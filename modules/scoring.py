"""
OrangeJudge, a competitive programming platform

Copyright (C) 2024-2026 LittleOrange666 (orangeminecraft123@gmail.com)

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

# Pure scoring helpers used by tasks.run_problem.
# Nothing here touches the sandbox, the database or Flask, so the verdict and scoring rules can be unit tested.

import json
import math
from typing import Any, Callable

from . import constants, objs
from .objs import TaskResult, TestcaseRule


def _parse_points(stderr: str) -> float | None:
    """Parse the score of a testlib ``points <score>`` message, or return None."""
    st = stderr.split(" ")
    if len(st) > 1 and st[1].replace(".", "", 1).isdigit():
        return float(st[1])
    return None


def checker_verdict(return_code: int, stderr: str, top_score: float) -> tuple[TaskResult, float]:
    """
    Turn the checker's exit code and stderr into (result, score) for one testcase.

    ``partially correct`` messages use the exit code as the score; testlib ``points`` messages carry the score in
    stderr. Unknown exit codes are a checker failure.
    """
    score = 0
    if stderr.startswith("partially correct"):
        score = return_code
        name = TaskResult.OK if score >= top_score else TaskResult.PARTIAL
    else:
        name = constants.checker_exit_codes.get(return_code, TaskResult.FAIL)
        if name is TaskResult.OK:
            score = top_score
        elif name is TaskResult.POINTS:
            points = _parse_points(stderr)
            if points is not None:
                score = points
            name = TaskResult.OK if score >= top_score else TaskResult.PARTIAL
    return name, max(score, 0)


def codechecker_verdict(return_code: int, stderr: str, top_score: float) -> tuple[TaskResult, float]:
    """
    Turn the codechecker's exit code and stderr into (result, score multiplier numerator).

    Unlike the checker, unknown exit codes are a judge error, and an unparsable ``points`` message keeps the full
    score.
    """
    if stderr.startswith("partially correct"):
        return TaskResult.OK, return_code
    name = constants.checker_exit_codes.get(return_code, TaskResult.JE)
    if name is TaskResult.OK:
        return name, top_score
    if name is TaskResult.POINTS:
        points = _parse_points(stderr)
        return name, top_score if points is None else points
    return name, 0


def run_verdict(res: objs.Result) -> tuple[TaskResult, str] | None:
    """
    Classify the judge server's result of running the contestant's program.

    Returns (result, message) when the run failed, or None when the program finished normally and its output
    should be checked.
    """
    exit_code = str(res.exit_code)
    if res.result == "JE":
        return TaskResult.JE, res.error
    if res.result == "TLE":
        return TaskResult.TLE, "Execution time is too long"
    if res.result == "MLE":
        return TaskResult.MLE, "Memory usage is too large"
    if exit_code == "153" or res.signal == 25:
        return TaskResult.OLE, "Output too large"
    if res.result == "RE":
        if res.signal == 31:
            return TaskResult.RF, "Violation of seccomp rules"
        if exit_code in constants.exit_codes:
            return TaskResult.RE, constants.exit_codes[exit_code]
        return TaskResult.RE, "Runtime Error"
    return None


# verdicts of the contestant's program that the interactor's verdict must not hide: when the program is stopped
# for using too many resources, the interactor usually fails only because its pipe was closed
RESOURCE_VERDICTS = frozenset({TaskResult.TLE, TaskResult.MLE, TaskResult.OLE, TaskResult.RF})


def interactive_verdict(res: objs.Result, int_res: objs.Result,
                        interactor_stderr: Callable[[], str]) -> tuple[TaskResult, str] | None:
    """
    Decide the verdict of an interactive run from the results of the program and of the interactor.

    Returns None when neither decided it, so the program's own result and then the checker decide.
    """
    if int_res.result == "JE":
        return TaskResult.JE, "Interactor: " + int_res.error
    failed = run_verdict(res)
    if failed is not None and failed[0] in RESOURCE_VERDICTS:
        return failed
    if int_res.result == "TLE":
        # the interactor waits for the program, so it runs out of time when the program stops talking
        return TaskResult.TLE, "Interactor timed out waiting for the program"
    if int_res.exit_code != 0:
        # the interactor's verdict wins over the program's other failures: the program usually only fails
        # (EOF / broken pipe) because the interactor has already quit
        return TaskResult.WA, interactor_stderr()
    if int_res.result == "RE" and int_res.signal == 13:
        return TaskResult.WA, "Interactor: broken pipe (the program exited too early)"
    if int_res.result == "RE":
        return TaskResult.JE, f"Interactor crashed (signal {int_res.signal})\n" + interactor_stderr()
    return None


def apply_codechecker(ret: tuple[TaskResult, str], score: float, codechecker_name: TaskResult,
                      codechecker_score: float, top_score: float) -> tuple[tuple[TaskResult, str], float]:
    """
    Scale a testcase score by the codechecker score. An OK testcase fails when the codechecker gave 0, and is
    PARTIAL when it gave part of the score.
    """
    if codechecker_score < top_score:
        score = score * codechecker_score / top_score
        if ret[0] is TaskResult.OK:
            name = codechecker_name if codechecker_score == 0 else TaskResult.PARTIAL
            ret = (name, ret[1] + f" (Codechecker {name.name})")
    return ret, score


def init_groups(groups: dict[str, objs.TestcaseGroup], testcases: list[objs.Testcase],
                top_score: float) -> dict[str, objs.RunningTestcaseGroup]:
    """Create the running state of every testcase group (plus ``default``) and count their testcases."""
    groups = dict(groups)
    if "default" not in groups:
        groups["default"] = objs.TestcaseGroup()
    running = {k: objs.RunningTestcaseGroup(score=v.score, rule=v.rule, dependency=v.dependency,
                                            gained_score=top_score if v.rule is TestcaseRule.min else 0)
               for k, v in groups.items()}
    for testcase in testcases:
        running[testcase.group].target_cnt += 1
    return running


def _dependency_failed(gp: objs.RunningTestcaseGroup) -> bool:
    """A dependency fails when it was skipped itself, or when it has been judged and gained nothing."""
    return gp.result is TaskResult.SKIP or (gp.cnt > 0 and gp.is_zero())


def should_skip(groups: dict[str, objs.RunningTestcaseGroup], group: str) -> bool:
    """
    Check whether the next testcase of a group should be skipped instead of judged.

    A group with a failed dependency gets no score and skips all of its testcases (``save_groups`` orders groups
    so that dependencies are judged first). A ``min`` group that has already lost its score skips the rest of its
    testcases.
    """
    gp = groups[group]
    if gp.result is not TaskResult.SKIP and any(_dependency_failed(groups[k]) for k in gp.dependency):
        gp.result = TaskResult.SKIP
        gp.gained_score = 0
    if gp.result is TaskResult.SKIP:
        return True
    return gp.is_zero() and gp.rule is TestcaseRule.min


def record_skip(gp: objs.RunningTestcaseGroup) -> None:
    """Count a skipped testcase as done, so a fully processed group is no longer reported as PENDING."""
    gp.cnt += 1


def record_testcase(gp: objs.RunningTestcaseGroup, result: TaskResult, score: float) -> None:
    """Add one judged testcase to its group."""
    if gp.result is not result and gp.result is TaskResult.OK:
        if gp.rule is TestcaseRule.min:
            gp.result = result
        else:
            gp.result = TaskResult.PARTIAL
    if gp.rule is TestcaseRule.min:
        gp.gained_score = min(gp.gained_score, score)
    else:
        gp.gained_score += score
    gp.cnt += 1


def finalize_groups(groups: dict[str, objs.RunningTestcaseGroup], top_score: float) -> float:
    """Scale every group's score to its weight and return the total score."""
    total_score = 0
    for o in groups.values():
        if o.cnt:
            if o.rule is TestcaseRule.avg:
                o.gained_score /= o.cnt
            o.gained_score = o.gained_score * o.score / top_score
            total_score += o.gained_score
        elif o.rule is TestcaseRule.avg:
            o.gained_score = o.score
    return total_score


# --- custom summary ----------------------------------------------------------------------------------------------

class SummaryError(Exception):
    """The problem's summary program failed or printed something unusable: the submission becomes a judge error."""


# verdicts a summary program may give; JE, CE, SKIP... are decided by the judge itself
SUMMARY_VERDICTS = frozenset({TaskResult.OK, TaskResult.PARTIAL, TaskResult.WA, TaskResult.TLE, TaskResult.MLE,
                              TaskResult.RE, TaskResult.RF, TaskResult.PE, TaskResult.OLE})
SUMMARY_MESSAGE_CHARS = 10000
SUMMARY_SHOWN_OUTPUT_CHARS = 200


def summary_meta(problem: str, submission_id: int, username: str, language: str, source_file: str,
                 top_score: float, default_verdict: TaskResult, default_score: float,
                 testcases: list[objs.Testcase], results: list[objs.TestcaseResult],
                 groups: dict[str, objs.RunningTestcaseGroup]) -> dict[str, Any]:
    """Build the JSON document given to the summary program (as the file named by argv[1])."""
    return {
        "problem": problem,
        "submission_id": submission_id,
        "username": username,
        "language": language,
        "source_file": source_file,
        "top_score": top_score,
        "default_verdict": default_verdict.name,
        "default_score": default_score,
        "testcases": [{"index": k, "group": testcase.group, "verdict": result.result.name, "score": result.score,
                       "time": result.time, "memory": result.mem, "message": result.info, "sample": testcase.sample}
                      for k, (testcase, result) in enumerate(zip(testcases, results), start=1)],
        "groups": {name: {"score": gp.score, "rule": gp.rule.name, "dependency": gp.dependency,
                          "verdict": gp.result.name, "gained_score": gp.gained_score}
                   for name, gp in groups.items() if gp.target_cnt > 0},
    }


def summary_verdict(stdout: str, top_score: float, default_verdict: TaskResult,
                    default_score: float) -> tuple[TaskResult, float, str]:
    """
    Read the summary program's stdout, a JSON object with the optional fields ``verdict`` (a TaskResult name such
    as ``"OK"`` or ``"WA"``), ``score`` (0 to top_score, clamped) and ``message``. Missing fields keep the judge's
    default result. Returns (verdict, score, message); OK with less than the full score becomes PARTIAL and PARTIAL
    with the full score becomes OK. Raises SummaryError on anything else.
    """
    try:
        data = json.loads(stdout)
    except ValueError:
        raise SummaryError(f"summary output is not JSON: {stdout[:SUMMARY_SHOWN_OUTPUT_CHARS]!r}") from None
    if not isinstance(data, dict):
        raise SummaryError("summary output must be a JSON object")
    score = data.get("score", default_score)
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score):
        raise SummaryError(f"summary score must be a finite number, got {score!r}")
    score = min(max(float(score), 0.0), float(top_score))
    verdict = default_verdict
    if "verdict" in data:
        name = data["verdict"]
        if not isinstance(name, str) or name not in TaskResult.__members__ or TaskResult[name] not in SUMMARY_VERDICTS:
            allowed = ", ".join(sorted(v.name for v in SUMMARY_VERDICTS))
            raise SummaryError(f"summary verdict must be one of {allowed}, got {name!r}")
        verdict = TaskResult[name]
    message = data.get("message", "")
    if not isinstance(message, str):
        raise SummaryError("summary message must be a string")
    if verdict is TaskResult.OK and score < top_score:
        verdict = TaskResult.PARTIAL
    elif verdict is TaskResult.PARTIAL and score >= top_score:
        verdict = TaskResult.OK
    return verdict, score, message[:SUMMARY_MESSAGE_CHARS]


def summary_simple_result(verdict: TaskResult, score: float) -> tuple[str, str]:
    """(simple_result, simple_result_flag) of a submission whose result the summary program decided."""
    if verdict is TaskResult.OK:
        return "AC", TaskResult.OK.name
    return f"{verdict.name} {score}%", verdict.name
