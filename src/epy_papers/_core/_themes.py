"""Theme catalogue assembled from the epy_docs layouts (``.epyson``).

Every theme — for both the Qt chrome and the rendered preview — is
derived from a layout file under ``assets/themes/*.epyson`` so that
``epy_papers`` mirrors the visual identities defined by the document
pipeline.

Public API:

* :data:`THEMES` — ``dict[id, Theme]`` keyed by ``layout_name``.
* :data:`DEFAULT_THEME_ID` — fallback theme used on first launch.
* :func:`get` — look up a theme by id with a safe fallback.
* :func:`apply_palette` — repaint the Qt application using a theme.
* :func:`qss_for` — build a Qt stylesheet for a theme so widgets
  beyond what ``QPalette`` reaches still follow the visual identity.
"""

from __future__ import annotations

from epy_export.epy_suite_connect import AppearanceError

from epy_papers._core._diagrams import DEFAULT_IDENTITY, set_identity
from epy_papers._core._epyson import (
    apply_palette,
    delete_user_theme,
    load_all_themes,
    qss_for,
    read_user_themes,
    save_user_theme,
    user_theme_ids,
    user_themes_dir,
)
from epy_papers._core._themes_base import Theme
from epy_papers.epy_suite_connect._adapters.docs_bridge import (
    DEFAULT_PAGE_FORMAT,
    applicable_page_formats,
)

DEFAULT_THEME_ID = DEFAULT_IDENTITY

THEMES: dict[str, Theme] = load_all_themes()

ACTIVE_THEME_ID = DEFAULT_THEME_ID
"""The theme whose document CSS the live preview should use."""


def set_active(theme_id: str) -> None:
    """Remember the theme that is actually selected in the window."""
    global ACTIVE_THEME_ID
    if theme_id in THEMES:
        ACTIVE_THEME_ID = theme_id
        set_identity(theme_id)


ACTIVE_FORMAT_ID = DEFAULT_PAGE_FORMAT
"""The page format whose columns the live preview should show."""


def set_active_format(format_id: str) -> None:
    """Remember the page format that is selected in the window.

    Raises:
        AppearanceError: Naming the formats, when ``format_id`` is not one
            the shared gallery lists.
    """
    global ACTIVE_FORMAT_ID
    applicable = applicable_page_formats()
    if format_id not in applicable:
        raise AppearanceError(
            f"unknown format {format_id!r}; the formats are {applicable}"
        )
    ACTIVE_FORMAT_ID = format_id


def reload() -> dict[str, Theme]:
    """Re-scan bundled + user themes and refresh :data:`THEMES` in place.

    Mutates the existing ``THEMES`` dict (rather than rebinding it) so any
    module that imported it keeps a live reference. Returns it.
    """
    THEMES.clear()
    THEMES.update(load_all_themes())
    return THEMES


class NoThemesError(LookupError):
    """The catalogue is empty, so there is no theme to answer with."""


def get(theme_id: str | None) -> Theme:
    """Return the theme for ``theme_id`` with a safe fallback.

    The fallback order is: requested id → :data:`DEFAULT_THEME_ID` →
    any registered theme.

    Raises:
        NoThemesError: When no theme is registered at all.
    """
    if theme_id and theme_id in THEMES:
        return THEMES[theme_id]
    if DEFAULT_THEME_ID in THEMES:
        return THEMES[DEFAULT_THEME_ID]
    if THEMES:
        return next(iter(THEMES.values()))
    raise NoThemesError(
        "no theme is registered: ePy Docs published no identity"
    )


__all__ = [
    "ACTIVE_FORMAT_ID",
    "ACTIVE_THEME_ID",
    "DEFAULT_THEME_ID",
    "THEMES",
    "NoThemesError",
    "Theme",
    "apply_palette",
    "delete_user_theme",
    "get",
    "qss_for",
    "read_user_themes",
    "reload",
    "save_user_theme",
    "set_active",
    "set_active_format",
    "user_theme_ids",
    "user_themes_dir",
]
