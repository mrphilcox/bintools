# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
"""Check that maintained Python and shell files carry the license header."""

from pathlib import Path

COPYRIGHT_LINE = "Copyright (c) 2026 Philip Cox"
SPDX_LINE = "SPDX-License-Identifier: Apache-2.0"

PYTHON_DIRS = ["src/bintools", "tests", "examples/generators"]
SHELL_DIRS = ["scripts", "examples/workflows"]


def _files(dirs, suffix):
    for dir_name in dirs:
        yield from Path(dir_name).rglob(f"*{suffix}")


def test_python_files_have_license_header():
    paths = list(_files(PYTHON_DIRS, ".py"))
    assert paths

    for path in paths:
        text = path.read_text()
        assert COPYRIGHT_LINE in text, f"{path} is missing the copyright line"
        assert SPDX_LINE in text, f"{path} is missing the SPDX identifier"


def test_shell_scripts_have_license_header():
    paths = list(_files(SHELL_DIRS, ".sh"))
    assert paths

    for path in paths:
        text = path.read_text()
        assert COPYRIGHT_LINE in text, f"{path} is missing the copyright line"
        assert SPDX_LINE in text, f"{path} is missing the SPDX identifier"
