from __future__ import annotations

import pytest

from epy_papers._core import _themes as themes
from epy_papers._core._diagrams import DEFAULT_IDENTITY


def test_get_returns_the_requested_theme_when_present():
    theme_id = next(iter(themes.THEMES))
    assert themes.get(theme_id).id == theme_id


def test_get_falls_back_to_default_for_an_unknown_id():
    assert DEFAULT_IDENTITY in themes.THEMES  # precondition
    result = themes.get("not-a-real-theme-id")
    assert result.id == DEFAULT_IDENTITY


def test_get_falls_back_to_default_for_a_falsy_id():
    result = themes.get(None)
    assert result.id == DEFAULT_IDENTITY
    assert themes.get("").id == DEFAULT_IDENTITY


def test_get_falls_back_to_any_registered_theme_when_default_is_missing(
    monkeypatch: pytest.MonkeyPatch,
):
    """Counter-example to the two tests above: the default id itself can go.

    missing (a corrupt/edited bundle) and the app must still boot with whatever
    theme IS registered, rather than crashing.
    """
    trimmed = {k: v for k, v in themes.THEMES.items() if k != DEFAULT_IDENTITY}
    assert trimmed  # precondition: at least one non-default theme exists
    monkeypatch.setattr(themes, "THEMES", trimmed)
    result = themes.get("also-not-real")
    assert result.id in trimmed


def test_get_refuses_when_nothing_is_registered(
    monkeypatch: pytest.MonkeyPatch,
):
    """No identity published means no theme: it is named, not invented."""
    monkeypatch.setattr(themes, "THEMES", {})
    with pytest.raises(themes.NoThemesError, match="no theme is registered"):
        themes.get("anything")


def test_reload_rescans_and_mutates_the_existing_dict_in_place():
    """``reload()`` must mutate THEMES, not rebind it.

    hold direct references to the original dict object.
    """
    original_dict = themes.THEMES
    result = themes.reload()
    assert result is original_dict  # same object, refreshed in place
    assert DEFAULT_IDENTITY in themes.THEMES


def test_set_active_ignores_an_unregistered_id():
    """An id that is not a registered theme leaves the active one alone."""
    before = themes.ACTIVE_THEME_ID
    themes.set_active("no-such-theme-id")
    assert before == themes.ACTIVE_THEME_ID


def test_set_active_format_remembers_a_published_format():
    before = themes.ACTIVE_FORMAT_ID
    try:
        themes.set_active_format("magazine")
        assert themes.ACTIVE_FORMAT_ID == "magazine"
    finally:
        themes.set_active_format(before)


def test_set_active_format_refuses_an_unknown_format_by_name():
    from epy_export.epy_suite_connect import AppearanceError

    before = themes.ACTIVE_FORMAT_ID
    with pytest.raises(AppearanceError, match="no-such-format"):
        themes.set_active_format("no-such-format")
    assert before == themes.ACTIVE_FORMAT_ID
