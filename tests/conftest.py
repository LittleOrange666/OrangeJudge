"""
Test setup.

The modules read and write paths relative to the working directory when they are imported (data/config.yaml,
langs/, sandbox/, ...), so before any test module imports them the session switches to a throwaway working
directory that links to the repository's langs/ and testlib/. This is done in pytest_sessionstart rather than at
import time so that pytest has already resolved testpaths against the real working directory.

External services are replaced before import as well: Redis by an in-process fakeredis server, and SMTP (which
login.py connects to at import time) by a stub that does nothing.
"""
import atexit
import os
import shutil
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

# the end-to-end tests need a real judge_server; they only run inside docker-compose-e2e.yml (tools/run_e2e.sh)
E2E = os.environ.get("ORANGEJUDGE_E2E") == "1"
collect_ignore = [] if E2E else ["e2e"]


class _NoSMTP:
    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


def _stub_external_services():
    import smtplib

    import fakeredis
    import redis

    fake_server = fakeredis.FakeServer()

    class FakeRedis(fakeredis.FakeStrictRedis):
        def __init__(self, *args, **kwargs):
            super().__init__(server=fake_server, decode_responses=kwargs.get("decode_responses", False))

    smtplib.SMTP = _NoSMTP
    redis.Redis = redis.StrictRedis = FakeRedis


def pytest_sessionstart(session):
    if not sys.platform.startswith("linux"):
        pytest.exit("OrangeJudge tests only run on Linux (use WSL on Windows)", returncode=4)
    workdir = Path(tempfile.mkdtemp(prefix="orangejudge-test-"))
    for name in ("data", "tmp"):
        (workdir / name).mkdir()
    shared_sandbox = os.environ.get("ORANGEJUDGE_TEST_SANDBOX")  # the volume shared with judge_server
    if shared_sandbox:
        (workdir / "sandbox").symlink_to(shared_sandbox)
    else:
        (workdir / "sandbox").mkdir()
    # langs: a folder with more installed languages for the end-to-end tests (see tools/run_e2e.sh)
    (workdir / "langs").symlink_to(os.environ.get("ORANGEJUDGE_TEST_LANGS") or REPO / "langs")
    (workdir / "testlib").symlink_to(REPO / "testlib")
    os.chdir(workdir)
    sys.path.insert(0, str(REPO))
    atexit.register(shutil.rmtree, workdir, ignore_errors=True)
    _stub_external_services()


# ---------- Flask app with an SQLite database ----------

@pytest.fixture(scope="session")
def app():
    from modules import server, constants, datas, login
    import modules.routers  # noqa: F401  registers the routes

    server.limiter.enabled = False
    flask_app = server.app
    flask_app.config["TESTING"] = True
    with flask_app.app_context():
        constants.init()
        constants.submission_path.mkdir(parents=True, exist_ok=True)
        datas.init()
        login.init()
    return flask_app


@dataclass
class ApiUser:
    username: str
    key: str


def _create_user(username: str, permissions: str) -> ApiUser:
    from modules import datas, login
    key = uuid.uuid4().hex
    with datas.SessionContext():
        user = datas.first(datas.User, username=username)
        if user is None:
            user = datas.User(username=username, display_name=username, email=f"{username}@example.test",
                              password_sha256_hex="", permissions=permissions)
            login.set_password(user, "password")
        user.api_key = login.try_hash(key)
        datas.add(user)
    return ApiUser(username, key)


@pytest.fixture(scope="session")
def users(app):
    """root, admin, a problem maker and two plain users, each with an API key."""
    with app.app_context():
        return {
            "root": _create_user("root", "root"),
            "admin": _create_user("admin1", "admin"),
            "maker": _create_user("maker1", "make_problems"),
            "maker2": _create_user("maker2", "make_problems"),
            "user": _create_user("user1", ""),
        }


class Api:
    """Small wrapper around the Flask test client that authenticates with an API key."""

    def __init__(self, client):
        self.client = client

    def request(self, method: str, path: str, user: ApiUser | None = None, **kwargs):
        headers = kwargs.pop("headers", {})
        if user is not None:
            headers["api-key"] = user.key
        return self.client.open("/api" + path, method=method, headers=headers, **kwargs)

    def get(self, path, user=None, **kwargs):
        return self.request("GET", path, user, **kwargs)

    def post(self, path, user=None, **kwargs):
        return self.request("POST", path, user, **kwargs)

    def put(self, path, user=None, **kwargs):
        return self.request("PUT", path, user, **kwargs)

    def delete(self, path, user=None, **kwargs):
        return self.request("DELETE", path, user, **kwargs)


@pytest.fixture
def api(app):
    return Api(app.test_client())


@pytest.fixture(scope="session")
def session_api(app):
    """Like `api`, for session- or module-scoped fixtures."""
    return Api(app.test_client())


@pytest.fixture
def unique():
    """A short unique id for names, so tests sharing the session database do not collide."""
    return "t" + uuid.uuid4().hex[:8]
