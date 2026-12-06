# Community Applications Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Book Keeper installable by any Unraid user from Community Applications.

**Architecture:** A public `POST /api/setup` creates the first account while none exists. GitHub Actions publishes the image to GHCR. A v2 container template lives in the `unraid-templates` repo.

**Tech Stack:** FastAPI, SQLite, vanilla JS, GitHub Actions, Docker, Unraid template XML.

**Spec:** `docs/superpowers/specs/2026-12-05-ca-release-design.md`

## Global Constraints

- Work on `dev` in both repos. Nothing is merged to `main`, pushed, tagged or submitted without explicit approval.
- LF line endings in everything committed.
- Both repos are public: no names, addresses, hostnames or local paths in any new or edited file.
- Image `ghcr.io/fugginold/bookkeeper`, amd64 only. Container name `bookkeeper`. Host port 8090, container port 8080. Data `/mnt/user/appdata/bookkeeper` to `/data`, run as `99:100`.
- Account rules unchanged: name 1 to 64 characters, password at least 8.
- Tests: `python -m pytest -q -p no:cacheprovider` (session venv), `node tests/test_theme.js`, `node --check app/static/app.js`.

## Review Focus

- An account is added from the console while the setup screen is open: submitting says so, no second account (Task 1).
- Short password, blank name or mismatched passwords: a plain message, no account (Tasks 1, 2).
- Setup behind an HTTPS proxy: the session cookie is HTTPS-only (Task 1).
- An existing install with accounts upgrades: it shows sign-in, never setup (Tasks 1, 6).
- `/data` not writable under `docker run`: the README tells the user to create the folder and give it to `99:100` (Task 4).

---

### Task 1: Setup route

**Files:** Modify `app/users.py`, `app/main.py`, `requirements.txt`, `tests/test_users.py`, `tests/test_api.py`

**Interfaces:**
- Produces: `users.add_first_user(conn, name: str, password: str) -> int` (raises `PermissionError` if any account exists, `ValueError` as `add_user`). A module lock covers the count and the insert.
- Produces: `POST /api/setup` `{name, password}` → `{"name": ...}` plus the session cookie; 400 with the `ValueError` text; 409 `There is already an account. Reload to sign in.`
- Produces: with no accounts, every 401 body is `{"detail": "No accounts yet.", "setup": true}`; otherwise no `setup` key. `/api/setup` joins `PUBLIC_API`. The cookie-setting lines of `login` become a helper both routes use.

- [ ] **Step 1: Write the failing tests**

`tests/test_users.py`:

```python
def test_first_user_only_once_even_when_racing(conn):
    barrier = threading.Barrier(8)
    made = []

    def go(i):
        barrier.wait()
        try:
            made.append(users.add_first_user(conn, f"user{i}", "password-a"))
        except PermissionError:
            pass

    threads = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(made) == 1 and users.count(conn) == 1
```

`tests/test_api.py` (replaces `test_no_accounts_message`):

```python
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


def test_setup_refused_once_an_account_exists(client):
    r = TestClient(app).post("/api/setup", json={"name": "eve", "password": "password-eve"})
    assert r.status_code == 409 and r.json()["detail"] == "There is already an account. Reload to sign in."
    assert "set-cookie" not in r.headers and users.count(app.state.users) == 2


def test_setup_refuses_non_json(client):
    anon = no_accounts()
    r = anon.post("/api/setup", content='{"name":"eve","password":"password-eve"}',
                  headers={"content-type": "text/plain"})
    assert r.status_code == 422 and users.count(app.state.users) == 0
```

Add `/api/setup` to the skip tuple in `test_every_api_route_needs_a_session`.

- [ ] **Step 2: Run** `python -m pytest -q -p no:cacheprovider`. Expected: the new tests FAIL (no `add_first_user`, no route).
- [ ] **Step 3: Implement** the interfaces above. In `requirements.txt` set `fastapi>=0.132,<1`: 0.132 is the first release that rejects non-JSON content types.
- [ ] **Step 4: Run tests.** Expected: all pass.
- [ ] **Step 5: Mutate.** Remove the lock → race test fails (repeat a few runs; if it never fails, add a short sleep between count and insert via monkeypatching `users._hash`). Set `FastAPI(strict_content_type=False)` → non-JSON test fails. Restore.
- [ ] **Step 6: Commit** `feat: create the first account from the web page`

### Task 2: Setup screen

**Files:** Modify `app/static/app.js`

**Interfaces:**
- Consumes: Task 1's 401 body and `POST /api/setup`.
- Produces: `signIn(message, setup)`; `api()` passes `data.setup`.

- [ ] **Step 1: Write a browser script in the scratchpad** (Playwright, `channel="msedge"`, throwaway server and data folder, phone viewport) that expects: heading text `Create your account`; fields name, password, "Password again"; button `Create account`; mismatched passwords show `The passwords don't match.` and create nothing; a short password shows the server's message; a good submit lands on My Library; after sign-out the normal sign-in screen appears.
- [ ] **Step 2: Run it.** Expected: FAIL, no setup screen.
- [ ] **Step 3: Implement** in the existing `signIn` form. Setup variant: subtitle `Create your account`; password inputs `autocomplete="new-password"`, `minlength="8"`; note `This is the first account on this server. Add more from the server console; see the README.`; match checked before posting; success runs the same `clearPersonal(); location.reload()`.
- [ ] **Step 4: Run** the script, `node --check app/static/app.js`, `node tests/test_theme.js`. Expected: all pass. Look at the screenshot in light and dark.
- [ ] **Step 5: Commit** `feat: first-run setup screen`

### Task 3: Image build

**Files:** Create `.github/workflows/docker.yml`

- [ ] **Step 1: Write the workflow**

```yaml
name: docker

# Publishes ghcr.io/fugginold/bookkeeper, the image the Unraid template pulls.
on:
  push:
    branches: [dev, main]
    tags: ["v*"]
  workflow_dispatch:

permissions:
  contents: read

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - run: pip install -r requirements.txt pytest
      - run: python -m pytest -q
      - run: node tests/test_theme.js

  publish:
    needs: test
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    steps:
      - uses: actions/checkout@v4
      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - id: meta
        uses: docker/metadata-action@v5
        with:
          images: ghcr.io/${{ github.repository }}
          tags: |
            type=raw,value=latest,enable={{is_default_branch}}
            type=raw,value=dev,enable=${{ github.ref == 'refs/heads/dev' }}
            type=semver,pattern={{version}}
      - uses: docker/build-push-action@v6
        with:
          context: .
          push: true
          platforms: linux/amd64
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
```

- [ ] **Step 2: Check what the runner will do**, locally: in a `python:3.13-slim` container with the repo mounted read-only, `pip install -r requirements.txt pytest` then `python -m pytest -q -p no:cacheprovider`; and `docker build .`. Expected: tests pass, image builds. The workflow itself is proven only after the push (Task 6).
- [ ] **Step 3: Commit** `ci: publish the image to GitHub Container Registry`

### Task 4: Documentation and clean-up

**Files:** Create `LICENSE`. Modify `README.md`, `docker-compose.yml`, `docs/superpowers/{specs,plans}/*`, `tests/test_api.py`, `tests/test_users.py`

- [ ] **Step 1: `LICENSE`** — standard MIT text, `Copyright (c) 2026 FugginOld`.
- [ ] **Step 2: `docker-compose.yml`** — `image: ghcr.io/fugginold/bookkeeper:latest`, drop `build:`, ports `"8090:8080"`, keep the rest.
- [ ] **Step 3: Rewrite `README.md`** for an Unraid user, sections in this order:
  1. What it is, with the logo (`app/static/icon-192.png`) and the existing feature list.
  2. Install on Unraid: Apps tab, search `bookkeeper`, apply, open `http://<server>:8090`.
  3. First account on the setup screen. Warning: do this before exposing it to the internet.
  4. More accounts and password resets (the two `docker exec` commands), session and lockout facts.
  5. HTTPS, reverse proxy and the camera (existing text).
  6. Other Docker hosts: compose, and `docker run`; both need the data folder created and `chown 99:100` (or `user:` removed).
  7. Settings table, backup (include `users.db`; if it is lost the setup screen returns and its first account gets the first library), updating.
  8. Using it: search, print editions, series, about-a-book, reading-log import, duplicates, genres, camera/scanner.
  9. Known limits: anyone with file access reads every library; five wrong passwords lock a name for five minutes, whoever typed them; signing in again does not end older sessions; unlabelled audiobooks can appear.
  10. Development: run without Docker, `docker build -t bookkeeper .`, tests, layout, tables, routes (add `POST /api/setup`).
  11. Licence (MIT; vendored libraries), support via GitHub issues, and: `Book Keeper is not affiliated with, endorsed by, or sponsored by Lime Technology or Unraid.`
- [ ] **Step 4: Scrub** the design notes and plans: personal names, the LAN address, the hostname and `C:/Users/...` paths become neutral wording (`two people`, `<server>`, `<venv>/Scripts/python`). In tests and in code quoted by old plans, rename the sample account (the owner's first name) to `alex`/`Alex`, mock routes included.
- [ ] **Step 5: Verify.** search tracked files for the owner's first name, the server's hostname, private addresses and local user paths — expected: no hits. Tests pass. `docker compose config -q` passes. Every command and path the README names exists.
- [ ] **Step 6: Commit** `docs: prepare for public release` (include this plan and its spec).

### Task 5: Template

**Files:** in the `unraid-templates` repo, branch `dev`: create `templates/bookkeeper.xml`, modify `README.md`

- [ ] **Step 1: Write `templates/bookkeeper.xml`**

```xml
<?xml version="1.0"?>
<Container version="2">
  <Name>bookkeeper</Name>
  <Repository>ghcr.io/fugginold/bookkeeper:latest</Repository>
  <Registry>https://github.com/FugginOld/bookkeeper/pkgs/container/bookkeeper</Registry>
  <Branch>
    <Tag>latest</Tag>
    <TagDescription>Latest release</TagDescription>
  </Branch>
  <Network>bridge</Network>
  <MyIP/>
  <Shell>bash</Shell>
  <Privileged>false</Privileged>
  <Support>https://github.com/FugginOld/bookkeeper/issues</Support>
  <Project>https://github.com/FugginOld/bookkeeper</Project>
  <Overview>
    Book Keeper is a self-hosted tracker for the books you own and read. Scan a barcode or
    search Open Library, keep bookmarks, mark books finished, follow series and export to CSV.
    Each person signs in to their own separate library.

    The first visitor creates the first account, so open the web page and do that right after
    installing, before you expose it to the internet. Camera scanning needs HTTPS (a reverse
    proxy); USB scanners and typed ISBNs work over plain HTTP.

    Book Keeper is not affiliated with, endorsed by, or sponsored by Lime Technology or Unraid.
  </Overview>
  <Category>MediaApp:Books Productivity:</Category>
  <WebUI>http://[IP]:[PORT:8080]/</WebUI>
  <TemplateURL>https://raw.githubusercontent.com/FugginOld/unraid-templates/main/templates/bookkeeper.xml</TemplateURL>
  <ReadMe>https://raw.githubusercontent.com/FugginOld/bookkeeper/main/README.md</ReadMe>
  <!-- Pinned to a commit so the URL never changes under CA's icon cache. -->
  <Icon>https://raw.githubusercontent.com/FugginOld/bookkeeper/afecf40/app/static/icon-512.png</Icon>
  <ExtraSearchTerms>book books library reading isbn barcode scanner bookmark series openlibrary</ExtraSearchTerms>
  <Requires/>
  <License>MIT</License>
  <MinVer>6.9</MinVer>
  <ExtraParams>--user 99:100</ExtraParams>
  <PostArgs/>
  <Config Name="WebUI Port" Target="8080" Default="8090" Mode="tcp"
          Description="Port for the web page."
          Type="Port" Display="always" Required="true" Mask="false">8090</Config>
  <Config Name="Data" Target="/data" Default="/mnt/user/appdata/bookkeeper" Mode="rw"
          Description="Libraries and accounts. Back up this whole folder."
          Type="Path" Display="always" Required="true" Mask="false">/mnt/user/appdata/bookkeeper</Config>
  <Config Name="OL_CONTACT" Target="OL_CONTACT" Default="" Mode=""
          Description="Optional. Your email, sent to Open Library with requests, as they ask of API users."
          Type="Variable" Display="always" Required="false" Mask="false"/>
</Container>
```

Use the full 40-character SHA of `afecf40` in `<Icon>`.

- [ ] **Step 2: Templates README** — add under Contents: `` `templates/bookkeeper.xml` — [bookkeeper](https://github.com/FugginOld/bookkeeper) ``.
- [ ] **Step 3: Verify.** The XML parses (`python -c "import xml.etree.ElementTree as E; E.parse('templates/bookkeeper.xml')"`); the icon URL returns 200 `image/png`; `git ls-files --eol` shows `i/lf`. Expected: all true.
- [ ] **Step 4: Commit** `feat: add the Book Keeper template`

### Final review

- [ ] Dispatch `reviewer` on both branches' changes with the spec, this plan and Review Focus. One fix pass for important findings.

### Task 6: Release (each step needs approval or the user's own action)

- [ ] **Push `dev`** in both repos. Watch the workflow: tests and publish succeed, tag `dev` exists.
- [ ] **User:** make the `bookkeeper` package public in GitHub's package settings. Check: an anonymous manifest request for `:dev` succeeds.
- [ ] **Unraid, fresh install** (one command block at a time): fetch the template from the `dev` branch into `/boot/config/plugins/dockerMan/templates-user/`; add a container from it as `bookkeeper-test`, tag `:dev`, port 8089, an appdata folder that does not exist yet. Pass: setup screen, account created, a book saved, folder owned by `99:100`, healthy. Then remove it and its folder.
- [ ] **Unraid, existing install:** back up appdata, remove the hand-made container, add from the template with `:dev` and the same data folder. Pass: sign-in (not setup) appears, both libraries intact, address behind the proxy still works.
- [ ] **Merge to `main`** in both repos with a merge or fast-forward, never a squash (the icon URL pins a commit). Tag `v1.0.0`, create the GitHub release. Pass: `:latest` and `:1.0.0` pull anonymously; raw `TemplateURL`, `ReadMe` and `Icon` URLs return 200.
- [ ] **Unraid:** switch the container to `:latest`.
- [ ] **User:** submit at ca.unraid.net/submit; run Validate then Scan. The scan is also where a name clash would show.
