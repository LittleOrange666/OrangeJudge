import pytest

from modules import scoring
from modules.objs import Result, TaskResult, TestcaseGroup, Testcase, TestcaseRule


# ---------- checker ----------

@pytest.mark.parametrize("code, expected", [
    (0, (TaskResult.OK, 100)),
    (1, (TaskResult.WA, 0)),
    (2, (TaskResult.PE, 0)),
    (3, (TaskResult.FAIL, 0)),
    (4, (TaskResult.DIRT, 0)),
    (42, (TaskResult.FAIL, 0)),  # unknown exit code is a checker failure
])
def test_checker_exit_codes(code, expected):
    assert scoring.checker_verdict(code, "", 100) == expected


@pytest.mark.parametrize("stderr, expected", [
    ("points 50", (TaskResult.PARTIAL, 50)),
    ("points 37.5 almost", (TaskResult.PARTIAL, 37.5)),
    ("points 100", (TaskResult.OK, 100)),
    ("points 150", (TaskResult.OK, 150)),
    ("points abc", (TaskResult.PARTIAL, 0)),
    ("points", (TaskResult.PARTIAL, 0)),
    ("points -5", (TaskResult.PARTIAL, 0)),
])
def test_checker_points(stderr, expected):
    assert scoring.checker_verdict(7, stderr, 100) == expected


def test_checker_partially_correct_uses_exit_code_as_score():
    assert scoring.checker_verdict(60, "partially correct", 100) == (TaskResult.PARTIAL, 60)
    assert scoring.checker_verdict(100, "partially correct", 100) == (TaskResult.OK, 100)


def test_checker_respects_top_score():
    assert scoring.checker_verdict(0, "ok", 200) == (TaskResult.OK, 200)
    assert scoring.checker_verdict(7, "points 150", 200) == (TaskResult.PARTIAL, 150)


# ---------- codechecker ----------

@pytest.mark.parametrize("code, stderr, expected", [
    (0, "", (TaskResult.OK, 100)),
    (1, "", (TaskResult.WA, 0)),
    (42, "", (TaskResult.JE, 0)),  # unlike the checker, unknown means judge error
    (7, "points 30", (TaskResult.POINTS, 30)),
    (7, "points ???", (TaskResult.POINTS, 100)),  # unparsable points keep the full score
    (40, "partially correct", (TaskResult.OK, 40)),
])
def test_codechecker_verdict(code, stderr, expected):
    assert scoring.codechecker_verdict(code, stderr, 100) == expected


@pytest.mark.parametrize("cc_name, cc_score, ret, score, expected", [
    (TaskResult.OK, 100, (TaskResult.OK, ""), 100, ((TaskResult.OK, ""), 100)),
    (TaskResult.POINTS, 50, (TaskResult.OK, ""), 100, ((TaskResult.PARTIAL, " (Codechecker PARTIAL)"), 50)),
    (TaskResult.OK, 40, (TaskResult.OK, "ok"), 100, ((TaskResult.PARTIAL, "ok (Codechecker PARTIAL)"), 40)),
    (TaskResult.POINTS, 50, (TaskResult.PARTIAL, ""), 40, ((TaskResult.PARTIAL, ""), 20)),
    (TaskResult.WA, 0, (TaskResult.OK, "ok"), 100, ((TaskResult.WA, "ok (Codechecker WA)"), 0)),
    (TaskResult.WA, 0, (TaskResult.TLE, "slow"), 0, ((TaskResult.TLE, "slow"), 0)),
])
def test_apply_codechecker(cc_name, cc_score, ret, score, expected):
    assert scoring.apply_codechecker(ret, score, cc_name, cc_score, 100) == expected


# ---------- run result ----------

def make_result(result="AC", exit_code=0, signal=0, error=""):
    return Result(cpu_time=10, real_time=10, memory=1024, signal=signal, exit_code=exit_code, error=error,
                  result=result, error_id=0, result_id=0)


@pytest.mark.parametrize("kwargs, expected", [
    (dict(), None),
    (dict(result="JE", error="boom"), (TaskResult.JE, "boom")),
    (dict(result="TLE"), (TaskResult.TLE, "Execution time is too long")),
    (dict(result="MLE"), (TaskResult.MLE, "Memory usage is too large")),
    (dict(exit_code=153), (TaskResult.OLE, "Output too large")),
    (dict(result="RE", signal=25), (TaskResult.OLE, "Output too large")),
    (dict(result="RE", signal=31), (TaskResult.RF, "Violation of seccomp rules")),
    (dict(result="RE", exit_code=139), (TaskResult.RE, "記憶體區段錯誤！")),
    (dict(result="RE", exit_code=5), (TaskResult.RE, "Runtime Error")),
    (dict(result="TLE", exit_code=153), (TaskResult.TLE, "Execution time is too long")),
])
def test_run_verdict(kwargs, expected):
    assert scoring.run_verdict(make_result(**kwargs)) == expected


# ---------- interactive ----------

AC = {}
INT_WA = {"exit_code": 1}


@pytest.mark.parametrize("user, interactor, expected", [
    (AC, AC, None),
    ({"result": "TLE"}, INT_WA, TaskResult.TLE),  # killed program: the interactor then fails on EOF
    ({"result": "MLE"}, INT_WA, TaskResult.MLE),
    ({"result": "RE", "signal": 31}, INT_WA, TaskResult.RF),
    ({"result": "RE", "signal": 25}, INT_WA, TaskResult.OLE),
    ({"result": "RE", "signal": 13}, INT_WA, TaskResult.WA),  # broken pipe: the interactor quit first
    ({"result": "RE", "exit_code": 3}, INT_WA, TaskResult.WA),
    (AC, {"result": "TLE", "signal": 9}, TaskResult.TLE),  # the program stopped talking
    ({"result": "TLE"}, {"result": "JE", "error": "boom"}, TaskResult.JE),
    (AC, {"result": "RE", "signal": 13}, TaskResult.WA),
    (AC, {"result": "RE", "signal": 11}, TaskResult.JE),
    ({"result": "RE", "exit_code": 3}, AC, None),  # left to run_verdict: RE
])
def test_interactive_verdict(user, interactor, expected):
    decided = scoring.interactive_verdict(make_result(**user), make_result(**interactor), lambda: "interactor says")
    assert (decided and decided[0]) == expected


# ---------- groups ----------

def judge(groups, cases, top_score=100):
    """
    Replay the group bookkeeping of tasks.run_problem.

    cases: list of (group, result, score). Returns (total, running groups, per-testcase results).
    """
    testcases = [Testcase(in_file="", out_file="", group=g) for g, _, _ in cases]
    running = scoring.init_groups(groups, testcases, top_score)
    results = []
    for (g, result, score) in cases:
        if scoring.should_skip(running, g):
            scoring.record_skip(running[g])
            results.append(TaskResult.SKIP)
            continue
        scoring.record_testcase(running[g], result, score)
        results.append(result)
    return scoring.finalize_groups(running, top_score), running, results


OK, WA, TLE = TaskResult.OK, TaskResult.WA, TaskResult.TLE


def test_all_ok_default_group():
    total, groups, _ = judge({}, [("default", OK, 100)] * 3)
    assert total == 100
    assert groups["default"].to_result().result is OK


def test_min_group_fails_and_skips_rest():
    total, groups, results = judge({"default": TestcaseGroup()},
                                   [("default", OK, 100), ("default", WA, 0), ("default", OK, 100)])
    assert total == 0
    assert results == [OK, WA, TaskResult.SKIP]
    assert groups["default"].result is WA
    assert groups["default"].to_result().result is WA  # skipped testcases count as done, not PENDING


def test_min_group_takes_lowest_partial_score():
    total, _, _ = judge({}, [("default", TaskResult.PARTIAL, 80), ("default", TaskResult.PARTIAL, 30)])
    assert total == 30


def test_avg_group_averages():
    groups = {"default": TestcaseGroup(score=100, rule=TestcaseRule.avg)}
    total, running, _ = judge(groups, [("default", OK, 100), ("default", WA, 0), ("default", OK, 100),
                                       ("default", TLE, 0)])
    assert total == 50
    assert running["default"].result is TaskResult.PARTIAL


def test_weighted_subtasks():
    groups = {"g1": TestcaseGroup(score=30), "g2": TestcaseGroup(score=70, rule=TestcaseRule.avg)}
    total, running, _ = judge(groups, [("g1", OK, 100), ("g2", OK, 100), ("g2", WA, 0)])
    assert running["g1"].gained_score == 30
    assert running["g2"].gained_score == 35
    assert total == 65


def test_top_score_scaling():
    groups = {"g1": TestcaseGroup(score=40), "g2": TestcaseGroup(score=60)}
    total, _, _ = judge(groups, [("g1", OK, 200), ("g2", TaskResult.PARTIAL, 100)], top_score=200)
    assert total == 40 + 30


def test_empty_avg_group_gets_full_score_but_is_not_reported():
    groups = {"default": TestcaseGroup(), "empty": TestcaseGroup(score=20, rule=TestcaseRule.avg)}
    total, running, _ = judge(groups, [("default", OK, 100)])
    assert running["empty"].gained_score == 20
    assert running["empty"].target_cnt == 0  # excluded from group_results
    assert total == 100  # ...and not added to the total


SKIP = TaskResult.SKIP


def test_failed_dependency_skips_dependent_group():
    groups = {"g1": TestcaseGroup(score=50), "g2": TestcaseGroup(score=50, dependency=["g1"])}
    total, running, results = judge(groups, [("g1", WA, 0), ("g2", OK, 100), ("g2", OK, 100)])
    assert results == [WA, SKIP, SKIP]
    assert total == 0
    assert running["g2"].gained_score == 0
    assert running["g2"].to_result().result is SKIP


def test_failed_dependency_zeroes_avg_group():
    # an avg group that judges nothing would get its full score; a skipped one must not
    groups = {"g1": TestcaseGroup(score=40), "g2": TestcaseGroup(score=60, rule=TestcaseRule.avg,
                                                                 dependency=["g1"])}
    total, running, results = judge(groups, [("g1", TLE, 0), ("g2", OK, 100)])
    assert results == [TLE, SKIP]
    assert running["g2"].gained_score == 0
    assert total == 0


def test_passed_dependency_does_not_skip():
    groups = {"g1": TestcaseGroup(score=40), "g2": TestcaseGroup(score=60, dependency=["g1"])}
    total, running, results = judge(groups, [("g1", OK, 100), ("g2", OK, 100)])
    assert results == [OK, OK]
    assert total == 100
    assert running["g2"].result is OK


def test_partial_avg_dependency_does_not_skip():
    groups = {"g1": TestcaseGroup(score=40, rule=TestcaseRule.avg),
              "g2": TestcaseGroup(score=60, dependency=["g1"])}
    total, _, results = judge(groups, [("g1", WA, 0), ("g1", OK, 100), ("g2", OK, 100)])
    assert results == [WA, OK, OK]
    assert total == 20 + 60


def test_dependency_that_has_not_run_does_not_skip():
    # save_groups orders dependencies first; an unjudged avg group (score 0 so far) is not a failure
    groups = {"g2": TestcaseGroup(score=60, dependency=["g1"]),
              "g1": TestcaseGroup(score=40, rule=TestcaseRule.avg)}
    _, _, results = judge(groups, [("g2", OK, 100), ("g1", OK, 100)])
    assert results == [OK, OK]


def test_skipped_dependency_propagates():
    groups = {"g1": TestcaseGroup(score=20), "g2": TestcaseGroup(score=30, rule=TestcaseRule.avg,
                                                                 dependency=["g1"]),
              "g3": TestcaseGroup(score=50, dependency=["g2"])}
    total, _, results = judge(groups, [("g1", WA, 0), ("g2", OK, 100), ("g3", OK, 100)])
    assert results == [WA, SKIP, SKIP]
    assert total == 0


def test_pretest_only_run_does_not_trigger_dependency_skip():
    # in a pretest-only run, run_problem records non-pretest testcases as (OK, top_score) and shows them as PASS
    groups = {"g1": TestcaseGroup(score=40), "g2": TestcaseGroup(score=60, dependency=["g1"])}
    total, running, results = judge(groups, [("g1", OK, 100), ("g1", OK, 100), ("g2", OK, 100)])
    assert results == [OK, OK, OK]
    assert running["g1"].result is OK and running["g2"].result is OK
    assert total == 100


def test_failed_pretest_skips_dependent_pretests():
    groups = {"g1": TestcaseGroup(score=40), "g2": TestcaseGroup(score=60, dependency=["g1"])}
    _, _, results = judge(groups, [("g1", WA, 0), ("g1", OK, 100), ("g2", OK, 100)])
    assert results == [WA, SKIP, SKIP]


def test_any_failed_dependency_skips():
    groups = {"g1": TestcaseGroup(score=30), "g2": TestcaseGroup(score=30),
              "g3": TestcaseGroup(score=40, dependency=["g1", "g2"])}
    total, _, results = judge(groups, [("g1", OK, 100), ("g2", WA, 0), ("g3", OK, 100)])
    assert results == [OK, WA, SKIP]
    assert total == 30


def test_tasks_module_imports():
    from modules import tasks
    assert tasks.scoring is scoring


def test_init_groups_does_not_mutate_problem_groups():
    groups = {"g1": TestcaseGroup()}
    scoring.init_groups(groups, [], 100)
    assert list(groups) == ["g1"]


# --- custom summary ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("stdout, expected", [
    ('{}', (TaskResult.WA, 40.0, "")),  # everything defaults to the judge's result
    ('{"score": 75, "message": "bonus"}', (TaskResult.WA, 75.0, "bonus")),
    ('{"verdict": "OK"}', (TaskResult.PARTIAL, 40.0, "")),  # OK without the full score is PARTIAL
    ('{"verdict": "OK", "score": 100}', (TaskResult.OK, 100.0, "")),
    ('{"verdict": "PARTIAL", "score": 100.0}', (TaskResult.OK, 100.0, "")),
    ('{"verdict": "TLE", "score": 0}', (TaskResult.TLE, 0.0, "")),
    ('{"score": 250}', (TaskResult.WA, 100.0, "")),  # clamped to the top score
    ('{"score": -3}', (TaskResult.WA, 0.0, "")),
])
def test_summary_verdict(stdout, expected):
    assert scoring.summary_verdict(stdout, 100, TaskResult.WA, 40.0) == expected


@pytest.mark.parametrize("stdout, error", [
    ("score: 10", "not JSON"),
    ("[1, 2]", "JSON object"),
    ('{"score": "10"}', "finite number"),
    ('{"score": true}', "finite number"),
    ('{"score": NaN}', "finite number"),
    ('{"verdict": "JE"}', "summary verdict must be one of"),
    ('{"verdict": "ok"}', "summary verdict must be one of"),
    ('{"message": 3}', "message must be a string"),
])
def test_summary_verdict_rejects_bad_output(stdout, error):
    with pytest.raises(scoring.SummaryError, match=error):
        scoring.summary_verdict(stdout, 100, TaskResult.OK, 100.0)


def test_summary_message_is_truncated():
    _, _, message = scoring.summary_verdict('{"message": "%s"}' % ("x" * 20000), 100, TaskResult.OK, 100.0)
    assert len(message) == scoring.SUMMARY_MESSAGE_CHARS


def test_summary_simple_result():
    assert scoring.summary_simple_result(TaskResult.OK, 100.0) == ("AC", "OK")
    assert scoring.summary_simple_result(TaskResult.PARTIAL, 37.5) == ("PARTIAL 37.5%", "PARTIAL")
    assert scoring.summary_simple_result(TaskResult.WA, 0.0) == ("WA 0.0%", "WA")


def test_summary_meta_describes_testcases_and_groups():
    from modules.objs import TestcaseResult
    groups = {"default": TestcaseGroup(), "sub": TestcaseGroup(score=60)}
    cases = [("sub", OK, 100), ("sub", WA, 0)]
    total, running, _ = judge(groups, cases)
    testcases = [Testcase(in_file=f"{i}.in", out_file="", group=g, sample=i == 0) for i, (g, _, _) in enumerate(cases)]
    results = [TestcaseResult(result=r, score=s, time=5, mem=7, info="m") for _, r, s in cases]
    meta = scoring.summary_meta("p", 3, "alice", "C++17", "/sandbox/x/a.cpp", 100, TaskResult.WA, total,
                                testcases, results, running)
    assert meta["default_verdict"] == "WA" and meta["default_score"] == 0
    assert meta["testcases"][0] == {"index": 1, "group": "sub", "verdict": "OK", "score": 100, "time": 5,
                                    "memory": 7, "message": "m", "sample": True}
    assert list(meta["groups"]) == ["sub"]  # groups without testcases are left out
    assert meta["groups"]["sub"]["score"] == 60 and meta["groups"]["sub"]["verdict"] == "WA"
