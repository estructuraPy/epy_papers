from __future__ import annotations

from pathlib import Path

import pytest
from epy_export.epy_suite_connect import ThemeError
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from epy_papers._core import _epyson as epyson
from epy_papers._core import _themes as themes
from epy_papers._core._themes_base import Theme
from epy_papers.epy_suite_connect._adapters import docs_bridge


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        return instance
    if instance is None:
        return QApplication([])
    raise RuntimeError("epyson tests need a QApplication.")


def _identity(layout_id: str):
    from epy_papers.epy_suite_connect._adapters import docs_bridge

    return docs_bridge.load_identity(layout_id)


def test_every_identity_loads_into_a_valid_theme_with_structure():
    from epy_papers.epy_suite_connect._adapters import docs_bridge

    ids = docs_bridge.list_layouts()
    assert "corporate" in ids
    for layout_id in ids:
        theme = epyson.theme_from_identity(_identity(layout_id))
        assert theme.id == layout_id
        assert theme.qt_palette["Window"].startswith("#")
        assert theme.css_vars["font-family-table"].startswith('"')
        assert "@font-face" in theme.structure_css
        assert "h1 {" in theme.structure_css


def test_the_identities_differ_in_structure_and_not_only_in_colour():
    corporate = _identity("corporate")
    handwritten = _identity("handwritten")
    classic = _identity("classic")
    css = {
        i.layout_id: epyson.theme_from_identity(i).structure_css
        for i in (corporate, handwritten, classic)
    }
    assert "border-bottom: 1.5pt solid" in css["corporate"]
    assert "double" in css["classic"]
    assert "double" not in css["handwritten"]
    handwritten_family = handwritten.fonts["table"].family
    assert f'font-family: "{handwritten_family}"' in css["handwritten"]


def test_the_structure_is_the_sheet_epy_export_compiles_for_the_identity():
    from epy_export.epy_suite_connect import identity_css

    theme = epyson.theme_from_identity(_identity("classic"))
    assert theme.structure_css == identity_css("classic")


@pytest.fixture
def user_themes_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "user_themes"
    monkeypatch.setattr(epyson, "user_themes_dir", lambda: directory)
    return directory


def test_user_themes_dir_lives_under_app_config_location():
    # Not monkeypatched here: the real function, checked directly.
    path = epyson.user_themes_dir()
    assert path.name == "themes"
    assert path.parent.name == "epy_papers"


def test_apply_palette_sets_the_style_font_and_palette(qapp: QApplication):
    theme = epyson.theme_from_identity(_identity("corporate"))
    epyson.apply_palette(qapp, theme)
    assert qapp.font().pointSize() == 10


def test_apply_palette_falls_back_to_segoe_ui_when_variable_text_absent(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
):
    """``QFont(name).family()`` always echoes the constructor argument back.

    verbatim regardless of real availability (verified with a probe), so the
    ``"segoe ui variable" not in family`` fallback can never fire through
    normal QFont behaviour on this platform.

    Forcing ``QFont.family()`` to return something else is the only way to
    exercise it.
    """
    monkeypatch.setattr(QFont, "family", lambda self: "Arial")
    theme = epyson.theme_from_identity(_identity("corporate"))
    epyson.apply_palette(qapp, theme)  # must not raise
    assert qapp.font().pointSize() == 10


def test_apply_palette_skips_an_unknown_color_role(qapp: QApplication):
    theme = Theme(
        id="t",
        display_name="T",
        qt_palette={"NotARealQPaletteRole": "#ffffff", "Window": "#ffffff"},
        css_vars={},
    )
    epyson.apply_palette(qapp, theme)  # must not raise


def test_qss_for_builds_a_stylesheet_from_a_declared_theme():
    theme = epyson.theme_from_identity(_identity("corporate"))
    qss = epyson.qss_for(theme)
    assert "QMainWindow" in qss
    assert theme.qt_palette["Highlight"] in qss


def test_qss_for_refuses_a_theme_that_declares_no_window_colour():
    from epy_export.epy_suite_connect import ThemeDeclarationError

    from epy_papers._core._themes_base import Theme

    bare = Theme(id="bare", display_name="Bare", qt_palette={}, css_vars={})
    with pytest.raises(ThemeDeclarationError, match="'bare'.*'Window'"):
        epyson.qss_for(bare)


def _user_values():
    """Return the arguments of ``save_user_theme`` for a plain theme."""
    first = docs_bridge.list_layouts()[0]
    colours = {
        "primary": "#00217e", "accent": "#0969da", "surface": "#ffffff",
        "surface_alt": "#f5f5f5", "text": "#1a1a1a", "muted": "#606060",
        "border": "#c8c8c8", "on_primary": "#ffffff",
    }
    return first, colours


def _save(name="Custom One", typography=None, callouts=None, layout=None):
    first, colours = _user_values()
    return epyson.save_user_theme(
        name, colours, theme_id=None, document_layout=layout or first,
        typography=typography, callouts=callouts,
    )


_TYPOGRAPHY = {
    "fonts": {"text": "Georgia", "text_fallback": "serif", "code": "Consolas"},
    "scales": {
        role: {"size": 11.0 + i, "weight": 400}
        for i, role in enumerate(
            ("h1", "h2", "h3", "h4", "h5", "h6", "text", "caption")
        )
    },
    "heading_color": "#112233",
    "mark_color": "#aa8800",
}
_CALLOUTS = {
    kind: {"bg": "#eaf2fb", "border": "#2f6fbf"}
    for kind in ("note", "tip", "warning", "important", "caution")
}


def test_save_then_load_user_theme(user_themes_dir):
    """A saved user theme is stored under its slug and reports its name."""
    theme_id = _save()
    assert theme_id == "custom-one"
    assert theme_id in epyson.user_theme_ids()
    theme = epyson.load_all_themes()[theme_id]
    assert theme.display_name == "Custom One"
    assert theme.css_vars["bg"] == "#ffffff"
    assert theme.css_vars["link"] == "#0969da"


def test_a_theme_without_blocks_keeps_the_fonts_of_its_identity(
    user_themes_dir,
):
    first, _ = _user_values()
    theme_id = _save()
    catalogue = epyson.load_all_themes()
    identity = catalogue[first]
    assert (
        catalogue[theme_id].css_vars["font-family-text"]
        == identity.css_vars["font-family-text"]
    )
    assert (
        catalogue[theme_id].css_vars["callout-note-bg"]
        == identity.css_vars["callout-note-bg"]
    )


def test_the_typography_and_callout_blocks_are_applied(user_themes_dir):
    theme_id = _save(typography=_TYPOGRAPHY, callouts=_CALLOUTS)
    css = epyson.load_all_themes()[theme_id].css_vars
    assert css["font-family-text"] == '"Georgia", serif'
    assert css["font-family-code"] == '"Consolas"'
    assert css["h1-size"] == "11pt"
    assert css["body-size"] == "17pt"
    assert css["caption-size"] == "18pt"
    assert css["body-weight"] == "400"
    assert css["heading-color"] == "#112233"
    assert css["mark-bg"] == "#aa8800"
    assert css["callout-tip-bg"] == "#eaf2fb"
    assert css["callout-caution-border"] == "#2f6fbf"


def test_the_file_keeps_every_leaf_object_on_one_line(user_themes_dir):
    theme_id = _save(typography=_TYPOGRAPHY, callouts=_CALLOUTS)
    text = (user_themes_dir / f"{theme_id}.epyson").read_text(encoding="utf-8")
    assert '"palette": {"primary": "#00217e"' in text
    assert '"note": {"bg": "#eaf2fb", "border": "#2f6fbf"}' in text


def test_a_theme_is_overwritten_under_its_own_id(user_themes_dir):
    first, colours = _user_values()
    theme_id = _save("Again")
    epyson.save_user_theme(
        "Again Renamed", colours, theme_id=theme_id, document_layout=first,
        typography=None, callouts=None,
    )
    assert epyson.user_theme_ids() == {theme_id}
    assert epyson.load_all_themes()[theme_id].display_name == "Again Renamed"


def test_a_name_that_is_an_identity_is_refused(user_themes_dir):
    first, colours = _user_values()
    with pytest.raises(ThemeError, match="identity"):
        epyson.save_user_theme(
            first, colours, theme_id=None, document_layout=first,
            typography=None, callouts=None,
        )
    assert not list(user_themes_dir.glob("*"))


def test_a_blank_name_is_refused(user_themes_dir):
    with pytest.raises(ThemeError, match="display name"):
        _save("   ")


def test_a_colour_the_door_refuses_leaves_no_file(user_themes_dir):
    first, colours = _user_values()
    with pytest.raises(ThemeError):
        epyson.save_user_theme(
            "Bad", {**colours, "primary": "red"}, theme_id=None,
            document_layout=first, typography=None, callouts=None,
        )
    assert not list(user_themes_dir.glob("*"))


def test_delete_user_theme(user_themes_dir):
    """Deleting a saved user theme removes its id."""
    theme_id = _save("Gone")
    assert theme_id in epyson.user_theme_ids()
    epyson.delete_user_theme(theme_id)
    assert theme_id not in epyson.user_theme_ids()


def test_load_all_themes_includes_user(user_themes_dir):
    """The catalogue loader merges user themes after the identities."""
    _save("Merged")
    catalogue = epyson.load_all_themes()
    assert "merged" in catalogue
    assert next(iter(themes.THEMES)) in catalogue


def test_a_corrupt_file_is_skipped_and_its_siblings_still_load(
    user_themes_dir,
):
    """One bad file among many must not hide the rest."""
    user_themes_dir.mkdir(parents=True, exist_ok=True)
    (user_themes_dir / "corrupt.epyson").write_text(
        "{not valid json", encoding="utf-8"
    )
    good_id = _save("Good One")
    assert epyson.user_theme_ids() == {good_id}
    assert good_id in epyson.load_all_themes()
    assert "corrupt" not in epyson.load_all_themes()


def test_a_theme_on_an_unpublished_identity_is_not_offered(user_themes_dir):
    _save("Orphan", layout="not-an-identity")
    assert epyson.user_theme_ids() == set()
    assert "orphan" not in epyson.load_all_themes()


def test_a_theme_file_in_the_suite_shape_is_read_as_it_is(user_themes_dir):
    """A hand-written file in the one suite shape loads without converting."""
    import json

    first, colours = _user_values()
    user_themes_dir.mkdir(parents=True, exist_ok=True)
    stored = {
        "display_name": "Hand Written", "document_layout": first,
        "palette": colours,
        "typography": {
            **_TYPOGRAPHY,
            "fonts": {"text": "Calibri", "text_fallback": "Arial, sans-serif",
                      "code": "Consolas"},
        },
        "callouts": _CALLOUTS,
    }
    (user_themes_dir / "hand-written.epyson").write_text(
        json.dumps(stored), encoding="utf-8"
    )
    theme = epyson.load_all_themes()["hand-written"]
    assert theme.display_name == "Hand Written"
    assert theme.css_vars["font-family-text"] == '"Calibri", Arial, sans-serif'
    assert theme.css_vars["link"] == "#0969da"


def test_a_theme_in_the_old_nested_shape_is_refused_by_name(user_themes_dir):
    """The old papers shape is refused, never translated; siblings load."""
    import json

    from epy_export.epy_suite_connect import read_theme_file

    first = docs_bridge.list_layouts()[0]
    user_themes_dir.mkdir(parents=True, exist_ok=True)
    nested = {
        "display_name": "Old Shape", "document_layout": first,
        "palette": {
            "page": {"background": [255, 255, 255], "text": [0, 0, 0]},
            "colors": {"primary": [0, 33, 126]},
        },
    }
    old = user_themes_dir / "old-shape.epyson"
    old.write_text(json.dumps(nested), encoding="utf-8")
    refusal = "old-shape.epyson: unknown palette key 'page'"
    with pytest.raises(ThemeError, match=refusal):
        read_theme_file(old)
    old.write_text(
        json.dumps({**nested, "palette": _user_values()[1],
                    "font_families": {"default": {"primary": "Calibri"}}}),
        encoding="utf-8",
    )
    with pytest.raises(ThemeError, match="unknown key 'font_families'"):
        read_theme_file(old)
    good_id = _save("Still Here")
    assert epyson.user_theme_ids() == {good_id}
    assert "old-shape" not in epyson.load_all_themes()
