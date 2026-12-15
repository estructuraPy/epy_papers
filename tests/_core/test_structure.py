from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from epy_papers._core import _structure as st
from epy_papers.epy_suite_connect._adapters import docs_bridge


@dataclass
class _Font:
    family: str
    faces: dict[str, Path]


def _layout(**overrides: object) -> dict:
    identity = docs_bridge.load_identity("corporate")
    layout = {k: v for k, v in identity.layout.items()}
    for key, patch in overrides.items():
        layout[key] = {**dict(layout[key]), **dict(patch)}  # type: ignore[arg-type]
    return layout


def test_font_faces_are_declared_once_and_math_is_skipped(tmp_path):
    file = tmp_path / "a.ttf"
    fonts = {
        "body": _Font("Fam", {"regular": file, "bold_italic": file}),
        "table": _Font("Fam", {"regular": file}),
        "math": _Font("Math", {"math": file}),
    }
    css = st.font_face_css(fonts)
    assert css.count("@font-face") == 2
    assert "font-weight: 700; font-style: italic" in css
    assert "Math" not in css


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        ("none", ""),
        ("below", "border-bottom: 2pt solid #123456; padding-bottom: 2pt;"),
        ("above", "border-top: 2pt solid #123456; padding-top: 2pt;"),
        (
            "double_below",
            "border-bottom: 5pt double #123456; padding-bottom: 2pt;",
        ),
    ],
)
def test_heading_rule_treatments(rule, expected):
    assert st._rule_css(rule, 2.0, "#123456") == expected


def test_unknown_heading_rule_is_refused():
    with pytest.raises(st.StructureError, match="heading rule"):
        st._rule_css("wavy", 1.0, "#000000")


def test_heading_css_numbers_only_when_the_identity_numbers():
    numbered = _layout(headings={"numbering": True})
    plain = _layout(headings={"numbering": False})
    assert "counter(s1)" in st.heading_css(numbered)
    assert "counter(s1)" not in st.heading_css(plain)


@pytest.mark.parametrize(
    ("ruling", "head", "stripe", "needle"),
    [
        ("horizontal", "fill", True, "tbody tr {"),
        ("booktabs", "rule", False, "th { font-weight"),
        ("grid", "fill", False, "td, th { border:"),
    ],
)
def test_table_css_variants(ruling, head, stripe, needle):
    layout = _layout(
        tables={"rules": ruling, "head_style": head, "stripe": stripe}
    )
    css = st.table_css(layout)
    assert needle in css
    assert ("nth-child(even)" in css) is stripe
    assert ("background:" in css.split("\nth {")[1].split("}")[0]) is (
        head == "fill"
    )


def test_unknown_table_ruling_and_head_style_are_refused():
    with pytest.raises(st.StructureError, match="table ruling"):
        st.table_css(_layout(tables={"rules": "dotted"}))
    with pytest.raises(st.StructureError, match="head style"):
        st.table_css(_layout(tables={"head_style": "glow"}))


@pytest.mark.parametrize(
    ("style", "needle"),
    [
        ("bar", "border-left:"),
        ("box", "border-radius:"),
        ("label", "border-top:"),
    ],
)
def test_callout_styles(style, needle):
    css = st.callout_css(_layout(callouts={"style": style}))
    assert needle in css
    assert ".callout-note" in css


def test_unknown_callout_style_is_refused():
    with pytest.raises(st.StructureError, match="callout style"):
        st.callout_css(_layout(callouts={"style": "cloud"}))


def test_structure_css_joins_every_part():
    identity = docs_bridge.load_identity("classic")
    css = st.structure_css(identity.layout, identity.fonts)
    for part in ("@font-face", "h1 {", "table {", ".callout-tip"):
        assert part in css
