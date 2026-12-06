/* Book Keeper front end — plain JS, no build step. */
'use strict';

const app = document.getElementById('app');
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const ICONS = {
  back: '<path d="M15 6l-6 6 6 6"/>',
  scan: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2M7 8v8M10 8v8M13 8v8M17 8v8"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
  check: '<path d="M5 12l5 5L20 7"/>',
  chev: '<path d="M9 6l6 6-6 6"/>',
  sort: '<path d="M7 4v16M3 8l4-4 4 4M17 20V4M13 16l4 4 4-4"/>',
  mark: '<path d="M6 3h12v18l-6-4.5L6 21z"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  print: '<path d="M7 9V3h10v6M7 17H4v-7h16v7h-3M7 14h10v7H7z"/>',
  flash: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  ext: '<path d="M14 4h6v6M20 4l-9 9M18 14v6H4V6h6"/>',
};
const icon = (n, cls = '') => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n]}</svg>`;

const logo = (size = 36) => `<img class="logo" src="/icon.svg" width="${size}" height="${size}" alt="">`;

const STATUS = { to_read: 'To read', reading: 'Reading', finished: 'Finished' };
const COVER_COLORS = ['#2F4858', '#9A5B2E', '#3D5A40', '#5B4B73', '#8A3B3B', '#24505F', '#6B5B2E', '#B8492E', '#4A5A6A'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

async function api(path, opts = {}) {
  const init = { ...opts, headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) } };
  if (init.body && typeof init.body !== 'string') init.body = JSON.stringify(init.body);
  const r = await fetch('/api' + path, init);
  let data = null;
  try { data = await r.json(); } catch (_) { /* empty */ }
  // never settles, so the view that asked cannot draw its error over the sign-in screen
  if (r.status === 401 && path !== '/login') { signIn(data && data.detail, data && data.setup); return new Promise(() => {}); }
  if (!r.ok) {
    const d = data && data.detail;
    throw new Error(typeof d === 'string' ? d : Array.isArray(d) ? d.map((x) => x.msg).join('; ') : `Request failed (${r.status})`);
  }
  return data;
}

let toastTimer;
function toast(msg) {
  let t = $('.toast');
  if (!t) { t = document.createElement('div'); t.className = 'toast'; t.setAttribute('role', 'status'); }
  ($('.about-panel') || document.body).appendChild(t);
  t.textContent = msg;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.remove(), 3200);
}

const prefs = {
  get(k, d) { try { const v = localStorage.getItem('bk.' + k); return v === null ? d : JSON.parse(v); } catch (_) { return d; } },
  set(k, v) { try { localStorage.setItem('bk.' + k, JSON.stringify(v)); } catch (_) { /* private mode */ } },
};

// typed by one person, so the next one on this device must not see them
function clearPersonal() {
  try { ['lastSearch', 'olUser'].forEach((k) => localStorage.removeItem('bk.' + k)); } catch (_) { /* private mode */ }
}

// setup: there are no accounts yet, so the same form creates the first one
function signIn(message, setup) {
  $('.nav').hidden = true;
  closeAbout();
  if ($('#signin')) return;
  if (cleanup) { try { cleanup(); } catch (_) { /* ignore */ } cleanup = null; } // stops the camera
  renderSeq++;
  app.innerHTML = `
    <header class="top"><div class="row">${logo(64)}<div><h1 class="title">Book Keeper</h1><p class="sub">${setup ? 'Create your account' : 'Sign in to your library'}</p></div></div></header>
    <div class="content"><form class="card" id="signin">
      <label class="field">Name<input class="input" name="name" maxlength="64" autocomplete="username" autocapitalize="off" autocorrect="off" required></label>
      <label class="field">Password<input class="input" name="password" type="password" maxlength="1024" autocomplete="${setup ? 'new-password' : 'current-password'}"${setup ? ' minlength="8"' : ''} required></label>
      ${setup ? '<label class="field">Password again<input class="input" name="again" type="password" maxlength="1024" autocomplete="new-password" minlength="8" required></label>' : ''}
      <p class="note" id="signinMsg" role="alert">${esc(setup ? 'This is the first account on this server. Add more from the server console; see the README.' : message)}</p>
      <button class="btn primary">${setup ? 'Create account' : 'Sign in'}</button>
    </form></div>`;
  $('#signin').onsubmit = async (ev) => {
    ev.preventDefault();
    const { name, password, again } = ev.target.elements;
    const button = $('#signin button');
    const fail = (text) => {
      $('#signinMsg').textContent = text;
      $('#signinMsg').classList.add('warn');
      button.disabled = false;
    };
    if (setup && again.value !== password.value) return fail("The passwords don't match.");
    button.disabled = true;
    try {
      await api(setup ? '/setup' : '/login', { method: 'POST', body: { name: name.value, password: password.value } });
      clearPersonal();
      location.reload(); // keeps the address (a bookmark card link) and drops everything held in memory
    } catch (e) {
      fail(e.message);
    }
  };
}

function parseDate(s) {
  if (!s) return null;
  const m = String(s).match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/);
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0)) : null;
}
function fmtDate(s, withYear) {
  const d = parseDate(s);
  if (!d) return '';
  const y = withYear || d.getFullYear() !== new Date().getFullYear() ? `, ${d.getFullYear()}` : '';
  return `${MONTHS[d.getMonth()]} ${d.getDate()}${y}`;
}
function fmtTime(s) {
  const d = parseDate(s);
  return d ? d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }) : '';
}
const daysBetween = (a, b) => Math.max(1, Math.round((parseDate(b) - parseDate(a)) / 864e5) + 1);

function coverHTML(b, lg) {
  const t = (b.title || '?').replace(/^(the|a|an)\s+/i, '');
  let h = 0;
  for (const c of b.title || '') h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const img = b.cover_url ? `<img src="${esc(b.cover_url)}" alt="" loading="lazy" onerror="this.remove()">` : '';
  return `<div class="cover${lg ? ' lg' : ''}" aria-hidden="true" style="background:${COVER_COLORS[h % COVER_COLORS.length]}">${esc(t.charAt(0).toUpperCase())}${img}</div>`;
}

/* ---------------- About a book ---------------- */

function bigCover(b) {
  const large = b.cover_url && b.cover_url.replace(/-M\.jpg$/, '-L.jpg');
  return coverHTML({ ...b, cover_url: large }).replace('class="cover"', 'class="cover xl"');
}

// undefined: still loading, '': Open Library has none, null: the lookup failed
const summary = (workKey) => api(`/work/${workKey}/about`).then((r) => r.description || '', () => null);

function showSummary(el, text) {
  if (!el || !el.isConnected) return;
  if (!text) {
    el.innerHTML = `<p class="sub">${text === undefined ? 'Loading summary…' : text === null ? "Couldn't load the summary." : 'Open Library has no summary for this book.'}</p>`;
    return;
  }
  el.innerHTML = `<p class="summary clamp">${esc(text)}</p><button type="button" class="btn ghost" data-more>Read more</button>`;
  const p = el.firstElementChild, more = el.lastElementChild;
  more.hidden = p.scrollHeight <= p.clientHeight + 1;
  more.onclick = () => { p.classList.remove('clamp'); more.hidden = true; };
}

// one request per book however many places ask: the row, the panel and a series batch share it
function addOnce(book, body) {
  book.pending ||= api('/add/work', { method: 'POST', body }).then((a) => {
    Object.assign(book, { owned_id: a.id, added: !a.duplicate });
    return a;
  }).finally(() => { book.pending = null; });
  return book.pending;
}

function closeAbout() {
  const panel = $('.about-panel');
  if (!panel) return;
  window.removeEventListener('popstate', panel.onPop);
  panel.remove();
}

// A panel over the current screen, so search results and ticked boxes stay as they were.
function openAbout(book, { add, series = [] }) {
  if ($('.about-panel')) return;
  const panel = document.createElement('dialog');
  panel.className = 'about-panel';
  const authors = (book.authors || []).map((a) => a.name).join(', ') || 'Unknown';
  panel.innerHTML = `
    <div class="about-bar"><button type="button" class="btn" data-close>${icon('back', 'sm')}Close</button></div>
    <div class="about-body centered">${bigCover(book)}
      <h1>${esc(book.title)}</h1>
      <div class="sub">${esc(authors)}${book.first_publish_year ? ` · ${esc(book.first_publish_year)}` : ''}</div>
      ${seriesLinks(series)}
      <div class="about-action" data-action></div>
      <div class="about-text" data-about></div></div>`;
  const action = () => {
    $('[data-action]', panel).innerHTML = book.owned_id
      ? `<a class="btn block" href="#/book/${book.owned_id}">Open in library</a>`
      : `<button type="button" class="btn primary block" data-add-here${book.pending ? ' disabled' : ''}>${book.pending ? '<span class="spin"></span>' : 'Add to library'}</button>`;
  };
  // closing goes through history, so the phone's Back button and the Close button do the same thing
  let closing = false, then = null;
  const close = (go) => {
    if (closing) return;
    closing = true;
    then = go || null;
    history.back();
  };
  panel.onPop = () => { closeAbout(); if (then) location.hash = then; };
  panel.addEventListener('cancel', (e) => { e.preventDefault(); close(); });
  panel.addEventListener('close', () => { if (panel.isConnected) close(); });
  panel.onclick = async (e) => {
    if (e.target.closest('[data-close]')) return close();
    const link = e.target.closest('a[href^="#/"]');
    if (link) { e.preventDefault(); return close(link.getAttribute('href')); }
    if (!e.target.closest('[data-add-here]')) return;
    const added = add();
    action();
    try { await added; } catch (err) { toast(err.message); }
    if (panel.isConnected) action();
  };
  document.body.appendChild(panel);
  history.pushState({ about: true }, '');
  window.addEventListener('popstate', panel.onPop);
  panel.showModal();
  action();
  if (book.pending) book.pending.catch(() => {}).then(() => { if (panel.isConnected) action(); });
  const text = $('[data-about]', panel);
  showSummary(text);
  summary(book.ol_work_key).then((t) => showSummary(text, t));
}

function loadScript(src) {
  return new Promise((ok, fail) => {
    if ($(`script[src="${src}"]`)) return ok();
    const s = document.createElement('script');
    s.src = src; s.onload = ok; s.onerror = () => fail(new Error('Could not load ' + src));
    document.head.appendChild(s);
  });
}

/* ---------------- Library ---------------- */

function statusLine(b) {
  if (b.status === 'reading') {
    const bm = b.bookmark;
    const txt = bm && bm.page != null ? (b.page_count ? `p. ${bm.page}/${b.page_count}` : `p. ${bm.page}`) : 'Reading';
    const bar = bm && bm.percent != null ? `<div class="bar"><i style="width:${bm.percent}%"></i></div>` : '';
    return `<div class="row" style="gap:8px;margin-top:4px">${bar}<span class="st reading" style="margin:0">${esc(txt)}</span></div>`;
  }
  if (b.status === 'finished') return `<span class="st finished">${icon('check', 'sm')}Finished ${esc(fmtDate(b.finished_on))}</span>`;
  return `<span class="st to_read">To read · added ${esc(fmtDate(b.acquired_on))}</span>`;
}

function bookRow(b) {
  return `<a class="book-row" href="#/book/${b.id}">${coverHTML(b)}
    <div class="grow" style="display:flex;flex-direction:column;gap:3px">
      <div class="b-title">${esc(b.title)}</div>
      <div class="b-meta">${esc(b.author)} · ${esc(b.genre)}</div>
      ${statusLine(b)}
    </div>${icon('chev', 'sm')}</a>`;
}

async function viewLibrary() {
  const st = { status: prefs.get('status', ''), sort: prefs.get('sort', 'title'), dir: prefs.get('dir', 'asc'), q: '' };
  app.innerHTML = `
    <header class="top">
      <div class="row between">
        <div class="row">${logo()}<div><h1 class="title">My Library</h1><p class="sub" id="stats">&nbsp;</p></div></div>
        <a class="icon-btn" href="#/scan" aria-label="Scan a book barcode">${icon('scan')}</a>
      </div>
      <label class="search">${icon('search', 'sm')}<span class="sr">Search your library</span>
        <input type="search" id="q" placeholder="Search title, author, genre, ISBN" autocomplete="off"></label>
      <div class="chips" id="filters"></div>
    </header>
    <div class="sortbar" id="sorts"></div>
    <div class="content" id="list"><p class="empty"><span class="spin"></span></p></div>`;

  const FILTERS = [['', 'All'], ['reading', 'Reading'], ['to_read', 'To read'], ['finished', 'Finished']];
  const SORTS = [['title', 'Title'], ['author', 'Author'], ['genre', 'Genre'], ['added', 'Added'], ['finished', 'Finished']];
  let stats = {};

  function drawControls() {
    $('#filters').innerHTML = FILTERS.map(([id, l]) =>
      `<button class="chip" data-f="${id}" aria-pressed="${st.status === id}">${l} <span class="n">${id ? stats[id] ?? 0 : stats.total ?? 0}</span></button>`).join('');
    const dirLabel = ['added', 'finished'].includes(st.sort) ? (st.dir === 'asc' ? 'Oldest' : 'Newest') : (st.dir === 'asc' ? 'A–Z' : 'Z–A');
    $('#sorts').innerHTML = `${icon('sort', 'sm')}<span class="sr">Sort by</span>` + SORTS.map(([id, l]) =>
      `<button class="pill" data-s="${id}" aria-pressed="${st.sort === id}">${l}</button>`).join('') +
      `<button class="pill" id="dir" aria-label="Reverse sort order">${dirLabel}</button>`;
  }

  async function refresh() {
    const qs = new URLSearchParams({ sort: st.sort, dir: st.dir });
    if (st.status) qs.set('status', st.status);
    if (st.q) qs.set('q', st.q);
    try {
      const [s, books] = await Promise.all([api('/stats'), api('/books?' + qs)]);
      stats = s;
      $('#stats').textContent = `${s.total} books · ${s.reading} reading · ${s.finished} finished`;
      drawControls();
      $('#list').innerHTML = books.length ? books.map(bookRow).join('') :
        (s.total ? '<p class="empty">No books match.</p>' :
          `<div class="empty"><p>Your library is empty.</p><p><a class="btn primary" href="#/scan">${icon('scan')}Scan your first book</a></p><p><a href="#/import">or import from Open Library</a></p></div>`);
    } catch (e) {
      $('#list').innerHTML = `<p class="note warn">${esc(e.message)}</p>`;
    }
  }

  app.addEventListener('click', onClick);
  function onClick(ev) {
    const f = ev.target.closest('[data-f]'), s = ev.target.closest('[data-s]'), d = ev.target.closest('#dir');
    if (f) { st.status = f.dataset.f; prefs.set('status', st.status); refresh(); }
    else if (s) {
      if (st.sort !== s.dataset.s) st.dir = ['added', 'finished'].includes(s.dataset.s) ? 'desc' : 'asc';
      st.sort = s.dataset.s; prefs.set('sort', st.sort); prefs.set('dir', st.dir); refresh();
    } else if (d) { st.dir = st.dir === 'asc' ? 'desc' : 'asc'; prefs.set('dir', st.dir); refresh(); }
  }
  let deb;
  $('#q').addEventListener('input', (e) => { clearTimeout(deb); deb = setTimeout(() => { st.q = e.target.value.trim(); refresh(); }, 200); });
  drawControls();
  await refresh();
  return () => app.removeEventListener('click', onClick);
}

/* ---------------- Scan ---------------- */

function statusSeg(name, current) {
  return `<div class="seg" role="group" aria-label="Status">${Object.entries(STATUS).map(([id, l]) =>
    `<button type="button" class="pill" data-${name}="${id}" aria-pressed="${current === id}">${l}</button>`).join('')}</div>`;
}

function manualForm(isbn, status) {
  return `<form id="manual" class="card" style="padding:0;border:0;gap:10px">
    <label class="field">Title<input class="input" name="title" required></label>
    <label class="field">Author<input class="input" name="author"></label>
    <div class="row"><label class="field grow">ISBN<input class="input" name="isbn" value="${esc(isbn || '')}" inputmode="numeric"></label>
      <label class="field" style="width:110px">Pages<input class="input" name="page_count" inputmode="numeric"></label></div>
    <label class="field">Genre<input class="input" name="genre" list="genres"></label>
    <input type="hidden" name="status" value="${esc(status)}">
    <button class="btn primary big">Add to library</button></form>`;
}

async function submitManual(form) {
  const fd = Object.fromEntries(new FormData(form));
  const body = { title: fd.title, author: fd.author || null, isbn: fd.isbn || null, genre: fd.genre || null,
    page_count: fd.page_count ? parseInt(fd.page_count, 10) : null, status: fd.status || 'to_read' };
  const r = await api('/add/manual', { method: 'POST', body });
  toast(r.duplicate ? 'Already in your library' : `Added “${body.title}”`);
  return r;
}

async function genreDatalist() {
  try {
    const g = await api('/genres');
    let dl = $('#genres');
    if (!dl) { dl = document.createElement('datalist'); dl.id = 'genres'; document.body.appendChild(dl); }
    dl.innerHTML = g.map((n) => `<option value="${esc(n)}">`).join('');
  } catch (_) { /* optional */ }
}

async function viewScan() {
  let status = prefs.get('scanStatus', 'to_read');
  let autoAdd = prefs.get('autoAdd', false);
  let busy = false, lastCode = '', lastAt = 0, stream = null, timer = null, controls = null, stopped = false, current = null;

  document.body.classList.add('scan');
  app.innerHTML = `
    <div class="scan-top">
      <a href="#/" aria-label="Back to library">${icon('back')}</a>
      <div class="row" style="gap:8px">${logo(28)}<h1 style="font:600 18px var(--display)">Scan barcode</h1></div>
      <button type="button" id="torch" aria-label="Toggle flashlight" hidden>${icon('flash')}</button><span id="torchSpacer" style="width:44px"></span>
    </div>
    <div class="cam"><video id="video" playsinline muted></video>
      <div class="finder" aria-hidden="true"><b></b><b></b><b></b><b></b></div>
      <div class="cam-msg" id="camMsg">Starting camera…</div></div>
    <form class="scan-form" id="isbnForm">
      <label for="isbn" class="sr">ISBN</label>
      <input id="isbn" class="input" inputmode="numeric" autocomplete="off" placeholder="Type an ISBN or use a USB scanner">
      <button class="btn">Look up</button>
    </form>
    <section class="sheet" id="sheet" aria-label="Scan result"></section>`;

  function idle() {
    $('#sheet').innerHTML = `
      <div><div class="label" style="margin-bottom:6px">Add scanned books as</div>${statusSeg('st', status)}</div>
      <label class="row" style="min-height:44px;font-size:14px"><input type="checkbox" id="auto" ${autoAdd ? 'checked' : ''} style="width:20px;height:20px;accent-color:var(--accent)">
        Add automatically (no confirm step — good for scanning a whole shelf)</label>
      <p class="note">Point the camera at the barcode on the back cover. A USB or Bluetooth barcode scanner works too: it types into the box above and presses Enter.</p>`;
  }

  async function lookup(raw) {
    const isbn = String(raw).replace(/[^0-9Xx]/g, '');
    if (!isbn || busy) return;
    busy = true;
    if (navigator.vibrate) navigator.vibrate(60);
    $('#isbn').value = isbn;
    if (autoAdd) {
      try {
        const r = await api('/add/isbn', { method: 'POST', body: { isbn, status, via: 'scan' } });
        const b = await api('/books/' + r.id);
        toast(r.duplicate ? `Already have “${b.title}”` : `Added “${b.title}” · ${STATUS[status]}`);
        $('#sheet').insertAdjacentHTML('beforeend', `<p class="note ${r.duplicate ? 'warn' : 'ok'}">${r.duplicate ? 'Already owned' : 'Added'}: <a href="#/book/${r.id}">${esc(b.title)}</a></p>`);
      } catch (e) { toast(e.message); }
      $('#isbn').value = ''; busy = false; awaitScanner();
      return;
    }
    $('#sheet').innerHTML = `<p class="empty"><span class="spin"></span><br>Looking up ${esc(isbn)} on Open Library…</p>`;
    try {
      const r = await api('/lookup/' + encodeURIComponent(isbn));
      current = r.book;
      const b = r.book;
      const meta = [b.format, b.publisher, b.publish_year].filter(Boolean).map(esc).join(' · ');
      const owned = r.owned_id ? `<p class="note warn">Already in your library. <a href="#/book/${r.owned_id}">Open it</a></p>` :
        r.same_work_id ? `<p class="note warn">You own a different edition of this book. <a href="#/book/${r.same_work_id}">Open it</a></p>` : '';
      $('#sheet').innerHTML = `
        <div class="found">${icon('check', 'sm')}Found on Open Library</div>
        <div class="row" style="align-items:flex-start;gap:14px">${coverHTML(b, true)}
          <div class="grow" style="display:flex;flex-direction:column;gap:3px">
            <h2 style="font:700 21px/1.15 var(--display)">${esc(b.title)}</h2>
            ${b.subtitle ? `<div class="b-meta" style="white-space:normal">${esc(b.subtitle)}</div>` : ''}
            <div style="font-size:14px;color:var(--ink-2)">${esc(b.authors.map((a) => a.name).join(', ') || 'Unknown author')}</div>
            <div style="font-size:12px;color:var(--muted)">${meta}${b.page_count ? ` · ${b.page_count} pages` : ''}</div>
            <div style="font-size:12px;color:var(--muted)">ISBN ${esc(b.isbn13)}</div>
            <div class="row" style="flex-wrap:wrap;gap:6px;margin-top:4px"><span class="tag">${esc(b.genre || 'Uncategorized')}</span></div>
          </div></div>
        ${owned}
        <div><div class="label" style="margin-bottom:6px">Add as</div>${statusSeg('st', status)}</div>
        <div class="row" id="actions"><button type="button" class="btn" id="next">Scan next</button>
          <button type="button" class="btn primary grow" id="add">${r.owned_id ? 'Add another copy' : 'Add to library'}</button></div>`;
      $('#add').onclick = async () => {
        $('#add').disabled = true;
        try {
          const res = await api('/add/isbn', { method: 'POST', body: { isbn: b.isbn13, status, via: 'scan', force: !!r.owned_id } });
          $('#actions').innerHTML = `<span class="grow st finished" style="font-size:14px;margin:0">${icon('check', 'sm')}Added as “${STATUS[status]}”</span>
            <a class="btn" href="#/book/${res.id}">View</a><button type="button" class="btn primary" id="next">Scan next</button>`;
          $('#next').onclick = resume;
        } catch (e) { toast(e.message); $('#add').disabled = false; }
      };
      $('#next').onclick = resume;
    } catch (e) {
      current = null;
      $('#sheet').innerHTML = `<p class="note warn">${esc(e.message)}</p>
        <div class="row"><button type="button" class="btn" id="next">Scan again</button></div>
        <h2 style="font-size:16px">Add it by hand</h2>${manualForm(/^\d+$/.test(isbn) ? isbn : '', status)}`;
      $('#next').onclick = resume;
      genreDatalist();
      $('#manual').onsubmit = async (ev) => {
        ev.preventDefault();
        try { const res = await submitManual(ev.target); location.hash = '#/book/' + res.id; } catch (err) { toast(err.message); }
      };
      busy = false; // let them scan again without pressing anything
      return;
    }
  }

  // lets a USB scanner type straight in; on a touch screen focusing would pop the number pad uninvited
  function awaitScanner() { if (matchMedia('(pointer: fine)').matches) $('#isbn').focus(); }

  function resume() { busy = false; current = null; $('#isbn').value = ''; idle(); awaitScanner(); }

  function onCode(text) {
    const digits = String(text).replace(/\D/g, '');
    if (!/^97[89]\d{10}$/.test(digits)) return; // ignore price add-ons and non-book codes
    const now = Date.now();
    if (busy || (digits === lastCode && now - lastAt < 4000)) return;
    lastCode = digits; lastAt = now;
    lookup(digits);
  }

  async function startCamera() {
    const msg = (t, html) => { const m = $('#camMsg'); if (m) m.innerHTML = html || esc(t); };
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      msg('', 'The camera needs HTTPS (or localhost). Type the ISBN or use a USB scanner below, or open Book Keeper through your HTTPS reverse proxy.');
      return;
    }
    const constraints = { video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false };
    try {
      let native = false;
      if ('BarcodeDetector' in window) {
        try { native = (await window.BarcodeDetector.getSupportedFormats()).includes('ean_13'); } catch (_) { native = false; }
      }
      const video = $('#video');
      if (native) {
        stream = await navigator.mediaDevices.getUserMedia(constraints);
        if (stopped) return stream.getTracks().forEach((t) => t.stop());
        video.srcObject = stream;
        await video.play();
        const det = new window.BarcodeDetector({ formats: ['ean_13'] });
        const tick = async () => {
          if (stopped) return;
          try { if (!busy && video.readyState >= 2) { const codes = await det.detect(video); if (codes[0]) onCode(codes[0].rawValue); } } catch (_) { /* frame not ready */ }
          timer = setTimeout(tick, 200);
        };
        tick();
      } else {
        msg('Loading scanner…');
        await loadScript('/vendor/zxing-browser.min.js');
        if (stopped) return;
        const reader = new window.ZXingBrowser.BrowserMultiFormatReader();
        controls = await reader.decodeFromConstraints(constraints, video, (res) => { if (res) onCode(res.getText()); });
        if (stopped) controls.stop();
        stream = video.srcObject;
      }
      msg('Point at the ISBN barcode on the back cover');
      const track = stream && stream.getVideoTracks()[0];
      const caps = track && track.getCapabilities ? track.getCapabilities() : {};
      if (caps.torch) {
        let on = false;
        $('#torch').hidden = false; $('#torchSpacer').remove();
        $('#torch').onclick = () => { on = !on; track.applyConstraints({ advanced: [{ torch: on }] }).catch(() => {}); };
      }
    } catch (e) {
      msg('', `Camera unavailable (${esc(e.name || e.message)}). Type the ISBN or use a USB scanner below.<br><button type="button" class="btn" id="retryCam">Try again</button>`);
      const b = $('#retryCam'); if (b) b.onclick = () => { msg('Starting camera…'); startCamera(); };
    }
  }

  app.addEventListener('click', onClick);
  function onClick(ev) {
    const s = ev.target.closest('[data-st]');
    if (s) { status = s.dataset.st; prefs.set('scanStatus', status); $$('[data-st]').forEach((x) => x.setAttribute('aria-pressed', x === s)); }
  }
  app.addEventListener('change', onChange);
  function onChange(ev) { if (ev.target.id === 'auto') { autoAdd = ev.target.checked; prefs.set('autoAdd', autoAdd); } }
  $('#isbnForm').onsubmit = (ev) => { ev.preventDefault(); busy = false; lookup($('#isbn').value); };

  idle();
  awaitScanner();
  startCamera();

  return () => {
    stopped = true;
    clearTimeout(timer);
    if (controls) { try { controls.stop(); } catch (_) { /* ignore */ } }
    if (stream) stream.getTracks().forEach((t) => t.stop());
    app.removeEventListener('click', onClick);
    app.removeEventListener('change', onChange);
    document.body.classList.remove('scan');
  };
}

/* ---------------- Book detail ---------------- */

async function viewBook(id) {
  let b;
  let editing = false;
  let series = [];
  let about;
  const seq = renderSeq;
  try { b = await api('/books/' + id); } catch (e) {
    app.innerHTML = `<div class="content"><p class="note warn">${esc(e.message)}</p><a class="btn" href="#/">Back to library</a></div>`;
    return;
  }
  genreDatalist();

  function draw() {
    const bm = b.bookmark;
    const meta = [b.genre, b.format, b.publish_year].filter(Boolean).map(esc).join(' · ');
    const pct = bm && bm.percent != null ? bm.percent : null;
    const progress = b.status === 'reading' && bm && bm.page != null ? `
      <div class="card" style="gap:8px">
        <div class="row between"><span style="font-weight:600">Page ${bm.page}${b.page_count ? ` of ${b.page_count}` : ''}</span>
          ${pct != null ? `<span style="font:700 20px var(--display);color:var(--amber-ink)">${Math.round(pct)}%</span>` : ''}</div>
        ${pct != null ? `<div class="bar" style="height:8px;flex:none"><i style="width:${pct}%"></i></div>` : ''}
        <div class="sub">${b.started_on ? `Started ${esc(fmtDate(b.started_on))}` : ''}${b.page_count ? ` · ${Math.max(0, b.page_count - bm.page)} pages to go` : ''}</div>
      </div>` : '';
    const finished = b.status === 'finished' ? `
      <div class="row" style="padding:14px;border-radius:14px;background:var(--accent-fill);color:#fff">
        ${icon('check')}<div class="grow"><div style="font-weight:600">Finished ${esc(fmtDate(b.finished_on, true))}</div>
        <div style="font-size:13px;color:#D1FAE5">${b.started_on ? `${daysBetween(b.started_on, b.finished_on)} days` : ''}${b.page_count ? `${b.started_on ? ' · ' : ''}${b.page_count} pages` : ''}</div></div>
        <button type="button" class="btn" data-status="reading" style="background:transparent;color:#fff;border-color:rgba(255,255,255,.55)">Read again</button></div>` : '';
    const current = bm ? `<div class="bm-now">
        <div class="bm-big">${bm.page != null ? `p. ${bm.page}` : ''}${bm.page != null && bm.chapter ? ' · ' : ''}${bm.chapter ? `Ch. ${esc(bm.chapter)}` : ''}</div>
        ${bm.note ? `<div style="font-size:14px;color:var(--ink-2)">“${esc(bm.note)}”</div>` : ''}
        <div class="sub">Saved ${esc(fmtDate(bm.created_at))}, ${esc(fmtTime(bm.created_at))}</div></div>` :
      `<p class="note">${b.status === 'finished' ? 'Finished — bookmark cleared.' : 'No bookmark yet. Save one when you put the book down.'}</p>`;
    const form = `<form id="bmForm" style="display:flex;flex-direction:column;gap:10px">
        <div class="row"><label class="field grow">Page<input class="input" name="page" inputmode="numeric" value="${bm && bm.page != null ? bm.page : ''}" autofocus></label>
        <label class="field grow">Chapter<input class="input" name="chapter" value="${esc(bm ? bm.chapter || '' : '')}"></label></div>
        <label class="field">Note (optional)<input class="input" name="note" placeholder="Where you stopped, a thought, a quote…"></label>
        <div class="row"><button type="button" class="btn" id="cancelBm">Cancel</button><button class="btn amber grow">Save bookmark</button></div></form>`;
    const hist = (b.history || []).filter((h) => !h.is_current).slice(0, 8);

    app.innerHTML = `
      <div class="row between" style="background:var(--surface);padding:8px">
        <a href="#/" class="btn ghost" aria-label="Back to library">${icon('back')}</a>
        <span class="row" style="gap:8px;font-weight:600">${logo(28)}Book</span>
        <button type="button" class="btn ghost danger" id="del" aria-label="Remove from library">${icon('trash')}</button>
      </div>
      <div class="book-head centered">
        ${bigCover(b)}
        <div style="display:flex;flex-direction:column;align-items:center;gap:4px">
          <h1 style="font:700 24px/1.1 var(--display);letter-spacing:-0.01em">${esc(b.title)}</h1>
          ${b.subtitle ? `<div class="sub" style="margin:0">${esc(b.subtitle)}</div>` : ''}
          <div style="font-size:14px;color:var(--ink-2)">${esc(b.author)}</div>
          <div style="font-size:12px;color:var(--muted)">${meta}</div>
          ${b.isbn13 ? `<div style="font-size:12px;color:var(--muted)">ISBN ${esc(b.isbn13)}</div>` : ''}
          <span class="badge ${b.status}" style="margin-top:4px">${STATUS[b.status]}</span>
          <div id="bookSeries" style="display:flex;flex-direction:column">${seriesLinks(series)}</div>
        </div>
      </div>
      <div class="content">
        ${b.ol_work_key ? '<div class="card"><h2 style="font-size:15px">About this book</h2><div id="summary"></div></div>' : ''}
        ${statusSeg('status', b.status)}
        ${finished}${progress}
        <div class="card">
          <div class="row">${icon('mark')}<h2 class="grow" style="font-size:15px">Your bookmark</h2>
            <a href="#/bookmark/${b.id}" style="min-height:44px;display:flex;align-items:center;font-weight:600;font-size:13px">Bookmark card</a></div>
          ${editing ? form : current + (b.status !== 'finished' ? '<button type="button" class="btn" id="editBm">Update bookmark</button>' : '')}
          ${hist.length ? `<div style="display:flex;flex-direction:column;gap:6px;border-top:1px solid var(--line);padding-top:10px">
            <span class="label">History</span>${hist.map((h) => `<div class="hist"><span>${h.page != null ? `p. ${h.page}` : ''}${h.chapter ? ` · Ch. ${esc(h.chapter)}` : ''}${h.note ? ` — ${esc(h.note)}` : ''}</span><span>${esc(fmtDate(h.created_at))}</span></div>`).join('')}</div>` : ''}
        </div>
        <div class="card">
          <h2 style="font-size:15px">Details</h2>
          <div class="row"><label class="field grow">Genre<input class="input" id="genre" list="genres" value="${esc(b.genre === 'Uncategorized' ? '' : b.genre)}" placeholder="Uncategorized"></label>
            <label class="field" style="width:110px">Pages<input class="input" id="pages" inputmode="numeric" value="${b.page_count || ''}"></label></div>
          <div class="field">Rating<div class="stars" role="group" aria-label="Rating">${[1, 2, 3, 4, 5].map((n) =>
            `<button type="button" data-rate="${n}" aria-label="${n} star${n > 1 ? 's' : ''}" aria-pressed="${(b.rating || 0) >= n}">★</button>`).join('')}</div></div>
          <label class="field">Notes<textarea class="input" id="notes" rows="3">${esc(b.notes || '')}</textarea></label>
          <div class="sub">Added ${esc(fmtDate(b.acquired_on, true))} via ${esc(b.added_via.replace('_', ' '))}${b.ol_work_key ? ` · <a href="https://openlibrary.org/works/${esc(b.ol_work_key)}" target="_blank" rel="noopener">Open Library ${icon('ext', 'sm')}</a>` : ''}</div>
        </div>
        ${b.status !== 'finished' ? `<button type="button" class="btn primary big block" data-status="finished">${icon('check')}Mark as finished</button>` : ''}
      </div>`;

    const bmForm = $('#bmForm');
    if (bmForm) {
      bmForm.onsubmit = async (ev) => {
        ev.preventDefault();
        const fd = Object.fromEntries(new FormData(bmForm));
        const page = fd.page.trim() ? parseInt(fd.page, 10) : null;
        if (fd.page.trim() && (Number.isNaN(page) || page < 0)) return toast('Page must be a number');
        try {
          b = await api(`/books/${b.id}/bookmarks`, { method: 'POST', body: { page, chapter: fd.chapter, note: fd.note } });
          editing = false; draw(); toast('Bookmark saved');
        } catch (e) { toast(e.message); }
      };
      $('#cancelBm').onclick = () => { editing = false; draw(); };
    }
    const eb = $('#editBm'); if (eb) eb.onclick = () => { editing = true; draw(); };
    $('#del').onclick = async () => {
      if (!confirm(`Remove “${b.title}” from your library? Its bookmarks go too.`)) return;
      try { await api('/books/' + b.id, { method: 'DELETE' }); toast('Removed'); location.hash = '#/'; } catch (e) { toast(e.message); }
    };
    $('#genre').onchange = (e) => patch({ genre: e.target.value });
    $('#pages').onchange = (e) => { const n = parseInt(e.target.value, 10); if (n > 0) patch({ page_count: n }); };
    $('#notes').onchange = (e) => patch({ notes: e.target.value }, 'Notes saved');
    showSummary($('#summary'), about);
  }

  async function patch(body, msg) {
    try { b = await api('/books/' + b.id, { method: 'PATCH', body }); draw(); if (msg) toast(msg); } catch (e) { toast(e.message); }
  }

  app.addEventListener('click', onClick);
  function onClick(ev) {
    const s = ev.target.closest('[data-status]'), r = ev.target.closest('[data-rate]');
    if (s && s.dataset.status !== b.status) patch({ status: s.dataset.status }, s.dataset.status === 'finished' ? 'Marked as finished' : `Moved to ${STATUS[s.dataset.status]}`);
    if (r) { const n = +r.dataset.rate; patch({ rating: b.rating === n ? 0 : n }); }
  }
  draw();
  if (b.ol_work_key) {
    summary(b.ol_work_key).then((t) => {
      about = t;
      if (seq === renderSeq) showSummary($('#summary'), about);
    });
    // no series line is better than an error: this is an extra on the page
    api('/series/for/' + b.ol_work_key).then((r) => {
      if (seq !== renderSeq) return;
      series = r.series;
      const el = $('#bookSeries');
      if (el) el.innerHTML = seriesLinks(series);
    }).catch(() => {});
  }
  return () => app.removeEventListener('click', onClick);
}

/* ---------------- Bookmark card ---------------- */

const BM_COLORS = ['#1E3140', '#3B2A1E', '#23392B', '#3A2540'];

async function viewBookmark(id) {
  let b;
  try { b = await api('/books/' + id); } catch (e) {
    app.innerHTML = `<div class="content"><p class="note warn">${esc(e.message)}</p></div>`; return;
  }
  let color = prefs.get('bmColor', BM_COLORS[0]);
  const bm = b.bookmark || (b.history || [])[0] || null;
  const link = `${location.origin}/#/book/${b.id}`;
  let qrSvg = '';
  try { const q = window.qrcode(0, 'M'); q.addData(link); q.make(); qrSvg = q.createSvgTag({ cellSize: 4, margin: 0, scalable: true }); } catch (_) { qrSvg = ''; }
  const pct = bm && bm.percent != null ? bm.percent : null;
  const d = bm ? parseDate(bm.created_at) : null;
  const when = d ? d.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' }) : '';

  function draw() {
    app.innerHTML = `
      <div class="row between no-print" style="background:var(--surface);padding:8px">
        <a href="#/book/${b.id}" class="btn ghost" aria-label="Back to book">${icon('back')}</a>
        <span class="row" style="gap:8px;font-weight:600">${logo(28)}Bookmark card</span>
        <button type="button" class="btn ghost" id="print" aria-label="Print bookmark">${icon('print')}</button>
      </div>
      <div class="bm-wrap">
        <div class="swatches no-print" role="group" aria-label="Bookmark colour">${BM_COLORS.map((c) =>
          `<button type="button" data-c="${c}" style="background:${c}" aria-label="Colour ${c}" aria-pressed="${c === color}"></button>`).join('')}</div>
        <article class="bookmark" style="background:${color}">
          <div style="display:flex;flex-direction:column;gap:14px">
            <div class="hole" aria-hidden="true"></div>
            <div class="brand">${icon('mark', 'sm')}Book Keeper</div>
            <div><h1>${esc(b.title)}</h1><p class="by">${esc(b.author)}</p></div>
          </div>
          <div class="mid">
            <span class="lbl">${bm && bm.page != null ? 'Left off at page' : bm ? 'Left off at' : 'Not started yet'}</span>
            <div class="pg">${bm && bm.page != null ? bm.page : bm && bm.chapter ? 'Ch. ' + esc(bm.chapter) : '—'}</div>
            <div class="of">${[b.page_count && bm && bm.page != null ? `of ${b.page_count}` : '', bm && bm.chapter && bm.page != null ? `Chapter ${esc(bm.chapter)}` : ''].filter(Boolean).join(' · ')}</div>
            ${pct != null ? `<div class="bar"><i style="width:${pct}%"></i></div><div class="pct">${Math.round(pct)}% read${b.page_count ? ` · ${Math.max(0, b.page_count - bm.page)} pages to go` : ''}</div>` : ''}
          </div>
          ${bm && bm.note ? `<p class="quote">“${esc(bm.note)}”</p>` : '<span></span>'}
          <div style="display:flex;flex-direction:column;gap:16px">
            ${bm ? `<div class="saved">Saved ${esc(when)}<br>${esc(fmtTime(bm.created_at))}</div>` : ''}
            <div class="row" style="gap:14px"><div class="qr" role="img" aria-label="QR code linking to this book">${qrSvg}</div>
              <div style="font-size:13px;line-height:1.4;color:#E5E7EB">Scan to open this book in Book Keeper and resume.</div></div>
          </div>
        </article>
        <p class="sub no-print" style="text-align:center;max-width:320px">Print it (2 × 6 in) or screenshot it. The QR code opens this book on your Book Keeper server.</p>
      </div>`;
    $('#print').onclick = () => window.print();
  }
  app.addEventListener('click', onClick);
  function onClick(ev) { const c = ev.target.closest('[data-c]'); if (c) { color = c.dataset.c; prefs.set('bmColor', color); draw(); } }
  draw();
  return () => app.removeEventListener('click', onClick);
}

/* ---------------- Import ---------------- */

async function viewImport() {
  let tab = prefs.get('importTab', 'search');
  let status = prefs.get('importStatus', 'to_read');
  const TABS = [['search', 'Search'], ['log', 'Reading log'], ['list', 'ISBN list'], ['manual', 'By hand']];

  app.innerHTML = `
    <header class="top">
      <div class="row">${logo()}<div><h1 class="title">Import</h1><p class="sub">Pull book details from Open Library</p></div></div>
      <div class="seg" style="padding:4px;border-radius:12px;background:var(--bg)" id="tabs"></div>
    </header>
    <div class="content" id="panel"></div>
    <div class="content" style="padding-top:0"><div class="card" style="flex-direction:row;align-items:center">
      <div class="grow"><h2 style="font-size:15px">Backup</h2><div class="sub">Download your whole library as a spreadsheet.</div></div>
      <a class="btn" href="/api/export.csv" download>Export CSV</a></div>
      <div class="card" style="flex-direction:row;align-items:center">
      <div class="grow"><h2 style="font-size:15px">Account</h2><div class="sub" id="who">&nbsp;</div></div>
      <button type="button" class="btn" id="signout">Sign out</button></div>
      <div class="card"><h2 style="font-size:15px">Appearance</h2>
        <div class="seg" role="group" aria-label="Appearance" id="theme">${[['light', 'Light'], ['dark', 'Dark'], ['system', 'System']].map(([id, l]) =>
          `<button type="button" class="pill" data-theme-choice="${id}">${l}</button>`).join('')}</div></div></div>`;

  function drawTheme(choice) {
    const on = ['light', 'dark'].includes(choice) ? choice : 'system';
    $$('#theme button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.themeChoice === on));
  }
  $('#theme').onclick = (e) => {
    const choice = e.target.dataset.themeChoice;
    if (!choice) return;
    // shortcut: with storage blocked the choice cannot be saved and the page keeps following the device
    prefs.set('theme', choice);
    applyTheme();
    drawTheme(choice);
  };
  drawTheme(prefs.get('theme', 'system'));

  $('#signout').onclick = async () => {
    try { await api('/logout', { method: 'POST' }); } catch (e) { toast(e.message); return; }
    clearPersonal();
    location.replace('/');
  };
  // also notices an expired session on this tab before Export CSV is tapped
  api('/me').then((me) => { const who = $('#who'); if (who) who.textContent = `Signed in as ${me.name}`; })
    .catch((e) => toast(e.message));

  function drawTabs() {
    $('#tabs').innerHTML = TABS.map(([id, l]) => `<button type="button" class="pill" data-tab="${id}" aria-pressed="${tab === id}" style="border:0;${tab === id ? 'background:var(--raised);box-shadow:0 1px 2px rgba(0,0,0,.1);color:var(--ink)' : 'background:transparent'}">${l}</button>`).join('');
  }
  const addAs = () => `<div><div class="label" style="margin-bottom:6px">Add as</div>${statusSeg('ist', status)}</div>`;

  function drawPanel() {
    const p = $('#panel');
    if (tab === 'search') {
      p.innerHTML = `<form id="sForm" class="row"><label class="search grow" style="background:var(--surface);border-color:var(--line-2);height:48px">${icon('search', 'sm')}<span class="sr">Search Open Library</span>
          <input type="search" name="q" placeholder="Title, author or ISBN" value="${esc(prefs.get('lastSearch', ''))}" autocomplete="off"></label>
          <button class="btn primary">Search</button></form>${addAs()}<div id="results" style="display:flex;flex-direction:column;gap:10px"></div>`;
      let search = 0; // a reply to an older search must not land in a newer one
      $('#sForm').onsubmit = async (ev) => {
        ev.preventDefault();
        const q = ev.target.q.value.trim();
        if (q.length < 2) return;
        prefs.set('lastSearch', q);
        const run = ++search;
        const digits = q.replace(/[\s-]/g, '');
        const typedIsbn = /^(\d{9}[\dXx]|\d{13})$/.test(digits) ? digits : null;
        const out = $('#results');
        const res = [];
        let page = 0;
        out.innerHTML = '<p class="empty"><span class="spin"></span></p>';
        const action = (r, i) => r.owned_id
          ? `<a class="st finished" href="#/book/${r.owned_id}" style="margin:0">${icon('check', 'sm')}${r.added ? 'Added' : 'In library'}</a>`
          : `<button type="button" class="btn" style="color:var(--accent);border-color:var(--accent)" data-add="${i}" aria-label="Add ${esc(r.title)}"${r.pending ? ' disabled' : ''}>${r.pending ? '<span class="spin"></span>' : 'Add'}</button>`;
        const row = (r, i) => `
            <div class="book-row"><button type="button" class="about-open" data-open="${i}" aria-label="About ${esc(r.title)}">${coverHTML(r)}</button>
              <div class="grow" style="display:flex;flex-direction:column;gap:3px">
                <button type="button" class="about-open text" data-open="${i}"><span class="b-title">${esc(r.title)}</span>
                  <span class="b-meta">${esc(r.authors.map((a) => a.name).join(', ') || 'Unknown')}${r.first_publish_year ? ` · ${esc(r.first_publish_year)}` : ''}</span></button>
                ${seriesLinks(r.series)}</div>
              <span data-act="${i}">${action(r, i)}</span></div>`;
        const paint = (i) => {
          const cell = $(`[data-act="${i}"]`, out);
          if (run === search && cell) cell.innerHTML = action(res[i], i);
        };
        const addRow = (i) => {
          const r = res[i];
          const added = addOnce(r, { ol_work_key: r.ol_work_key, isbn13: typedIsbn, status });
          paint(i);
          return added.finally(() => paint(i));
        };
        const load = async () => {
          const found = await api(`/search?q=${encodeURIComponent(q)}&page=${page + 1}`);
          if (run !== search) return;
          if (!page) {
            out.innerHTML = '<p class="sub" style="margin:0" id="count"></p><div id="rows" style="display:flex;flex-direction:column;gap:10px"></div><button type="button" class="btn block" id="more">Show more</button>';
          }
          page += 1;
          $('#rows', out).insertAdjacentHTML('beforeend', found.results.map((r, i) => row(r, res.length + i)).join(''));
          res.push(...found.results);
          const more = page * 20 < found.total;
          $('#count', out).textContent = more ? `Showing ${res.length} of ${found.total}` : `${res.length} result${res.length === 1 ? '' : 's'}`;
          $('#more', out).hidden = !more;
        };
        out.onclick = async (e) => {
          if (e.target.closest('#more')) {
            const more = $('#more', out);
            more.disabled = true; more.innerHTML = '<span class="spin"></span>';
            try { await load(); } catch (err) { toast(err.message); }
            more.disabled = false; more.textContent = 'Show more';
            return;
          }
          const open = e.target.closest('[data-open]');
          if (open) {
            const i = +open.dataset.open;
            openAbout(res[i], { add: () => addRow(i), series: res[i].series });
            return;
          }
          const btn = e.target.closest('[data-add]');
          if (btn) addRow(+btn.dataset.add).catch((err) => toast(err.message));
        };
        try { await load(); } catch (e) { if (run === search) out.innerHTML = `<p class="note warn">${esc(e.message)}</p>`; }
      };
    } else if (tab === 'log') {
      p.innerHTML = `<form id="lForm" class="card">
          <div><h2 style="font-size:16px">Import your Open Library reading log</h2><p class="sub">Your reading log must be public on openlibrary.org (Settings › Privacy).</p></div>
          <label class="field">Open Library username<input class="input" name="username" value="${esc(prefs.get('olUser', ''))}" required autocapitalize="off" autocomplete="off"></label>
          <div style="display:flex;flex-direction:column"><span class="field">Shelves to import</span>
            ${[['want-to-read', 'Want to Read', 'To read'], ['currently-reading', 'Currently Reading', 'Reading'], ['already-read', 'Already Read', 'Finished']].map(([v, l, m]) =>
              `<label class="row" style="min-height:44px"><input type="checkbox" name="shelf" value="${v}" checked style="width:20px;height:20px;accent-color:var(--accent)">${l}<span class="sub" style="margin-left:auto">→ ${m}</span></label>`).join('')}
          </div>
          <button class="btn primary big">Import</button>
          <p class="sub" style="margin:0">Books you already own are skipped. Large logs can take a minute.</p>
          <div id="lOut"></div></form>`;
      $('#lForm').onsubmit = async (ev) => {
        ev.preventDefault();
        const f = ev.target;
        const shelves = $$('input[name=shelf]:checked', f).map((x) => x.value);
        if (!shelves.length) return toast('Pick at least one shelf');
        prefs.set('olUser', f.username.value.trim());
        const btn = $('button', f); btn.disabled = true; btn.innerHTML = '<span class="spin"></span> Importing…';
        try {
          const s = await api('/import/reading-log', { method: 'POST', body: { username: f.username.value.trim(), shelves } });
          $('#lOut').innerHTML = `<p class="note ok">Added ${s.added} book${s.added === 1 ? '' : 's'} · skipped ${s.skipped} already owned${s.failed ? ` · ${s.failed} failed` : ''}.</p>
            <a class="btn" href="#/">Go to library</a>`;
        } catch (e) { $('#lOut').innerHTML = `<p class="note warn">${esc(e.message)}</p>`; }
        btn.disabled = false; btn.textContent = 'Import';
      };
    } else if (tab === 'list') {
      p.innerHTML = `<form id="iForm" class="card">
          <div><h2 style="font-size:16px">Paste a list of ISBNs</h2><p class="sub">One per line (or comma-separated), ISBN-10 or ISBN-13. Each one is looked up on Open Library.</p></div>
          <label class="field"><span class="sr">ISBN list</span><textarea class="input" name="isbns" rows="7" style="font-family:var(--mono);font-size:14px" placeholder="9780441172719&#10;0553418025"></textarea></label>
          ${addAs()}
          <button class="btn primary big">Look up all</button><div id="iOut"></div></form>`;
      $('#iForm').onsubmit = async (ev) => {
        ev.preventDefault();
        const btn = $('button.primary', ev.target); btn.disabled = true; btn.innerHTML = '<span class="spin"></span> Looking up…';
        try {
          const r = await api('/import/isbns', { method: 'POST', body: { isbns: ev.target.isbns.value, status } });
          const c = r.counts;
          const misses = r.results.filter((x) => x.result === 'not_found' || x.result === 'invalid');
          $('#iOut').innerHTML = `<p class="note ok">Added ${c.added} · already owned ${c.duplicate} · not found ${c.not_found} · invalid ${c.invalid}</p>` +
            (misses.length ? `<table class="res"><tbody>${misses.map((m) => `<tr><td style="font-family:var(--mono)">${esc(m.input)}</td><td>${esc(m.detail)}</td></tr>`).join('')}</tbody></table>` : '');
        } catch (e) { $('#iOut').innerHTML = `<p class="note warn">${esc(e.message)}</p>`; }
        btn.disabled = false; btn.textContent = 'Look up all';
      };
    } else {
      p.innerHTML = `<div class="card"><div><h2 style="font-size:16px">Add a book by hand</h2><p class="sub">For books Open Library doesn't have.</p></div>${addAs()}${manualForm('', status)}</div>`;
      genreDatalist();
      $('#manual').onsubmit = async (ev) => {
        ev.preventDefault();
        ev.target.status.value = status;
        try { const r = await submitManual(ev.target); location.hash = '#/book/' + r.id; } catch (e) { toast(e.message); }
      };
    }
  }

  app.addEventListener('click', onClick);
  function onClick(ev) {
    const t = ev.target.closest('[data-tab]'), s = ev.target.closest('[data-ist]');
    if (t) { tab = t.dataset.tab; prefs.set('importTab', tab); drawTabs(); drawPanel(); }
    if (s) { status = s.dataset.ist; prefs.set('importStatus', status); $$('[data-ist]').forEach((x) => x.setAttribute('aria-pressed', x === s)); }
  }
  drawTabs(); drawPanel();
  return () => app.removeEventListener('click', onClick);
}

/* ---------------- Series ---------------- */

const seriesLinks = (list) => (list || []).map((s) =>
  `<a class="series" href="#/series/${esc(s.key)}">${esc(s.name)}${s.position ? ` · Book ${esc(s.position)}` : ''}</a>`).join('');

async function viewSeries(key) {
  const seq = renderSeq;
  let stopped = false, adding = false;
  let status = prefs.get('importStatus', 'to_read');
  const stop = () => { stopped = true; };
  app.innerHTML = `
    <div class="row between" style="background:var(--surface);padding:8px">
      <button type="button" class="btn ghost" id="back" aria-label="Back">${icon('back')}</button>
      <span class="row" style="gap:8px;font-weight:600">${logo(28)}Series</span><span style="width:54px"></span></div>
    <div class="content" id="series"><p class="empty"><span class="spin"></span></p></div>`;
  $('#back').onclick = () => history.back();
  const box = $('#series');
  let s;
  try { s = await api('/series/' + key); } catch (e) {
    if (seq === renderSeq) box.innerHTML = `<p class="note warn">${esc(e.message)}</p>`;
    return stop;
  }
  if (seq !== renderSeq) return stop;

  const owned = () => s.books.filter((b) => b.owned_id).length;
  const state = (b, i) => {
    if (b.pending) return '<span class="spin"></span>';
    if (b.owned_id) return `<a class="st finished" href="#/book/${b.owned_id}" style="margin:0">${icon('check', 'sm')}${b.added ? 'Added' : 'In library'}</a>`;
    return `${b.failed ? '<span class="st" style="color:var(--danger);margin:0">Failed</span>' : ''}<label class="pick"><input type="checkbox" data-pick="${i}" aria-label="Select ${esc(b.title)}"${b.picked ? ' checked' : ''}></label>`;
  };
  box.innerHTML = `
    <div><h1 class="title" style="font-size:24px">${esc(s.name)}</h1><p class="sub" id="have"></p></div>
    <div><div class="label" style="margin-bottom:6px">Add as</div>${statusSeg('ist', status)}</div>
    <div id="books" style="display:flex;flex-direction:column;gap:10px">${s.books.map((b, i) => `
      <div class="book-row series-row"><span class="series-no">${esc(b.position ?? '–')}</span>
        <button type="button" class="about-open" data-open="${i}" aria-label="About ${esc(b.title)}">${coverHTML(b)}</button>
        <button type="button" class="about-open text grow" data-open="${i}"><span class="b-title">${esc(b.title)}</span><span class="b-meta">${esc(b.first_publish_year ?? '')}</span></button>
        <span class="row" style="gap:8px" data-state="${i}">${state(b, i)}</span></div>`).join('')}</div>
    <div class="row series-actions"><button type="button" class="btn" id="all">Select all missing</button>
      <button type="button" class="btn primary grow" id="addSel"></button></div>`;

  function refresh() {
    const picked = s.books.filter((b) => b.picked && !b.owned_id).length;
    $('#have', box).textContent = `You have ${owned()} of ${s.books.length}`;
    $('#addSel', box).textContent = `Add ${picked} selected`;
    $('#addSel', box).disabled = adding || !picked;
    $('#all', box).disabled = adding || owned() === s.books.length;
    $$('[data-pick], [data-ist]', box).forEach((el) => (el.disabled = adding));
  }
  function paint(i) {
    if (stopped) return;
    $(`[data-state="${i}"]`, box).innerHTML = state(s.books[i], i);
    refresh();
  }
  function addAt(i) {
    const b = s.books[i];
    const added = addOnce(b, { ol_work_key: b.ol_work_key, isbn13: null, status });
    b.failed = false;
    paint(i);
    return added.then(() => { b.picked = false; }, (e) => { b.failed = true; throw e; }).finally(() => paint(i));
  }
  async function addPicked() {
    adding = true;
    refresh();
    // one at a time: kinder to Open Library, and leaving the screen stops the rest
    for (const [i, b] of s.books.entries()) {
      if (stopped) return;
      if (!b.picked || b.owned_id) continue;
      try { await addAt(i); } catch (e) { if (!stopped) toast(`${b.title}: ${e.message}`); }
    }
    if (stopped) return;
    adding = false;
    refresh();
  }
  box.onchange = (ev) => {
    const pick = ev.target.dataset.pick;
    if (pick !== undefined) { s.books[+pick].picked = ev.target.checked; refresh(); }
  };
  box.onclick = (ev) => {
    const choice = ev.target.closest('[data-ist]');
    const open = ev.target.closest('[data-open]');
    if (open) {
      const i = +open.dataset.open, b = s.books[i];
      openAbout(b, { add: () => addAt(i), series: [{ key, name: s.name, position: b.position }] });
    } else if (choice) {
      status = choice.dataset.ist;
      prefs.set('importStatus', status);
      $$('[data-ist]', box).forEach((x) => x.setAttribute('aria-pressed', x === choice));
    } else if (ev.target.closest('#all')) {
      s.books.forEach((b) => { if (!b.owned_id) b.picked = true; });
      $$('[data-pick]', box).forEach((el) => (el.checked = true));
      refresh();
    } else if (ev.target.closest('#addSel')) addPicked();
  };
  refresh();
  return stop;
}

/* ---------------- Router ---------------- */

const ROUTES = [
  [/^#?\/?$/, viewLibrary, 'library'],
  [/^#\/scan$/, viewScan, 'scan'],
  [/^#\/import$/, viewImport, 'import'],
  [/^#\/book\/(\d+)$/, viewBook, 'library'],
  [/^#\/bookmark\/(\d+)$/, viewBookmark, 'library'],
  [/^#\/series\/(OL\d+L)$/, viewSeries, 'library'],
];
let cleanup = null;
let renderSeq = 0;

async function render() {
  const seq = ++renderSeq;
  closeAbout();
  $('.nav').hidden = false;
  if (cleanup) { try { cleanup(); } catch (_) { /* ignore */ } cleanup = null; }
  const hash = location.hash || '#/';
  const [, view, nav] = ROUTES.find(([re]) => re.test(hash)) || ROUTES[0];
  const args = (hash.match(ROUTES.find(([re]) => re.test(hash))?.[0] || /$^/) || []).slice(1);
  $$('.nav a').forEach((a) => (a.dataset.nav === nav ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
  window.scrollTo(0, 0);
  const c = await view(...args);
  if (seq !== renderSeq) { if (typeof c === 'function') c(); return; }
  cleanup = typeof c === 'function' ? c : null;
}

window.addEventListener('hashchange', render);
render();
