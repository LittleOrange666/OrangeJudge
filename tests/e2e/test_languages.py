"""
Languages installed by OrangeJudgeLangs, judged by a real judge_server.

Only the languages present in langs/ are tested: run tools/setup_e2e_langs.sh once, then
E2E_LANGS_DIR=~/.cache/orangejudge-e2e/langs tools/run_e2e.sh tests/e2e/test_languages.py
"""
import json
from pathlib import Path

import pytest

from test_judging import A_PLUS_B

MB = "300 << 20"  # above the 256MB memory limit, below the 2 x 256MB address space limit

PROGRAMS = {
    "Python": {
        "AC": "a, b = map(int, input().split())\nprint(a + b)\n",
        "CE": "def f(:\n",
        "RE": "raise ValueError('boom')\n",
        "TLE": "while True:\n    pass\n",
        "MLE": f"a = b'x' * ({MB})\nprint(a[5])\n",
        "spawn": "import subprocess\nprint(subprocess.run(['/bin/echo', '3'], capture_output=True).stdout.decode())\n",
        "write": "open('x.txt', 'w').write('1')\nprint(3)\n",
    },
    "Go": {
        "AC": 'package main\nimport "fmt"\nfunc main() { var a, b int64; fmt.Scan(&a, &b); fmt.Println(a + b) }\n',
        "CE": "package main\nfunc main() { x }\n",
        "RE": 'package main\nfunc main() { panic("boom") }\n',
        "TLE": "package main\nfunc main() { for {} }\n",
        "MLE": f'package main\nimport "fmt"\nfunc main() {{ b := make([]byte, {MB}); for i := range b {{ b[i] = 1 }};'
               ' fmt.Println(b[5]) }\n',
        "spawn": 'package main\nimport ("fmt"; "os/exec")\nfunc main() { out, err := exec.Command("/bin/echo", "3")'
                 '.Output(); if err != nil { panic(err) }; fmt.Print(string(out)) }\n',
        "write": 'package main\nimport ("fmt"; "os")\nfunc main() { if err := os.WriteFile("x.txt", []byte("1"), 0644);'
                 ' err != nil { panic(err) }; fmt.Println(3) }\n',
    },
    "Java": {
        "AC": "import java.util.*;\npublic class Main { public static void main(String[] args) { Scanner s = "
              "new Scanner(System.in); long a = s.nextLong(), b = s.nextLong(); System.out.println(a + b); } }\n",
        "CE": "public class Main { void }\n",
        "RE": 'public class Main { public static void main(String[] args) { throw new RuntimeException("boom"); } }\n',
        "TLE": "public class Main { public static void main(String[] args) { while (true) {} } }\n",
        "MLE": f"public class Main {{ public static void main(String[] args) {{ byte[] b = new byte[{MB}];"
               " java.util.Arrays.fill(b, (byte) 1); System.out.println(b[5]); } }\n",
        "spawn": "public class Main { public static void main(String[] args) throws Exception { Process p = "
                 'Runtime.getRuntime().exec(new String[]{"/bin/echo", "3"}); '
                 "System.out.print(new String(p.getInputStream().readAllBytes())); } }\n",
        "write": "public class Main { public static void main(String[] args) throws Exception { "
                 'java.nio.file.Files.writeString(java.nio.file.Path.of("x.txt"), "1"); System.out.println(3); } }\n',
    },
    "JavaScript": {
        "AC": 'const [a, b] = require("fs").readFileSync(0, "utf8").trim().split(/\\s+/).map(BigInt);\n'
              "console.log((a + b).toString());\n",
        "CE": "function (\n",
        "RE": 'throw new Error("boom");\n',
        "TLE": "while (true) {}\n",
        "MLE": f"const b = Buffer.alloc({MB}, 1);\nconsole.log(b[5]);\n",
        "spawn": 'console.log(require("child_process").execSync("/bin/echo 3").toString());\n',
        "write": 'require("fs").writeFileSync("x.txt", "1");\nconsole.log(3);\n',
    },
    "TypeScript": {
        "AC": 'import * as fs from "fs";\nconst [a, b] = fs.readFileSync(0, "utf8").trim().split(/\\s+/).map(BigInt);\n'
              "console.log((a + b).toString());\n",
        "CE": 'const x: number = "a";\nconsole.log(x);\n',
        "RE": 'throw new Error("boom");\n',
        "TLE": "while (true) {}\n",
        "MLE": f"const b = Buffer.alloc({MB}, 1);\nconsole.log(b[5]);\n",
        "spawn": 'import { execSync } from "child_process";\nconsole.log(execSync("/bin/echo 3").toString());\n',
        "write": 'import * as fs from "fs";\nfs.writeFileSync("x.txt", "1");\nconsole.log(3);\n',
    },
    "Rust": {
        "AC": "use std::io::*;\nfn main() { let mut s = String::new(); stdin().read_to_string(&mut s).unwrap();"
              " let v: Vec<i64> = s.split_whitespace().map(|x| x.parse().unwrap()).collect();"
              ' println!("{}", v[0] + v[1]); }\n',
        "CE": 'fn main() { let x: i32 = "a"; }\n',
        "RE": 'fn main() { panic!("boom"); }\n',
        "TLE": "fn main() { loop {} }\n",
        "MLE": f'fn main() {{ let v = std::hint::black_box(vec![1u8; {MB}]); println!("{{}}", v[5]); }}\n',
        "spawn": 'fn main() { let out = std::process::Command::new("/bin/echo").arg("3").output().unwrap();'
                 ' print!("{}", String::from_utf8(out.stdout).unwrap()); }\n',
        "write": 'fn main() { std::fs::write("x.txt", "1").unwrap(); println!("3"); }\n',
    },
}
PROGRAMS["PyPy"] = PROGRAMS["Python"]


def installed_branches() -> list[tuple[str, str]]:
    """(language name, branch) of every branch in langs/ that has test programs (C/C++ are tested elsewhere)."""
    found = []
    for path in sorted(Path("langs").glob("*.json")):
        dat = json.loads(path.read_text())
        if dat["name"] in PROGRAMS:
            found += [(dat["name"], branch) for branch in dat["branches"]]
    return found


BRANCHES = installed_branches()
CASES = ["AC", "CE", "RE", "TLE", "MLE", "spawn", "write"]

pytestmark = pytest.mark.skipif(not BRANCHES, reason="no extra language installed (see tools/setup_e2e_langs.sh)")


@pytest.fixture(scope="module")
def problem(make_problem):
    return make_problem(A_PLUS_B, general={"timelimit": "2000", "memorylimit": "256"})


@pytest.mark.parametrize("name, branch", BRANCHES, ids=[b for _, b in BRANCHES])
@pytest.mark.parametrize("case", CASES)
def test_language(problem, judge_code, name, branch, case):
    res = judge_code(problem, PROGRAMS[name][case], lang=branch)
    if case == "AC":
        assert res.results == ["OK", "OK", "OK"], res.infos
    elif case == "CE":
        assert res.flag == "CE"
        assert res.ce_msg
    elif case in ("RE", "TLE", "MLE"):
        assert res.results == [case, "SKIP", "SKIP"], res.infos
    else:
        # the runtime seccomp rule makes forbidden calls fail instead of killing the program
        assert res.results[0] in ("RE", "RF"), res.infos


# --- runner (grader): the submission only implements add() -----------------------------------------------------

RUNNERS = {
    "Go": ('package main\nimport "fmt"\nfunc main() { var a, b int64; fmt.Scan(&a, &b); fmt.Println(add(a, b)) }\n',
           "package main\nfunc add(a, b int64) int64 { return a + b }\n"),
    "Java": ("import java.util.*;\npublic class Runner { public static void main(String[] args) { Scanner s = "
             "new Scanner(System.in); long a = s.nextLong(), b = s.nextLong(); System.out.println(Main.add(a, b)); } }\n",
             "public class Main { public static long add(long a, long b) { return a + b; } }\n"),
}


def runner_branches() -> list[tuple[str, str]]:
    supported = {json.loads(p.read_text())["name"] for p in Path("langs").glob("*.json")
                 if "compile_runner_cmd" in json.loads(p.read_text())}
    return [(name, branch) for name, branch in BRANCHES if name in supported]


RUNNER_BRANCHES = runner_branches()


@pytest.mark.skipif(not RUNNER_BRANCHES, reason="no installed language supports runners")
@pytest.mark.parametrize("name, branch", RUNNER_BRANCHES, ids=[b for _, b in RUNNER_BRANCHES])
def test_language_runner(make_problem, judge_code, name, branch):
    from modules import executing
    ext = executing.langs[branch].source_ext
    form = {f"my_runner_{k}": "" for k in executing.langs} | {"enable_runner": "on", f"my_runner_{branch}": "r" + ext}
    pid = make_problem(A_PLUS_B, general={"timelimit": "2000", "memorylimit": "256"},
                       files={"r" + ext: RUNNERS[name][0]}, setup=[("PUT", "/runner", form)])
    res = judge_code(pid, RUNNERS[name][1], lang=branch)
    assert res.results == ["OK", "OK", "OK"], (res.ce_msg, res.infos)
