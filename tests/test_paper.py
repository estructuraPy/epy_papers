from __future__ import annotations

import re

import pytest

import epy_papers as ep
from epy_papers import JournalProfile, Paper, available_journals

SOURCE = "---\ntitle: Test\nauthors:\n  - name: A. Author\n---\n# Intro\n"


def _first_journal_id() -> str:
    journals = available_journals()
    assert journals
    return journals[0][0]


class TestPaperConstruction:
    def test_from_source_text(self):
        paper = Paper(SOURCE)
        assert paper.manuscript is not None

    def test_from_file_reads_and_sets_base_dir(self, tmp_path):
        md = tmp_path / "paper.md"
        md.write_text(SOURCE, encoding="utf-8")
        paper = Paper.from_file(md)
        assert paper.base_dir == tmp_path
        assert paper.manuscript is not None


class TestPaperProfile:
    def test_profile_returns_journal_profile(self):
        prof = Paper(SOURCE).profile(_first_journal_id())
        assert isinstance(prof, JournalProfile)
        assert prof.name

    def test_unknown_journal_raises(self):
        with pytest.raises(KeyError):
            Paper(SOURCE).profile("no-such-journal-xyz")


class TestPaperValidate:
    def test_validate_returns_iterable_result(self):
        result = Paper(SOURCE).validate(_first_journal_id())
        assert isinstance(list(result), list)

    def test_validate_is_iterable_twice(self):
        result = Paper(SOURCE).validate(_first_journal_id())
        assert list(result) == list(result)


class TestPaperRenderNotes:
    def test_render_notes_returns_list(self):
        notes = Paper(SOURCE).render_notes(_first_journal_id(), "tex")
        assert isinstance(notes, list)


class TestImportability:
    def test_package_importable(self):
        assert ep is not None

    def test_paper_importable(self):
        from epy_papers import Paper

        assert isinstance(Paper, type)

    def test_journal_profile_importable(self):
        from epy_papers import JournalProfile

        assert isinstance(JournalProfile, type)

    def test_manuscript_importable(self):
        from epy_papers import Manuscript

        assert isinstance(Manuscript, type)


class TestVersion:
    def test_version_attribute_exists(self):
        assert hasattr(ep, "__version__")

    def test_version_is_string(self):
        assert isinstance(ep.__version__, str)

    def test_version_semver_format(self):
        parts = ep.__version__.split(".")
        assert len(parts) == 3, f"Expected 3 version parts, got {parts}"

    def test_version_parts_are_numeric(self):
        for part in ep.__version__.split("."):
            assert re.match(r"^\d+", part), (
                f"Non-numeric version part: {part!r}"
            )


class TestAllContract:
    _EXPECTED = [
        "Paper",
        "JournalProfile",
        "Manuscript",
        "Author",
        "Bilingual",
        "BilingualList",
        "ValidationResult",
        "Warning",
        "Severity",
        "MarkdownEngineError",
        "available_journals",
        "journal_profile",
        "load_journals",
        "load_user_journals",
        "user_journals_path",
        "add_journal",
        "remove_user_journal",
        "get_theme",
        "themes",
    ]

    def test_all_exists(self):
        assert hasattr(ep, "__all__")

    def test_all_matches_declared_contract(self):
        assert sorted(ep.__all__) == sorted(self._EXPECTED)

    def test_all_symbols_importable(self):
        for name in ep.__all__:
            assert hasattr(ep, name), (
                f"__all__ member {name!r} not found on module"
            )


class TestPaperMethods:
    _REQUIRED_METHODS = ["profile", "validate", "to_draft", "render_notes"]
    _REQUIRED_CLASSMETHODS = ["from_file"]

    def test_required_methods_present(self):
        from epy_papers import Paper

        for method in self._REQUIRED_METHODS:
            assert hasattr(Paper, method), f"Paper missing: {method!r}"

    def test_required_classmethods_present(self):
        from epy_papers import Paper

        for method in self._REQUIRED_CLASSMETHODS:
            assert callable(getattr(Paper, method)), (
                f"Paper.{method!r} is not callable"
            )

    def test_all_required_methods_callable(self):
        from epy_papers import Paper

        for method in self._REQUIRED_METHODS:
            assert callable(getattr(Paper, method)), (
                f"{method!r} is not callable"
            )


class TestJournalProfile:
    def test_get_method_present(self):
        from epy_papers import JournalProfile

        assert hasattr(JournalProfile, "get")

    def test_name_property_present(self):
        from epy_papers import JournalProfile

        assert isinstance(JournalProfile.name, property)


class TestJournalCatalog:
    def test_available_journals_returns_list(self):
        journals = ep.available_journals()
        assert isinstance(journals, list)
        assert len(journals) > 0

    def test_available_journals_entries_are_id_name_tuples(self):
        journals = ep.available_journals()
        for entry in journals:
            assert isinstance(entry, tuple)
            assert len(entry) == 2

    def test_load_journals_returns_dict(self):
        catalog = ep.load_journals()
        assert isinstance(catalog, dict)
        assert len(catalog) > 0

    def test_journal_profile_returns_dict(self):
        catalog = ep.load_journals()
        first_id = next(iter(catalog))
        prof = ep.journal_profile(first_id)
        assert isinstance(prof, dict)

    def test_journal_profile_unknown_raises_key_error(self):
        import pytest

        with pytest.raises(KeyError):
            ep.journal_profile("__definitely_not_a_real_journal_id__")

    def test_user_journals_path_returns_path(self):
        from pathlib import Path

        assert isinstance(ep.user_journals_path(), Path)


# (fixture file, target journal id, expected language pair)
CASES = [
    ("navarro_bridge_health_index.md", "tec-marcha"),
    ("navarro_timber_beam_values.md", "eng-structures"),
    ("navarro_upala_bridge_forensic.md", "asce-jse"),
]


def _load(fixtures_dir, name):
    """Load a fixture paper bound to the fixtures directory."""
    return ep.Paper.from_file(fixtures_dir / name)


def test_fixtures_parse(fixtures_dir):
    """All three replication fixtures parse with real metadata."""
    for name, _ in CASES:
        paper = _load(fixtures_dir, name)
        assert not paper.manuscript.title.is_empty()
        assert paper.manuscript.authors
        assert paper.manuscript.authors[0].orcid == "0000-0002-0539-7014"


def test_bilingual_fixture_is_clean_for_bilingual_venue(fixtures_dir):
    """The Tecnologia en Marcha fixture has both languages and validates."""
    paper = _load(fixtures_dir, "navarro_bridge_health_index.md")
    res = paper.validate("tec-marcha")
    # Bilingual title/abstract/keywords are present -> none of those codes.
    codes = {w.code for w in res}
    assert "abstract-bilingual" not in codes
    assert "title-bilingual" not in codes
    assert "keywords-bilingual" not in codes


def test_elsevier_fixture_has_highlights_and_declarations(fixtures_dir):
    """The Engineering Structures fixture satisfies highlights + CRediT."""
    paper = _load(fixtures_dir, "navarro_timber_beam_values.md")
    res = paper.validate("eng-structures")
    codes = {w.code for w in res}
    assert "highlights-missing" not in codes
    # All required declarations are supplied in the fixture.
    assert "declaration-missing" not in codes


def test_asce_fixture_validates(fixtures_dir):
    """The ASCE fixture validates without an error-severity finding."""
    paper = _load(fixtures_dir, "navarro_upala_bridge_forensic.md")
    res = paper.validate("asce-jse")
    assert res.ok


def test_replication_drafts_produced(fixtures_dir, tmp_path):
    """Each replication target produces a non-empty DOCX draft."""
    for name, jid in CASES:
        paper = _load(fixtures_dir, name)
        out = paper.to_draft(jid, tmp_path / f"{jid}.docx", fmt="docx")
        assert out.exists() and out.stat().st_size > 0


def test_replication_latex_for_class_journals(fixtures_dir, tmp_path):
    """Elsevier and ASCE fixtures produce LaTeX using their official class."""
    es = _load(fixtures_dir, "navarro_timber_beam_values.md")
    es_out = es.to_draft("eng-structures", tmp_path / "es.tex", fmt="tex")
    assert "elsarticle" in es_out.read_text(encoding="utf-8")

    asce = _load(fixtures_dir, "navarro_upala_bridge_forensic.md")
    asce_out = asce.to_draft("asce-jse", tmp_path / "asce.tex", fmt="tex")
    assert "ascelike" in asce_out.read_text(encoding="utf-8")
