from __future__ import annotations

import pytest
from epy_export.epy_suite_connect import ThemeDeclarationError

from epy_papers._core import _themes as themes
from epy_papers._core._design import (
    DESIGN_BLOCK_LABELS,
    DESIGN_BLOCKS,
    DISCLOSURE_KINDS,
    DISCLOSURE_PRESETS,
    DesignBlockError,
    design_block,
    design_css,
    disclosure_block,
    document_css,
)
from epy_papers._core._diagrams import DEFAULT_IDENTITY
from epy_papers._core._themes_base import Theme

_SELECTORS = (
    ".lead",
    ".badge",
    ".card",
    ".cards",
    ".stat",
    ".stats",
    ".timeline",
    ".agenda",
    ".disclosure",
)


def test_every_block_has_label_skeleton_and_token():
    assert len(DESIGN_BLOCKS) == 8
    for kind in DESIGN_BLOCKS:
        assert kind in DESIGN_BLOCK_LABELS
        skeleton, token = design_block(kind)
        assert skeleton.strip()
        assert token
        assert token in skeleton


def test_an_unknown_design_block_is_refused_by_name():
    with pytest.raises(DesignBlockError, match="does-not-exist"):
        design_block("does-not-exist")


def test_design_css_defines_component_selectors():
    theme = themes.get(DEFAULT_IDENTITY)
    css = design_css(theme, scope="")
    for selector in _SELECTORS:
        assert selector in css


def test_document_css_wraps_components_with_root_vars():
    theme = themes.get(DEFAULT_IDENTITY)
    css = document_css(theme)
    assert "--epy-primary" in css
    assert ".stat" in css


def test_stat_block_is_a_big_number_with_label():
    skeleton, _ = design_block("stat")
    assert "{.stat}" in skeleton
    assert "{.stat-label}" in skeleton
    assert "**42**" in skeleton


def test_disclosure_presets_render_a_disclosure_block():
    assert set(DISCLOSURE_KINDS) == set(DISCLOSURE_PRESETS)
    assert {"ai", "integrity"} <= set(DISCLOSURE_PRESETS)
    for kind in DISCLOSURE_KINDS:
        label, text = DISCLOSURE_PRESETS[kind]
        assert label and text
        skeleton, token = disclosure_block(kind)
        assert "{.disclosure}" in skeleton
        assert token in skeleton


def test_an_unknown_disclosure_is_refused_by_name():
    with pytest.raises(DesignBlockError, match="nope"):
        disclosure_block("nope")


def test_design_css_refuses_a_theme_that_declares_no_background():
    bare = Theme(id="bare", display_name="Bare", qt_palette={}, css_vars={})
    with pytest.raises(ThemeDeclarationError, match="'bare'.*'bg'"):
        design_css(bare)


def test_preview_design_css_is_injected():
    from epy_papers._design._widgets.tab import _design_css

    css = _design_css()
    assert ".stat" in css
    assert ".card" in css
