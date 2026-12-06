import threading
import time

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


def test_first_user_only_once_even_when_racing(conn, monkeypatch):
    real_hash = users._hash

    def slow_hash(password):
        time.sleep(0.05)  # hold the window between "no accounts yet" and the insert open
        return real_hash(password)

    monkeypatch.setattr(users, "_hash", slow_hash)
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
