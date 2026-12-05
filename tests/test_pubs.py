"""The /api/submission/wait server-sent event stream: completion, timeout and the per-user stream limit."""
from datetime import datetime

import pytest

from modules import pubs


def slots_in_use(user_key):
    return int(pubs.r.get(pubs._stream_counter(user_key)) or 0)


def test_completed_submission_ends_at_once(unique):
    pubsub = pubs.open_submission_stream(1, unique)
    assert list(pubs.submission_stream(pubsub, unique, completed=True)) == \
           ["info: connected\n\n", "data: completed\n\n"]
    assert slots_in_use(unique) == 0


def test_stream_forwards_progress_until_completed(unique):
    pubsub = pubs.open_submission_stream(12345, unique)
    pubs.pub_submission_info(12345, pubs.PROGRESS_MSG)
    pubs.pub_submission_info(12345, pubs.COMPLETED_MSG)
    pubs.pub_submission_info(12345, pubs.PROGRESS_MSG)  # after completion: not read
    events = list(pubs.submission_stream(pubsub, unique, completed=False, timeout=5))
    assert events == ["info: connected\n\n", "data: progress\n\n", "data: completed\n\n"]
    assert slots_in_use(unique) == 0


def test_stream_ends_after_timeout(unique):
    pubsub = pubs.open_submission_stream(23456, unique)
    events = list(pubs.submission_stream(pubsub, unique, completed=False, timeout=0.3))
    assert events == ["info: connected\n\n", "info: timeout\n\n"]
    assert slots_in_use(unique) == 0


def test_idle_stream_sends_heartbeats(unique, monkeypatch):
    monkeypatch.setattr(pubs, "HEARTBEAT_SECONDS", 0.2)
    monkeypatch.setattr(pubs, "_POLL_SECONDS", 0.1)
    pubsub = pubs.open_submission_stream(45678, unique)
    events = list(pubs.submission_stream(pubsub, unique, completed=False, timeout=0.7))
    assert events[0] == "info: connected\n\n" and events[-1] == "info: timeout\n\n"
    assert 2 <= events.count(": ping\n\n") <= 4


def test_client_disconnect_releases_slot(unique):
    stream = pubs.submission_stream(pubs.open_submission_stream(34567, unique), unique, completed=False)
    assert next(stream) == "info: connected\n\n"
    stream.close()  # what the WSGI server does when the client goes away
    assert slots_in_use(unique) == 0


def test_streams_per_user_are_limited(unique):
    opened = [pubs.open_submission_stream(i, unique) for i in range(pubs.MAX_STREAMS_PER_USER)]
    assert all(opened)
    assert pubs.open_submission_stream(99, unique) is None
    assert pubs.open_submission_stream(99, unique + "x") is not None  # other users are not affected
    list(pubs.submission_stream(opened[0], unique, completed=True))
    assert pubs.open_submission_stream(99, unique) is not None


# ---------- the API endpoint ----------

def add_submission(app, username, completed):
    from modules import datas, objs
    with app.app_context(), datas.SessionContext():
        user = datas.first(datas.User, username=username)
        test_problem = datas.first(datas.Problem, pid="test")
        dat = datas.Submission(source="a.cpp", time=datetime.now(), user_id=user.id, problem_id=test_problem.id,
                               language="C++17", data={}, pid="test", simple_result="OK", queue_position=0,
                               simple_result_flag=objs.TaskResult.OK.name, completed=completed)
        datas.add(dat)
        datas.flush()
        return dat.id


@pytest.fixture
def free_slots(users):
    pubs.r.delete(pubs._stream_counter(users["user"].username))
    yield
    pubs.r.delete(pubs._stream_counter(users["user"].username))


def test_wait_api_for_completed_submission(app, api, users, free_slots):
    sid = add_submission(app, users["user"].username, completed=True)
    resp = api.get("/submission/wait", users["user"], query_string={"submission_id": sid})
    assert resp.status_code == 200
    assert resp.get_data(as_text=True) == "info: connected\n\ndata: completed\n\n"


def test_wait_api_rejects_other_users(app, api, users, free_slots):
    sid = add_submission(app, users["user"].username, completed=True)
    resp = api.get("/submission/wait", users["maker2"], query_string={"submission_id": sid})
    assert resp.status_code == 403


def test_wait_api_limits_open_streams(app, api, users, free_slots):
    sid = add_submission(app, users["user"].username, completed=False)
    for _ in range(pubs.MAX_STREAMS_PER_USER):
        pubs.open_submission_stream(sid, users["user"].username)
    resp = api.get("/submission/wait", users["user"], query_string={"submission_id": sid})
    assert resp.status_code == 429
