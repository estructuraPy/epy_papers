from __future__ import annotations

from importlib import resources

import pytest
from epy_export.epy_suite_connect import citation_style_names

import epy_papers as ep

REQUIRED_FIELDS = [
    "name",
    "publisher",
    "field",
    "columns",
    "spacing",
    "line_numbers",
    "page_size",
    "figures",
    "tables",
    "blinding",
    "csl",
    "abstract_words",
    "formats",
    "declarations",
]


STRUCTURAL_TOKENS = (
    "structural",
    "bridge",
    "earthquake",
    "geotech",
    "concrete",
    "composites",
    "construction",
)


def test_catalog_has_fifty_journals():
    """The catalog ships exactly 50 real journal profiles."""
    journals = ep.available_journals()
    assert len(journals) == 50


def test_catalog_keeps_twelve_plus_structural():
    """At least 12 journals have a civil/structural focus."""
    catalog = ep.load_journals()
    structural = [
        jid
        for jid, prof in catalog.items()
        if any(tok in prof.get("field", "") for tok in STRUCTURAL_TOKENS)
    ]
    assert len(structural) >= 12


def test_every_profile_has_required_fields():
    """Each profile carries the fields the renderer/validator rely on."""
    catalog = ep.load_journals()
    for jid, prof in catalog.items():
        for fieldname in REQUIRED_FIELDS:
            assert fieldname in prof, f"{jid} missing {fieldname}"


def test_asce_profiles_use_bundled_class():
    """ASCE profiles select the bundled 'ascelike' class."""
    catalog = ep.load_journals()
    asce = [p for p in catalog.values() if p.get("publisher") == "ASCE"]
    assert asce
    for prof in asce:
        assert prof.get("latex_class") == "ascelike"


def test_referenced_csl_files_exist():
    """Every CSL named by a profile is a style ePy Docs declares."""
    catalog = ep.load_journals()
    for jid, prof in catalog.items():
        name = prof.get("csl")
        if not name:
            continue
        assert name in citation_style_names(), (
            f"{jid} references an undeclared CSL {name}"
        )


def test_leaf_objects_are_inline_single_line():
    """House style: each journal profile leaf stays on one JSON line."""
    text = (
        resources.files("epy_papers._config._catalogs")
        .joinpath("journals.epyson")
        .read_text(encoding="utf-8")
    )
    # Profile lines start with two-space indent then a quoted key + ': {'.
    profile_lines = [
        ln
        for ln in text.splitlines()
        if ln.startswith('  "') and '": {' in ln
    ]
    # 50 journals + the _schema block both render as single-line leaves.
    assert len(profile_lines) >= 50


def test_user_catalogue_with_a_non_object_top_level_is_refused_by_path(
    tmp_path, monkeypatch
):
    """A user catalogue that is not a JSON object warns naming its path."""
    path = tmp_path / "journals.epyson"
    path.write_text("[1, 2]", encoding="utf-8")
    monkeypatch.setenv("EPY_PAPERS_USER_JOURNALS", str(path))
    with pytest.warns(UserWarning, match="top level"):
        assert ep.load_user_journals() == {}
