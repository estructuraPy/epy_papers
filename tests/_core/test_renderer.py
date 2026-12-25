from __future__ import annotations

import os
from pathlib import Path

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


def test_to_docx_uses_engine_defaults_when_no_reference_is_bundled(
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


class _Engine:
    """A stand-in for the LaTeX run: records the calls, writes the PDF."""

    def __init__(self, log="", returncode=0):
        self.calls: list[dict] = []
        self.log = log
        self.returncode = returncode

    def __call__(self, command, **options):
        from types import SimpleNamespace

        self.calls.append({"command": command, **options})
        work = options["cwd"]
        (work / "manuscript.pdf").write_bytes(b"%PDF-1.4 fake")
        (work / "manuscript.log").write_text(self.log, encoding="utf-8")
        return SimpleNamespace(returncode=self.returncode, stdout="")


def _use_engine(monkeypatch, engine):
    from epy_papers._core import _latex, _renderer

    monkeypatch.setattr(_latex, "find_engine", lambda: Path("pdflatex"))
    monkeypatch.setattr(_renderer.subprocess, "run", engine)


def test_to_pdf_compiles_the_latex_and_copies_the_result(
    tmp_path, monkeypatch
):
    engine = _Engine()
    _use_engine(monkeypatch, engine)
    out = _renderer("eng-structures").to_pdf(tmp_path / "draft.pdf")
    assert out.read_bytes().startswith(b"%PDF")
    assert len(engine.calls) == 1
    command = engine.calls[0]["command"]
    assert command[0] == "pdflatex" and command[-1] == "manuscript.tex"
    assert "-halt-on-error" in command


def test_to_pdf_refuses_a_manuscript_that_leaves_a_box_overfull(
    tmp_path, monkeypatch
):
    engine = _Engine(log="Overfull \\hbox (42.0pt too wide) in paragraph\n")
    _use_engine(monkeypatch, engine)
    out = tmp_path / "draft.pdf"
    with pytest.raises(RuntimeError, match="overflow"):
        _renderer("eng-structures").to_pdf(out)
    assert not out.exists()


def test_to_pdf_repeats_the_run_while_latex_asks_for_it(tmp_path, monkeypatch):
    engine = _Engine(log="LaTeX Warning: Rerun to get cross-references right.")
    _use_engine(monkeypatch, engine)
    _renderer("eng-structures").to_pdf(tmp_path / "draft.pdf")
    assert len(engine.calls) == 3


def test_to_pdf_searches_the_bundled_classes_without_touching_the_env(
    tmp_path, monkeypatch
):
    """TEXINPUTS reaches the child process only; the process env is intact."""
    prior = str(tmp_path / "prior") + os.pathsep
    monkeypatch.setenv("TEXINPUTS", prior)
    engine = _Engine()
    _use_engine(monkeypatch, engine)
    r = _renderer("eng-structures")
    r.to_pdf(tmp_path / "draft.pdf")
    inputs = engine.calls[0]["env"]["TEXINPUTS"]
    assert inputs.startswith(str(r._latex_dir()))
    assert inputs.endswith(prior)
    assert os.environ["TEXINPUTS"] == prior


def test_to_pdf_quotes_the_first_latex_error(tmp_path, monkeypatch):
    from epy_papers._core._latex import LatexBuildError

    _use_engine(
        monkeypatch,
        _Engine(log="x\n! Undefined control sequence.\ny", returncode=1),
    )
    with pytest.raises(LatexBuildError, match="Undefined control sequence"):
        _renderer("eng-structures").to_pdf(tmp_path / "draft.pdf")


def test_to_pdf_names_the_exit_code_when_the_log_has_no_error(
    tmp_path, monkeypatch
):
    from epy_papers._core._latex import LatexBuildError

    _use_engine(monkeypatch, _Engine(log="", returncode=2))
    with pytest.raises(LatexBuildError, match="exited with code 2"):
        _renderer("eng-structures").to_pdf(tmp_path / "draft.pdf")


def test_a_run_without_a_log_file_reads_the_engine_output(
    tmp_path, monkeypatch
):
    from types import SimpleNamespace

    from epy_papers._core import _renderer
    from epy_papers._core._latex import LatexBuildError

    monkeypatch.setattr(
        _renderer.subprocess,
        "run",
        lambda *_a, **_o: SimpleNamespace(
            returncode=1, stdout="! Emergency stop."
        ),
    )
    with pytest.raises(LatexBuildError, match="Emergency stop"):
        Renderer._run_engine(
            Path("pdflatex"), tmp_path / "manuscript.tex", tmp_path, {}
        )


def test_a_missing_manuscript_template_is_refused_by_name(monkeypatch):
    """A latex export without its bundled template refuses and names it."""
    monkeypatch.setattr(Renderer, "_asset", lambda self, pkg, fn: None)
    with pytest.raises(FileNotFoundError, match="manuscript.latex"):
        _renderer("eng-structures")._latex_document("body")


def test_a_missing_html_template_is_refused_by_name(tmp_path, monkeypatch):
    monkeypatch.setattr(Renderer, "_asset", lambda self, pkg, fn: None)
    with pytest.raises(FileNotFoundError, match="manuscript.html"):
        _renderer("eng-structures").to_html(tmp_path / "d.html")


def test_a_missing_vendor_directory_is_refused_by_name(tmp_path, monkeypatch):
    """The LaTeX class search refuses when ``_config/_vendors`` is absent."""
    from epy_papers._core import _renderer as renderer_module

    renderer = _renderer("eng-structures")
    monkeypatch.setattr(
        renderer_module.resources, "files", lambda _pkg: tmp_path / "gone"
    )
    with pytest.raises(FileNotFoundError, match="_config/_vendors"):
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


def test_pdf_compiles_the_drawn_diagram_not_the_code(
    tmp_path, diagrams, monkeypatch
):
    from epy_papers._core._authoring import Manuscript

    seen: list[str] = []

    def run(command, **options):
        work = options["cwd"]
        seen.append((work / "manuscript.tex").read_text(encoding="utf-8"))
        return _Engine()(command, **options)

    from epy_papers._core import _latex, _renderer

    monkeypatch.setattr(_latex, "find_engine", lambda: Path("xelatex"))
    monkeypatch.setattr(_renderer.subprocess, "run", run)
    Renderer(Manuscript.from_source(DIAGRAM_MS), {}).to_pdf(tmp_path / "d.pdf")
    assert "flow" not in seen[0].split("\\begin{document}")[1]
    assert "diagram_1.png" in seen[0]


# -- citations, bibliography lookup and the standalone HTML ---------------

CITED = (
    "---\ntitle: {en: Cited}\nabstract: {en: Short.}\nkeywords: {en: [t]}\n"
    "bibliography: refs.bib\n---\n\n# Intro\n\nSee [@k1].\n"
)
BIB = (
    "@article{k1, author={Doe, Jane}, title={A Title}, journal={J}, "
    "year={2020}}\n"
)


def _cited(tmp_path, profile, *, in_base=True):
    from epy_papers._core._authoring import Manuscript

    ms = Manuscript.from_source(CITED, base_dir=tmp_path if in_base else None)
    return Renderer(ms, profile)


def test_the_bibliography_is_found_next_to_the_source(tmp_path):
    (tmp_path / "refs.bib").write_text(BIB, encoding="utf-8")
    fragment = _cited(tmp_path, {"csl": "apa"}).to_html_fragment()
    assert "(Doe, 2020)" in fragment
    assert 'id="refs"' in fragment


def test_the_bibliography_is_found_next_to_the_export(tmp_path):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / "refs.bib").write_text(BIB, encoding="utf-8")
    renderer = _cited(tmp_path, {"csl": "ieee"}, in_base=False)
    out = renderer.to_html(out_dir / "d.html")
    assert "[1]" in out.read_text(encoding="utf-8")


def test_an_absolute_bibliography_path_is_used_as_is(tmp_path):
    bib = tmp_path / "abs.bib"
    bib.write_text(BIB, encoding="utf-8")
    renderer = _cited(tmp_path, {})
    renderer.ms.bibliography = str(bib)
    assert renderer._bibliography_path() == bib


def test_a_relative_bibliography_without_any_directory_stays_relative():
    from epy_papers._core._authoring import Manuscript

    renderer = Renderer(Manuscript.from_source(CITED), {})
    assert renderer._bibliography_path() == Path("refs.bib")
    plain = Renderer(Manuscript.from_source(SIMPLE), {})
    assert plain._bibliography_path() is None


def test_a_missing_bibliography_is_an_os_error(tmp_path):
    with pytest.raises(OSError):
        _cited(tmp_path, {}).to_html_fragment()


def test_a_declared_style_id_is_passed_by_name_and_others_by_file(tmp_path):
    assert _cited(tmp_path, {"csl": "apa"})._csl() == "apa"
    chicago = _cited(tmp_path, {"csl": "chicago-author-date"})
    assert chicago._csl() == "chicago-author-date"
    assert _cited(tmp_path, {})._csl() is None
    other = _cited(tmp_path, {"csl": "not-a-declared-style"})
    with pytest.raises(Exception, match="csl_not_a_declared_style"):
        other._csl()  # the owner publishes no such style


def test_the_standalone_html_embeds_local_images(tmp_path):
    from epy_papers._core._authoring import Manuscript

    (tmp_path / "pic one.png").write_bytes(b"\x89PNG-bytes")
    src = SIMPLE + (
        "\n![Local](pic%20one.png)\n\n![Remote](http://x.y/z.png)\n\n"
        "![Gone](gone.png)\n"
    )
    ms = Manuscript.from_source(src, base_dir=tmp_path)
    out = Renderer(ms, {}).to_html(tmp_path / "d.html")
    text = out.read_text(encoding="utf-8")
    assert "data:image/png;base64," in text
    assert 'src="http://x.y/z.png"' in text
    assert 'src="gone.png"' in text
    assert "<title>A test manuscript</title>" in text
    assert 'lang="en"' in text


def test_the_standalone_html_title_falls_back_to_the_file_stem(tmp_path):
    from epy_papers._core._authoring import Manuscript

    ms = Manuscript.from_source("---\nabstract: {en: A.}\n---\n\n# H\n")
    out = Renderer(ms, {}).to_html(tmp_path / "stem name.html")
    assert "<title>stem name</title>" in out.read_text(encoding="utf-8")


def test_the_preview_numbers_sections():
    fragment = _renderer("generic-manuscript").to_html_fragment()
    assert 'class="header-section-number"' in fragment
