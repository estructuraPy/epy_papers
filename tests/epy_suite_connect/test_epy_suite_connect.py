from __future__ import annotations

import importlib

import pytest

import epy_papers
from epy_papers.epy_suite_connect import get_suite_info


def test_get_suite_info_reports_the_real_package_identity():
    info = get_suite_info()
    assert info["pkg"] == "epy_papers"
    assert info["version"] == epy_papers.__version__


def test_get_suite_info_author_defaults_to_empty_string():
    """epy_papers carries no ``__author__`` attribute (verified: the package.

    only ever sets ``__version__``), so this is always the ``getattr`` default
    path -- exercised for real, not mocked.
    """
    assert not hasattr(epy_papers, "__author__")
    info = get_suite_info()
    assert info["author"] == ""


def test_the_version_history_is_the_one_epy_export_publishes():
    import epy_export.epy_suite_connect as door

    from epy_papers import epy_suite_connect as connect

    assert connect.versions is door.kepy_versions
    assert connect.content is door.kepy_content
    assert connect.diff is door.kepy_diff
    assert connect.restore is door.kepy_restore
    assert connect.version_diff is door.kepy_version_diff


@pytest.mark.parametrize(
        ("name", "module"),
    [
        ("Paper", "epy_papers.paper"),
        ("available_journals", "epy_papers._core._catalog"),
    ],
)
def test_door_publishes_the_entry_point_the_library_defines(name, module):
    door = importlib.import_module("epy_papers.epy_suite_connect")
    defined = getattr(importlib.import_module(module), name)
    assert getattr(door, name) is defined


def test_door_rejects_an_unknown_name():
    door = importlib.import_module("epy_papers.epy_suite_connect")
    missing = "not_a_published_name"
    with pytest.raises(AttributeError):
        getattr(door, missing)


def test_every_shipped_fix_names_a_module_that_holds_its_literal():
    import importlib.util
    from pathlib import Path

    from epy_papers import epy_suite_connect as door

    assert door.SHIPPED_FIXES
    for row in door.SHIPPED_FIXES:
        assert set(row) == {"module", "literal"}
        spec = importlib.util.find_spec(row["module"])
        assert spec is not None
        assert spec.origin is not None
        source = Path(spec.origin).read_text(encoding="utf-8")
        assert row["literal"] in source
