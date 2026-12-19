"""Toolchain details of the languages (langs/*.json "info" / "version_cmd") shown on the about page."""
from modules import executing, objs


def test_format_safe_keeps_strings_it_cannot_format():
    assert executing._format_safe("{arg}/bin", {"arg": "x"}) == "x/bin"
    assert executing._format_safe("{missing}", {}) == "{missing}"
    assert executing._format_safe("a { b", {}) == "a { b"


def test_branch_info_overrides_language_info():
    cpp26 = executing.langs["C++26"]
    assert cpp26.info["compiler"] == "GCC (g++)"
    assert cpp26.info["status"] == "experimental"
    assert "status" not in executing.langs["C++17"].info
    # "info" is not a branch parameter for the commands
    assert "info" not in cpp26.kwargs
    assert cpp26.sample_compile_cmd[5] == "-std=c++26"


def test_version_output_first_line_and_detail():
    lang = executing.langs["C++17"]
    lang.set_version_output("\ng++ (Ubuntu 15.2.0) 15.2.0\nCopyright (C) 2025\n\n")
    assert lang.version == "g++ (Ubuntu 15.2.0) 15.2.0"
    assert lang.version_detail == "g++ (Ubuntu 15.2.0) 15.2.0\nCopyright (C) 2025"
    lang.set_version_output("")
    assert lang.version == "" and lang.version_detail == ""


def test_detect_versions_shares_a_command_and_reads_stderr():
    calls = []

    class FakeEnv:
        def call(self, cmd, timeout=None):
            calls.append(tuple(cmd))
            if cmd[0] == "gcc":
                return objs.CallResult(stdout="", stderr="gcc 15.2.0\n", return_code=0)
            raise RuntimeError("judge down")

    executing.detect_versions(FakeEnv())
    assert calls.count(("gcc", "--version")) == 1
    assert executing.langs["C99"].version == "gcc 15.2.0"
    assert executing.langs["C23"].version == "gcc 15.2.0"
    assert executing.langs["C++17"].version == ""  # failing command leaves it empty


def test_judge_info_lists_toolchain(api):
    langs = {x["name"]: x for x in api.get("/judge_info").get_json()["data"]["langs"]}
    assert langs["C++23"]["language"] == "C++"
    assert {"key": "compiler", "value": "GCC (g++)"} in langs["C++23"]["toolchain"]
    assert langs["PlainText"]["toolchain"] == []
    assert isinstance(langs["C11"]["version"], str)
