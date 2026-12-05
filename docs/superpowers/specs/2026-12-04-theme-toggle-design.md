# Light / Dark / System theme toggle

Status: approved 2026-12-04.

**Intent:** let the user choose Light or Dark, or follow the device (System).

**Goals:** three-way choice; System is the default and follows device changes live; choice persists per device; no flash of the wrong theme on load.

**Non-goals:** server-side or synced preference; a Settings screen.

**Anti-goals:** unreadable controls in dark mode; any change to the scanner, bookmark card or printed output.

**Constraints:** vanilla CSS/JS, no new dependencies.

**Approaches (theming):** one set of dark CSS variables (chosen). Rejected: a second stylesheet (duplicates rules); media query only (no manual choice).

**Approaches (control):**
1. Card on the Import page next to Backup, three labelled buttons reusing `.seg .pill` (chosen: out of the way, reuses existing style; less discoverable).
2. Cycling icon in the Library header (easy to find; current mode unclear).
3. Settings tab (clearest; a whole screen for one option).

**Design:** dark variables in `styles.css`; hardcoded colours that break in dark (selected chips, toasts, Import tabs, current-bookmark panel) move to variables; preference stored with the existing `prefs` helper; theme applied before first paint.

**Left to the builder:** palette values, how the theme is marked on the document, `theme-color` meta handling.
