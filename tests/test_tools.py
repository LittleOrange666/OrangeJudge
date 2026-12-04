import pytest

from modules import constants, tools
from modules.server import CustomHTTPException


@pytest.mark.parametrize("text, value", [("0", 0), ("42", 42)])
def test_to_int(text, value):
    assert tools.to_int(text) == value


@pytest.mark.parametrize("text", ["", "-1", "1.5", "abc", " 1"])
def test_to_int_rejects(text):
    with pytest.raises(CustomHTTPException) as e:
        tools.to_int(text)
    assert e.value.code == 400


def test_to_int_custom_code():
    with pytest.raises(CustomHTTPException) as e:
        tools.to_int("x", 404)
    assert e.value.code == 404


@pytest.mark.parametrize("text, value", [("1", 1.0), ("1.5", 1.5), (".5", 0.5)])
def test_to_float(text, value):
    assert tools.to_float(text) == value


@pytest.mark.parametrize("text", ["", ".", "1.2.3", "-1", "nan", "1e3"])
def test_to_float_rejects(text):
    with pytest.raises(CustomHTTPException):
        tools.to_float(text)


def test_to_datetime():
    assert tools.to_datetime("0").timestamp() == 0


@pytest.mark.parametrize("text", ["99999999999999", "1" + "0" * 30])
def test_to_datetime_out_of_range_is_bad_request(text):
    with pytest.raises(CustomHTTPException) as e:
        tools.to_datetime(text)
    assert e.value.code == 400


def test_create_truncated(tmp_path):
    small, big, missing, out = (tmp_path / n for n in ("small", "big", "missing", "out"))
    small.write_text("hello")
    big.write_text("x" * 600)
    assert tools.create_truncated(small, out) == "hello" and out.read_text() == "hello"
    assert tools.create_truncated(big, out) == "x" * 500 + "\n(truncated)"
    assert tools.create_truncated(missing, out) == ""


@pytest.mark.parametrize("value, ok", [("ab", True), ("A_1", True), ("a", False), ("a-b", False), ("a" * 81, False)])
def test_user_id_reg(value, ok):
    assert bool(constants.user_id_reg.match(value)) is ok


@pytest.mark.parametrize("value, ok", [("a", True), ("A_1", True), ("", False), ("a" * 21, False), ("a/b", False)])
def test_problem_id_reg(value, ok):
    assert bool(constants.problem_id_reg.match(value)) is ok
