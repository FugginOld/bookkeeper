// Loaded blocking in <head> so the theme is set before first paint.
const darkQuery = matchMedia('(prefers-color-scheme: dark)');

function applyTheme() {
  let choice;
  try { choice = JSON.parse(localStorage.getItem('bk.theme')); } catch (_) { /* blocked or junk: follow the device */ }
  document.documentElement.dataset.theme = choice === 'light' || choice === 'dark' ? choice : darkQuery.matches ? 'dark' : 'light';
}

darkQuery.addEventListener('change', applyTheme);
applyTheme();
