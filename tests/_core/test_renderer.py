from __future__ import annotations

import os

import pytest

import epy_papers as ep
from epy_papers._core._renderer import Renderer

SIMPLE = (
    "---\ntitle: {en: A test manuscript}\n"
    "abstract: {en: A short abstract.}\nkeywords: {en: [test]}\n"
    "---\n\n# Introduction\n\nBody text.\n"
)


def _renderer(jid: str) -> Renderer:
    """Build a Renderer for the given journal id."""
    paper = ep.Paper(SIMPLE)
    return Renderer(paper.manuscript, paper.profile(jid))


def test_latex_class_bundled_elsarticle():
    """Engineering Structures resolves to the bundled elsarticle class."""
    cls, bundled = _renderer("eng-structures").latex_class()
    assert cls == "elsarticle"
    assert bundled is True


def test_latex_class_bundled_ascelike():
    """An ASCE journal resolves to the bundled ascelike class."""
    cls, bundled = _renderer("asce-jse").latex_class()
    assert cls == "ascelike"
    assert bundled is True


def test_latex_class_fallback_records_note():
    """An unbundled class falls back to article and records a note."""
    r = _renderer("bee")  # svjour3 is not bundled
    cls, bundled = r.latex_class()
    assert cls == "article"
    assert bundled is False
    assert any("not bundled" in n for n in r.notes)


def test_latex_class_no_class_uses_article():
    """A profile with no class uses the generic article template."""
    cls, bundled = _renderer("aci-structural").latex_class()
    assert cls == "article"
    assert bundled is False


def test_to_docx_produces_file(tmp_path):
    """DOCX export writes a non-empty file."""
    out = ep.Paper(SIMPLE).to_draft(
        "generic-manuscript", tmp_path / "draft.docx", fmt="docx"
    )
    assert out.exists() and out.stat().st_size > 0


def test_to_latex_selects_elsarticle(tmp_path):
    """LaTeX export for Engineering Structures uses elsarticle."""
    out = ep.Paper(SIMPLE).to_draft(
        "eng-structures", tmp_path / "draft.tex", fmt="tex"
    )
    text = out.read_text(encoding="utf-8")
    assert "\\documentclass" in text
    assert "elsarticle" in text


def test_to_latex_ascelike(tmp_path):
    """LaTeX export for an ASCE journal uses ascelike."""
    out = ep.Paper(SIMPLE).to_draft(
        "asce-jse", tmp_path / "asce.tex", fmt="tex"
    )
    assert "ascelike" in out.read_text(encoding="utf-8")


def test_latex_applies_line_numbers_for_continuous(tmp_path):
    """Continuous line numbers add the lineno package."""
    out = ep.Paper(SIMPLE).to_draft(
        "eng-structures", tmp_path / "ln.tex", fmt="tex"
    )
    assert "lineno" in out.read_text(encoding="utf-8")


def test_latex_figures_at_end_uses_endfloat(tmp_path):
    """A figures-at-end profile pulls in endfloat."""
    out = ep.Paper(SIMPLE).to_draft(
        "asce-jse", tmp_path / "end.tex", fmt="tex"
    )
    assert "endfloat" in out.read_text(encoding="utf-8")


def test_a4_geometry_for_a4_profile(tmp_path):
    """An A4 profile renders with a4paper geometry."""
    out = ep.Paper(SIMPLE).to_draft(
        "eng-structures", tmp_path / "a4.tex", fmt="tex"
    )
    assert "a4paper" in out.read_text(encoding="utf-8")


def test_to_docx_falls_back_to_the_plain_reference_when_lineno_missing(
    tmp_path, monkeypatch
):
    from epy_papers._core._authoring import Manuscript

    real_asset = Renderer._asset

    def _fake_asset(self, package, filename):
        if filename == "submission_lineno.docx":
            return None
        return real_asset(self, package, filename)

    monkeypatch.setattr(Renderer, "_asset", _fake_asset)
    r = Renderer(
        Manuscript.from_source(SIMPLE),
        {"line_numbers": "continuous"},
    )
    out = r.to_docx(tmp_path / "draft.docx")
    assert out.exists() and out.stat().st_size > 0
    assert any(
        "Line-numbered reference DOCX not bundled" in n for n in r.notes
    )


def test_to_docx_uses_pandoc_defaults_when_no_reference_is_bundled(
    tmp_path, monkeypatch
):
    from epy_papers._core._authoring import Manuscript

    monkeypatch.setattr(Renderer, "_asset", lambda self, pkg, fn: None)
    r = Renderer(Manuscript.from_source(SIMPLE), {})
    out = r.to_docx(tmp_path / "draft.docx")
    assert out.exists() and out.stat().st_size > 0
    assert any("Reference DOCX not bundled" in n for n in r.notes)


def test_to_pdf_raises_latex_missing_error_when_no_engine_is_found(
    tmp_path, monkeypatch
):
    from epy_papers._core import _latex
    from epy_papers._core._authoring import Manuscript
    from epy_papers._core._latex import LatexMissingError

    monkeypatch.setattr(_latex, "find_engine", lambda: None)
    r = Renderer(Manuscript.from_source(SIMPLE), {})
    with pytest.raises(LatexMissingError):
        r.to_pdf(tmp_path / "draft.pdf")


def test_to_pdf_restores_a_previously_set_texinputs(tmp_path, monkeypatch):
    """Counter-example to the "nothing was set before" path already exercised.

    by the real PDF export test: TEXINPUTS must come back to exactly what it
    was, not be left cleared, when something else in the process had already
    set it (e.g.

    a sibling epy_* tool in the same session).
    """
    from epy_papers._core._authoring import Manuscript

    monkeypatch.setenv("TEXINPUTS", "C:\\some\\prior\\path;")
    r = Renderer(Manuscript.from_source(SIMPLE), {})
    r.to_pdf(tmp_path / "draft.pdf")
    assert os.environ["TEXINPUTS"] == "C:\\some\\prior\\path;"


def test_a_missing_manuscript_template_is_refused_by_name(monkeypatch):
    """A latex export without its bundled template refuses and names it."""
    monkeypatch.setattr(Renderer, "_asset", lambda self, pkg, fn: None)
    with pytest.raises(FileNotFoundError, match="manuscript.latex"):
        _renderer("eng-structures")._latex_args()


def test_a_missing_vendor_directory_is_refused_by_name(tmp_path, monkeypatch):
    """The LaTeX class search refuses when ``_config/_vendor`` is absent."""
    from epy_papers._core import _renderer as renderer_module

    renderer = _renderer("eng-structures")
    monkeypatch.setattr(
        renderer_module.resources, "files", lambda _pkg: tmp_path / "gone"
    )
    with pytest.raises(FileNotFoundError, match="_config/_vendor"):
        renderer._latex_dir()


# -- diagram fences: one test per output route -----------------------------

DIAGRAM_MS = SIMPLE + "\n```flow\na -> b\n```\n"


@pytest.fixture
def diagrams(monkeypatch):
    """Stand in for the owner of the vocabulary on every route."""
    from tests._core.test_diagrams import PNG, _ImageOwner

    class _Owner(_ImageOwner):
        def diagram_html(self, kind, source, identity_id, language):
            return "<figure class='drawn'>DRAWN</figure>"

    from epy_papers._core import _diagrams

    owner = _Owner()
    monkeypatch.setattr(_diagrams, "diagram_owner", lambda: owner)
    monkeypatch.setattr(_diagrams, "diagram_image_owner", lambda: owner)
    monkeypatch.setattr(_diagrams, "epy_docs_available", lambda: True)
    return PNG


def test_html_draws_a_diagram_fence_through_the_owner(tmp_path, diagrams):
    out = ep.Paper(DIAGRAM_MS).to_draft(
        "generic-manuscript", tmp_path / "d.html", fmt="html"
    )
    text = out.read_text(encoding="utf-8")
    assert "DRAWN" in text and "a -&gt; b" not in text


def test_docx_embeds_the_drawn_diagram_not_the_code(tmp_path, diagrams):
    import zipfile

    out = ep.Paper(DIAGRAM_MS).to_draft(
        "generic-manuscript", tmp_path / "d.docx", fmt="docx"
    )
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        body = z.read("word/document.xml").decode("utf-8")
    assert any(n.startswith("word/media/") for n in names)
    assert "a -&gt; b" not in body


def test_latex_links_the_drawn_diagram_and_keeps_its_file(tmp_path, diagrams):
    out = ep.Paper(DIAGRAM_MS).to_draft(
        "generic-manuscript", tmp_path / "d.tex", fmt="tex"
    )
    assert "includegraphics" in out.read_text(encoding="utf-8")
    assert (tmp_path / "d_diagrams" / "diagram_1.png").read_bytes() == diagrams


def test_latex_without_a_diagram_leaves_no_folder(tmp_path):
    ep.Paper(SIMPLE).to_draft(
        "generic-manuscript", tmp_path / "d.tex", fmt="tex"
    )
    assert not (tmp_path / "d_diagrams").exists()


def test_pdf_hands_the_drawn_diagram_to_pandoc(
    tmp_path, diagrams, monkeypatch
):
    from epy_papers._core import _latex

    seen: list[str] = []

    class _Pandoc:
        @staticmethod
        def convert_text(text, **_options):
            seen.append(text)

    monkeypatch.setattr(_latex, "find_engine", lambda: "xelatex")
    monkeypatch.setattr(Renderer, "_require_pandoc", lambda self: _Pandoc)
    from epy_papers._core._authoring import Manuscript

    Renderer(Manuscript.from_source(DIAGRAM_MS), {}).to_pdf(tmp_path / "d.pdf")
    assert "```flow" not in seen[0] and "diagram_1.png" in seen[0]
