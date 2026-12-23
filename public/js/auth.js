const API_URL = (window.APP_CONFIG && window.APP_CONFIG.API_URL) || '';
const signup = location.pathname === '/signup';
const $ = (id) => document.getElementById(id);

if (signup) {
  document.title = 'Sign up · Ticklist';
  $('title').textContent = 'Create your account';
  $('submit').textContent = 'Sign up';
  $('switch-text').textContent = 'Already have an account?';
  $('switch-link').textContent = 'Log in';
  $('switch-link').href = '/login';
  $('password').autocomplete = 'new-password';
  $('hint').hidden = false;
}

$('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  $('error').hidden = true;
  $('submit').disabled = true;
  try {
    const res = await fetch(`${API_URL}/api/auth/${signup ? 'signup' : 'login'}`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ identifier: $('identifier').value, password: $('password').value }),
    });
    if (res.ok) return location.assign('/');
    const data = await res.json().catch(() => ({}));
    throw new Error(data.error || 'Something went wrong. Please try again.');
  } catch (err) {
    $('error').textContent = err instanceof TypeError ? 'Cannot reach the server. Check your connection.' : err.message;
    $('error').hidden = false;
    $('submit').disabled = false;
    // Put the keyboard where the problem is: the first empty field, else the password.
    ($('identifier').value.trim() ? $('password') : $('identifier')).focus();
  }
});
