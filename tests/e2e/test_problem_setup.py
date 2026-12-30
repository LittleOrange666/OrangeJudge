"""Problem features beyond the default checker: special checkers, codecheckers, runners, libraries and groups."""
import json

import pytest

from test_judging import AC_CPP, A_PLUS_B

# --- special checker -------------------------------------------------------------------------------------------

CHECKER = r"""
#include "testlib.h"
#include <cstdlib>
int main(int argc, char *argv[]) {
    registerTestlibCmd(argc, argv);
    std::string want = ans.readToken();
    std::string got = ouf.readToken();
    if (got == "pe") quitf(_pe, "presentation error");
    if (got == "fail") quitf(_fail, "checker gave up");
    if (got == "points") quitp(50.0, "half of the points");
    if (got == "partial") quitf(_pc(30), "partially");
    if (got == "exit5") exit(5);
    if (got == "loop") { volatile unsigned x = 0; while (true) x++; }
    if (got == want) quitf(_ok, "fine");
    quitf(_wa, "expected %s, found %s", want.c_str(), got.c_str());
}
"""


@pytest.fixture(scope="module")
def checker_problem(make_problem):
    return make_problem([("\n", "ok\n")], files={"chk.cpp": CHECKER},
                        setup=[("PUT", "/checker", {"checker_type": "my", "my_checker": "chk.cpp"})])


def echo(word: str) -> str:
    return f'#include <cstdio>\nint main() {{ puts("{word}"); }}\n'


@pytest.mark.parametrize("word, result, score, info", [
    ("ok", "OK", 100, "fine"),
    ("no", "WA", 0, "expected ok, found no"),
    ("pe", "PE", 0, "presentation error"),
    ("fail", "FAIL", 0, "checker gave up"),
    ("points", "PARTIAL", 50, "half of the points"),
    ("partial", "PARTIAL", 30, "partially"),
    ("exit5", "FAIL", 0, ""),  # unknown exit code
])
def test_special_checker(checker_problem, judge_code, word, result, score, info):
    res = judge_code(checker_problem, echo(word))
    assert res.results == [result]
    assert res.scores == [score]
    assert info in res.infos[0]
    assert res.total_score == score


def test_checker_running_too_long_fails(checker_problem, judge_code):
    """judge_server stops a call after 30 seconds."""
    res = judge_code(checker_problem, echo("loop"))
    assert res.results == ["FAIL"]
    assert res.infos == ["Checker 執行時間過長"]


def test_default_checker_ncmp(make_problem, judge_code):
    pid = make_problem([("\n", "1 2 3\n")],
                       setup=[("PUT", "/checker", {"checker_type": "default", "default_checker": "ncmp.cpp"})])
    assert judge_code(pid, echo("1  2\\n3")).results == ["OK"]
    assert judge_code(pid, echo("1 2 4")).results == ["WA"]


# --- codechecker -----------------------------------------------------------------------------------------------

CODECHECKER = r"""
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
int main(int argc, char *argv[]) {
    std::ifstream f(argv[1]);
    std::stringstream ss; ss << f.rdbuf();
    std::string src = ss.str();
    if (src.find("while") != std::string::npos) { fprintf(stderr, "loops are not allowed"); return 1; }
    if (src.find("scanf") != std::string::npos) { fprintf(stderr, "partially correct: use cin"); return 50; }
    fprintf(stderr, "fine (%s)", argv[2]);
    return 0;
}
"""

AC_CIN = r"""
#include <iostream>
int main() { long long a, b; std::cin >> a >> b; std::cout << a + b << std::endl; }
"""


@pytest.fixture(scope="module")
def codechecker_problem(make_problem):
    return make_problem(A_PLUS_B, files={"cc.cpp": CODECHECKER},
                        setup=[("PUT", "/codechecker", {"my_codechecker": "cc.cpp", "codechecker_mode": "public"})])


def test_codechecker_accepts(codechecker_problem, judge_code):
    res = judge_code(codechecker_problem, AC_CIN)
    assert res.results == ["OK", "OK", "OK"]
    assert res.total_score == 100
    assert res.codechecker_msg == "fine (C++17)"


def test_codechecker_rejects(codechecker_problem, judge_code):
    code = AC_CIN.replace("std::cin >> a >> b;", "std::cin >> a >> b; while (false) {}")
    res = judge_code(codechecker_problem, code)
    assert res.results == ["WA", "SKIP", "SKIP"]
    assert "Codechecker WA" in res.infos[0]
    assert res.total_score == 0
    assert res.codechecker_msg == "loops are not allowed"


def test_codechecker_partial(codechecker_problem, judge_code):
    res = judge_code(codechecker_problem, AC_CPP)
    assert res.results == ["PARTIAL", "PARTIAL", "PARTIAL"]
    assert res.scores == [50, 50, 50]
    assert res.total_score == 50
    assert (res.flag, res.simple) == ("PARTIAL", "PARTIAL 50.0%")


CODECHECKER_UID = r"""
#include <cstdio>
#include <unistd.h>
int main(int argc, char *argv[]) {
    fprintf(stderr, "uid %d, source %s", (int) geteuid(), fopen(argv[1], "r") ? "readable" : "unreadable");
    return 0;
}
"""


def test_codechecker_runs_as_judge_user(make_problem, judge_code):
    pid = make_problem(A_PLUS_B, files={"cc.cpp": CODECHECKER_UID},
                       setup=[("PUT", "/codechecker", {"my_codechecker": "cc.cpp", "codechecker_mode": "public"})])
    assert judge_code(pid, AC_CIN).codechecker_msg == "uid 1500, source readable"


# --- runner (grader) and library files ----------------------------------------------------------------------------

RUNNER = r"""
#include <cstdio>
long long add(long long a, long long b);
int main() { long long a, b; scanf("%lld %lld", &a, &b); printf("%lld\n", add(a, b)); }
"""


@pytest.fixture(scope="module")
def runner_problem(make_problem):
    from modules import executing
    form = {f"my_runner_{k}": "" for k in executing.langs} | {"enable_runner": "on", "my_runner_C++17": "runner.cpp"}
    return make_problem(A_PLUS_B, files={"runner.cpp": RUNNER}, setup=[("PUT", "/runner", form)])


def test_runner_compiled_with_the_submission(runner_problem, judge_code):
    res = judge_code(runner_problem, "long long add(long long a, long long b) { return a + b; }\n")
    assert res.results == ["OK", "OK", "OK"]


def test_runner_submission_with_its_own_main_is_a_compile_error(runner_problem, judge_code):
    res = judge_code(runner_problem, AC_CPP + "long long add(long long a, long long b) { return a + b; }\n")
    assert res.flag == "CE"
    assert "main" in res.ce_msg


def test_runner_missing_for_the_language_is_rejected(runner_problem, api, users):
    resp = api.post("/submission", users["maker"], data={"pid": runner_problem, "lang": "C++20", "code": "int x;"})
    assert resp.status_code == 400
    assert resp.get_json()["description"] == "Language not allowed for this problem"


def test_library_file_can_be_included(make_problem, judge_code):
    lib = "inline long long add(long long a, long long b) { return a + b; }\n"
    pid = make_problem(A_PLUS_B, files={"lib.h": lib}, setup=[("POST", "/library", {"library": "lib.h"})])
    code = '#include <cstdio>\n#include "lib.h"\n' \
           'int main() { long long a, b; scanf("%lld %lld", &a, &b); printf("%lld\\n", add(a, b)); }\n'
    assert judge_code(pid, code).results == ["OK", "OK", "OK"]


# --- groups --------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def grouped_problem(make_problem):
    """g1 (40 points, min) holds testcase 0; g2 (60 points, avg, depends on g1) holds testcases 1 and 2."""
    modify = [[0, False, False, "g1"], [1, False, False, "g2"], [2, False, False, "g2"]]
    groups = {"score_default": "0", "rule_default": "min", "score_g1": "40", "rule_g1": "min",
              "score_g2": "60", "rule_g2": "avg", "dependency_2_1": "on"}
    return make_problem(A_PLUS_B, setup=[
        ("POST", "/group", {"name": "g1"}),
        ("POST", "/group", {"name": "g2"}),
        ("PUT", "/testcases", {"modify": json.dumps(modify)}),
        ("PUT", "/group", groups),
    ])


def wrong_when(a: int) -> str:
    return ('#include <cstdio>\nint main() { long long a, b; scanf("%lld %lld", &a, &b); '
            f'printf("%lld\\n", a == {a} ? -1 : a + b); }}\n')


def test_groups_all_passed(grouped_problem, judge_code):
    res = judge_code(grouped_problem, AC_CPP)
    assert res.groups == {"g1": ("OK", 40), "g2": ("OK", 60)}
    assert res.total_score == 100


def test_groups_failed_dependency_skips(grouped_problem, judge_code):
    res = judge_code(grouped_problem, wrong_when(1))
    assert res.results == ["WA", "SKIP", "SKIP"]
    assert res.groups["g2"] == ("SKIP", 0)
    assert res.total_score == 0


def test_groups_avg_rule(grouped_problem, judge_code):
    res = judge_code(grouped_problem, wrong_when(1000000))
    assert res.results == ["OK", "OK", "WA"]
    assert res.groups["g1"] == ("OK", 40)
    assert res.groups["g2"][1] == 30
    assert res.total_score == 70


def test_version_fails_when_the_checker_rejects_an_answer(make_problem):
    pid, log = make_problem([("\n", "ok\n"), ("\n", "pe\n"), ("\n", "points\n")], files={"chk.cpp": CHECKER},
                            setup=[("PUT", "/checker", {"checker_type": "my", "my_checker": "chk.cpp"})],
                            expect_failure=True)
    assert "checker rejected 2 of 3 answers" in log
    assert "#2 (1.in): checker gave PE: wrong output format presentation error" in log
    assert "#3 (2.in): checker gave PARTIAL: points 50.0 half of the points" in log
    assert "#1 " not in log


def test_version_logs_checker_validation(make_problem):
    from modules.constants import preparing_problem_path
    pid = make_problem([("1 2\n", "3\n")])
    log = sorted((preparing_problem_path / pid / "actions").glob("*.log"))[-1].read_text()
    assert "validating checker on 1 answers" in log and "checker accepted all answers" in log
