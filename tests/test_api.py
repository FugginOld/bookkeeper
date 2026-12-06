"""End-to-end API tests with Open Library mocked (no network needed)."""
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import db, users
from app.main import app, conn
from app.openlibrary import ISBNError, OpenLibrary, normalize_isbn, pick_genre

MARTIAN = "9780553418026"

EDITION = {
    "key": "/books/OL26420821M", "title": "The Martian", "works": [{"key": "/works/OL17091839W"}],
    "covers": [12065533], "publishers": ["Broadway Books"], "publish_date": "2014", "number_of_pages": 388,
    "isbn_13": [MARTIAN], "isbn_10": ["0553418025"], "physical_format": "Paperback",
}
WORK = {
    "key": "/works/OL17091839W", "title": "The Martian", "first_publish_date": "2011",
    "authors": [{"author": {"key": "/authors/OL7234434A"}, "type": {"key": "/type/author_role"}}],
    "subjects": ["Mars (Planet) -- Fiction", "Science fiction", "Survival"],
}
LOG = {
    "page": 1, "numFound": 2,
    "reading_log_entries": [
        {"work": {"title": "Dune", "key": "/works/OL893415W", "author_keys": ["/authors/OL79034A"],
                  "author_names": ["Frank Herbert"], "first_publish_year": 1965, "cover_id": 11481354,
                  "edition_key": ["OL1M"], "cover_edition_key": "OL1M"},
         "logged_edition": "/books/OL1M", "logged_date": "2026/10/12, 20:01:00"},
        {"work": {"title": "The Martian", "key": "/works/OL17091839W", "author_keys": ["/authors/OL7234434A"],
                  "author_names": ["Andy Weir"], "first_publish_year": 2011, "cover_id": 12065533},
         "logged_edition": None, "logged_date": "2026/11/01, 10:00:00"},
    ],
}


def handler(request: httpx.Request) -> httpx.Response:
    p = request.url.path
    page = request.url.params.get("page", "1")
    routes = {
        f"/isbn/{MARTIAN}.json": EDITION,
        "/works/OL17091839W.json": WORK,
        "/works/OL17091839W/editions.json": {"entries": [
            {"isbn_13": ["9780804139021"], "physical_format": "Audio CD", "publish_date": "2014"}, EDITION]},
        "/works/OL893415W.json": {"title": "Dune", "subjects": ["Science fiction", "Dune (Imaginary place)"]},
        "/authors/OL7234434A.json": {"name": "Andy Weir"},
        "/search.json": {"numFound": 1, "docs": [{
            "key": "/works/OL17091839W", "title": "The Martian", "author_name": ["Andy Weir"],
            "author_key": ["OL7234434A"], "first_publish_year": 2011, "isbn": ["0553418025", MARTIAN],
            "cover_i": 12065533, "subject": ["Science fiction"]}]},
    }
    if p == "/people/alex/books/already-read.json":
        return httpx.Response(200, json=LOG if page == "1" else {"page": 2, "reading_log_entries": []})
    if p.startswith("/people/alex/books/"):
        return httpx.Response(200, json={"page": 1, "numFound": 0, "reading_log_entries": []})
    if p in routes:
        return httpx.Response(200, json=routes[p])
    return httpx.Response(404, json={"error": "notfound"})


def sign_in(c, name):
    r = c.post("/api/login", json={"name": name, "password": f"password-{name}"})
    assert r.status_code == 200
    return c


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "bookkeeper.db"))
    old = db.connect()  # a library from before accounts existed
    db.init(old)
    old.close()
    app.state.ol = OpenLibrary(httpx.AsyncClient(base_url="https://openlibrary.org",
                                                 transport=httpx.MockTransport(handler)))
    with TestClient(app) as c:
        for name in ("alex", "sam"):
            users.add_user(app.state.users, name, f"password-{name}")
        yield sign_in(c, "alex")
    del app.state.users, app.state.libraries, app.state.throttle, app.state.ol


def test_isbn_normalize():
    assert normalize_isbn("978-0-553-41802-6") == MARTIAN
    assert normalize_isbn("0553418025") == MARTIAN
    assert normalize_isbn("080442957X") == "9780804429573"
    for bad in ("9780553418027", "12345", "5012345678900"):
        with pytest.raises(ISBNError):
            normalize_isbn(bad)


def test_genre_rules():
    assert pick_genre(["Mars (Planet) -- Fiction", "Science fiction"]) == "Science fiction"
    assert pick_genre(["Habit", "Self-actualization (Psychology)"]) == "Self-help"
    assert pick_genre([]) is None
    assert db.sort_name("Andy Weir") == "Weir, Andy"
    assert db.sort_name("Martin Luther King Jr.") == "King, Martin Luther, Jr."


def test_scan_lookup_add_and_duplicate(client):
    r = client.get(f"/api/lookup/{MARTIAN}")
    assert r.status_code == 200
    b = r.json()["book"]
    assert b["title"] == "The Martian" and b["authors"][0]["name"] == "Andy Weir"
    assert b["genre"] == "Science fiction" and b["page_count"] == 388
    assert b["cover_url"].endswith("/b/id/12065533-M.jpg")
    assert r.json()["owned_id"] is None

    r = client.post("/api/add/isbn", json={"isbn": "0553418025", "status": "reading"})
    assert r.status_code == 200 and r.json()["duplicate"] is False
    lib_id = r.json()["id"]
    assert client.get(f"/api/lookup/{MARTIAN}").json()["owned_id"] == lib_id
    assert client.post("/api/add/isbn", json={"isbn": MARTIAN}).json() == {"id": lib_id, "duplicate": True}

    book = client.get(f"/api/books/{lib_id}").json()
    assert book["author"] == "Andy Weir" and book["status"] == "reading" and book["started_on"]


def test_unknown_and_invalid_isbn(client):
    assert client.get("/api/lookup/9780000000002").status_code == 404
    assert client.get("/api/lookup/9780553418027").status_code == 400


def test_bookmarks_finish_and_sort(client):
    lib_id = client.post("/api/add/isbn", json={"isbn": MARTIAN}).json()["id"]
    client.post("/api/add/manual", json={"title": "The Hobbit", "author": "J.R.R. Tolkien", "genre": "Fantasy",
                                         "page_count": 300, "status": "finished"})
    client.post("/api/add/manual", json={"title": "Atomic Habits", "author": "James Clear", "genre": "Self-help"})

    b = client.post(f"/api/books/{lib_id}/bookmarks", json={"page": 97, "chapter": "8", "note": "Potatoes"}).json()
    assert b["status"] == "reading"  # first bookmark starts the book
    assert b["bookmark"]["page"] == 97 and b["bookmark"]["percent"] == 25.0
    b = client.post(f"/api/books/{lib_id}/bookmarks", json={"page": 194}).json()
    assert b["bookmark"]["page"] == 194 and len(b["history"]) == 2
    assert sum(h["is_current"] for h in b["history"]) == 1

    b = client.patch(f"/api/books/{lib_id}", json={"status": "finished"}).json()
    assert b["status"] == "finished" and b["finished_on"] and b["bookmark"] is None

    titles = lambda **kw: [x["title"] for x in client.get("/api/books", params=kw).json()]
    assert titles(sort="title") == ["Atomic Habits", "The Hobbit", "The Martian"]
    assert titles(sort="author") == ["Atomic Habits", "The Hobbit", "The Martian"]  # Clear, Tolkien, Weir
    assert titles(sort="genre") == ["The Hobbit", "The Martian", "Atomic Habits"]
    assert titles(sort="title", dir="desc")[0] == "The Martian"
    assert titles(status="to_read") == ["Atomic Habits"]
    assert titles(q="tolkien") == ["The Hobbit"]
    assert titles(q="0553418025") == ["The Martian"]
    assert client.get("/api/stats").json() == {"total": 3, "to_read": 1, "reading": 0, "finished": 2}


def test_search_and_add_work(client):
    res = client.get("/api/search", params={"q": "andy weir"}).json()["results"]
    assert res[0]["isbn13"] == MARTIAN and res[0]["owned_id"] is None
    r = client.post("/api/add/work", json={"ol_work_key": "OL17091839W", "isbn13": MARTIAN}).json()
    assert r["duplicate"] is False
    assert client.get("/api/search", params={"q": "andy weir"}).json()["results"][0]["owned_id"] == r["id"]


def test_reading_log_import(client):
    client.post("/api/add/isbn", json={"isbn": MARTIAN})  # already owned -> skipped
    s = client.post("/api/import/reading-log", json={"username": "alex"}).json()
    assert s["added"] == 1 and s["skipped"] == 1
    dune = [b for b in client.get("/api/books").json() if b["title"] == "Dune"][0]
    assert dune["status"] == "finished" and dune["finished_on"] == "2026-10-12"
    assert dune["genre"] == "Science fiction" and dune["author"] == "Frank Herbert"
    # running it again adds nothing
    assert client.post("/api/import/reading-log", json={"username": "alex"}).json()["added"] == 0
    assert client.post("/api/import/reading-log", json={"username": "nobody"}).status_code == 404


def test_isbn_list_and_export_and_delete(client):
    r = client.post("/api/import/isbns", json={"isbns": f"{MARTIAN}\n9780000000002\nabc\n0553418025"}).json()
    assert r["counts"] == {"added": 1, "duplicate": 1, "not_found": 1, "invalid": 1}
    csv_text = client.get("/api/export.csv").text
    assert "The Martian" in csv_text and csv_text.startswith("title,author")
    lib_id = r["results"][0]["id"]
    assert client.delete(f"/api/books/{lib_id}").status_code == 200
    assert client.get("/api/books").json() == []
    assert client.get(f"/api/lookup/{MARTIAN}").json()["owned_id"] is None


def test_front_end_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Book Keeper" in r.text
    assert client.get("/app.js").status_code == 200


def test_reading_log_skips_hand_added_duplicate(client):
    client.post("/api/add/manual", json={"title": "Dune", "author": "Frank Herbert"})
    s = client.post("/api/import/reading-log", json={"username": "alex", "shelves": ["already-read"]}).json()
    assert s["added"] == 1 and s["skipped"] == 1  # Dune matched by title+author; The Martian added


def test_libraries_are_separate(client):
    sam = sign_in(TestClient(app), "sam")
    mine = client.post("/api/add/isbn", json={"isbn": MARTIAN}).json()["id"]
    client.patch(f"/api/books/{mine}", json={"genre": "Secret", "page_count": 111, "notes": "private"})

    assert sam.get("/api/books").json() == []
    assert sam.get("/api/stats").json()["total"] == 0
    assert sam.get("/api/genres").json() == []
    assert "The Martian" not in sam.get("/api/export.csv").text
    assert sam.get(f"/api/lookup/{MARTIAN}").json()["owned_id"] is None
    assert sam.get("/api/search", params={"q": "martian"}).json()["results"][0]["owned_id"] is None
    assert sam.get(f"/api/books/{mine}").status_code == 404
    assert sam.patch(f"/api/books/{mine}", json={"notes": "x"}).status_code == 404
    assert sam.post(f"/api/books/{mine}/bookmarks", json={"page": 5}).status_code == 404
    assert sam.delete(f"/api/books/{mine}").status_code == 404

    theirs = sam.post("/api/add/isbn", json={"isbn": MARTIAN}).json()
    assert theirs["duplicate"] is False
    sam.delete(f"/api/books/{theirs['id']}")
    b = client.get(f"/api/books/{mine}").json()
    assert (b["notes"], b["genre"], b["page_count"], b["bookmark"]) == ("private", "Secret", 111, None)


def test_first_account_keeps_existing_library(client, tmp_path):
    client.post("/api/add/manual", json={"title": "Dune"})
    old = db.connect(str(tmp_path / "bookkeeper.db"))
    assert old.execute("SELECT title FROM books").fetchone()[0] == "Dune"
    old.close()


def test_every_api_route_needs_a_session(client):
    anon = TestClient(app)
    checked = 0
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/") or path in ("/api/health", "/api/login", "/api/setup"):
            continue
        url = path.replace("{lib_id}", "1").replace("{isbn}", MARTIAN)
        for method in route.methods:
            r = anon.request(method, url)
            assert r.status_code == 401, (method, path)
            assert r.headers["cache-control"] == "no-store"
            checked += 1
    assert checked >= 15
    assert anon.get("/api/health").status_code == 200
    assert anon.get("/").status_code == 200


def test_login_logout(client):
    anon = TestClient(app)
    bad = anon.post("/api/login", json={"name": "alex", "password": "wrong"})
    assert bad.status_code == 401 and bad.json()["detail"] == "Wrong name or password"
    r = anon.post("/api/login", json={"name": "alex", "password": "password-alex"})
    cookie = r.headers["set-cookie"].lower()
    assert all(s in cookie for s in ("bk_session=", "httponly", "samesite=lax", "max-age=7776000"))
    assert "secure" not in cookie
    https = TestClient(app, base_url="https://testserver")
    r = https.post("/api/login", json={"name": "alex", "password": "password-alex"})
    assert "secure" in r.headers["set-cookie"].lower()
    assert client.get("/api/me").json() == {"name": "alex"}
    assert client.get("/api/books").headers["cache-control"] == "no-store"
    token = client.cookies["bk_session"]
    assert client.post("/api/logout").status_code == 200
    replay = TestClient(app, cookies={"bk_session": token})
    assert replay.get("/api/books").status_code == 401


def test_login_is_limited(client):
    anon = TestClient(app)
    for _ in range(5):
        assert anon.post("/api/login", json={"name": "sam", "password": "nope"}).status_code == 401
    assert anon.post("/api/login", json={"name": "sam", "password": "password-sam"}).status_code == 429


def no_accounts():
    app.state.users.execute("DELETE FROM users")
    app.state.users.commit()
    return TestClient(app, base_url="https://testserver")


def test_setup_creates_the_first_account(client):
    assert "setup" not in TestClient(app).get("/api/me").json()
    anon = no_accounts()
    assert anon.get("/api/me").json() == {"detail": "No accounts yet.", "setup": True}
    for name, password in (("  ", "password-a"), ("pat", "short")):
        assert anon.post("/api/setup", json={"name": name, "password": password}).status_code == 400
    assert users.count(app.state.users) == 0
    r = anon.post("/api/setup", json={"name": " pat ", "password": "password-a"})
    assert r.json() == {"name": "pat"} and "secure" in r.headers["set-cookie"].lower()
    assert r.headers["cache-control"] == "no-store"
    assert anon.get("/api/me").json() == {"name": "pat"}
    # the first account takes over the library from before accounts existed
    assert app.state.users.execute("SELECT library FROM users").fetchone()[0] == "bookkeeper.db"


def test_setup_stays_closed_when_the_library_already_has_books(client):
    # users.db lost, or an upgrade from before accounts: a stranger must not be handed these books
    assert client.post("/api/add/manual", json={"title": "Kept"}).status_code == 200
    anon = no_accounts()
    closed = "This library already has books. Create the account from the server console; see the README."
    assert anon.get("/api/me").json() == {"detail": closed}  # no "setup", so the page does not offer it
    assert anon.post("/api/login", json={"name": "eve", "password": "password-eve"}).json() == {"detail": closed}
    r = anon.post("/api/setup", json={"name": "eve", "password": "password-eve"})
    assert r.status_code == 409 and r.json()["detail"] == closed
    assert "set-cookie" not in r.headers and users.count(app.state.users) == 0
    users.add_user(app.state.users, "pat", "password-a")  # the console command still can
    assert app.state.users.execute("SELECT library FROM users").fetchone()[0] == "bookkeeper.db"


def test_setup_refused_once_an_account_exists(client):
    r = TestClient(app).post("/api/setup", json={"name": "eve", "password": "password-eve"})
    assert r.status_code == 409 and r.json()["detail"] == "There is already an account. Reload to sign in."
    assert "set-cookie" not in r.headers and users.count(app.state.users) == 2


def test_setup_refuses_non_json(client):
    anon = no_accounts()
    # another website can send these without a preflight; a browser omits the type for an untyped Blob
    for headers in ({}, {"content-type": "text/plain"}):
        r = anon.post("/api/setup", content='{"name":"eve","password":"password-eve"}', headers=headers)
        assert r.status_code == 422 and users.count(app.state.users) == 0


def test_new_library_is_opened_once_when_requests_race(client, monkeypatch):
    real_init, opened = db.init, []

    def slow_init(c):
        opened.append(c)
        time.sleep(0.05)  # hold the window open so every thread arrives during the first open
        real_init(c)

    monkeypatch.setattr(db, "init", slow_init)
    request = SimpleNamespace(app=app, state=SimpleNamespace(user={"library": "library-99.db"}))
    with ThreadPoolExecutor(5) as pool:
        got = list(pool.map(lambda _: conn(request), range(5)))
    assert len(opened) == 1 and all(c is got[0] for c in got)


def test_icons_are_served_without_a_session(client):
    anon = TestClient(app)
    page = anon.get("/").text
    assert 'rel="apple-touch-icon" href="/icon-180.png"' in page
    listed = {i["src"]: i["sizes"] for i in anon.get("/manifest.webmanifest").json()["icons"]}
    assert listed == {"/icon.svg": "any", "/icon-192.png": "192x192", "/icon-512.png": "512x512"}
    assert anon.get("/icon.svg").headers["content-type"].startswith("image/svg+xml")
    for size in (180, 192, 512):
        r = anon.get(f"/icon-{size}.png")
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        # PNG header: width, height, bit depth, colour type (2 = RGB, no transparency)
        assert int.from_bytes(r.content[16:20], "big") == int.from_bytes(r.content[20:24], "big") == size
        if size == 180:
            assert r.content[25] == 2


def test_front_end_files_are_rechecked_after_an_upgrade(client):
    for path in ("/", "/app.js", "/styles.css", "/icon.svg"):
        assert client.get(path).headers["cache-control"] == "no-cache", path
    etag = client.get("/app.js").headers["etag"]
    again = client.get("/app.js", headers={"If-None-Match": etag})
    assert again.status_code == 304 and again.headers["cache-control"] == "no-cache"
    assert client.get("/api/books").headers["cache-control"] == "no-store"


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


def test_add_from_search_rejects_an_isbn_that_resolves_to_an_ebook(client, monkeypatch):
    real = app.state.ol.lookup_isbn

    async def resolves_to_ebook(isbn13):
        return {**await real(isbn13), "format": "Ebook"}

    monkeypatch.setattr(app.state.ol, "lookup_isbn", resolves_to_ebook)
    r = client.post("/api/add/work", json={"ol_work_key": "OL17091839W"}).json()
    b = client.get(f"/api/books/{r['id']}").json()
    assert (b["title"], b["isbn13"], b["format"]) == ("The Martian", None, None)


def test_series_marks_what_you_own(client, monkeypatch):
    async def series(key):
        book = lambda k, t, a: {"ol_work_key": k, "title": t, "authors": [{"name": a, "key": None}], "position": "1"}
        return {"name": "S", "books": [book("OL17091839W", "Renamed", "X"), book("OL9W", "Dune", "Frank Herbert"),
                                       book("OL8W", "Dune Messiah", "Frank Herbert")]}

    monkeypatch.setattr(app.state.ol, "series", series)
    martian = client.post("/api/add/isbn", json={"isbn": MARTIAN}).json()["id"]
    dune = client.post("/api/add/manual", json={"title": "Dune", "author": "Frank Herbert"}).json()["id"]
    got = client.get("/api/series/OL5L").json()
    assert [b["owned_id"] for b in got["books"]] == [martian, dune, None]
    sam = sign_in(TestClient(app), "sam")
    assert [b["owned_id"] for b in sam.get("/api/series/OL5L").json()["books"]] == [None, None, None]


def test_series_keys_are_checked(client, monkeypatch):
    asked = []

    async def nothing(key):
        asked.append(key)
        return None

    async def none_for(key):
        asked.append(key)
        return []

    monkeypatch.setattr(app.state.ol, "series", nothing)
    monkeypatch.setattr(app.state.ol, "series_for", none_for)
    for path in ("/api/series/OL5L%20OR%20*", "/api/series/OL5W", "/api/series/for/OL5L", "/api/series/for/OL1W%20OR%20*"):
        assert client.get(path).status_code == 404, path
    assert asked == []
    assert client.get("/api/series/OL5L").status_code == 404
    assert client.get("/api/series/for/OL1W").json() == {"series": []}


def test_series_owns_a_hand_added_book_with_no_author(client, monkeypatch):
    async def series(key):
        book = lambda k, t: {"ol_work_key": k, "title": t, "authors": [{"name": "Frank Herbert", "key": None}], "position": "1"}
        return {"name": "S", "books": [book("OL9W", "Dune Messiah"), book("OL8W", "Children of Dune")]}

    monkeypatch.setattr(app.state.ol, "series", series)
    bare = client.post("/api/add/manual", json={"title": "Dune Messiah"}).json()["id"]
    client.post("/api/add/manual", json={"title": "Children of Dune", "author": "Someone Else"})
    got = client.get("/api/series/OL5L").json()
    assert [b["owned_id"] for b in got["books"]] == [bare, None]


def test_about_a_work(client, monkeypatch):
    assert client.get("/api/work/OL17091839W/about").json() == {"description": None}
    monkeypatch.setitem(WORK, "description", {"value": "Stranded on [Mars](https://x.test)."})
    assert client.get("/api/work/OL17091839W/about").json() == {"description": "Stranded on Mars."}
    for bad in ("OL1L", "OL1W%20OR%20*", "nope"):
        assert client.get(f"/api/work/{bad}/about").status_code == 404, bad
