from __future__ import annotations

from typing import Any, cast

import pytest

import epy_papers as ep
from epy_papers._core._catalog import _dumps_compact


def test_public_names_present():
    """The documented public names are importable."""
    for name in (
        "Paper",
        "JournalProfile",
        "Manuscript",
        "Author",
        "Bilingual",
        "ValidationResult",
        "Warning",
        "Severity",
        "available_journals",
        "journal_profile",
        "load_journals",
    ):
        assert hasattr(ep, name), name


def test_available_journals_shape():
    """available_journals returns (id, name) tuples."""
    items = ep.available_journals()
    assert all(
        isinstance(t, tuple) and len(t) == 2 for t in items
    )


def test_journal_profile_lookup():
    """journal_profile returns a dict and raises on unknown ids."""
    prof = ep.journal_profile("eng-structures")
    assert prof["publisher"] == "Elsevier"
    with pytest.raises(KeyError):
        ep.journal_profile("does-not-exist")


def test_paper_from_string_and_profile_view():
    """Paper builds from a string and exposes JournalProfile views."""
    paper = ep.Paper("---\ntitle: {en: T}\n---\n# Body")
    view = paper.profile("eng-structures")
    assert view.name == "Engineering Structures"
    assert view.get("page_size") == "a4"
    assert view.columns == "single"


def test_theme_surface_matches_the_document_family():
    """epy_papers exposes get_theme/themes like epy_reports and epy_slides."""
    assert hasattr(ep, "get_theme")
    assert hasattr(ep, "themes")
    theme = cast(Any, ep).get_theme("corporate")
    assert cast(Any, ep).themes.get("corporate") is not None
    assert theme is not None


SIMPLE = (
    "---\ntitle: {en: A test manuscript}\n"
    "abstract: {en: A short abstract.}\nkeywords: {en: [test]}\n"
    "---\n\n# Introduction\n\nBody text.\n"
)


def test_to_draft_pdf_produces_a_real_pdf_file(tmp_path):
    out = ep.Paper(SIMPLE).to_draft(
        "eng-structures", tmp_path / "draft.pdf", fmt="pdf"
    )
    assert out.exists()
    assert out.read_bytes().startswith(b"%PDF-")


def test_to_draft_html_produces_a_real_html_file(tmp_path):
    out = ep.Paper(SIMPLE).to_draft(
        "generic-manuscript", tmp_path / "draft.html", fmt="html"
    )
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert "<html" in text.lower()
    assert "Introduction" in text


def test_to_draft_defaults_to_the_journals_first_declared_format(tmp_path):
    """No ``fmt`` given: the journal's own ``formats`` list picks it, not a.

    hardcoded ``docx`` -- the guard this is a counter-example for is ``fmt =
    fmt or (prof.get("formats") or ["docx"])[0]``.

    ``eng-structures`` declares ``["tex", "docx"]`` (verified directly
    against the catalog below), so a plain call with no ``fmt`` must
    produce LaTeX source, not a Word document -- checked by content
    signature since ``to_draft`` writes to the exact path given and never
    renames its extension.
    """
    prof = ep.journal_profile("eng-structures")
    formats = prof.get("formats")
    assert formats is not None
    assert formats[0] == "tex"
    out = ep.Paper(SIMPLE).to_draft(
        "eng-structures", tmp_path / "draft_default"
    )
    assert out.exists()
    assert "\\documentclass" in out.read_text(encoding="utf-8")


def test_render_notes_reports_an_unbundled_latex_class(tmp_path):
    """``bee`` resolves to ``svjour3``, which is not bundled (see.

    ``test_api_formal.test_latex_class_fallback_records_note``) -- the same
    fact surfaced through the public ``render_notes`` API instead of reaching
    into the ``Renderer`` directly.
    """
    notes = ep.Paper(SIMPLE).render_notes("bee", "tex")
    assert any("not bundled" in n for n in notes)


def test_render_notes_html_never_touches_the_latex_class():
    """``fmt="html"`` must not probe for a LaTeX class at all -- only.

    ``tex``/``pdf`` do.

    A profile with no bundled class would otherwise add a spurious note to a
    format that never uses LaTeX.
    """
    notes = ep.Paper(SIMPLE).render_notes("bee", "html")
    assert not any("not bundled" in n for n in notes)


def test_remove_user_journal_with_no_catalog_file_returns_false(
    tmp_path, monkeypatch
):
    monkeypatch.setenv(
        "EPY_PAPERS_USER_JOURNALS", str(tmp_path / "never_created.json")
    )
    assert ep.remove_user_journal("anything") is False


def test_remove_user_journal_absent_from_an_existing_catalog_returns_false(
    tmp_path, monkeypatch
):
    catalog = tmp_path / "journals.json"
    monkeypatch.setenv("EPY_PAPERS_USER_JOURNALS", str(catalog))
    ep.add_journal("present", {"name": "Present Journal"})
    assert ep.remove_user_journal("not-present") is False
    # Counter-example: the journal that IS there is unaffected.
    assert "present" in ep.load_user_journals()


def test_dumps_compact_leaf_list_stays_on_one_line():
    assert _dumps_compact([1, 2, "three"]) == '[1, 2, "three"]'


def test_dumps_compact_empty_list_is_bracket_pair():
    assert _dumps_compact([]) == "[]"


def test_dumps_compact_list_of_dicts_expands_multiline():
    result = _dumps_compact([{"a": 1}, {"b": 2}])
    assert result == '[\n  {"a": 1},\n  {"b": 2}\n]'


def test_dumps_compact_round_trips_through_add_journal_with_a_list_field(
    tmp_path, monkeypatch
):
    """A profile field holding a list of mappings parses back unchanged."""
    import json

    monkeypatch.setenv(
        "EPY_PAPERS_USER_JOURNALS", str(tmp_path / "journals.json")
    )
    ep.add_journal(
        "list-field-journal",
        {"name": "N", "reviewers": [{"name": "R1"}, {"name": "R2"}]},
    )
    written = json.loads(
        (tmp_path / "journals.json").read_text(encoding="utf-8")
    )
    assert written["list-field-journal"]["reviewers"] == [
        {"name": "R1"},
        {"name": "R2"},
    ]
