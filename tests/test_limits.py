"""Input length limits, request and zip size limits, and the login rate limit."""
import io
import json
import zipfile

import pytest

from modules import constants, tools
from modules.server import CustomHTTPException


def abort_code(fn, *args):
    try:
        fn(*args)
    except CustomHTTPException as e:
        return e.code
    return None


# ---------- names and file names ----------

@pytest.mark.parametrize("length, code", [(0, 400), (1, None), (constants.name_max_length, None),
                                          (constants.name_max_length + 1, 400)])
def test_check_name(length, code):
    assert abort_code(tools.check_name, "x" * length, "Problem") == code


def test_safe_filename():
    assert tools.safe_filename("../a b.txt") == "a_b.txt"
    assert tools.safe_filename("x" * constants.filename_max_length) == "x" * constants.filename_max_length
    assert abort_code(tools.safe_filename, "x" * (constants.filename_max_length + 1)) == 400


# ---------- zip size ----------

def big_zip(size: int):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.txt", b"0" * size)
    buf.seek(0)
    return zipfile.ZipFile(buf)


def test_unzipped_size_limit(monkeypatch):
    from modules import config
    monkeypatch.setattr(config.server, "max_unzipped_size", 1)
    assert tools.unzipped_size_error(big_zip(1024 * 1024)) is None
    assert "exceeds 1 MB" in tools.unzipped_size_error(big_zip(1024 * 1024 + 1))
    assert abort_code(tools.check_unzipped_size, big_zip(1024 * 1024 + 1)) == 400


# ---------- pagination ----------

class FakeQuery:
    def __init__(self, items):
        self.items = items

    def count(self):
        return len(self.items)

    def slice(self, start, stop):
        return FakeQuery(self.items[start:stop])

    def all(self):
        return list(self.items)


@pytest.mark.parametrize("rev, page, expected", [
    (False, 1, [0, 1, 2]), (False, 2, [3, 4, 5]), (False, 4, [9]),
    (True, 1, [9, 8, 7]), (True, 4, [0]),
])
def test_pagination_respects_page_size(app, rev, page, expected):
    with app.test_request_context():
        got, page_cnt, _, _ = tools.pagination(FakeQuery(list(range(10))), rev, page, 3)
    assert got == expected and page_cnt == 4


# ---------- accounts ----------

def signup(api, unique, password="secret1", email=None):
    return api.post("/accounts/signup", data={"email": email or f"{unique}@example.test", "user_id": unique,
                                              "password": password, "password_again": password})


@pytest.mark.parametrize("password, code", [
    ("x" * (constants.password_min_length - 1), 400), ("x" * constants.password_min_length, 200),
    ("x" * constants.password_max_length, 200), ("x" * (constants.password_max_length + 1), 400),
])
def test_signup_password_length(api, unique, password, code):
    assert signup(api, unique, password).status_code == code


def test_signup_email_length(api, unique):
    email = "x" * (constants.email_max_length - len("@example.test") + 1) + "@example.test"
    assert signup(api, unique, email=email).status_code == 400


def test_change_password_length(api, users):
    resp = api.put("/accounts/settings/password", users["user"],
                   data={"old_password": "password", "new_password": "x" * (constants.password_max_length + 1)})
    assert resp.status_code == 400


def test_batch_create_skips_invalid_accounts(app, api, users, unique):
    rows = [[unique + "a", "x" * (constants.password_max_length + 1)],
            [unique + "b", "secret1", "", "x" * (constants.display_name_max_length + 1)],
            [unique + "c", "secret1"]]
    resp = api.post("/admin/users", users["root"], data={"users": json.dumps(rows)})
    assert resp.status_code == 200 and resp.get_json()["data"]["created"] == 1


def test_contest_name_must_not_be_empty(api, users):
    assert api.post("/contest", users["maker"], data={"contest_name": ""}).status_code == 400


# ---------- request size and login rate ----------

def test_request_body_size_is_limited(app, api, monkeypatch):
    monkeypatch.setitem(app.config, "MAX_CONTENT_LENGTH", 1000)
    resp = api.post("/login", data={"username": "nobody", "password": "x" * 2000})
    assert resp.status_code == 413


@pytest.fixture
def limiter_on(monkeypatch):
    """Turn the rate limiter on, with in-memory storage instead of Redis."""
    from limits.storage import MemoryStorage
    from limits.strategies import FixedWindowRateLimiter
    from modules import config, server
    storage = MemoryStorage()
    monkeypatch.setattr(server.limiter, "_storage", storage)
    monkeypatch.setattr(server.limiter, "_limiter", FixedWindowRateLimiter(storage))
    monkeypatch.setattr(config.server, "login_limit", "1 per minute")
    monkeypatch.setattr(server.limiter, "enabled", True)
    yield


def test_login_is_rate_limited(api, limiter_on):
    # two requests stay under the default "3 per 1 second", so a 429 comes from the login limit
    assert api.get("/login").status_code == 200  # GET (login status) does not count
    assert api.post("/login", data={"username": "nobody", "password": "wrong"}).status_code == 401
    assert api.post("/login", data={"username": "nobody", "password": "wrong"}).status_code == 429
