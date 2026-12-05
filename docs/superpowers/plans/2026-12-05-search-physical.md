# Physical-only Search Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Import search adds physical editions only and can page through every match.

**Architecture:** Format rules and edition picking are pure functions in `app/openlibrary.py`. `/api/add/work` picks the edition on the server; `/api/search` returns pages.

**Tech Stack:** FastAPI, httpx, plain JS. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-05-search-physical-design.md`

## Global Constraints

- Branch `dev`; push only when asked; LF line endings.
- An edition with no format label counts as physical.
- 20 works per page. Scan, ISBN list, reading-log and manual add are unchanged.
- Tests: `C:/Users/Joe/AppData/Local/Temp/claude/s/816805504279/scratchpad/venv/Scripts/python -m pytest -q -p no:cacheprovider` (baseline 23 passed).

## Review Focus

1. Search text is itself an ISBN: Add saves that edition if it is physical, not another one (Task 1 test).
2. A work already owned: Add still reports a duplicate and adds no second edition (Task 2 test).
3. Editions cannot be fetched while filtering: the search still returns, with the work shown (Task 1 test).
4. A second search while "Show more" is loading: old results are not appended to the new ones (Task 2 manual check).
5. Format labels such as "School & Library Binding" or "Compact Disc" are judged correctly (Task 1 test).

---

### Task 1: Format rules, edition picking and paged search

**Files:** Modify `app/openlibrary.py`; create `tests/test_search.py`.

**Interfaces (produces):**
- `is_physical(label: str | None) -> bool`: false when the label has, as whole words ignoring case: audio…, e-audio…, cassette(s), mp3, cd(s), cd-rom, compact disc, sound recording, audible, playaway, daisy, dvd, e-book / ebook, epub, kindle, electronic, digital, online, microform/film/fiche.
- `pick_edition(entries: list[dict], wanted: str | None = None) -> str | None`: ISBN-13 to add, from raw Open Library edition entries. Only physical editions with a valid ISBN (`isbn_13`, else `isbn_10`, through `normalize_isbn`). `wanted` wins if it is among them. Otherwise order by: language (`/languages/eng`, none stated, other); print label (paperback, hardcover, hardback, softcover, binding, pocket, board book, turtleback) before unlabelled; has `covers`; newest `publish_date` year.
- `OpenLibrary.editions(work_key: str) -> list[dict]`: `/works/{key}/editions.json?limit=1000`, `entries`, `[]` on 404.
- `OpenLibrary.search(q: str, page: int = 1, limit: int = 20) -> dict`: `{"total": numFound, "results": [...]}` with result items as today. Sends `page` and asks for the `format` field. Only when a doc has labels and none is physical, fetches its editions and drops it if there are editions and none is physical; an `httpx.HTTPError` there keeps the doc.

- [ ] **Step 1: Write the failing tests**

```python
import asyncio

import httpx

from app.openlibrary import OpenLibrary, is_physical, pick_edition

PRINT, AUDIO, EBOOK, TYPED = "9780553418026", "9780804139021", "9780804139038", "9780306406157"


def ed(isbn, fmt=None, lang="eng", year="2014", cover=True):
    e = {"isbn_13": [isbn], "publish_date": year}
    if fmt:
        e["physical_format"] = fmt
    if lang:
        e["languages"] = [{"key": f"/languages/{lang}"}]
    if cover:
        e["covers"] = [1]
    return e


def test_is_physical():
    for label in (None, "", "Paperback", "School & Library Binding", "Unknown Binding", "Turtleback", "De poche"):
        assert is_physical(label), label
    for label in ("Audio CD", "audio cassette", "mp3 cd", "Compact Disc", "Audible eAudiobook", "Digital Audio",
                  "eBook", "E-book", "Epub", "Kindle Edition", "[electronic resource] /", "Microform", "Playaway"):
        assert not is_physical(label), label


def test_pick_edition():
    assert pick_edition([ed(AUDIO, "Audio CD"), ed(EBOOK, "eBook")]) is None
    assert pick_edition([ed(AUDIO, "Audio CD"), ed(PRINT, "Paperback")]) == PRINT
    assert pick_edition([ed(TYPED, "Paperback", lang="ger"), ed(PRINT, lang=None, cover=False)]) == PRINT
    assert pick_edition([ed(TYPED), ed(PRINT, "Hardcover", year="1999")]) == PRINT
    assert pick_edition([ed(TYPED, "Paperback", cover=False), ed(PRINT, "Paperback", year="1999")]) == PRINT
    assert pick_edition([ed(TYPED, "Paperback", year="1999"), ed(PRINT, "Paperback", year="2020")]) == PRINT
    assert pick_edition([ed(PRINT, "Paperback"), ed(TYPED, "Paperback", lang="ger")], wanted=TYPED) == TYPED
    assert pick_edition([ed(PRINT, "Paperback"), ed(AUDIO, "Audio CD")], wanted=AUDIO) == PRINT
    assert pick_edition([{"isbn_10": ["0553418025"]}]) == PRINT
    assert pick_edition([{"isbn_13": ["junk"]}, {}]) is None


def test_search_pages_and_hides_only_all_non_physical_works():
    docs = [{"key": f"/works/{k}", "title": k, **({"format": f} if f else {})} for k, f in (
        ("OL1W", ["Audio CD"]),               # every edition audio: hidden
        ("OL2W", ["Audio CD"]),               # has an unlabelled edition: kept
        ("OL3W", ["Audio CD", "Paperback"]),  # no edition fetch needed
        ("OL4W", None),
        ("OL5W", ["eBook"]),                  # editions unreachable: kept
    )]
    editions = {"OL1W": [ed(AUDIO, "Audio CD")], "OL2W": [ed(AUDIO, "Audio CD"), ed(PRINT)]}
    seen = []

    def handler(request):
        path = request.url.path
        if path == "/search.json":
            assert request.url.params["page"] == "3" and "format" in request.url.params["fields"]
            return httpx.Response(200, json={"numFound": 45, "docs": docs})
        key = path.split("/")[2]
        seen.append(key)
        if key == "OL5W":
            return httpx.Response(500)
        return httpx.Response(200, json={"entries": editions[key]})

    client = OpenLibrary(httpx.AsyncClient(base_url="https://openlibrary.org", transport=httpx.MockTransport(handler)))
    got = asyncio.run(client.search("x", page=3))
    assert got["total"] == 45
    assert [r["title"] for r in got["results"]] == ["OL2W", "OL3W", "OL4W", "OL5W"]
    assert sorted(seen) == ["OL1W", "OL2W", "OL5W"]
```

- [ ] **Step 2: Run, expect FAIL** (`cannot import name 'is_physical'`).
- [ ] **Step 3: Implement** the interfaces above. Fetch the suspect works' editions with `asyncio.gather`.
- [ ] **Step 4: Run, expect** `tests/test_search.py` 3 passed. The old search assertions in `test_api.py` fail until Task 2.
- [ ] **Step 5: Commit** with Task 2, so `dev` is never left red.

---

### Task 2: Add picks the edition; the screen shows more

**Files:** Modify `app/main.py`, `app/static/app.js`, `README.md`, `tests/test_api.py`.

**Interfaces:**
- Consumes: Task 1.
- `GET /api/search?q=&page=` (`page` at least 1) → `{"total", "results"}`; under 2 characters, `{"total": 0, "results": []}`.
- `POST /api/add/work`, same body. First: a work already owned returns `{"id", "duplicate": true}` unless `force`. Then `pick_edition(await ol.editions(key), wanted=<body.isbn13 normalised, or None if invalid>)`. A picked ISBN goes through `add_isbn` (via `search`); with none, or a 404 there, add from the work as today. `body.isbn13` is never added directly.

- [ ] **Step 1: Tests.** In `handler`, add route `/works/OL17091839W/editions.json` returning `{"entries": [<Audio CD edition with ISBN 9780804139021>, EDITION]}`, with the audio one first. Change the existing search assertions to read `["results"]`. Add:

```python
def test_add_from_search_saves_a_print_edition(client):
    page = client.get("/api/search", params={"q": "martian"}).json()
    assert page["total"] == 1 and len(page["results"]) == 1
    r = client.post("/api/add/work", json={"ol_work_key": "OL17091839W", "isbn13": "9780804139021"}).json()
    b = client.get(f"/api/books/{r['id']}").json()
    assert (b["isbn13"], b["format"]) == (MARTIAN, "Paperback")


def test_add_from_search_does_not_add_a_second_edition(client):
    first = client.post("/api/add/isbn", json={"isbn": MARTIAN}).json()["id"]
    again = client.post("/api/add/work", json={"ol_work_key": "OL17091839W"}).json()
    assert again == {"id": first, "duplicate": True}
    assert client.get("/api/stats").json()["total"] == 1


def test_search_page_must_be_positive(client):
    assert client.get("/api/search", params={"q": "martian", "page": 0}).status_code == 422
    assert client.get("/api/search", params={"q": "m"}).json() == {"total": 0, "results": []}
```

- [ ] **Step 2: Run, expect FAIL** on the new tests.
- [ ] **Step 3: Implement.** In the search tab: send `isbn13` to `/add/work` only when the search text is 10 or 13 digits (ignoring spaces and dashes); show "Showing N of TOTAL"; a Show more button while `page * 20 < total` appends the next page and is disabled while loading; a response from a superseded search is ignored. README: update the routes row and say search adds print editions.
- [ ] **Step 4: Run, expect 29 passed;** `node --check app/static/app.js`; in a browser against real Open Library, search "project hail mary": count line, Show more, Add one and check its format on the book page; start a new search while Show more is loading.
- [ ] **Step 5: Commit** `fix: add print editions from search and page through results`

---

## Deploy

Same steps as the last update (push when asked, build, copy, check, back up, recreate with the same options and icon label), one block at a time.
