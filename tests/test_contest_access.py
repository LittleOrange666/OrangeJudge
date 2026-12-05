"""contests.check_access / check_status / check_period around the contest period boundaries."""
from datetime import datetime, timedelta

import pytest

from modules.objs import ContestStatus, PracticeType

T0 = datetime(2030, 1, 1, 12, 0)  # start of the main period
LENGTH = timedelta(minutes=60)
SECOND = timedelta(seconds=1)


class _Clock(datetime):
    current = T0

    @classmethod
    def now(cls, tz=None):
        return cls.current


@pytest.fixture
def clock(monkeypatch):
    """Freeze datetime.now() as seen by datas.Period."""
    from modules import datas
    monkeypatch.setattr(datas, "datetime", _Clock)

    def set_time(t):
        _Clock.current = t

    set_time(T0)
    return set_time


@pytest.fixture
def make(app, users):
    """Create a contest owned by `maker` with its main period at [T0, T0 + LENGTH]."""
    from modules import contests, datas

    def factory(practice=PracticeType.no, participants=(), virtual=None, hidden=False):
        with app.test_request_context(), datas.SessionContext():
            owner = datas.first(datas.User, username=users["maker"].username)
            cid = contests.create_contest("C", owner)
            cdat = datas.first(datas.Contest, cid=cid)
            per = datas.get_by_id(datas.Period, cdat.main_period_id)
            per.start_time, per.end_time = T0, T0 + LENGTH
            info = cdat.datas
            info.practice = practice
            info.participants = list(participants)
            for username, (start, end) in (virtual or {}).items():
                vper = datas.Period(start_time=start, end_time=end, is_virtual=True, contest_id=cdat.id)
                datas.add(vper)
                datas.flush()
                info.virtual_participants[username] = vper.id
            cdat.datas = info
            cdat.hidden = hidden
            datas.add(cdat, per)
        return cid

    return factory


@pytest.fixture
def run(app):
    """Call fn(contest, user) inside a request with nobody logged in, as the API does."""
    from modules import contests, datas, login

    def call(fn, cid, username=None):
        with app.test_request_context():
            cdat = datas.first(datas.Contest, cid=cid)
            user = login.User(username) if username else contests.current_user
            return fn(cdat, user)

    return call


def status_of(run, cid, username=None):
    from modules import contests
    st, _, can_see = run(contests.check_status, cid, username)
    return st, can_see


def access_code(run, cid, username=None):
    """None when check_access lets the user in, otherwise the HTTP error code."""
    from modules import contests
    from modules.server import CustomHTTPException
    try:
        run(contests.check_access, cid, username)
    except CustomHTTPException as e:
        return e.code
    return None


# ---------- participants around the main period ----------

@pytest.mark.parametrize("now, expected", [
    (T0 - SECOND, (ContestStatus.waiting, False)),
    (T0, (ContestStatus.running, True)),
    (T0 + LENGTH, (ContestStatus.running, True)),
    (T0 + LENGTH + SECOND, (ContestStatus.practice, True)),
])
def test_participant_status(clock, make, run, now, expected):
    cid = make(practice=PracticeType.private, participants=["user1"])
    clock(now)
    assert status_of(run, cid, "user1") == expected


def test_participant_status_after_contest_without_practice(clock, make, run):
    cid = make(practice=PracticeType.no, participants=["user1"])
    clock(T0 + LENGTH + SECOND)
    assert status_of(run, cid, "user1") == (ContestStatus.guest, False)


def test_waiting_status_reports_start_time(clock, make, run):
    from modules import contests
    cid = make(participants=["user1"])
    clock(T0 - SECOND)
    _, ts, _ = run(contests.check_status, cid, "user1")
    assert ts == T0.timestamp()


@pytest.mark.parametrize("now, expected", [
    (T0 - SECOND, 403),
    (T0, None),
    (T0 + LENGTH, None),
    (T0 + LENGTH + SECOND, None),
])
def test_participant_access_with_private_practice(clock, make, run, now, expected):
    cid = make(practice=PracticeType.private, participants=["user1"])
    clock(now)
    assert access_code(run, cid, "user1") == expected


def test_participant_access_after_contest_without_practice(clock, make, run):
    cid = make(practice=PracticeType.no, participants=["user1"])
    clock(T0 + LENGTH + SECOND)
    assert access_code(run, cid, "user1") == 403


# ---------- non participants ----------

@pytest.mark.parametrize("practice, now, expected", [
    (PracticeType.public, T0 + LENGTH + SECOND, (ContestStatus.guest, True)),
    (PracticeType.public, T0 + LENGTH, (ContestStatus.guest, False)),
    (PracticeType.private, T0 + LENGTH + SECOND, (ContestStatus.guest, False)),
])
def test_anonymous_status(clock, make, run, practice, now, expected):
    cid = make(practice=practice)
    clock(now)
    assert status_of(run, cid) == expected


def test_logged_in_non_participant_can_practice_public_contest(clock, make, run):
    cid = make(practice=PracticeType.public)
    clock(T0 + LENGTH + SECOND)
    assert status_of(run, cid, "user1") == (ContestStatus.practice, True)
    assert access_code(run, cid, "user1") is None


@pytest.mark.parametrize("practice, now, expected", [
    (PracticeType.public, T0 + LENGTH + SECOND, None),
    (PracticeType.public, T0, 403),
    (PracticeType.private, T0 + LENGTH + SECOND, 403),
])
def test_anonymous_access(clock, make, run, practice, now, expected):
    cid = make(practice=practice)
    clock(now)
    assert access_code(run, cid) == expected


# ---------- owners and hidden contests ----------

@pytest.mark.parametrize("username", ["maker1", "admin1"])
def test_super_access_before_start(clock, make, run, username):
    cid = make(hidden=True)
    clock(T0 - SECOND)
    assert access_code(run, cid, username) is None


def test_hidden_contest_is_not_found_for_others(clock, make, run):
    cid = make(practice=PracticeType.public, hidden=True)
    clock(T0 + LENGTH + SECOND)
    assert access_code(run, cid, "user1") == 404
    assert access_code(run, cid) == 404


@pytest.mark.parametrize("username", ["maker1", "admin1"])
def test_owner_status_is_testing(clock, make, run, username):
    # the API passes the API-key user explicitly; nobody is logged in to the session
    cid = make()
    clock(T0)
    assert status_of(run, cid, username) == (ContestStatus.testing, True)


# ---------- virtual participation ----------

V0 = T0 + timedelta(days=1)


@pytest.mark.parametrize("now, expected", [
    (V0 - SECOND, (ContestStatus.waiting_virtual, False)),
    (V0, (ContestStatus.running_virtual, True)),
    (V0 + LENGTH + SECOND, (ContestStatus.practice, True)),  # falls back to public practice
])
def test_virtual_participant_status(clock, make, run, now, expected):
    cid = make(practice=PracticeType.public, virtual={"user1": (V0, V0 + LENGTH)})
    clock(now)
    assert status_of(run, cid, "user1") == expected


def test_check_period(app, clock, make, run):
    from modules import contests, datas
    cid = make(practice=PracticeType.public, participants=["user1"], virtual={"maker2": (V0, V0 + LENGTH)})
    with app.app_context(), datas.SessionContext():
        cdat = datas.first(datas.Contest, cid=cid)
        main_id, virtual_id = cdat.main_period_id, cdat.datas.virtual_participants["maker2"]
    clock(T0)
    assert run(contests.check_period, cid, "user1") == main_id
    assert run(contests.check_period, cid, "maker2") == 0
    clock(V0)
    assert run(contests.check_period, cid, "user1") == 0
    assert run(contests.check_period, cid, "maker2") == virtual_id


# ---------- asking questions ----------

def ask(api, users, cid, who, title="Q", content="Is n positive?"):
    return api.post(f"/contest/{cid}/questions", users.get(who), data={"title": title, "content": content})


def questions_of(api, users, cid, who):
    return api.get(f"/contest/{cid}", users[who]).get_json()["data"]["questions"]


def test_participant_can_ask_during_contest(api, users, clock, make):
    cid = make(participants=["user1"])
    clock(T0 + SECOND)
    resp = ask(api, users, cid, "user")
    assert resp.status_code == 200, resp.get_json()
    asked = questions_of(api, users, cid, "user")
    assert [(q["title"], q["content"], q["author"]) for q in asked] == [("Q", "Is n positive?", "user1")]
    assert [q["content"] for q in questions_of(api, users, cid, "maker")] == ["Is n positive?"]


def test_virtual_participant_can_ask_during_own_period(api, users, clock, make):
    v0 = T0 + timedelta(days=1)
    cid = make(practice=PracticeType.public, virtual={"user1": (v0, v0 + LENGTH)})
    clock(v0 + SECOND)
    assert ask(api, users, cid, "user").status_code == 200


@pytest.mark.parametrize("practice, now", [
    (PracticeType.no, T0 - SECOND),  # not started
    (PracticeType.no, T0 + LENGTH + SECOND),  # ended
    (PracticeType.private, T0 + LENGTH + SECOND),  # ended, participants may still practice
    (PracticeType.public, T0 + LENGTH + SECOND),
])
def test_participant_cannot_ask_outside_contest(api, users, clock, make, practice, now):
    cid = make(practice=practice, participants=["user1"])
    clock(now)
    assert ask(api, users, cid, "user").status_code == 403
    assert questions_of(api, users, cid, "user") == []


@pytest.mark.parametrize("who, expected", [(None, 403), ("maker2", 403)])
def test_non_participant_cannot_ask(api, users, clock, make, who, expected):
    cid = make(practice=PracticeType.public, participants=["user1"])
    clock(T0 + SECOND)
    assert ask(api, users, cid, who).status_code == expected


def test_question_length_is_limited(api, users, clock, make):
    cid = make(participants=["user1"])
    clock(T0 + SECOND)
    assert ask(api, users, cid, "user", title="x" * 81).status_code == 400
    assert ask(api, users, cid, "user", content="x" * 1001).status_code == 400
