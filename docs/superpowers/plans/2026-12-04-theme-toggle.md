# Light / Dark / System Theme Toggle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the user choose Light, Dark or System appearance.

**Architecture:** A small blocking script in `<head>` resolves the saved choice to `data-theme="light|dark"` on `<html>`. CSS variables switch on that attribute. A card on the Import page changes the choice.

**Tech Stack:** Vanilla JS and CSS; `node` for the one self-check.

**Spec:** `docs/superpowers/specs/2026-12-04-theme-toggle-design.md`

## Global Constraints

- No new dependencies.
- Storage key `bk.theme`, JSON-encoded (what `prefs.set('theme', v)` writes). Values `light`, `dark`, `system`; default `system`.
- No change to the scanner camera area, the bookmark card or printed output. The scanner's result sheet follows the theme.
- Light mode looks exactly as it does today.
- Work on branch `dev`. Never push to `main`. Keep each file's existing line endings.

## Review Focus

- `localStorage` blocked or holding junk: page still loads and follows the device.
- Device theme changes while the app is open: follows only when the choice is System.
- White text on a lightened accent or amber in dark mode: buttons, finished panel, toast, selected chips must stay readable.
- Printing the bookmark page while in dark mode: output matches light mode.
- Native controls (inputs, checkboxes, scrollbars) in dark mode: dark, not white.

---

### Task 1: Theme resolution and dark palette

**Files:**
- Create: `app/static/theme.js`, `tests/test_theme.js`
- Modify: `app/static/index.html` (head), `app/static/styles.css`, `app/static/app.js` (two inline styles)

**Interfaces:**
- Produces: global `applyTheme(): void`, reading `bk.theme` and setting `document.documentElement.dataset.theme` to `light` or `dark`.

- [ ] **Step 1: Write the failing test** in `tests/test_theme.js`

```js
const assert = require('node:assert');
const fs = require('node:fs');
const vm = require('node:vm');
const src = fs.readFileSync(__dirname + '/../app/static/theme.js', 'utf8');

function load(stored, deviceDark) {
  let onChange;
  const mq = { matches: deviceDark, addEventListener: (_, f) => { onChange = f; } };
  const ctx = {
    document: { documentElement: { dataset: {} } },
    localStorage: { getItem: (k) => { assert.equal(k, 'bk.theme'); if (stored instanceof Error) throw stored; return stored; } },
    matchMedia: () => mq,
  };
  vm.runInNewContext(src, ctx);
  return { theme: () => ctx.document.documentElement.dataset.theme, device: (d) => { mq.matches = d; onChange(); } };
}

for (const [stored, deviceDark, want] of [
  [null, false, 'light'], [null, true, 'dark'],
  ['"system"', true, 'dark'], ['"light"', true, 'light'], ['"dark"', false, 'dark'],
  ['junk', true, 'dark'], [new Error('blocked'), true, 'dark'],
]) assert.equal(load(stored, deviceDark).theme(), want, `${stored} ${deviceDark}`);

const sys = load(null, false); sys.device(true); assert.equal(sys.theme(), 'dark');
const fixed = load('"light"', false); fixed.device(true); assert.equal(fixed.theme(), 'light');
console.log('theme ok');
```

- [ ] **Step 2:** Run `node tests/test_theme.js`. Expected: FAIL, `ENOENT ... theme.js`.

- [ ] **Step 3: Implement `app/static/theme.js`**: define `applyTheme()`, call it once, and call it again on the `change` event of `matchMedia('(prefers-color-scheme: dark)')`. Storage reads are wrapped in `try`; anything other than `light` or `dark` means follow the device.

- [ ] **Step 4:** In `index.html`, add `<script src="/theme.js"></script>` immediately before the stylesheet link (no `defer`, so it runs before first paint).

- [ ] **Step 5: Edit `styles.css`**

New variables in `:root`, equal to today's colours:
`--accent-fill: #1F6F54; --accent-fill-hover: #174F3C; --amber-fill: #B45309; --on-ink: #fff; --raised: #FFFFFF; --bm-now: #FDF6EC;`

Dark block, inside `@media screen` so print stays light:

```css
@media screen {
  :root[data-theme="dark"] {
    color-scheme: dark;
    --bg: #0F1318; --surface: #181E25; --ink: #F3F4F6; --ink-2: #D1D5DB; --muted: #9CA3AF; --line: #29313B; --line-2: #3A4450;
    --accent: #5CC4A0; --accent-dark: #8AD9BC; --accent-tint: #17352B;
    --amber: #F0A04B; --amber-ink: #F5B46B; --amber-tint: #36260F; --amber-track: #3D3020;
    --danger: #F97066;
    --on-ink: #111827; --raised: #2C353F; --bm-now: #2A2115;
  }
}
```

`--accent-fill`, `--accent-fill-hover` and `--amber-fill` are not overridden: they carry white text.

Repoint:
- `.btn.primary` background and border, `.icon-btn` background: `--accent-fill`; `.btn.primary:hover`: `--accent-fill-hover`
- `.btn.amber` background and border: `--amber-fill`
- `.chip[aria-pressed="true"]` and `.toast` text: `--on-ink`
- `.bm-now` background: `--bm-now`

- [ ] **Step 6: Edit inline styles in `app.js`**: line 409 finished panel `background:var(--accent)` becomes `var(--accent-fill)`; line 577 selected tab `background:#fff` becomes `var(--raised)`.

- [ ] **Step 7:** Run `node tests/test_theme.js && node --check app/static/app.js`. Expected: `theme ok`, exit 0.

- [ ] **Step 8:** Commit `feat: add dark palette that follows the device theme`.

### Task 2: Appearance control on the Import page

**Files:**
- Modify: `app/static/app.js` (`viewImport`, from line 561)

**Interfaces:**
- Consumes: `applyTheme()`, `prefs.get/set`.

- [ ] **Step 1:** After the Backup card, inside the same `.content` wrapper, add a `.card` with `<h2 style="font-size:15px">Appearance</h2>` and a `<div class="seg" role="group" aria-label="Appearance" id="theme">` holding three `<button type="button" class="pill">` with `data-theme-choice` of `light`, `dark`, `system`, labelled Light, Dark, System. Give the wrapper a flex gap through its existing `.content` class (the two cards are siblings).

- [ ] **Step 2:** On click: `prefs.set('theme', choice)`, `applyTheme()`, update `aria-pressed` on all three. Initial `aria-pressed` comes from `prefs.get('theme', 'system')`; an unknown value shows System.

- [ ] **Step 3:** `shortcut:` if storage is blocked the choice cannot be saved and `applyTheme()` falls back to the device; add that one-line comment at the handler.

- [ ] **Step 4:** Run `node tests/test_theme.js && node --check app/static/app.js`. Expected: `theme ok`, exit 0.

- [ ] **Step 5: Browser check** (app run as in README). Pass means:
  - Each of the three buttons changes the page and survives a reload with no white flash.
  - With System selected, switching the device theme updates the open page; with Light or Dark it does not.
  - In Dark: Library, book detail (reading and finished), all Import tabs, scan result sheet and a toast are readable; inputs are dark.
  - In Dark: print preview of a bookmark card matches Light.

- [ ] **Step 6:** Commit `feat: add light/dark/system toggle`.
