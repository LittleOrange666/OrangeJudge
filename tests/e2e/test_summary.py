"""Custom summary programs: they read the judged results (argv[1], JSON) and decide the final verdict and score."""
import pytest

from test_judging import AC_CPP, A_PLUS_B

# Counts the testcases judged OK (each testcase entry has "verdict" followed by "score") and gives 10 points each.
COUNTING_SUMMARY = r"""
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
int main(int argc, char *argv[]) {
    std::ifstream f(argv[1]);
    std::stringstream ss;
    ss << f.rdbuf();
    std::string s = ss.str(), key = "\"verdict\": \"OK\", \"score\"";
    int ok = 0;
    for (size_t p = s.find(key); p != std::string::npos; p = s.find(key, p + 1)) ok++;
    printf("{\"verdict\": \"PARTIAL\", \"score\": %d, \"message\": \"%d testcases passed\"}\n", ok * 10, ok);
}
"""

WA_CPP = "#include <cstdio>\nint main() { puts(\"0\"); }\n"


def summary_problem(make_problem, source, **kwargs):
    return make_problem(A_PLUS_B, files={"summary.cpp": source},
                        setup=[("PUT", "/summary", {"my_summary": "summary.cpp"})], **kwargs)


@pytest.fixture(scope="module")
def counting_problem(make_problem):
    return summary_problem(make_problem, COUNTING_SUMMARY)


def test_summary_decides_score_and_verdict(counting_problem, judge_code):
    res = judge_code(counting_problem, AC_CPP)
    assert res.results == ["OK", "OK", "OK"]
    assert (res.flag, res.simple, res.total_score) == ("PARTIAL", "PARTIAL 30.0%", 30)
    assert res.summary_msg == "3 testcases passed"


def test_summary_sees_failed_and_skipped_testcases(counting_problem, judge_code):
    res = judge_code(counting_problem, WA_CPP)
    assert res.results == ["WA", "SKIP", "SKIP"]
    assert (res.flag, res.total_score, res.summary_msg) == ("PARTIAL", 0, "0 testcases passed")


@pytest.mark.parametrize("body, error", [
    ('puts("nope");', "summary output is not JSON"),
    ("return 3;", "summary program exited with code 3"),
    ('puts("{\\"verdict\\": \\"JE\\"}");', "summary verdict must be one of"),
])
def test_broken_summary_is_a_judge_error(make_problem, judge_code, body, error):
    pid = summary_problem(make_problem, f"#include <cstdio>\nint main() {{ {body} }}\n")
    log = judge_code(pid, AC_CPP, expect_je=True)
    assert "SummaryError" in log and error in log


def test_summary_compile_error_fails_the_version(make_problem):
    _, log = summary_problem(make_problem, "int main() { return x; }", expect_failure=True)
    assert "summary CE" in log


def test_summary_can_be_turned_off(make_problem, judge_code):
    pid = make_problem(A_PLUS_B, files={"summary.cpp": COUNTING_SUMMARY},
                       setup=[("PUT", "/summary", {"my_summary": "summary.cpp"}), ("PUT", "/summary", {})])
    res = judge_code(pid, AC_CPP)
    assert (res.flag, res.simple, res.total_score, res.summary_msg) == ("OK", "AC", 100, "")


def test_summary_must_be_a_problem_file(make_problem, api, users):
    pid = make_problem(A_PLUS_B)
    resp = api.put(f"/problem/{pid}/manage/summary", users["maker"], data={"my_summary": "missing.cpp"})
    assert resp.status_code == 404
