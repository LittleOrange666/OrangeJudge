"""Error reporting: API 500 responses, background action failures and judge errors."""
import json
import queue
import time

import pytest


class Broken:
    def values(self):
        raise RuntimeError("secret detail /srv/orangejudge/data")


@pytest.fixture
def broken_judge_info(monkeypatch):
    from modules import executing
    monkeypatch.setattr(executing, "langs", Broken())


# ---------- API 500 ----------

def test_api_500_returns_log_uid_without_internal_details(api, broken_judge_info):
    from modules.constants import log_path
    resp = api.get("/judge_info")
    body = resp.get_json()
    assert resp.status_code == 500
    assert body["status"] == "error" and body["error_code"] == 500
    assert body["description"] == "500 Internal Server Error"
    assert "secret detail" not in resp.get_data(as_text=True)
    log = (log_path / f"{body['log_uid']}.log").read_text()
    assert "RuntimeError: secret detail" in log


def test_admin_can_read_the_500_log(api, users, broken_judge_info):
    uid = api.get("/judge_info").get_json()["log_uid"]
    assert api.get(f"/admin/log/{uid}", users["user"]).status_code == 403
    resp = api.get(f"/admin/log/{uid}", users["admin"])
    assert resp.status_code == 200 and "secret detail" in str(resp.get_json()["data"])


def test_validation_errors_still_explain_themselves(api, users):
    resp = api.get("/submission", users["user"], query_string={"submission_id": "abc"})
    assert resp.status_code == 400
    assert "submission_id" in resp.get_data(as_text=True)


def test_custom_errors_keep_their_description(api, users):
    resp = api.get("/submission", users["user"], query_string={"submission_id": 987654321})
    assert resp.status_code == 404 and resp.get_json()["description"] == "Submission not found."


# ---------- background actions ----------

@pytest.fixture(scope="module")
def test_actions():
    from modules import problemsetting, server

    def test_action_ok(pid):
        problemsetting.log("working")

    def test_action_refused(pid):
        server.custom_abort(400, "Invalid Polygon problem: missing problem.xml")

    def test_action_crash(pid):
        raise RuntimeError("boom /srv/secret")

    for fn in (test_action_ok, test_action_refused, test_action_crash):
        problemsetting.background_actions.bind(fn)


def make_problem(api, users, unique):
    resp = api.post("/problem", users["maker"], data={"name": "P", "pid": unique})
    assert resp.status_code == 200, resp.get_json()
    return unique


def run_action(app, pid: str, name: str, timeout: float = 30) -> None:
    """Run one background action synchronously. When the E2E background runner thread (tests/e2e/conftest.py)
    is running in the same session it may take the action off the queue first; then wait for it to finish.
    worker_queue is a multiprocessing.Queue: put() hands the item to a feeder thread, so get_nowait() right
    after it can miss the item; a short blocking get() does not."""
    from modules import problemsetting
    from modules.constants import preparing_problem_path
    action = {"action": name, "pid": pid}
    with app.app_context():
        problemsetting.add_background_action(action)  # sets action["idx"]
        try:
            problemsetting.run_background_action(problemsetting.worker_queue.get(timeout=1))
            return
        except queue.Empty:
            pass
    record = preparing_problem_path / pid / "actions" / f"{action['idx']}.json"
    deadline = time.time() + timeout
    while not json.loads(record.read_text()).get("completed"):
        if time.time() > deadline:
            raise TimeoutError(f"background action {name} of problem {pid} did not finish")
        time.sleep(0.05)


def action_log(api, users, pid, idx, who="maker"):
    resp = api.get(f"/problem/{pid}/actions/{idx}", users[who])
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["data"]


def test_background_action_history_and_logs(app, api, users, unique, test_actions):
    from modules.constants import log_path
    pid = make_problem(api, users, unique)
    for name in ("test_action_ok", "test_action_refused", "test_action_crash"):
        run_action(app, pid, name)

    listed = api.get(f"/problem/{pid}/actions", users["maker"]).get_json()["data"]["actions"]
    assert [(a["idx"], a["action"], a["completed"], a["success"]) for a in listed] == [
        (3, "test_action_crash", True, False), (2, "test_action_refused", True, False),
        (1, "test_action_ok", True, True)]

    assert "working" in action_log(api, users, pid, 1)["log"]
    assert "failed: Invalid Polygon problem: missing problem.xml" in action_log(api, users, pid, 2)["log"]
    crash = action_log(api, users, pid, 3)["log"]
    assert "boom" not in crash
    log_id = crash.split("log id: ")[1].split(")")[0]
    assert "RuntimeError: boom" in (log_path / f"{log_id}.log").read_text()


@pytest.mark.parametrize("who, code", [("maker", 200), ("admin", 200), ("maker2", 403), ("user", 403)])
def test_background_action_logs_need_manage_access(app, api, users, unique, test_actions, who, code):
    pid = make_problem(api, users, unique)
    run_action(app, pid, "test_action_ok")
    assert api.get(f"/problem/{pid}/actions", users[who]).status_code == code
    assert api.get(f"/problem/{pid}/actions/1", users[who]).status_code == code


def test_missing_background_action(api, users, unique):
    pid = make_problem(api, users, unique)
    assert api.get(f"/problem/{pid}/actions", users["maker"]).get_json()["data"]["actions"] == []
    assert api.get(f"/problem/{pid}/actions/7", users["maker"]).status_code == 404


# ---------- judge errors ----------

def test_judge_error_is_recorded_and_announced(app, api, users, unique):
    from datetime import datetime
    from modules import datas, objs, pubs, tasks
    from modules.constants import log_path
    pid = make_problem(api, users, unique)  # never published: judging it fails
    with app.app_context(), datas.SessionContext():
        user = datas.first(datas.User, username=users["user"].username)
        pdat = datas.first(datas.Problem, pid=pid)
        dat = datas.Submission(source="a.cpp", time=datetime.now(), user_id=user.id, problem_id=pdat.id,
                               language="C++17", data={}, pid=pid, simple_result="waiting", queue_position=0,
                               simple_result_flag=objs.TaskResult.PENDING.name, running=True)
        datas.add(dat)
        datas.flush()
        sid = dat.id
        dat.path.mkdir(parents=True, exist_ok=True)
        (dat.path / "a.cpp").write_text("int main(){}")
    listener = pubs.r.pubsub(ignore_subscribe_messages=True)
    listener.subscribe(f"submission_info:{sid}")

    tasks.runner(sid, pid)

    messages = [listener.get_message(timeout=0.2) for _ in range(5)]  # the subscribe confirmation yields None
    assert pubs.COMPLETED_MSG in [m["data"] for m in messages if m]
    listener.close()
    mine = api.get("/submission", users["user"], query_string={"submission_id": sid}).get_json()["data"]
    assert mine["completed"] and mine["je"] and mine["simple_result"] == "JE" and mine["log_uid"] is None
    as_admin = api.get("/submission", users["admin"], query_string={"submission_id": sid}).get_json()["data"]
    assert (log_path / f"{as_admin['log_uid']}.log").is_file()
    status = api.get("/status", users["admin"], query_string={"pid": pid}).get_json()["data"]["data"]
    assert status[0]["result"] == "JE"
