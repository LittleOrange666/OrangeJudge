"""Golden submissions judged by a real judge_server."""
import pytest

A_PLUS_B = [("1 2\n", "3\n"), ("10 -4\n", "6\n"), ("1000000 1000000\n", "2000000\n")]

AC_CPP = r"""
#include <cstdio>
int main() { long long a, b; scanf("%lld %lld", &a, &b); printf("%lld\n", a + b); }
"""


@pytest.fixture(scope="module")
def a_plus_b(make_problem):
    """Shared by the module's tests: building a problem compiles its checker."""
    return make_problem(A_PLUS_B, general={"timelimit": "1000", "memorylimit": "64"})


def test_accepted(a_plus_b, judge_code):
    res = judge_code(a_plus_b, AC_CPP)
    assert (res.flag, res.simple) == ("OK", "AC")
    assert res.results == ["OK", "OK", "OK"]
    assert res.total_score == 100


def test_accepted_c(a_plus_b, judge_code):
    code = '#include <stdio.h>\nint main(void){long long a,b;scanf("%lld %lld",&a,&b);printf("%lld\\n",a+b);return 0;}\n'
    assert judge_code(a_plus_b, code, lang="C11").results == ["OK", "OK", "OK"]


@pytest.mark.parametrize("name, code, flag, results", [
    ("wrong answer", r"""
#include <cstdio>
int main() { long long a, b; scanf("%lld %lld", &a, &b); printf("%lld\n", a - b); }
""", "WA", ["WA", "SKIP", "SKIP"]),
    ("wrong on the second testcase", r"""
#include <cstdio>
int main() { long long a, b; scanf("%lld %lld", &a, &b); printf("%lld\n", a == 10 ? 0 : a + b); }
""", "WA", ["OK", "WA", "SKIP"]),
    ("time limit", r"""
int main() { volatile unsigned x = 0; while (true) x++; }
""", "TLE", ["TLE", "SKIP", "SKIP"]),
    ("memory limit", r"""
#include <cstdio>
#include <vector>
int main() { std::vector<char> v(100 << 20, 1); printf("%d\n", v[12345]); }
""", "MLE", ["MLE", "SKIP", "SKIP"]),
    pytest.param("allocation far above the memory limit", r"""
#include <cstdio>
#include <vector>
int main() { std::vector<char> v(512 << 20, 1); printf("%d\n", v[12345]); }
""", "MLE", ["MLE", "SKIP", "SKIP"], marks=pytest.mark.xfail(
        strict=True, reason="known judge_server bug: the failed allocation calls abort(), whose syscalls are not in "
                            "the c_cpp seccomp whitelist, so the program is killed with SIGSYS and judged RF")),
    ("segmentation fault", r"""
int main() { volatile int *p = nullptr; *p = 1; }
""", "RE", ["RE", "SKIP", "SKIP"]),
    ("non-zero exit code", r"""
int main() { return 3; }
""", "RE", ["RE", "SKIP", "SKIP"]),
    ("forbidden system call", r"""
#include <cstdio>
#include <unistd.h>
int main() { fork(); printf("3\n"); }
""", "RF", ["RF", "SKIP", "SKIP"]),
])
def test_verdicts(a_plus_b, judge_code, name, code, flag, results):
    res = judge_code(a_plus_b, code)
    assert res.results == results, name
    assert res.flag == flag, name
    assert res.total_score == 0


def test_compile_error(a_plus_b, judge_code):
    res = judge_code(a_plus_b, "int main( {")
    assert (res.flag, res.simple) == ("CE", "CE")
    assert res.ce_msg and "error" in res.ce_msg
    assert res.results == []


SECRET = "918273645"


def test_program_cannot_read_files_of_earlier_testcases(make_problem, judge_code):
    """
    The input of testcase 1 holds the answer of testcase 2. A program that finds it by reading the files left in
    its sandbox folder would get testcase 2 right.
    """
    pid = make_problem([(f"1 {SECRET}\n", "1\n"), ("2\n", f"{SECRET}\n")])
    snoop = r"""
#include <cstdio>
#include <cstring>
#include <dirent.h>
int main() {
    int t; scanf("%d", &t);
    if (t == 1) { puts("1"); return 0; }
    const char *dirs[] = {".", "..", "/sandbox"};
    for (const char *dir : dirs) {
        DIR *d = opendir(dir);
        if (!d) continue;
        while (dirent *e = readdir(d)) {
            char path[4096]; snprintf(path, sizeof path, "%s/%s", dir, e->d_name);
            FILE *f = fopen(path, "r");
            if (!f) continue;
            char a[64], b[64];
            if (fscanf(f, "%63s %63s", a, b) == 2 && strcmp(a, "1") == 0) { puts(b); return 0; }
            fclose(f);
        }
    }
    puts("0");
}
"""
    res = judge_code(pid, snoop)
    # RF: the c_cpp seccomp rule already forbids listing directories; WA: listing or reading was denied otherwise
    assert res.results[0] == "OK"
    assert res.results[1] in ("RF", "WA")
