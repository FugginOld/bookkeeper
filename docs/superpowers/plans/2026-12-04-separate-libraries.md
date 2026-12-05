# Separate Libraries Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Two people sign in to one Book Keeper and each sees only their own library.

**Architecture:** A new `app/users.py` holds accounts, sessions and the login limit in `users.db`. A middleware in `main.py` requires a session for `/api/`, and `conn()` returns that account's own SQLite file. `db.py` and its schema do not change.

**Tech Stack:** FastAPI, sqlite3, `hashlib.scrypt`, plain JS. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-04-separate-libraries-design.md`

## Global Constraints

- Branch `dev`. Never push to `main`. Do not push at all without being asked.
- Keep LF line endings. No new runtime dependencies.
- Files live in the folder of `db.DB_PATH`, read at call time (tests monkeypatch it): first account keeps `basename(DB_PATH)`, later accounts get `library-<user id>.db`, accounts go in `users.db`.
- Passwords are never a command argument, never logged, never in a URL.
- Session: random token, cookie `bk_session`, `HttpOnly`, `SameSite=Lax`, `Secure` when the request is HTTPS, 90 days. Only the token's SHA-256 is stored.
- Five attempts per name, then blocked for five minutes.
- Tests run with `C:/Users/Joe/AppData/Local/Temp/claude/s/816805504279/scratchpad/venv/Scripts/python -m pytest -q -p no:cacheprovider` (baseline: 10 passed). If the venv is gone, recreate it from `requirements.txt` plus `pytest`.

## Additions to the spec

- `GET /api/me`, so the Import tab can show who is signed in.
- Passwords need at least 8 characters.
- Every `/api/` response is `Cache-Control: no-store`, so a proxy or browser cannot serve one person's data to the other.
- Signing in and out clears the stored last search and Open Library username, which would otherwise show to the next person on a shared device.

## Review Focus

1. A caching reverse proxy replays an API response to the other person: `no-store` on every `/api/` response (test in Task 2).
2. A burst of parallel guesses beats the limit: attempts are counted before the password is checked (test in Task 1).
3. Session expires or password is reset: server answers 401 (tests in Tasks 1 and 2) and the sign-in screen is not overwritten by the view's error text (manual check in Task 3).
4. Shared device: the next person sees no search text, username or screen content from the last (manual check in Task 3).
5. Proxy omits `X-Forwarded-Proto`, so the cookie lacks `Secure` (checked on the server, see Final verification).

---

### Task 1: Accounts, sessions and the add/password command

**Files:**
- Create: `app/users.py`, `tests/test_users.py`

**Interfaces (produces):**
- `connect() -> sqlite3.Connection`: `users.db` beside `db.DB_PATH`, via `db.connect`, schema created.
- `add_user(conn, name: str, password: str) -> int`: strips the name; `ValueError` for empty or over 64 characters, duplicate (case-insensitive), or password under 8 characters.
- `set_password(conn, name: str, password: str) -> None`: `KeyError` if unknown, same password rule, deletes that account's sessions.
- `count(conn) -> int`
- `verify(conn, name: str, password: str) -> int | None`: user id; hashes even for unknown names; compares with `hmac.compare_digest`.
- `create_session(conn, user_id: int) -> str`: also purges expired rows.
- `session_user(conn, token: str | None) -> sqlite3.Row | None`: columns `id`, `name`, `library` (a bare file name); `None` once expired.
- `delete_session(conn, token: str) -> None`
- `library_path(file_name: str) -> str`
- `SESSION_SECONDS = 90 * 86400`
- `class Throttle(clock=time.monotonic)`: `allow(name: str) -> bool` records an attempt under a lock, keyed on the lowercased name, and drops expired entries; `reset(name: str) -> None`.
- `main(argv: list[str] | None = None) -> int`: `add <name>` and `password <name>`, password read twice with `getpass.getpass`; non-zero with a plain message on mismatch or error.

Tables: `users(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, password TEXT NOT NULL, library TEXT NOT NULL)` and `sessions(token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires_at REAL NOT NULL)`. Password stored as `salt_hex$hash_hex`, scrypt `n=2**14, r=8, p=1`, 16-byte salt.

- [ ] **Step 1: Write the failing tests** in `tests/test_users.py`

```python
import pytest

from app import db, users


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "bookkeeper.db"))
    c = users.connect()
    yield c
    c.close()


def test_accounts_and_library_files(conn):
    a = users.add_user(conn, " Joe ", "password-a")
    b = users.add_user(conn, "Sam", "password-b")
    rows = [users.session_user(conn, users.create_session(conn, i)) for i in (a, b)]
    assert [r["library"] for r in rows] == ["bookkeeper.db", f"library-{b}.db"]
    assert rows[0]["name"] == "Joe"
    assert users.verify(conn, "JOE", "password-a") == a
    assert users.verify(conn, "Joe", "password-b") is None
    assert users.verify(conn, "nobody", "password-a") is None
    stored = [r["password"] for r in conn.execute("SELECT password FROM users")]
    assert not any("password-" in s for s in stored)
    for name, pw in (("joe", "password-c"), ("", "password-c"), ("x" * 65, "password-c"), ("Ann", "short")):
        with pytest.raises(ValueError):
            users.add_user(conn, name, pw)


def test_sessions(conn, monkeypatch):
    uid = users.add_user(conn, "Joe", "password-a")
    token = users.create_session(conn, uid)
    assert conn.execute("SELECT token_hash FROM sessions").fetchone()[0] != token
    assert users.session_user(conn, token)["id"] == uid
    assert users.session_user(conn, None) is None and users.session_user(conn, "junk") is None
    users.set_password(conn, "joe", "password-new")
    assert users.session_user(conn, token) is None
    token = users.create_session(conn, uid)
    now = users.time.time()
    monkeypatch.setattr(users.time, "time", lambda: now + users.SESSION_SECONDS + 1)
    assert users.session_user(conn, token) is None
    with pytest.raises(KeyError):
        users.set_password(conn, "nobody", "password-a")


def test_throttle():
    t = [0.0]
    th = users.Throttle(clock=lambda: t[0])
    assert [th.allow(n) for n in ("Joe", "joe", "JOE", "joe", "joe", "joe")] == [True] * 5 + [False]
    assert th.allow("sam")
    t[0] = 299
    assert not th.allow("joe")
    t[0] = 301
    assert th.allow("joe")
    th.reset("joe")
    assert all(th.allow("joe") for _ in range(5))


def test_cli(conn, monkeypatch):
    monkeypatch.setattr(users.getpass, "getpass", lambda *_: "password-a")
    assert users.main(["add", "Joe"]) == 0
    assert users.main(["add", "Joe"]) != 0
    assert users.main(["password", "nobody"]) != 0
    answers = iter(["password-b", "password-c"])
    monkeypatch.setattr(users.getpass, "getpass", lambda *_: next(answers))
    assert users.main(["password", "Joe"]) != 0
    assert users.verify(conn, "Joe", "password-a")
```

- [ ] **Step 2: Run, expect FAIL** (`cannot import name 'users'`).
- [ ] **Step 3: Implement `app/users.py`** to the interfaces above, ending in `if __name__ == "__main__": raise SystemExit(main())`.
- [ ] **Step 4: Run, expect 14 passed.**
- [ ] **Step 5: Commit** `feat: add accounts and sessions`

---

### Task 2: Require sign-in and open each account's own library

**Files:**
- Modify: `app/main.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: everything in Task 1.
- Produces:
  - `POST /api/login` `{name, password}` (max lengths 64 and 1024) → 200 `{"name"}` and the cookie; 401 `Wrong name or password`; 429 `Too many tries. Wait five minutes.`
  - `POST /api/logout` → 200, session deleted, cookie cleared.
  - `GET /api/me` → `{"name"}`.
  - 401 detail without a session: `Sign in to see your library.` With no accounts (this and login): `No accounts yet. On the server, run: docker exec -it bookkeeper python -m app.users add <name>`
  - `app.state.users` (connection), `app.state.libraries` (dict, file name → connection), `app.state.throttle`.

Rules:
- One HTTP middleware guards paths starting `/api/`, except `/api/health` and `/api/login`, and sets `request.state.user`. Read `request.scope["path"]`, not `request.url` (which is built from the `Host` header). It adds `Cache-Control: no-store` to every `/api/` response, including 401s.
- `conn(request)` is the only place a library is chosen: from `request.state.user["library"]`, opened and `db.init`-ed on first use, cached with `setdefault`.
- Lifespan creates the three state objects (replacing `app.state.conn`) and closes the connections on shutdown.

- [ ] **Step 1: Change the fixture** in `tests/test_api.py` and add the tests

```python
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
        for name in ("joe", "sam"):
            users.add_user(app.state.users, name, f"password-{name}")
        yield sign_in(c, "joe")
    del app.state.users, app.state.libraries, app.state.throttle, app.state.ol


def test_libraries_are_separate(client):
    sam = sign_in(TestClient(app), "sam")
    mine = client.post("/api/add/isbn", json={"isbn": MARTIAN}).json()["id"]
    client.patch(f"/api/books/{mine}", json={"genre": "Secret", "page_count": 111, "notes": "private"})

    assert sam.get("/api/books").json() == []
    assert sam.get("/api/stats").json()["total"] == 0
    assert sam.get("/api/genres").json() == []
    assert "The Martian" not in sam.get("/api/export.csv").text
    assert sam.get(f"/api/lookup/{MARTIAN}").json()["owned_id"] is None
    assert sam.get("/api/search", params={"q": "martian"}).json()[0]["owned_id"] is None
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
        if not path.startswith("/api/") or path in ("/api/health", "/api/login"):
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
    bad = anon.post("/api/login", json={"name": "joe", "password": "wrong"})
    assert bad.status_code == 401 and bad.json()["detail"] == "Wrong name or password"
    r = anon.post("/api/login", json={"name": "joe", "password": "password-joe"})
    cookie = r.headers["set-cookie"].lower()
    assert all(s in cookie for s in ("bk_session=", "httponly", "samesite=lax", "max-age=7776000"))
    assert "secure" not in cookie
    https = TestClient(app, base_url="https://testserver")
    r = https.post("/api/login", json={"name": "joe", "password": "password-joe"})
    assert "secure" in r.headers["set-cookie"].lower()
    assert client.get("/api/me").json() == {"name": "joe"}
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


def test_no_accounts_message(client):
    app.state.users.execute("DELETE FROM users")
    app.state.users.commit()
    r = client.get("/api/books")
    assert r.status_code == 401 and "python -m app.users add" in r.json()["detail"]
```

The `joe` login in the fixture counts one attempt; a successful login calls `throttle.reset`.

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** in `app/main.py`. `login` is a plain `def` (scrypt runs in the threadpool), checks `throttle.allow` before `users.verify`, and sets `secure=request.url.scheme == "https"`.
- [ ] **Step 4: Run, expect 20 passed.** Then temporarily make `conn()` always use `bookkeeper.db`: `test_libraries_are_separate` must fail. Restore.
- [ ] **Step 5: Commit** `feat: give each account its own library`

---

### Task 3: Sign-in screen, sign out and README

**Files:**
- Modify: `app/static/app.js`, `app/static/styles.css` (only if existing classes are not enough), `README.md`

**Interfaces (consumes):** the three routes and 401 details from Task 2.

Behaviour:
- `api()`: on 401 for any path but `/login`, call `signIn(detail)` and return a promise that never settles, so the calling view cannot overwrite the screen.
- `signIn(message)`: if the form is already shown, do nothing. Otherwise run `cleanup` (stops the camera), bump `renderSeq`, hide `.nav`, and draw into `#app` a `.card` with Name (`autocomplete="username"`, `autocapitalize="off"`), Password (`type="password"`, `autocomplete="current-password"`), a `.btn.primary` "Sign in", and the server's message escaped with `esc`. `render()` unhides `.nav`. A hidden nav must stay hidden until the next `render()`.
- Submit: errors (401, 429) show in the form. Success removes `bk.lastSearch` and `bk.olUser`, then `location.reload()`, which keeps the hash and drops all in-memory state.
- Import tab: a `.card` "Signed in as <name>" (from `api('/me')`) with a Sign out button: `POST /logout`, remove the same two keys, `location.replace('/')`. This call also catches an expired session on the one tab that draws without other API calls, before Export CSV is tapped.
- README: replace the intro's single-library wording; add an **Accounts** section (the two `docker exec` commands, first account takes the existing library, upgrade order: back up, rebuild, create your account first); list `users.db` and `library-<n>.db` under Backup; note the reverse proxy must send `X-Forwarded-Proto`; add `/api/login`, `/api/logout`, `/api/me` to the routes table; add `users.py` to the layout.

- [ ] **Step 1: Implement** the behaviour above.
- [ ] **Step 2: Check** `node --check app/static/app.js`, `node tests/test_theme.js` (`theme ok`), pytest (20 passed).
- [ ] **Step 3: Browser check** on a local run with `BOOKKEEPER_DB` in the scratchpad and two accounts:
  - Signed out, `#/book/1` shows the sign-in form; after signing in, that page loads.
  - Sign out, sign in as the other: no books, search box and Open Library username empty.
  - Delete the sessions rows, then tap a book and each tab: the form appears and stays, with no error text over it.
  - The form is readable in light and dark at phone width.
- [ ] **Step 4: Commit** `feat: add sign-in screen`

---

## Final verification (on the server)

Needs `dev` pushed (ask first). One command block at a time, output pasted back: back up `bookkeeper.db`; rebuild; create the first account, then the second; confirm the existing books appear for the first and none for the second; check that a login through the proxy's HTTPS address returns a cookie containing `Secure`.
