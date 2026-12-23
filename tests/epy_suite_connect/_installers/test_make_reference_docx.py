from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from docx import Document
from docx.enum.text import WD_LINE_SPACING

from epy_papers.epy_suite_connect._installers import make_reference_docx as mrd


def test_build_writes_us_letter_geometry_and_body_font(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(mrd, "_REF_DIR", tmp_path)
    out = mrd.build(line_numbered=False)

    assert out == tmp_path / "submission.docx"
    assert out.exists()
    doc = Document(str(out))
    section = doc.sections[0]
    assert section.page_width == mrd.Inches(8.5)
    assert section.page_height == mrd.Inches(11)
    assert section.top_margin == mrd.Inches(1)
    normal = cast(Any, doc.styles["Normal"])
    assert normal.font.name == mrd.BODY_FONT
    assert normal.font.size == mrd.BODY_SIZE
    assert (
        normal.paragraph_format.line_spacing_rule == WD_LINE_SPACING.DOUBLE
    )


def test_build_seeds_every_heading_style_and_a_body_paragraph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(mrd, "_REF_DIR", tmp_path)
    out = mrd.build(line_numbered=False)
    doc = Document(str(out))
    styles_used = {cast(Any, p.style).name for p in doc.paragraphs}
    assert {"Title", "Heading 1", "Heading 2", "Heading 3", "Heading 4"} <= (
        styles_used
    )
    assert any(
        "Times New Roman 12 pt" in p.text for p in doc.paragraphs
    )


def test_build_line_numbered_writes_a_different_file_with_lnnumtype(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from docx.oxml.ns import qn

    monkeypatch.setattr(mrd, "_REF_DIR", tmp_path)
    out = mrd.build(line_numbered=True)

    assert out == tmp_path / "submission_lineno.docx"
    doc = Document(str(out))
    sect_pr = doc.sections[0]._sectPr
    ln = sect_pr.find(qn("w:lnNumType"))
    assert ln is not None
    assert ln.get(qn("w:countBy")) == "1"
    assert ln.get(qn("w:restart")) == "continuous"


def test_build_creates_the_output_directory_if_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target_dir = tmp_path / "not_yet_created"
    monkeypatch.setattr(mrd, "_REF_DIR", target_dir)
    out = mrd.build(line_numbered=False)
    assert out.exists()


def test_add_line_numbering_inserts_before_existing_cols_element(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """When a ``<w:cols>`` element is already present, the line-number element.

    must be inserted before it (required element ordering in the OOXML schema),
    not just appended at the end.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    monkeypatch.setattr(mrd, "_REF_DIR", tmp_path)
    doc = Document()
    section = doc.sections[0]
    cols = OxmlElement("w:cols")
    section._sectPr.append(cols)

    mrd._add_line_numbering(section)

    sect_pr = section._sectPr
    children = list(sect_pr)
    ln_index = children.index(sect_pr.find(qn("w:lnNumType")))
    cols_index = children.index(cols)
    assert ln_index < cols_index


def test_add_line_numbering_appends_when_there_is_no_cols_element():
    """Counter-example to the "insert before an existing <w:cols>" test above.

    A default ``Document()`` section actually DOES carry a ``<w:cols>`` element
    already (verified: asserting its absence on a fresh document fails) --
    removing it is what genuinely exercises the "just append" branch.
    """
    from docx.oxml.ns import qn

    doc = Document()
    section = doc.sections[0]
    sect_pr = section._sectPr
    existing_cols = sect_pr.find(qn("w:cols"))
    if existing_cols is not None:
        sect_pr.remove(existing_cols)
    assert sect_pr.find(qn("w:cols")) is None  # precondition, now genuine

    mrd._add_line_numbering(section)

    assert sect_pr.find(qn("w:lnNumType")) is not None


def test_build_skips_a_heading_style_missing_from_the_base_template(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Every real ``Document()`` ships all five styles, so hitting the.

    ``KeyError`` guard means faking a template that is missing one.
    """
    monkeypatch.setattr(mrd, "_REF_DIR", tmp_path)
    real_document = mrd.Document

    class _MissingHeading2:
        def __init__(self) -> None:
            self._doc = real_document()

        def __getattr__(self, name):
            return getattr(self._doc, name)

        @property
        def styles(self):
            real_styles = self._doc.styles

            class _Styles:
                def __getitem__(self, key):
                    if key == "Heading 2":
                        raise KeyError(key)
                    return real_styles[key]

            return _Styles()

    monkeypatch.setattr(mrd, "Document", _MissingHeading2)
    out = mrd.build(line_numbered=False)
    assert out.exists()  # the build still completes despite the gap


def test_the_main_trailer_writes_both_documents_under_the_fake_root(
    tmp_path, capsys, fake_tool_path, run_as_main
):
    package = Path(mrd.__file__).resolve().parents[2]
    real_dir = package / "_config" / "_templates"

    def _stamps() -> dict[str, int]:
        return {p.name: p.stat().st_mtime_ns for p in real_dir.glob("*.docx")}

    before = _stamps()

    run_as_main(mrd, fake_tool_path("make_reference_docx.py"))

    assert "Wrote" in capsys.readouterr().out
    assert len(list(tmp_path.rglob("*.docx"))) == 2
    assert _stamps() == before
