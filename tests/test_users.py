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
    a = users.add_user(conn, " Alex ", "password-a")
    b = users.add_user(conn, "Sam", "password-b")
    rows = [users.session_user(conn, users.create_session(conn, i)) for i in (a, b)]
    assert [r["library"] for r in rows] == ["bookkeeper.db", f"library-{b}.db"]
    assert rows[0]["name"] == "Alex"
    assert users.verify(conn, "ALEX", "password-a") == a
    assert users.verify(conn, "Alex", "password-b") is None
    assert users.verify(conn, "nobody", "password-a") is None
    stored = [r["password"] for r in conn.execute("SELECT password FROM users")]
    assert not any("password-" in s for s in stored)
    for name, pw in (("alex", "password-c"), ("", "password-c"), ("x" * 65, "password-c"), ("Ann", "short")):
        with pytest.raises(ValueError):
            users.add_user(conn, name, pw)


def test_sessions(conn, monkeypatch):
    uid = users.add_user(conn, "Alex", "password-a")
    token = users.create_session(conn, uid)
    assert conn.execute("SELECT token_hash FROM sessions").fetchone()[0] != token
    assert users.session_user(conn, token)["id"] == uid
    assert users.session_user(conn, None) is None and users.session_user(conn, "junk") is None
    users.set_password(conn, "alex", "password-new")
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
        except users.SetupClosed:
            pass

    threads = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(made) == 1 and users.count(conn) == 1


def test_first_user_refused_when_the_console_adds_one_meanwhile(conn, monkeypatch):
    real_hash = users._hash

    def hash_while_console_adds(password):
        if password == "password-web":  # the console is a separate process: no shared lock, its own connection
            other = users.connect()
            users.add_user(other, "console", "password-console")
            other.close()
        return real_hash(password)

    monkeypatch.setattr(users, "_hash", hash_while_console_adds)
    with pytest.raises(users.SetupClosed):
        users.add_first_user(conn, "web", "password-web")
    assert [r["name"] for r in conn.execute("SELECT name FROM users")] == ["console"]


def test_throttle():
    t = [0.0]
    th = users.Throttle(clock=lambda: t[0])
    assert [th.allow(n) for n in ("Alex", "alex", "ALEX", "alex", "alex", "alex")] == [True] * 5 + [False]
    assert th.allow("sam")
    t[0] = 299
    assert not th.allow("alex")
    t[0] = 301
    assert th.allow("alex")
    th.reset("alex")
    assert all(th.allow("alex") for _ in range(5))


def test_cli(conn, monkeypatch):
    monkeypatch.setattr(users.getpass, "getpass", lambda *_: "password-a")
    assert users.main(["add", "Alex"]) == 0
    assert users.main(["add", "Alex"]) != 0
    assert users.main(["password", "nobody"]) != 0
    answers = iter(["password-b", "password-c"])
    monkeypatch.setattr(users.getpass, "getpass", lambda *_: next(answers))
    assert users.main(["password", "Alex"]) != 0
    assert users.verify(conn, "Alex", "password-a")
