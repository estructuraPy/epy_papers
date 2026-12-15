from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from epy_papers._core import _epyson as epyson
from epy_papers._core._themes_base import Theme


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        return instance
    if instance is None:
        return QApplication([])
    raise RuntimeError("epyson tests need a QApplication.")


def test_coerce_hex_passes_through_an_already_hashed_string():
    assert epyson._coerce_hex("#112233") == "#112233"


def test_coerce_hex_adds_the_missing_hash():
    assert epyson._coerce_hex("112233") == "#112233"


def test_coerce_hex_converts_an_rgb_triplet():
    assert epyson._coerce_hex([17, 34, 51]) == "#112233"


def test_lighten_mixes_toward_white():
    assert epyson._lighten("#000000", 0.5) == "#7F7F7F"
    assert epyson._lighten("#000000", 0.0) == "#000000"


def test_darken_mixes_toward_black():
    assert epyson._darken("#FFFFFF", 0.5) == "#7F7F7F"


def test_callout_vars_uses_direct_colors_when_both_are_given():
    """User themes carry direct colours, in either hex or RGB form."""
    callouts = {
        "types": {
            "note": {"bg": "#ABCDEF", "border": [1, 2, 3]},
        }
    }
    full = {
        kind: {"bg": "#000000", "border": "#FFFFFF"}
        for kind in ("tip", "warning", "important", "caution")
    }
    out = epyson._callout_vars({"types": {**full, **callouts["types"]}})
    assert out["callout-note-bg"] == "#ABCDEF"
    assert out["callout-note-border"] == "#010203"
    assert out["callout-tip-bg"] == "#000000"


def _identity(layout_id: str):
    from epy_papers.epy_suite_connect._adapters import docs_bridge

    return docs_bridge.load_identity(layout_id)


def _values(name: str, layout_name: str | None = None) -> dict:
    scales = {
        role: {"size": 12.0, "weight": "400"}
        for role in ("h1", "h2", "h3", "h4", "h5", "h6", "text", "caption")
    }
    callouts = {
        kind: {"bg": "#EEEEEE", "border": "#111111"}
        for kind in ("note", "tip", "warning", "important", "caution")
    }
    payload = epyson.build_epyson(
        {
            "display_name": name,
            "page_bg": "#FFFFFF", "text": "#000000", "heading": "#223344",
            "primary": "#112233", "secondary": "#334455",
            "border": "#CCCCCC", "code_bg": "#F0F0F0", "mark": "#FFCC00",
            "text_font": "Arial", "code_font": "Consolas",
            "scales": scales, "callouts": callouts,
        }
    )
    if layout_name is not None:
        payload["layout_name"] = layout_name
    return payload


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


def test_safe_stem_slugifies_a_display_name():
    assert epyson._safe_stem("My Custom Theme!") == "my-custom-theme"


def test_safe_stem_falls_back_when_nothing_survives():
    assert epyson._safe_stem("!!!") == "custom-theme"


def test_save_load_and_list_a_user_theme_round_trips(
    user_themes_dir: Path,
):
    payload = _values("My Test Theme")
    theme_id = epyson.save_user_theme(payload)
    assert theme_id == "my-test-theme"
    assert (user_themes_dir / "my-test-theme.epyson").exists()

    assert epyson.user_theme_ids() == {"my-test-theme"}

    theme = epyson.load_user_theme(user_themes_dir / "my-test-theme.epyson")
    assert isinstance(theme, Theme)
    assert theme.display_name == "My Test Theme"


def test_user_theme_ids_skips_a_corrupt_file_without_raising(
    user_themes_dir: Path,
):
    user_themes_dir.mkdir(parents=True)
    (user_themes_dir / "broken.epyson").write_text(
        "{not valid json", encoding="utf-8"
    )
    epyson.save_user_theme(_values("Good", "good-one"))
    assert epyson.user_theme_ids() == {"good-one"}


def test_delete_user_theme_removes_the_file(user_themes_dir: Path):
    epyson.save_user_theme(_values("Doomed"))
    assert (user_themes_dir / "doomed.epyson").exists()
    epyson.delete_user_theme("doomed")
    assert not (user_themes_dir / "doomed.epyson").exists()


def test_delete_user_theme_is_a_noop_for_a_theme_that_never_existed(
    user_themes_dir: Path,
):
    user_themes_dir.mkdir(parents=True)
    epyson.delete_user_theme("never-existed")  # must not raise


def test_user_themes_dir_lives_under_app_config_location():
    # Not monkeypatched here: the real function, checked directly.
    path = epyson.user_themes_dir()
    assert path.name == "themes"
    assert path.parent.name == "epy_papers"


def test_load_all_themes_skips_a_corrupt_user_theme(
    user_themes_dir: Path,
):
    user_themes_dir.mkdir(parents=True)
    (user_themes_dir / "broken.epyson").write_text("nope", encoding="utf-8")
    epyson.save_user_theme(_values("Fine", "fine"))

    themes = epyson.load_all_themes()
    assert "fine" in themes
    assert "broken" not in themes


def test_load_all_themes_user_theme_overrides_a_bundled_id_of_the_same_name(
    user_themes_dir: Path,
):
    user_themes_dir.mkdir(parents=True)
    epyson.save_user_theme(_values("Overridden Corporate", "corporate"))
    themes = epyson.load_all_themes()
    assert themes["corporate"].display_name == "Overridden Corporate"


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


def test_tonal_variants_light_theme_darkens_surfaces():
    result = epyson._tonal_variants("#FFFFFF", "#0000FF", is_dark_theme=False)
    assert set(result) == {
        "bg_toolbar",
        "bg_statusbar",
        "bg_panel",
        "bg_menu",
        "accent_soft",
        "accent_strong",
        "scrollbar_handle",
    }
    # Darkened from pure white: every value must differ from the bg.
    assert result["bg_toolbar"] != "#FFFFFF"


def test_tonal_variants_dark_theme_lightens_surfaces():
    result = epyson._tonal_variants("#000000", "#00FFFF", is_dark_theme=True)
    assert result["bg_toolbar"] != "#000000"
    assert result["bg_panel"] != "#000000"


def test_build_epyson_assembles_a_loadable_payload():
    values = {
        "display_name": "Built Theme",
        "text_font": "Georgia",
        "code_font": "Fira Code",
        "page_bg": "#FFFFFF",
        "text": "#000000",
        "heading": "#111111",
        "primary": "#0000FF",
        "secondary": "#00FF00",
        "border": "#CCCCCC",
        "code_bg": "#EEEEEE",
        "mark": "#FFFF00",
        "scales": {
            role: {"size": 24 if role == "h1" else 12, "weight": "400"}
            for role in ("h1", "h2", "h3", "h4", "h5", "h6", "text", "caption")
        },
        "callouts": {
            kind: {"bg": "#CCCCFF", "border": "#0000FF"}
            for kind in ("note", "tip", "warning", "important", "caution")
        },
    }
    payload = epyson.build_epyson(values)
    assert payload["display_name"] == "Built Theme"
    assert payload["font_families"]["default"]["primary"] == "Georgia"
    assert payload["palette"]["page"]["background"] == [255, 255, 255]
    assert payload["typography"]["scales"]["h1"]["size"] == 24
    assert payload["callouts"]["types"]["note"]["bg"] == "#CCCCFF"

    # The payload round-trips through the same theme builder used for
    # bundled/user layouts.
    theme = epyson._theme_from_raw({**payload, "layout_name": "built-theme"})
    assert theme.display_name == "Built Theme"


def test_user_theme_ids_skips_a_file_without_a_layout_name(
    user_themes_dir: Path,
):
    user_themes_dir.mkdir(parents=True)
    (user_themes_dir / "nameless.epyson").write_text(
        "{}", encoding="utf-8"
    )
    epyson.save_user_theme(_values("Kept"))
    assert epyson.user_theme_ids() == {"kept"}


def test_qss_for_builds_a_stylesheet_from_a_declared_theme():
    theme = epyson.theme_from_identity(_identity("corporate"))
    qss = epyson.qss_for(theme)
    assert "QMainWindow" in qss
    assert theme.qt_palette["Highlight"] in qss


def test_qss_for_refuses_a_theme_that_declares_no_window_colour():
    from epy_papers._core._themes_base import Theme, ThemeDeclarationError

    bare = Theme(id="bare", display_name="Bare", qt_palette={}, css_vars={})
    with pytest.raises(ThemeDeclarationError, match="'bare'.*'Window'"):
        epyson.qss_for(bare)
