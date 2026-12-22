const API_URL = (window.APP_CONFIG && window.APP_CONFIG.API_URL) || '';
const $ = (id) => document.getElementById(id);
let lists = [];
let items = [];
let current = null; // id of the open list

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

// Runs an action and shows any failure in the banner.
async function run(action) {
  $('error').hidden = true;
  try {
    await action();
  } catch (err) {
    $('error').textContent = err instanceof TypeError ? 'Cannot reach the server. Check your connection.' : err.message;
    $('error').hidden = false;
  }
}

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

// Resolves to the typed value (or true) on confirm, null on cancel.
function ask({ title, message = '', value, ok = 'Save', danger = false }) {
  const dialog = $('dialog');
  const input = $('dialog-input');
  $('dialog-title').textContent = title;
  $('dialog-message').textContent = message;
  input.hidden = value === undefined;
  input.value = value ?? '';
  input.maxLength = 500;
  $('dialog-ok').textContent = ok;
  $('dialog-ok').className = danger ? 'danger solid' : 'primary';
  dialog.returnValue = '';
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => {
      if (dialog.returnValue !== 'ok') return resolve(null);
      resolve(value === undefined ? true : input.value);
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

function renderLists() {
  $('lists').replaceChildren(...lists.map((list) => el('li', {},
    el('a', { href: `#list-${list.id}`, className: list.id === current ? 'active' : '' },
      el('span', { textContent: list.name }),
      el('span', { className: 'badge', textContent: list.open_count, title: `${list.open_count} open` })),
  )));
  $('no-lists').hidden = lists.length > 0;
}

function renderDetail() {
  const list = lists.find((l) => l.id === current);
  $('detail').hidden = !list;
  $('pick').hidden = Boolean(list);
  document.body.classList.toggle('viewing', Boolean(list));
  if (!list) return;

  list.open_count = items.filter((i) => !i.done).length;
  $('list-name').textContent = list.name;
  $('count').textContent = `${list.open_count} open ${list.open_count === 1 ? 'item' : 'items'}`;
  items.sort((a, b) => a.done - b.done || a.id - b.id);
  $('items').replaceChildren(...items.map(renderItem));
  if (!items.length) $('items').append(el('li', { className: 'empty', textContent: 'Nothing here yet. Add your first item above.' }));
  renderLists();
}

function renderItem(item) {
  const box = el('input', { type: 'checkbox', checked: item.done, id: `item-${item.id}` });
  box.addEventListener('change', () => run(async () => {
    try {
      Object.assign(item, await api('PATCH', `/items/${item.id}`, { done: box.checked }));
    } finally {
      renderDetail();
    }
  }));

  const edit = el('button', { textContent: 'Edit', ariaLabel: `Edit ${item.text}` });
  edit.addEventListener('click', async () => {
    const text = await ask({ title: 'Edit item', value: item.text });
    if (text === null) return;
    run(async () => {
      Object.assign(item, await api('PATCH', `/items/${item.id}`, { text }));
      renderDetail();
    });
  });

  const remove = el('button', { textContent: 'Delete', className: 'danger', ariaLabel: `Delete ${item.text}` });
  remove.addEventListener('click', () => run(async () => {
    await api('DELETE', `/items/${item.id}`);
    items = items.filter((i) => i.id !== item.id);
    renderDetail();
  }));

  return el('li', { className: item.done ? 'done' : '' },
    box, el('label', { htmlFor: box.id, textContent: item.text }), edit, remove);
}

// The open list is kept in the URL, so a refresh stays on it.
async function openFromUrl() {
  const id = Number(location.hash.match(/^#list-(\d+)$/)?.[1]);
  current = lists.some((l) => l.id === id) ? id : null;
  items = [];
  renderLists();
  if (!current) return renderDetail();
  $('detail').hidden = true;
  const loaded = await api('GET', `/lists/${id}/items`);
  if (current !== id) return; // the user has moved on
  items = loaded;
  renderDetail();
}

// Clears the field only after the server has accepted the value.
function onAdd(formId, field, action) {
  const form = $(formId);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const button = form.querySelector('button');
    if (button.disabled) return;
    button.disabled = true;
    run(async () => {
      await action(form.elements[field].value);
      form.reset();
    }).finally(() => { button.disabled = false; });
  });
}

onAdd('new-list', 'name', async (name) => {
  const list = await api('POST', '/lists', { name });
  lists.push(list);
  location.hash = `list-${list.id}`;
});

onAdd('new-item', 'text', async (text) => {
  const item = await api('POST', `/lists/${current}/items`, { text });
  if (item.list_id !== current) return;
  items.push(item);
  renderDetail();
});

$('rename').addEventListener('click', async () => {
  const list = lists.find((l) => l.id === current);
  const name = await ask({ title: 'Rename list', value: list.name });
  if (name === null) return;
  run(async () => {
    Object.assign(list, await api('PATCH', `/lists/${list.id}`, { name }));
    renderDetail();
  });
});

$('delete-list').addEventListener('click', async () => {
  const list = lists.find((l) => l.id === current);
  const yes = await ask({
    title: 'Delete this list?',
    message: `“${list.name}” and all its items will be permanently deleted.`,
    ok: 'Delete list',
    danger: true,
  });
  if (!yes) return;
  run(async () => {
    await api('DELETE', `/lists/${list.id}`);
    lists = lists.filter((l) => l.id !== list.id);
    location.hash = '';
  });
});

$('logout').addEventListener('click', () => run(async () => {
  await api('POST', '/auth/logout');
  location.assign('/login');
}));

window.addEventListener('hashchange', () => run(openFromUrl));
// The Back button must not show a signed-out user cached data.
window.addEventListener('pageshow', (event) => { if (event.persisted) location.reload(); });

run(async () => {
  const [me, all] = await Promise.all([api('GET', '/auth/me'), api('GET', '/lists')]);
  $('who').textContent = me.identifier;
  lists = all;
  await openFromUrl();
});
