from __future__ import annotations

import pytest

from epy_papers._core._themes_base import Theme, ThemeDeclarationError


def test_to_css_renders_a_root_block_with_every_variable():
    theme = Theme(
        id="t",
        display_name="T",
        qt_palette={},
        css_vars={"primary": "#123456", "spacing": "8px"},
    )
    css = theme.to_css()
    assert css == (
        ":root {\n    --primary: #123456;\n    --spacing: 8px;\n}"
    )


def test_to_css_is_empty_string_with_no_variables():
    theme = Theme(id="t", display_name="T", qt_palette={}, css_vars={})
    assert theme.to_css() == ""


def test_declared_values_are_returned():
    theme = Theme(
        id="t",
        display_name="T",
        qt_palette={"Window": "#ffffff"},
        css_vars={"bg": "#fefefe"},
    )
    assert theme.css_var("bg") == "#fefefe"
    assert theme.palette_color("Window") == "#ffffff"


def test_an_undeclared_value_is_refused_naming_theme_and_key():
    theme = Theme(id="t", display_name="T", qt_palette={}, css_vars={})
    with pytest.raises(ThemeDeclarationError, match="'t'.*'bg'"):
        theme.css_var("bg")
    with pytest.raises(ThemeDeclarationError, match="'t'.*'Window'"):
        theme.palette_color("Window")
