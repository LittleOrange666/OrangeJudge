"""
End-to-end fixtures: problems are built and versions created through the API and the real background action
runner, and submissions are judged by tasks.runner against a real judge_server.
"""
import io
import json
import threading
import time
from dataclasses import dataclass

import pytest


@pytest.fixture(scope="session")
def judge_app(app):
    from modules import executing, judge, problemsetting
    with app.app_context():
        judge.init()
        executing.init()  # measures each language's base time/memory, like the real server

    def background_runner():
        with app.app_context():
            try:
                problemsetting.runner()
            except (EOFError, OSError):  # the queue is closed when the test process exits
                pass

    problemsetting.root_folder = problemsetting.Path.cwd().absolute()
    threading.Thread(target=background_runner, daemon=True).start()
    return app


def wait_background_action(pid: str, timeout: float = 120) -> tuple[bool, str]:
    """Wait for the problem's background action to finish and return (success, log)."""
    from modules import problemsetting
    from modules.constants import preparing_problem_path
    deadline = time.time() + timeout
    while problemsetting.check_background_action(pid) is not None:
        if time.time() > deadline:
            raise TimeoutError(f"background action of problem {pid} did not finish")
        time.sleep(0.2)
    idx = (preparing_problem_path / pid / "background_action_cnt").read_text()
    result = json.loads((preparing_problem_path / pid / "actions" / f"{idx}.json").read_text())
    log = (preparing_problem_path / pid / "actions" / f"{idx}.log").read_text()
    return result["success"], log


def ok(resp):
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["data"]


def build_problem(app, api, maker, testcases, general=None, files=None, setup=(), expect_failure=False):
    """
    Build and publish a problem through the API (by default with the testlib lcmp checker).

    testcases: list of (input, answer) strings. general: overrides for save_general_info (e.g. timelimit).
    files: {filename: content} uploaded as private files (checkers, interactors, runners, libraries...).
    setup: (method, path under /problem/<pid>/manage, form) requests sent before the version is created.
    expect_failure: creating the version must fail; returns (pid, log of the failed action) instead of pid.
    """
    pid = ok(api.post("/problem", maker, data={"name": "E2E"}))["pid"]
    for i, (inp, ans) in enumerate(testcases):
        ok(api.post(f"/problem/{pid}/manage/testcase", maker,
                    data={"input_name": f"{i}.in", "output_name": f"{i}.out",
                          "input_content": inp, "output_content": ans}))
    if general:
        form = {"title": "E2E", "ac_info": "", "timelimit": "1000", "memorylimit": "256",
                "show_testcase": "no", "show_checker": "no"} | general
        ok(api.put(f"/problem/{pid}/manage/general", maker, data=form))
    for name, content in (files or {}).items():
        ok(api.post(f"/problem/{pid}/manage/file/private", maker,
                    data={"files": (io.BytesIO(content.encode()), name)}, content_type="multipart/form-data"))
    for method, path, form in setup:
        ok(api.request(method, f"/problem/{pid}/manage{path}", maker, data=form))
    ok(api.post(f"/problem/{pid}/manage/version", maker, data={"description": "e2e"}))
    with app.app_context():
        success, log = wait_background_action(pid)
    if expect_failure:
        assert not success, log
        return pid, log
    assert success, f"creating the version failed:\n{log}"
    return pid


@pytest.fixture(scope="session")
def make_problem(judge_app, session_api, users):
    """make_problem(testcases, **build_problem options) -> pid; session scoped so module fixtures can share problems."""
    return lambda testcases, **kwargs: build_problem(judge_app, session_api, users["maker"], testcases, **kwargs)


@dataclass
class Judged:
    flag: str  # simple_result_flag, e.g. OK / WA / CE / PARTIAL
    simple: str  # simple_result, e.g. "AC", "WA 0%"
    results: list  # TaskResult of each testcase
    total_score: float
    ce_msg: str | None
    scores: list  # score of each testcase
    infos: list  # checker / judge message of each testcase
    groups: dict  # group name -> (TaskResult name, gained score)
    codechecker_msg: str
    times: list  # time usage (ms) of each testcase
    summary_msg: str


def judge_submission(app, pid: str, idx: int, expect_je: bool = False) -> Judged | str:
    """Judge a submission synchronously and return the outcome (with expect_je, the judge error log instead)."""
    from modules import datas, tasks
    from modules.constants import log_path
    tasks.runner(idx, pid)
    with app.app_context(), datas.SessionContext():
        dat = datas.get_by_id(datas.Submission, idx)
        assert dat.completed
        if expect_je:
            assert dat.datas.JE, dat.simple_result
            return (log_path / f"{dat.datas.log_uuid}.log").read_text()
        assert not dat.datas.JE, "judge error, see data/logs/" + dat.datas.log_uuid
        res = dat.results
        return Judged(dat.simple_result_flag, dat.simple_result, [r.result.name for r in res.results],
                      res.total_score, dat.ce_msg, [r.score for r in res.results], [r.info for r in res.results],
                      {k: (v.result.name, v.gained_score) for k, v in res.group_results.items()},
                      res.codechecker_msg, [r.time for r in res.results], res.summary_msg)


@pytest.fixture
def judge_code(judge_app, api, users):
    """Submit code through the API, judge it synchronously and return the outcome."""

    def submit(pid, code, lang="C++17", expect_je=False):
        idx = int(ok(api.post("/submission", users["maker"], data={"pid": pid, "lang": lang, "code": code}))
                  ["submission_id"])
        return judge_submission(judge_app, pid, idx, expect_je)

    return submit


@pytest.fixture
def judge_outputs(judge_app, api, users):
    """Submit output files ({filename: content}) of an output-only problem and judge them."""

    def submit(pid, files: dict[str, str | bytes]):
        uploads = [(io.BytesIO(c if isinstance(c, bytes) else c.encode()), name) for name, c in files.items()]
        idx = int(ok(api.post("/submission", users["maker"], data={"pid": pid, "outputs": uploads},
                              content_type="multipart/form-data"))["submission_id"])
        return judge_submission(judge_app, pid, idx)

    return submit

