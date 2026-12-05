"""Problem sets: admins group public problems; everyone can browse them."""
import pytest


def make_problem(app, api, users, pid, public=True):
    from modules import datas
    resp = api.post("/problem", users["maker"], data={"name": f"Name {pid}", "pid": pid})
    assert resp.status_code == 200, resp.get_json()
    with app.app_context(), datas.SessionContext():
        dat = datas.first(datas.Problem, pid=pid)
        dat.is_public = public
        datas.add(dat)
    return pid


@pytest.fixture
def problems(app, api, users, unique):
    """Three public problems and a hidden one."""
    return {"a": make_problem(app, api, users, unique + "a"), "b": make_problem(app, api, users, unique + "b"),
            "c": make_problem(app, api, users, unique + "c"),
            "hidden": make_problem(app, api, users, unique + "h", public=False)}


def create_set(api, users, problems_text, name="Graphs", description="BFS and DFS"):
    resp = api.post("/problem_set", users["admin"],
                    data={"name": name, "description": description, "problems": problems_text})
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["data"]["id"]


def set_detail(api, set_id, user=None):
    resp = api.get(f"/problem_set/{set_id}", user)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["data"]


def test_create_and_view_problem_set_in_order(api, users, problems):
    set_id = create_set(api, users, f"{problems['c']}, {problems['a']}\n{problems['c']} {problems['b']}")
    detail = set_detail(api, set_id)  # anonymous visitors can browse
    assert (detail["name"], detail["description"]) == ("Graphs", "BFS and DFS")
    assert detail["problems"] == [{"pid": problems[k], "name": f"Name {problems[k]}"} for k in "cab"]
    assert detail["pids"] is None  # only admins see the stored list
    listed = {s["id"]: s for s in api.get("/problem_set").get_json()["data"]["data"]}
    assert listed[set_id]["problem_count"] == 3


def test_only_public_problems_can_be_added(api, users, problems):
    resp = api.post("/problem_set", users["admin"],
                    data={"name": "X", "problems": f"{problems['a']} {problems['hidden']} nosuchproblem"})
    assert resp.status_code == 400
    assert resp.get_json()["description"] == f"Not public problems: {problems['hidden']}, nosuchproblem"


def test_problem_that_stops_being_public_is_hidden(app, api, users, problems):
    from modules import datas
    set_id = create_set(api, users, f"{problems['a']} {problems['b']}")
    with app.app_context(), datas.SessionContext():
        dat = datas.first(datas.Problem, pid=problems["b"])
        dat.is_public = False
        datas.add(dat)
    assert [p["pid"] for p in set_detail(api, set_id)["problems"]] == [problems["a"]]
    assert set_detail(api, set_id, users["admin"])["pids"] == [problems["a"], problems["b"]]


def test_update_and_delete_problem_set(api, users, problems):
    set_id = create_set(api, users, problems["a"])
    resp = api.put(f"/problem_set/{set_id}", users["admin"],
                   data={"name": "Trees", "description": "", "problems": f"{problems['b']} {problems['a']}"})
    assert resp.status_code == 200, resp.get_json()
    detail = set_detail(api, set_id)
    assert detail["name"] == "Trees" and [p["pid"] for p in detail["problems"]] == [problems["b"], problems["a"]]
    assert api.delete(f"/problem_set/{set_id}", users["admin"]).status_code == 200
    assert api.get(f"/problem_set/{set_id}").status_code == 404
    assert api.get(f"/problem/{problems['a']}", users["user"]).status_code == 200  # the problems stay


@pytest.mark.parametrize("who", ["maker", "user"])
def test_only_admins_edit_problem_sets(api, users, problems, who):
    set_id = create_set(api, users, problems["a"])
    assert api.post("/problem_set", users[who], data={"name": "X"}).status_code == 403
    assert api.put(f"/problem_set/{set_id}", users[who], data={"name": "X"}).status_code == 403
    assert api.delete(f"/problem_set/{set_id}", users[who]).status_code == 403


@pytest.mark.parametrize("form, error", [
    ({"name": ""}, "Problem set name must be between 1 and"),
    ({"name": "x" * 121}, "Problem set name must be between 1 and"),
    ({"name": "X", "description": "d" * 5001}, "Description must be at most 5000 characters"),
])
def test_problem_set_input_limits(api, users, form, error):
    resp = api.post("/problem_set", users["admin"], data=form)
    assert resp.status_code == 400 and resp.get_json()["description"].startswith(error)


def test_problem_set_size_limit(api, users, monkeypatch):
    from modules import constants
    monkeypatch.setattr(constants, "problem_set_max_problems", 2)
    resp = api.post("/problem_set", users["admin"], data={"name": "X", "problems": "p1 p2 p3"})
    assert resp.status_code == 400 and "at most 2 problems" in resp.get_json()["description"]


def test_missing_problem_set(api, users):
    assert api.get("/problem_set/987654").status_code == 404
    assert api.put("/problem_set/987654", users["admin"], data={"name": "X"}).status_code == 404
