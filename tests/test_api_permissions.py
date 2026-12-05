"""Permission checks of the /api endpoints: anonymous, insufficient and sufficient users."""
from datetime import datetime

import pytest


def status(resp):
    return resp.status_code


def read_db(app, fn):
    from modules import datas
    with app.app_context(), datas.SessionContext():
        return fn(datas)


def make_problem(api, user, pid=None, name="P"):
    data = {"name": name}
    if pid:
        data["pid"] = pid
    resp = api.post("/problem", user, data=data)
    assert status(resp) == 200, resp.get_json()
    return resp.get_json()["data"]["pid"]


def make_contest(api, user, name="C"):
    resp = api.post("/contest", user, data={"contest_name": name})
    assert status(resp) == 200, resp.get_json()
    return resp.get_json()["data"]["contest_id"]


def set_problem_public(app, pid, public=True):
    from modules import datas
    with app.app_context(), datas.SessionContext():
        pdat = datas.first(datas.Problem, pid=pid)
        pdat.is_public = public
        datas.add(pdat)


def update_contest(app, cid, **changes):
    """Change Contest columns (hidden=...) or ContestData fields (data__practice=...)."""
    from modules import datas
    with app.app_context(), datas.SessionContext():
        cdat = datas.first(datas.Contest, cid=cid)
        info = cdat.datas
        for k, v in changes.items():
            if k.startswith("data__"):
                setattr(info, k[6:], v)
            else:
                setattr(cdat, k, v)
        cdat.datas = info
        datas.add(cdat)


# ---------- authentication ----------

def test_missing_and_wrong_api_key(api):
    assert api.get("/admin/config").get_json()["description"] == "Login required"
    resp = api.get("/admin/config", headers={"api-key": "not-a-key"})
    assert status(resp) == 403 and resp.get_json()["description"] == "API key not match"


# ---------- admin ----------

@pytest.mark.parametrize("who, expected", [("root", 200), ("admin", 403), ("maker", 403), ("user", 403), (None, 403)])
def test_admin_config_requires_root(api, users, who, expected):
    assert status(api.get("/admin/config", users.get(who))) == expected


@pytest.mark.parametrize("who, expected", [("root", 200), ("admin", 403), ("user", 403)])
def test_admin_user_list_requires_root(api, users, who, expected):
    assert status(api.get("/admin/users", users[who])) == expected


def test_paging_is_optional_and_respected(api, users):
    default = api.get("/admin/users", users["root"]).get_json()["data"]
    assert default["page"] == 1 and len(default["data"]) >= 5
    one = api.get("/admin/users", users["root"], query_string={"page": 2, "page_size": 1}).get_json()["data"]
    assert one["page"] == 2 and len(one["data"]) == 1


@pytest.mark.parametrize("who, expected", [("root", 200), ("admin", 200), ("maker", 403), ("user", 403)])
def test_admin_log_requires_admin(app, api, users, who, expected, unique):
    from modules.constants import log_path
    (log_path / f"{unique}.log").write_text("trace", encoding="utf-8")
    assert status(api.get(f"/admin/log/{unique}", users[who])) == expected


def test_admin_log_missing(api, users):
    assert status(api.get("/admin/log/doesnotexist", users["admin"])) == 404


# ---------- problems ----------

@pytest.mark.parametrize("who, expected", [("maker", 200), ("admin", 200), ("user", 403), (None, 403)])
def test_create_problem_requires_make_problems(api, users, who, expected):
    assert status(api.post("/problem", users.get(who), data={"name": "P"})) == expected


def test_create_problem_validates_pid(api, users, unique):
    assert status(api.post("/problem", users["maker"], data={"name": "P", "pid": "bad/pid"})) == 400
    make_problem(api, users["maker"], pid=unique)
    assert status(api.post("/problem", users["maker"], data={"name": "P", "pid": unique})) == 409


@pytest.mark.parametrize("who, expected", [("maker", 200), ("admin", 200), ("maker2", 403), ("user", 403),
                                           (None, 403)])
def test_private_problem_visibility(api, users, who, expected):
    pid = make_problem(api, users["maker"])
    assert status(api.get(f"/problem/{pid}", users.get(who))) == expected


def test_public_problem_visible_to_anonymous(app, api, users):
    pid = make_problem(api, users["maker"])
    set_problem_public(app, pid)
    assert status(api.get(f"/problem/{pid}")) == 200


def test_unknown_problem(api, users):
    assert status(api.get("/problem/nosuchproblem", users["admin"])) == 404


@pytest.mark.parametrize("who, expected", [("maker", 200), ("admin", 200), ("maker2", 403), ("user", 403),
                                           (None, 403)])
def test_problem_manage_details(api, users, who, expected):
    pid = make_problem(api, users["maker"])
    assert status(api.get(f"/problem/{pid}/manage", users.get(who))) == expected


@pytest.mark.parametrize("who, expected", [("maker", 200), ("admin", 200), ("maker2", 403), ("user", 403),
                                           (None, 403)])
def test_problem_action_permission(app, api, users, who, expected, unique):
    pid = make_problem(api, users["maker"])
    assert status(api.post(f"/problem/{pid}/manage/group", users.get(who), data={"name": unique})) == expected
    groups = read_db(app, lambda d: d.first(d.Problem, pid=pid).new_datas.groups)
    assert (unique in groups) is (expected == 200)


def test_problem_action_unknown_problem(api, users):
    assert status(api.post("/problem/nosuchproblem/manage/group", users["admin"], data={"name": "g"})) == 404


# ---------- submissions ----------

@pytest.fixture
def submission(app, api, users):
    """A completed submission by `user` to a problem of `maker`."""
    from modules import datas, objs
    pid = make_problem(api, users["maker"])
    with app.app_context(), datas.SessionContext():
        author = datas.first(datas.User, username=users["user"].username)
        pdat = datas.first(datas.Problem, pid=pid)
        dat = datas.Submission(source="Main.cpp", time=datetime.now(), user=author, problem=pdat, language="C++17",
                               data=objs.as_dict(objs.SubmissionData()), pid=pid, completed=True,
                               simple_result="AC", simple_result_flag="OK", queue_position=0,
                               result=objs.as_dict(objs.SubmissionResult()))
        datas.add(dat)
        datas.flush()
        dat.path.mkdir(parents=True, exist_ok=True)
        (dat.path / "Main.cpp").write_text("int main(){}")
        return dat.id


@pytest.mark.parametrize("who, expected", [("user", 200), ("admin", 200), ("maker", 403), ("maker2", 403),
                                           (None, 403)])
def test_submission_visibility(api, users, submission, who, expected):
    assert status(api.get("/submission", users.get(who), query_string={"submission_id": submission})) == expected


def test_unknown_submission(api, users):
    assert status(api.get("/submission", users["admin"], query_string={"submission_id": 10 ** 9})) == 404


def add_problem_owner(app, submission_id, username):
    from modules import datas
    with app.app_context(), datas.SessionContext():
        pdat = datas.get_by_id(datas.Submission, submission_id).problem
        info = pdat.new_datas
        info.users.append(username)
        pdat.new_datas = info
        datas.add(pdat)
        return pdat.pid


def is_requeued(app, submission_id):
    return read_db(app, lambda d: not d.get_by_id(d.Submission, submission_id).completed)


@pytest.mark.parametrize("who, expected", [("maker", 200), ("maker2", 200), ("admin", 200), ("user", 403),
                                           (None, 403)])
def test_rejudge_by_problem_owners(app, api, users, submission, who, expected):
    add_problem_owner(app, submission, users["maker2"].username)  # maker2 co-owns, maker created the problem
    assert status(api.post("/rejudge", users.get(who), data={"idx": submission})) == expected
    assert is_requeued(app, submission) is (expected == 200)


def test_rejudge_by_non_owner(app, api, users, submission):
    assert status(api.post("/rejudge", users["maker2"], data={"idx": submission})) == 403
    assert not is_requeued(app, submission)


def test_rejudge_with_contest_id_of_non_contest_submission(api, users, submission):
    assert status(api.post("/rejudge", users["admin"], data={"idx": submission, "cid": "1"})) == 400


@pytest.mark.parametrize("co_owner, expected", [(True, 200), (False, 403)])
def test_rejudge_all_by_co_owner(app, api, users, submission, co_owner, expected):
    pid = read_db(app, lambda d: d.get_by_id(d.Submission, submission).pid)
    if co_owner:
        add_problem_owner(app, submission, users["maker2"].username)
    assert status(api.post("/rejudge_all", users["maker2"], data={"pid": pid})) == expected
    assert is_requeued(app, submission) is (expected == 200)


# ---------- contests ----------

@pytest.mark.parametrize("who, expected", [("maker", 200), ("admin", 200), ("user", 403), (None, 403)])
def test_create_contest_requires_make_problems(api, users, who, expected):
    assert status(api.post("/contest", users.get(who), data={"contest_name": "C"})) == expected


@pytest.mark.parametrize("who, expected", [("maker", 200), ("admin", 200), ("maker2", 403), ("user", 403),
                                           (None, 403)])
def test_contest_settings_requires_owner(api, users, who, expected):
    cid = make_contest(api, users["maker"])
    assert status(api.get(f"/contest/{cid}/manage/settings", users.get(who))) == expected


@pytest.mark.parametrize("who, expected", [("maker", 200), ("admin", 200), ("maker2", 403), ("user", 403)])
def test_contest_action_requires_owner(app, api, users, who, expected):
    cid = make_contest(api, users["maker"])
    resp = api.post(f"/contest/{cid}/manage/participant", users[who], data={"username": users["user"].username})
    assert status(resp) == expected
    participants = read_db(app, lambda d: d.first(d.Contest, cid=cid).datas.participants)
    assert (users["user"].username in participants) is (expected == 200)


@pytest.mark.parametrize("who, expected", [("maker", 200), ("admin", 200), ("user", 404), (None, 404)])
def test_hidden_contest_status(app, api, users, who, expected):
    cid = make_contest(api, users["maker"])
    update_contest(app, cid, hidden=True)
    assert status(api.get(f"/contest/{cid}/status", users.get(who))) == expected


@pytest.mark.parametrize("who, expected", [("maker", 200), ("admin", 200), ("user", 403), (None, 403)])
def test_private_standings(app, api, users, who, expected):
    from modules import objs
    cid = make_contest(api, users["maker"])
    update_contest(app, cid, data__standing=objs.StandingsData(public=False))
    assert status(api.get(f"/contest/{cid}/standing", users.get(who))) == expected


def test_unknown_contest(api, users):
    assert status(api.get("/contest/nosuchcontest/manage/settings", users["admin"])) == 404


# ---------- global status hides submissions to unpublished problems ----------

def add_submission(app, pid, username):
    from modules import datas, objs
    with app.app_context(), datas.SessionContext():
        pdat = datas.first(datas.Problem, pid=pid)
        user = datas.first(datas.User, username=username)
        dat = datas.Submission(source="a.cpp", time=datetime.now(), user_id=user.id, problem_id=pdat.id,
                               language="C++17", data={}, pid=pid, simple_result="OK", queue_position=0,
                               simple_result_flag=objs.TaskResult.OK.name)
        datas.add(dat)
        datas.flush()
        return str(dat.id)


def status_ids(api, user, pid):
    resp = api.get("/status", user, query_string={"pid": pid})
    assert status(resp) == 200, resp.get_json()
    return [row["id"] for row in resp.get_json()["data"]["data"]]


@pytest.mark.parametrize("who, sees", [
    ("root", True), ("admin", True), ("maker", True), ("maker2", False), ("user", False), (None, False),
])
def test_status_hides_unpublished_problem(app, api, users, unique, who, sees):
    pid = make_problem(api, users["maker"], unique, name="Secret name")
    sid = add_submission(app, pid, users["maker"].username)
    assert status_ids(api, users.get(who), pid) == ([sid] if sees else [])


def test_status_shows_own_submission_to_unpublished_problem(app, api, users, unique):
    pid = make_problem(api, users["maker"], unique)
    sid = add_submission(app, pid, users["user"].username)
    assert status_ids(api, users["user"], pid) == [sid]
    assert status_ids(api, users["maker2"], pid) == []


def test_status_shows_published_problem_to_everyone(app, api, users, unique):
    pid = make_problem(api, users["maker"], unique)
    sid = add_submission(app, pid, users["maker"].username)
    set_problem_public(app, pid)
    assert status_ids(api, users["user"], pid) == [sid]
    assert status_ids(api, None, pid) == [sid]
