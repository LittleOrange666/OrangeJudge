"""
Test setup.

The modules read and write paths relative to the working directory when they are imported (data/config.yaml,
langs/, sandbox/, ...), so before any test module imports them the session switches to a throwaway working
directory that links to the repository's langs/. This is done in pytest_sessionstart rather than at import time so
that pytest has already resolved testpaths against the real working directory.
"""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def pytest_sessionstart(session):
    if not sys.platform.startswith("linux"):
        pytest.exit("OrangeJudge tests only run on Linux (use WSL on Windows)", returncode=4)
    workdir = Path(tempfile.mkdtemp(prefix="orangejudge-test-"))
    for name in ("data", "tmp", "sandbox"):
        (workdir / name).mkdir()
    (workdir / "langs").symlink_to(REPO / "langs")
    os.chdir(workdir)
    sys.path.insert(0, str(REPO))
    atexit.register(shutil.rmtree, workdir, ignore_errors=True)
