// Dark mode. Runs in <head> so the saved choice is applied before the page is painted.
// With no saved choice the page follows the device setting (see style.css).
(function () {
  var root = document.documentElement;
  var KEY = 'theme';
  try {
    var saved = localStorage.getItem(KEY);
    if (saved === 'dark' || saved === 'light') root.dataset.theme = saved;
  } catch (e) { /* storage blocked: follow the device setting */ }

  var query = window.matchMedia('(prefers-color-scheme: dark)');
  function effective() { return root.dataset.theme || (query.matches ? 'dark' : 'light'); }
  function show(button) {
    var dark = effective() === 'dark';
    button.textContent = dark ? 'Light mode' : 'Dark mode';
    button.setAttribute('aria-label', dark ? 'Switch to light mode' : 'Switch to dark mode');
  }

  document.addEventListener('DOMContentLoaded', function () {
    var button = document.getElementById('theme');
    if (!button) return;
    show(button);
    button.addEventListener('click', function () {
      var next = effective() === 'dark' ? 'light' : 'dark';
      root.dataset.theme = next;
      try { localStorage.setItem(KEY, next); } catch (e) { /* not saved */ }
      show(button);
    });
    query.addEventListener('change', function () { show(button); });
  });
})();
