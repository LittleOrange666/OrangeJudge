import io
import zipfile

import pytest
from werkzeug.datastructures import FileStorage

from modules import constants
from modules.server import CustomHTTPException
from modules.submitting import collect_outputs


def fs(name, content: bytes):
    return FileStorage(stream=io.BytesIO(content), filename=name)


def zipped(name, members: dict[str, bytes]):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for k, v in members.items():
            zf.writestr(k, v)
    return fs(name, buf.getvalue())


def test_plain_files():
    assert collect_outputs([fs("output_1.txt", b"a"), fs("output_3.txt", b"c")], 3) == {1: b"a", 3: b"c"}


def test_unrelated_and_empty_uploads_are_ignored():
    assert collect_outputs([fs("notes.txt", b"x"), fs("", b"y"), None], 3) == {}


def test_zip_with_directories_and_windows_paths():
    upload = zipped("out.ZIP", {"sub/output_1.txt": b"a", "sub\\output_2.txt": b"b", "readme.md": b"?"})
    assert collect_outputs([upload], 2) == {1: b"a", 2: b"b"}


def test_later_file_overrides_earlier():
    assert collect_outputs([fs("output_1.txt", b"old"), fs("output_1.txt", b"new")], 1) == {1: b"new"}


@pytest.mark.parametrize("name", ["output_0.txt", "output_4.txt"])
def test_codename_out_of_range(name):
    with pytest.raises(CustomHTTPException) as e:
        collect_outputs([fs(name, b"x")], 3)
    assert e.value.code == 400


def test_bad_zip():
    with pytest.raises(CustomHTTPException, match="Invalid zip"):
        collect_outputs([fs("out.zip", b"not a zip")], 1)


def test_total_size_limit(monkeypatch):
    monkeypatch.setattr(constants, "output_only_max_size", 10)
    with pytest.raises(CustomHTTPException, match="too large"):
        collect_outputs([fs("output_1.txt", b"x" * 6), fs("output_2.txt", b"y" * 6)], 2)


def test_single_file_size_limit(monkeypatch):
    monkeypatch.setattr(constants, "output_only_max_size", 10)
    with pytest.raises(CustomHTTPException, match="too large"):
        collect_outputs([fs("output_1.txt", b"x" * 11)], 1)
