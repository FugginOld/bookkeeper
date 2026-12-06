# About a Book Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A large cover and a summary for any book: on the book page, and in a panel over search results and series.

**Architecture:** One lookup and route for a work's description; one `<dialog>` panel in `app.js` shared by search and series, with history handling so Back closes it.

**Tech Stack:** FastAPI, httpx, plain JS. No new dependencies, no database change.

**Spec:** `docs/superpowers/specs/2026-12-05-about-book-design.md`

## Global Constraints

- Branch `dev`; push only when asked; LF line endings.
- The summary is shown as escaped plain text. Saved cover addresses are not changed.
- Tests: `C:/Users/Joe/AppData/Local/Temp/claude/s/816805504279/scratchpad/venv/Scripts/python -m pytest -q -p no:cacheprovider` (baseline 42 passed).

## Review Focus

1. Add tapped in the panel and on the row (or in a series batch) for one book: one request, one copy (Task 2 browser check).
2. Back, Escape and the close button each leave the screen underneath intact; one Back press afterwards leaves it as before (Task 2 browser check).
3. A series line or "Open in library" inside the panel goes there without leaving a dead history step (Task 2 browser check).
4. A summary arriving after the panel is closed or another book is opened lands nowhere (Task 2 browser check).
5. Descriptions with link markup, source notes or HTML read as plain text (Task 1 test).

---

### Task 1: Summary lookup and route

**Files:** Modify `app/openlibrary.py`, `app/main.py`, `tests/test_api.py`; create `tests/test_about.py`.

**Interfaces (produces):**
- `clean_description(raw: str | dict | None) -> str | None`: takes `raw["value"]` for a dict; drops a line of 5+ dashes and everything after it, `([source][n])` notes, `[n]: url` lines and HTML tags; `[text](url)` and `[text][n]` become `text`; `**` removed; runs of blank lines collapsed; `None` when nothing is left.
- `OpenLibrary.about(work_key: str) -> str | None`: `/works/{key}.json`, `description`, cleaned.
- `GET /api/work/{work_key}/about` → `{"description": str | null}`; a key not matching `OL\d+W` is 404 without a request.

- [ ] **Step 1: Write the failing tests**

`tests/test_about.py`:

```python
from app.openlibrary import clean_description


def test_clean_description():
    raw = {"type": "/type/text", "value": "A **desert** planet, [Arrakis](https://x.test/a).\r\n\r\n\r\n\r\n"
           "See [the sequel][2] <br/>too. ([source][1])\r\n\r\n[1]: https://x.test/s\r\n[2]: https://x.test/t\r\n"
           "----------\r\nAlso contained in: a box set"}
    assert clean_description(raw) == "A desert planet, Arrakis.\n\nSee the sequel too."
    assert clean_description("Plain [1] text - with a dash.") == "Plain [1] text - with a dash."
    for empty in (None, "", "   ", {"value": ""}, {}, "----------\nonly notes"):
        assert clean_description(empty) is None, empty
```

Append to `tests/test_api.py`:

```python
def test_about_a_work(client, monkeypatch):
    assert client.get("/api/work/OL17091839W/about").json() == {"description": None}
    monkeypatch.setitem(WORK, "description", {"value": "Stranded on [Mars](https://x.test)."})
    assert client.get("/api/work/OL17091839W/about").json() == {"description": "Stranded on Mars."}
    for bad in ("OL1L", "OL1W%20OR%20*", "nope"):
        assert client.get(f"/api/work/{bad}/about").status_code == 404, bad
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect 44 passed.**
- [ ] **Step 5: Commit** `feat: add book summaries`

---

### Task 2: Large cover, summary and panel

**Files:** Modify `app/static/app.js`, `app/static/styles.css`, `README.md`.

**Interfaces (consumes):** Task 1 route; `POST /api/add/work`.

Behaviour:
- `.cover.xl` is 200×300, centred, with the cover address's `-M.jpg` swapped for `-L.jpg`.
- Summary block: "Loading summary…", then the text (clamped, with "Read more" only when it overflows), "Open Library has no summary for this book.", or "Couldn't load the summary." It writes only if its element is still on screen.
- Book page: large cover above the title block; the summary card under the header only when there is an `ol_work_key`, fetched once and kept across redraws.
- `addOnce(book, body)`: one `/add/work` request in flight per book object, shared by row, panel and series batch; sets `owned_id` and `added`.
- `openAbout(book, {add, series})`: a modal `<dialog>` with close button, large cover, title, authors, year, series lines, summary, and either "Add to library" (calls `add()`, which also repaints the row) or "Open in library". It pushes a history entry; close, Escape and Back remove it through `popstate`. A link inside closes first, then navigates. `render()` and `signIn()` remove an open panel.
- Search rows and series rows: cover and title are buttons that open the panel. Series rows stop being one big `<label>`; the box at the right sits in a label at least 44px wide.
- README: one paragraph and the route.

- [ ] **Step 1: Implement.**
- [ ] **Step 2: Check** `node --check app/static/app.js`, `node tests/test_theme.js`, pytest (44 passed).
- [ ] **Step 3: Browser check**, scripted at 390px: the five review-focus cases and a missing summary with mocked routes; then against real Open Library open a search result, add from the panel, open the book page, open a series row. Screenshot panel and book page, light and dark.
- [ ] **Step 4: Commit** `feat: show a large cover and summary for any book`

---

## Deploy

As the last updates: push when asked, build, copy, check, back up, recreate with the same options and icon label, one block at a time.
