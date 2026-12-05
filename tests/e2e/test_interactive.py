"""Interactive problems: a testlib interactor (one process) and CMS Communication with several processes."""
import pytest

GENERAL = {"timelimit": "1000", "memorylimit": "64"}

# --- one process: guess the number --------------------------------------------------------------------------------

GUESS_INTERACTOR = r"""
#include "testlib.h"
int main(int argc, char *argv[]) {
    registerInteraction(argc, argv);
    int n = inf.readInt();
    for (int q = 1; q <= 20; q++) {
        int g = ouf.readInt();
        if (g == -1) { volatile int *p = nullptr; *p = 1; }
        if (g < 1 || g > 1000) quitf(_wa, "guess %d out of range", g);
        if (g == n) { std::cout << "=" << std::endl; tout << n << std::endl; quitf(_ok, "found in %d queries", q); }
        std::cout << (g < n ? "<" : ">") << std::endl;
    }
    quitf(_wa, "too many queries");
}
"""

GUESS_CASES = [("1\n", "1\n"), ("1000\n", "1000\n"), ("777\n", "777\n")]

BINARY_SEARCH = r"""
#include <cstdio>
int main() {
    int lo = 1, hi = 1000;
    while (true) {
        int m = (lo + hi) / 2;
        printf("%d\n", m); fflush(stdout);
        char c[3];
        if (scanf("%2s", c) != 1 || c[0] == '=') return %RET%;
        if (c[0] == '<') lo = m + 1; else hi = m - 1;
    }
}
"""


@pytest.fixture(scope="module")
def guess_problem(make_problem):
    return make_problem(GUESS_CASES, general=GENERAL, files={"int.cpp": GUESS_INTERACTOR},
                        setup=[("PUT", "/interactor", {"my_interactor": "int.cpp", "enable_interactor": "on"})])


def test_interactive_accepted(guess_problem, judge_code):
    res = judge_code(guess_problem, BINARY_SEARCH.replace("%RET%", "0"))
    assert (res.flag, res.simple) == ("OK", "AC")


def guesses(body: str) -> str:
    return "#include <cstdio>\n#include <cstdlib>\nint main() { " + body + " }\n"


@pytest.mark.parametrize("name, code, results, info", [
    ("too many queries", guesses('for (int g = 1;; g++) { printf("%d\\n", g); fflush(stdout); char c[3];'
                                 ' if (scanf("%2s", c) != 1 || c[0] == \'=\') return 0; }'),
     ["OK", "WA", "SKIP"], "too many queries"),
    ("guess out of range", guesses('printf("0\\n"); fflush(stdout); char c[3]; scanf("%2s", c);'),
     ["WA", "SKIP", "SKIP"], "guess 0 out of range"),
    ("exits without guessing", guesses("return 0;"), ["WA", "SKIP", "SKIP"], ""),
    ("interactor crashes", guesses('printf("-1\\n"); fflush(stdout); char c[3]; scanf("%2s", c);'),
     ["JE", "SKIP", "SKIP"], "Interactor crashed"),
    ("runtime error after the game", BINARY_SEARCH.replace("%RET%", "3"), ["RE", "SKIP", "SKIP"], ""),
    pytest.param("busy loop", guesses("volatile unsigned x = 0; while (true) x++;"), ["TLE", "SKIP", "SKIP"], "",
                 marks=pytest.mark.xfail(strict=True, reason="the interactor fails on EOF after the program is "
                                                             "killed, and its WA overrides the TLE")),
    # same cause as the busy loop, but racy: TLE when the interactor is stopped first (so not strict)
    pytest.param("both sides wait for input", guesses('int x; scanf("%d", &x);'), ["TLE", "SKIP", "SKIP"], "",
                 marks=pytest.mark.xfail(strict=False, reason="WA when the program is killed before the interactor")),
])
def test_interactive_verdicts(guess_problem, judge_code, name, code, results, info):
    res = judge_code(guess_problem, code)
    assert res.results == results, (name, res.infos)
    assert info in res.infos[results.index(next(r for r in results if r != "OK"))], name
    assert res.total_score == 0


# --- CMS Communication with two processes -------------------------------------------------------------------------

COMM_INTERACTOR = r"""
#include <cstdio>
int main(int argc, char *argv[]) {
    FILE *in = fopen(argv[1], "r"), *out = fopen(argv[2], "w");
    long long v[2];
    fscanf(in, "%lld %lld", &v[0], &v[1]);
    FILE *from[2], *to[2];
    for (int i = 0; i < 2; i++) { from[i] = fopen(argv[3 + 2 * i], "r"); to[i] = fopen(argv[4 + 2 * i], "w"); }
    for (int i = 0; i < 2; i++) { fprintf(to[i], "%lld\n", v[i]); fflush(to[i]); }
    long long sum = 0;
    for (int i = 0; i < 2; i++) {
        long long r;
        if (fscanf(from[i], "%lld", &r) != 1) { fprintf(stderr, "process %d gave no answer", i); return 1; }
        sum += r;
    }
    fprintf(out, "%lld\n", sum);
    return 0;
}
"""

# process i answers 2 * x + i
COMM_CASES = [("3 4\n", "15\n"), ("0 0\n", "1\n")]

COMM_SOLUTION = r"""
#include <cstdio>
#include <cstdlib>
#include <ctime>
int main(int argc, char *argv[]) {
    int idx = atoi(argv[1]);
    %BURN%
    long long x; scanf("%lld", &x);
    printf("%lld\n", 2 * x + idx);
}
"""


@pytest.fixture(scope="module")
def comm_problem(make_problem):
    return make_problem(COMM_CASES, general=GENERAL, files={"comm.cpp": COMM_INTERACTOR}, setup=[
        ("PUT", "/interactor", {"my_interactor": "comm.cpp", "interact_num": "2"}),
        ("PUT", "/problem_type", {"problem_type": "communication", "interact_num": "2"}),
    ])


def test_communication_accepted(comm_problem, judge_code):
    res = judge_code(comm_problem, COMM_SOLUTION.replace("%BURN%", ""))
    assert (res.flag, res.simple) == ("OK", "AC")


def test_communication_wrong_answer(comm_problem, judge_code):
    res = judge_code(comm_problem, COMM_SOLUTION.replace("%BURN%", "").replace("2 * x + idx", "2 * x"))
    assert res.results == ["WA", "SKIP"]


def test_communication_time_limit_is_on_the_total_cpu_time(comm_problem, judge_code):
    """
    Each process stays under the 1 s limit, together they exceed it. judge_server only counts user CPU time, so the
    loop polls CLOCK_MONOTONIC (vDSO, no system call) instead of clock().
    """
    burn = ("struct timespec s, t; clock_gettime(CLOCK_MONOTONIC, &s); do clock_gettime(CLOCK_MONOTONIC, &t); "
            "while ((t.tv_sec - s.tv_sec) * 1000 + (t.tv_nsec - s.tv_nsec) / 1000000 < 700);")
    res = judge_code(comm_problem, COMM_SOLUTION.replace("%BURN%", burn))
    assert res.results == ["TLE", "SKIP"], (res.times, res.infos)


@pytest.mark.parametrize("num", ["0", "65"])
def test_communication_process_count_is_limited(make_problem, api, users, num):
    pid = make_problem(COMM_CASES, files={"comm.cpp": COMM_INTERACTOR},
                       setup=[("PUT", "/interactor", {"my_interactor": "comm.cpp"})])
    resp = api.put(f"/problem/{pid}/manage/problem_type", users["maker"],
                   data={"problem_type": "communication", "interact_num": num})
    assert resp.status_code == 400


def test_communication_needs_an_interactor(make_problem, api, users):
    pid = make_problem(COMM_CASES)
    resp = api.put(f"/problem/{pid}/manage/problem_type", users["maker"], data={"problem_type": "communication"})
    assert resp.status_code == 400
