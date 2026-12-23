const API_URL = (window.APP_CONFIG && window.APP_CONFIG.API_URL) || '';
const $ = (id) => document.getElementById(id);
let lists = []; // every list the person can see: their own and shared with them
let items = []; // the open list's items, in the server's order (by position)
let current = null; // id of the open list
let filter = 'all'; // all | open | done
let pendingFocus = null; // where to put the keyboard after the next navigation

async function api(method, url, body) {
  const res = await fetch(`${API_URL}/api${url}`, {
    method,
    credentials: 'include',
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body && JSON.stringify(body),
  });
  if (res.status === 401) {
    location.assign('/login');
    return new Promise(() => {});
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || 'Something went wrong. Please try again.');
  return data;
}

const problem = (err) => (err instanceof TypeError ? 'Cannot reach the server. Check your connection.' : err.message);

// Runs an action and shows any failure in the banner.
async function run(action) {
  $('error').hidden = true;
  try {
    await action();
  } catch (err) {
    $('error').textContent = problem(err);
    $('error').hidden = false;
  }
}

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith('aria-') || key.startsWith('data-') || key === 'role') node.setAttribute(key, value);
    else node[key] = value;
  }
  node.append(...children);
  return node;
}

// Screen readers: announce what just happened in a polite live region.
function say(message) {
  const status = $('status');
  status.textContent = '';
  setTimeout(() => { status.textContent = message; }, 60);
}

// Rebuilding the page would drop the keyboard's place, so every control that can
// have focus carries a data-focus key and we put focus back on the same key.
const focusKey = () => document.activeElement?.dataset?.focus || null;
function focusByKey(key) {
  const target = key && document.querySelector(`[data-focus="${key}"]`);
  if (target && !target.disabled) target.focus();
}
const keyed = (node, key) => { node.dataset.focus = key; return node; };

// Dates are plain "YYYY-MM-DD" strings, compared in the person's own time zone.
const pad = (n) => String(n).padStart(2, '0');
function today() {
  const now = new Date();
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}
function formatDate(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

// Dialog helper. Resolves to null on cancel. With `value` it asks for text (and a due date
// when `date` is given) and resolves to { value, date }; without it, to true on confirm.
function ask({ title, message = '', value, label = 'Value', date, ok = 'Save', danger = false }) {
  const dialog = $('dialog');
  const input = $('dialog-input');
  $('dialog-title').textContent = title;
  $('dialog-message').textContent = message;
  input.hidden = value === undefined;
  input.value = value ?? '';
  input.maxLength = 500;
  input.setAttribute('aria-label', label);
  $('dialog-date-row').hidden = date === undefined;
  $('dialog-date').value = date || '';
  $('dialog-ok').textContent = ok;
  $('dialog-ok').className = danger ? 'danger solid' : 'primary';
  dialog.returnValue = '';
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => {
      if (dialog.returnValue !== 'ok') return resolve(null);
      resolve(value === undefined ? true : { value: input.value, date: $('dialog-date').value || null });
    }, { once: true });
  });
}
// Enter in the text box should save, not press Cancel (the first button).
$('dialog-input').addEventListener('keydown', (event) => {
  if (event.key === 'Enter') {
    event.preventDefault();
    $('dialog').close('ok');
  }
});
$('dialog-date-clear').addEventListener('click', () => { $('dialog-date').value = ''; });

const currentList = () => lists.find((l) => l.id === current);
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

function listLink(list) {
  const note = list.role === 'member' ? `by ${list.owner}` : list.member_count ? `Shared with ${list.member_count}` : '';
  const open = plural(list.open_count, 'open item', 'open items');
  const link = el('a', { href: `#list-${list.id}` },
    el('span', { className: 'list-name' }, el('span', { textContent: list.name }), note ? el('small', { textContent: note }) : ''),
    el('span', { className: 'badge' }, el('span', { 'aria-hidden': 'true', textContent: list.open_count }), el('span', { className: 'sr-only', textContent: `, ${open}` })));
  if (list.id === current) link.setAttribute('aria-current', 'page');
  return el('li', {}, keyed(link, `list-${list.id}`));
}

function renderLists() {
  const key = focusKey();
  const mine = lists.filter((l) => l.role === 'owner');
  const shared = lists.filter((l) => l.role !== 'owner');
  $('lists').replaceChildren(...mine.map(listLink));
  $('shared-lists').replaceChildren(...shared.map(listLink));
  $('shared-section').hidden = shared.length === 0;
  $('no-lists').hidden = lists.length > 0;
  focusByKey(key);
}

const EMPTY = {
  all: 'Nothing here yet. Add your first item above.',
  open: 'No open items. Nice work!',
  done: 'No completed items yet.',
};
const matches = (item) => filter === 'all' || (filter === 'done') === item.done;
const FILTER_SAYS = { all: 'Showing all items.', open: 'Showing open items.', done: 'Showing done items.' };

function renderDetail(key = focusKey()) {
  const list = currentList();
  $('detail').hidden = !list;
  $('pick').hidden = Boolean(list);
  document.body.classList.toggle('viewing', Boolean(list));
  document.title = list ? `${list.name} · Ticklist` : 'Ticklist';
  if (!list) return renderLists();

  const owner = list.role === 'owner';
  for (const id of ['share', 'rename', 'delete-list']) $(id).hidden = !owner;
  $('leave').hidden = owner;
  const note = $('role-note');
  note.hidden = owner && !list.member_count;
  note.textContent = owner
    ? `Shared with ${plural(list.member_count, 'person', 'people')}.`
    : `Shared with you by ${list.owner}. You can edit items, but not rename, delete or share the list.`;

  const doneCount = items.filter((i) => i.done).length;
  list.open_count = items.length - doneCount;
  $('list-name').textContent = list.name;
  $('count').textContent = plural(list.open_count, 'open item', 'open items');

  for (const button of document.querySelectorAll('[data-filter]')) {
    button.setAttribute('aria-pressed', String(button.dataset.filter === filter));
  }
  $('clear-done').disabled = doneCount === 0;
  $('clear-done').textContent = doneCount ? `Clear completed (${doneCount})` : 'Clear completed';

  const visible = items.filter(matches);
  $('items').replaceChildren(...visible.map(renderItem));
  if (!visible.length) $('items').append(el('li', { className: 'empty', textContent: EMPTY[items.length ? filter : 'all'] }));
  $('reorder-help').hidden = visible.length < 2;
  renderLists();
  focusByKey(key);
}

function renderItem(item) {
  const overdue = Boolean(item.due_date) && !item.done && item.due_date < today();
  const dueId = `due-${item.id}`;

  const box = keyed(el('input', { type: 'checkbox', checked: item.done, id: `item-${item.id}` }), `box-${item.id}`);
  if (item.due_date) box.setAttribute('aria-describedby', dueId);
  box.addEventListener('change', () => run(async () => {
    try {
      Object.assign(item, await api('PATCH', `/items/${item.id}`, { done: box.checked }));
      say(`${item.text} marked ${item.done ? 'done' : 'not done'}.`);
    } finally {
      renderDetail();
    }
  }));

  const edit = keyed(el('button', { type: 'button', textContent: 'Edit', 'aria-label': `Edit ${item.text}` }), `edit-${item.id}`);
  edit.addEventListener('click', async () => {
    const result = await ask({ title: 'Edit item', value: item.text, label: 'Item text', date: item.due_date });
    if (result === null) return;
    run(async () => {
      Object.assign(item, await api('PATCH', `/items/${item.id}`, { text: result.value, due_date: result.date }));
      say(`${item.text} updated.`);
      renderDetail();
    });
  });

  const remove = keyed(el('button', { type: 'button', textContent: 'Delete', className: 'danger', 'aria-label': `Delete ${item.text}` }), `del-${item.id}`);
  remove.addEventListener('click', () => run(async () => {
    const shown = items.filter(matches);
    const next = shown[shown.indexOf(item) + 1] || shown[shown.indexOf(item) - 1]; // where the keyboard goes next
    await api('DELETE', `/items/${item.id}`);
    items = items.filter((i) => i.id !== item.id);
    say(`${item.text} deleted.`);
    renderDetail(next ? `box-${next.id}` : null);
    if (!next) $('new-item').elements.text.focus();
  }));

  const content = el('div', { className: 'content' }, el('label', { htmlFor: box.id, textContent: item.text }));
  if (item.due_date) {
    const when = item.due_date === today() && !item.done ? 'Due today' : `Due ${formatDate(item.due_date)}`;
    content.append(el('span', { id: dueId, className: 'due', textContent: overdue ? `Overdue, ${formatDate(item.due_date)}` : when }));
  }

  const grip = keyed(el('button', {
    type: 'button', className: 'grip', title: 'Drag, or use the arrow keys, to reorder',
    'aria-label': `Reorder ${item.text}`, 'aria-describedby': 'reorder-help',
  }, el('span', { 'aria-hidden': 'true', textContent: '⠿' })), `grip-${item.id}`);
  grip.addEventListener('keydown', (event) => {
    const where = { ArrowUp: 'up', ArrowDown: 'down', Home: 'top', End: 'bottom' }[event.key];
    if (!where || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    moveItem(item.id, where);
  });

  const li = el('li', { className: ['item', item.done && 'done', overdue && 'overdue'].filter(Boolean).join(' ') },
    grip, box, content, edit, remove);
  li.dataset.id = item.id;
  return li;
}

// ---- Reordering: drag, touch, or keyboard. All three end up here. ----
// The same rule as the server: the given items swap among the places they already hold,
// so a filtered view only moves what it shows.
function applyOrder(ids) {
  const chosen = new Set(ids);
  const byId = new Map(items.map((i) => [i.id, i]));
  const places = items.flatMap((item, n) => (chosen.has(item.id) ? [n] : []));
  const next = [...items];
  places.forEach((place, k) => { next[place] = byId.get(ids[k]); });
  items = next;
  items.forEach((item, n) => { item.position = n + 1; });
}

let saving = Promise.resolve(); // saves go one after another so they cannot arrive out of order
function saveOrder(ids) {
  const listId = current;
  saving = saving.then(() => run(async () => {
    try {
      await api('PUT', `/lists/${listId}/items/order`, { ids });
    } catch (err) {
      if (current === listId) { // put the screen back to what the server has
        items = await api('GET', `/lists/${listId}/items`);
        renderDetail();
      }
      throw err;
    }
  }));
}

function announceMove(id, ids) {
  const item = items.find((i) => i.id === id);
  say(`${item.text} moved to position ${ids.indexOf(id) + 1} of ${ids.length}.`);
}

function moveItem(id, where) {
  const ids = items.filter(matches).map((i) => i.id);
  const from = ids.indexOf(id);
  const to = { up: from - 1, down: from + 1, top: 0, bottom: ids.length - 1 }[where];
  if (to < 0 || to >= ids.length || to === from) {
    return say(where === 'up' || where === 'top' ? 'Already first.' : 'Already last.');
  }
  ids.splice(from, 1);
  ids.splice(to, 0, id);
  applyOrder(ids);
  saveOrder(ids);
  renderDetail(`grip-${id}`);
  announceMove(id, ids);
}

// The handle is the only draggable part, so the checkbox, text and buttons keep working
// and a finger can still scroll the page. The fallback mode makes touch screens work too.
Sortable.create($('items'), {
  draggable: 'li.item',
  handle: '.grip',
  animation: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 150,
  forceFallback: true,
  ghostClass: 'dragging',
  onEnd(event) {
    if (event.oldIndex === event.newIndex) return;
    const ids = [...$('items').querySelectorAll('li.item')].map((li) => Number(li.dataset.id));
    applyOrder(ids);
    saveOrder(ids);
    renderDetail();
    announceMove(Number(event.item.dataset.id), ids);
  },
});

for (const button of document.querySelectorAll('[data-filter]')) {
  button.addEventListener('click', () => {
    filter = button.dataset.filter;
    renderDetail();
    const shown = items.filter(matches).length;
    say(`${FILTER_SAYS[filter]} ${plural(shown, 'item', 'items')}.`);
  });
}

$('clear-done').addEventListener('click', async () => {
  const count = items.filter((i) => i.done).length;
  if (!count) return;
  const yes = await ask({
    title: 'Clear completed items?',
    message: `${plural(count, 'completed item', 'completed items')} will be permanently deleted from this list.`,
    ok: 'Clear completed',
    danger: true,
  });
  if (!yes) return;
  run(async () => {
    await api('DELETE', `/lists/${current}/items/completed`);
    items = items.filter((i) => !i.done);
    renderDetail(null);
    $('new-item').elements.text.focus(); // the button is now disabled, so move on
    say(`Cleared ${plural(count, 'completed item', 'completed items')}.`);
  });
});

// ---- Opening lists ----
// The open list is kept in the URL, so a refresh stays on it.
async function openFromUrl() {
  const id = Number(location.hash.match(/^#list-(\d+)$/)?.[1]);
  // A list shared with you after this page loaded is not known yet, so ask again before giving up.
  if (id && !lists.some((l) => l.id === id)) lists = await api('GET', '/lists');
  current = lists.some((l) => l.id === id) ? id : null;
  items = [];
  renderLists();
  if (!current) return renderDetail();
  $('detail').hidden = true;
  const loaded = await api('GET', `/lists/${id}/items`);
  if (current !== id) return; // the person has moved on
  items = loaded;
  renderDetail();
}

// After the person navigates, move the keyboard (and the screen reader) to the new view.
function landOnView() {
  const target = pendingFocus;
  pendingFocus = null;
  if (!current) return $('lists-heading').focus();
  if (target === 'new-item') $('new-item').elements.text.focus();
  else $('list-name').focus();
}

// Clears the form only after the server has accepted the values.
function onAdd(formId, action) {
  const form = $(formId);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const button = form.querySelector('button');
    if (button.disabled) return;
    button.disabled = true;
    run(async () => {
      await action(form.elements);
      form.reset();
    }).finally(() => { button.disabled = false; });
  });
}

onAdd('new-list', async (fields) => {
  const list = await api('POST', '/lists', { name: fields.name.value });
  lists.push(list);
  pendingFocus = 'new-item';
  say(`List ${list.name} created.`);
  location.hash = `list-${list.id}`;
});

onAdd('new-item', async (fields) => {
  const item = await api('POST', `/lists/${current}/items`, { text: fields.text.value, due_date: fields.due_date.value || null });
  if (item.list_id !== current) return;
  items.push(item);
  renderDetail();
  say(`${item.text} added.`);
});

$('rename').addEventListener('click', async () => {
  const list = currentList();
  const result = await ask({ title: 'Rename list', value: list.name, label: 'List name' });
  if (result === null) return;
  run(async () => {
    Object.assign(list, await api('PATCH', `/lists/${list.id}`, { name: result.value }));
    renderDetail();
    say(`List renamed to ${list.name}.`);
  });
});

$('delete-list').addEventListener('click', async () => {
  const list = currentList();
  const yes = await ask({
    title: 'Delete this list?',
    message: `“${list.name}” and all its items will be permanently deleted${list.member_count ? ' for everyone it is shared with' : ''}.`,
    ok: 'Delete list',
    danger: true,
  });
  if (!yes) return;
  run(async () => {
    await api('DELETE', `/lists/${list.id}`);
    lists = lists.filter((l) => l.id !== list.id);
    say(`List ${list.name} deleted.`);
    location.hash = '';
  });
});

$('leave').addEventListener('click', async () => {
  const list = currentList();
  const yes = await ask({
    title: 'Leave this list?',
    message: `“${list.name}” will disappear from your lists. ${list.owner} can share it with you again.`,
    ok: 'Leave list',
    danger: true,
  });
  if (!yes) return;
  run(async () => {
    await api('DELETE', `/lists/${list.id}/members/me`);
    lists = lists.filter((l) => l.id !== list.id);
    say(`You left ${list.name}.`);
    location.hash = '';
  });
});

// ---- Sharing ----
let sharing = null; // { owner, members: [{ id, identifier }] } for the open list

function renderPeople() {
  const rows = sharing.members.map((person) => {
    const stop = el('button', { type: 'button', className: 'danger', textContent: 'Remove', 'aria-label': `Stop sharing with ${person.identifier}` });
    stop.addEventListener('click', () => removePerson(person));
    return el('li', {}, el('span', { textContent: person.identifier }), stop);
  });
  $('people').replaceChildren(el('li', {}, el('span', { textContent: `${sharing.owner} (you, owner)` })), ...rows);
  currentList().member_count = sharing.members.length;
  renderDetail();
}

async function removePerson(person) {
  $('share-error').hidden = true;
  try {
    await api('DELETE', `/lists/${current}/members/${person.id}`);
    sharing.members = sharing.members.filter((m) => m.id !== person.id);
    renderPeople();
    say(`Stopped sharing with ${person.identifier}.`);
    $('share-input').focus();
  } catch (err) {
    $('share-error').textContent = problem(err);
    $('share-error').hidden = false;
  }
}

$('share').addEventListener('click', () => run(async () => {
  const list = currentList();
  $('share-title').textContent = `Share “${list.name}”`;
  $('share-error').hidden = true;
  $('share-input').value = '';
  sharing = await api('GET', `/lists/${list.id}/members`);
  renderPeople();
  $('share-dialog').showModal();
  $('share-input').focus();
}));

$('share-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const input = $('share-input');
  $('share-error').hidden = true;
  try {
    const person = await api('POST', `/lists/${current}/members`, { identifier: input.value });
    sharing.members = [...sharing.members, person].sort((a, b) => a.identifier.localeCompare(b.identifier));
    renderPeople();
    say(`Shared with ${person.identifier}.`);
    input.value = '';
  } catch (err) {
    $('share-error').textContent = problem(err);
    $('share-error').hidden = false;
  }
  input.focus();
});
$('share-close').addEventListener('click', () => $('share-dialog').close());

// ---- Page level ----
$('logout').addEventListener('click', () => run(async () => {
  await api('POST', '/auth/logout');
  location.assign('/login');
}));

// The skip link moves focus without touching the address, so a refresh keeps the open list.
document.querySelector('.skip').addEventListener('click', (event) => {
  event.preventDefault();
  $('main').focus();
});

window.addEventListener('hashchange', () => run(async () => {
  if (location.hash && !/^#list-\d+$/.test(location.hash)) return; // some other link, not a list
  await openFromUrl();
  landOnView();
}));
// The Back button must not show a signed-out user cached data.
window.addEventListener('pageshow', (event) => { if (event.persisted) location.reload(); });

// Shared lists change while you are away; catch up when you come back to the tab.
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible' || document.querySelector('dialog[open]')) return;
  run(async () => {
    lists = await api('GET', '/lists');
    if (current && !lists.some((l) => l.id === current)) { location.hash = ''; return; }
    if (current) items = await api('GET', `/lists/${current}/items`);
    renderDetail();
  });
});

run(async () => {
  const [me, all] = await Promise.all([api('GET', '/auth/me'), api('GET', '/lists')]);
  $('who').textContent = me.identifier;
  lists = all;
  await openFromUrl();
});
