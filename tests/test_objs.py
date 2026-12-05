from modules import objs
from modules.objs import (ContestData, ProblemInfo, Result, CommunicateResult, SubmissionResult, TaskResult,
                          TestcaseResult, TestcaseRule, GroupResult, Testcase, TestcaseGroup)


def test_legacy_problem_json_gets_defaults():
    info = ProblemInfo(**{"name": "A", "timelimit": "2000", "removed_field": 1})
    assert info.name == "A" and info.timelimit == "2000"
    assert info.top_score == 100
    assert info.output_only is False
    assert set(info.groups) == {"default"}


def test_nested_values_are_resolved_from_json():
    info = ProblemInfo(groups={"g1": {"score": 30, "rule": "avg", "dependency": []}},
                       testcases=[{"in_file": "1.in", "out_file": "1.out", "group": "g1"}],
                       codechecker_mode="public")
    assert info.groups["g1"] == TestcaseGroup(score=30, rule=TestcaseRule.avg)
    assert info.testcases[0] == Testcase(in_file="1.in", out_file="1.out", group="g1")
    assert info.codechecker_mode is objs.CodecheckerMode.public


def test_problem_info_round_trip():
    info = ProblemInfo(name="B", groups={"g1": TestcaseGroup(score=40, rule=TestcaseRule.avg)},
                       testcases=[Testcase(in_file="a", out_file="b", group="g1", sample=True)])
    dumped = info.as_dict()
    assert dumped["groups"]["g1"]["rule"] == "avg"
    assert ProblemInfo(**dumped) == info


def test_submission_result_round_trip():
    res = SubmissionResult(results=[TestcaseResult(result=TaskResult.WA, info="x", score=0)],
                           group_results={"default": GroupResult(result=TaskResult.WA)}, total_score=12.5)
    dumped = res.as_dict()
    assert dumped["results"][0]["result"] == "WA"
    assert SubmissionResult(**dumped) == res


def test_default_factories_are_independent():
    a, b = ContestData(), ContestData()
    a.participants.append("x")
    a.standing.public = False
    assert b.participants == [] and b.standing.public is True


def test_ordered_testcases_groups_and_marks_generated():
    info = ProblemInfo(groups={"g1": TestcaseGroup(), "g2": TestcaseGroup()},
                       testcases=[Testcase("1", "1", group="g2"), Testcase("2", "2", group="g1"),
                                  Testcase("3", "3", group="default")],
                       testcases_gen=[Testcase("4", "4", group="g1")])
    ordered = info.ordered_testcases()
    assert [(t.in_file, t.gen) for t in ordered] == [("2", False), ("4", True), ("1", False), ("3", False)]


def r(result, cpu=10, mem=100, **kw):
    return Result(cpu_time=cpu, real_time=cpu, memory=mem, signal=kw.get("signal", 0), exit_code=0, error="",
                  result=result, error_id=0, result_id=0)


def test_communicate_merged_sums_time_and_memory_and_picks_worst():
    merged = CommunicateResult(results=[r("AC", 10, 100), r("RE", 20, 300, signal=11), r("TLE", 30, 200)],
                               interact_result=r("AC")).merged().result
    assert merged.cpu_time == 60
    assert merged.memory == 600  # CMS adds the memory of concurrent processes
    assert merged.result == "TLE"  # TLE outranks RE


def test_communicate_merged_prefers_judge_error():
    merged = CommunicateResult(results=[r("TLE"), r("JE")], interact_result=r("AC")).merged().result
    assert merged.result == "JE"


def test_task_result_is_zero():
    scoring = {TaskResult.OK, TaskResult.PARTIAL, TaskResult.POINTS, TaskResult.PENDING, TaskResult.SKIP}
    for t in TaskResult:
        assert t.is_zero() is (t not in scoring)
