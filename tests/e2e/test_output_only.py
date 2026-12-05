"""Output-only (CMS OutputOnly) problems: inputs are downloaded, output files are submitted and checked."""
import io
import zipfile

import pytest

from test_judging import A_PLUS_B

OUTPUT_ONLY = [("PUT", "/problem_type", {"problem_type": "output_only"})]
CORRECT = {f"output_{i + 1}.txt": ans for i, (_, ans) in enumerate(A_PLUS_B)}


@pytest.fixture
def output_only_problem(make_problem):
    """A fresh problem for each test: a submission inherits missing outputs from the previous one."""
    return make_problem(A_PLUS_B, setup=OUTPUT_ONLY)


def zipped(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def test_inputs_zip(output_only_problem, api, users):
    resp = api.get(f"/problem/{output_only_problem}/inputs", users["maker"])
    assert resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(resp.data)) as zf:
        assert {name: zf.read(name).decode() for name in zf.namelist()} == \
               {f"input_{i + 1}.txt": inp for i, (inp, _) in enumerate(A_PLUS_B)}


def test_all_outputs_correct(output_only_problem, judge_outputs):
    res = judge_outputs(output_only_problem, CORRECT)
    assert (res.flag, res.simple) == ("OK", "AC")
    assert res.total_score == 100


def test_outputs_in_a_zip(output_only_problem, judge_outputs):
    res = judge_outputs(output_only_problem, {"answers.zip": zipped({f"dir/{k}": v for k, v in CORRECT.items()})})
    assert res.results == ["OK", "OK", "OK"]


def test_wrong_output(output_only_problem, judge_outputs):
    res = judge_outputs(output_only_problem, CORRECT | {"output_2.txt": "7\n"})
    assert res.results == ["OK", "WA", "SKIP"]


def test_missing_output_then_inherited(output_only_problem, judge_outputs):
    res = judge_outputs(output_only_problem, {"output_1.txt": CORRECT["output_1.txt"]})
    assert res.results[:2] == ["OK", "WA"]
    assert res.infos[1] == "Output file not submitted"
    assert res.total_score == 0
    # output_1 is taken from the previous submission
    res = judge_outputs(output_only_problem, {k: v for k, v in CORRECT.items() if k != "output_1.txt"})
    assert res.results == ["OK", "OK", "OK"]


@pytest.mark.parametrize("files, message", [
    ({"output_4.txt": "1\n"}, "there are only 3 testcases"),
    ({"answer.txt": "1\n"}, "No output file found"),
    ({"outputs.zip": b"not a zip"}, "Invalid zip file"),
])
def test_rejected_uploads(output_only_problem, api, users, files, message):
    uploads = [(io.BytesIO(c if isinstance(c, bytes) else c.encode()), name) for name, c in files.items()]
    resp = api.post("/submission", users["maker"], data={"pid": output_only_problem, "outputs": uploads},
                    content_type="multipart/form-data")
    assert resp.status_code == 400
    assert message in resp.get_json()["description"]


def test_code_submission_is_rejected(output_only_problem, api, users):
    resp = api.post("/submission", users["maker"], data={"pid": output_only_problem, "lang": "C++17", "code": "x"})
    assert resp.status_code == 400
