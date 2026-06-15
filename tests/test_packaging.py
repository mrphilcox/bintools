# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
import importlib
import sys

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


def test_console_scripts_include_all_tool_entrypoints():
    with open("pyproject.toml", "rb") as f:
        scripts = tomllib.load(f)["project"]["scripts"]

    expected = {
        "bindiffmap": "bintools.bindiffmap:main",
        "bindelta": "bintools.bindelta:main",
        "genbytes": "bintools.genbytes:main",
        "mapranges": "bintools.mapranges:main",
        "fieldscan": "bintools.fieldscan:main",
        "payloadscan": "bintools.payloadscan:main",
        "maskdiff": "bintools.maskdiff:main",
        "offsetstats": "bintools.offsetstats:main",
        "layoutcheck": "bintools.layoutcheck:main",
    }

    assert scripts == expected

    for target in expected.values():
        module_name, _, attr_name = target.partition(":")
        module = importlib.import_module(module_name)
        assert callable(getattr(module, attr_name))
