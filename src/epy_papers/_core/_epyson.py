"""Build :class:`Theme` objects from the identities ePy Docs publishes.

The visual identities (palette, fonts, type scale, headings, tables,
callouts) are owned by ePy Docs and read through
:mod:`epy_papers.epy_suite_connect._adapters.docs_bridge`; no copy of a
layout lives in this library. Each identity becomes one ``Theme``. User
themes saved from the theme editor live in a writable directory and are
built from their own, smaller payload.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from epy_export.epy_suite_connect import (
    CSS_WEIGHTS,
    UserTheme,
    UserThemeCatalogue,
    apply_qt_palette,
    identity_css,
    identity_theme_vars,
    merge_user_themes,
    themed_qss,
    user_theme_vars,
)
from PySide6.QtWidgets import QApplication

from epy_papers._core._themes_base import Theme
from epy_papers.epy_suite_connect._adapters import docs_bridge

# ---------------------------------------------------------------- load


def theme_from_identity(identity: docs_bridge.LayoutIdentity) -> Theme:
    """Build a :class:`Theme` from one identity read from its owner.

    Colours, fonts and the type scale become CSS variables and the Qt
    palette; the identity's structure (heading, table and callout
    treatments, font files) becomes ``Theme.structure_css``.
    """
    built = identity_theme_vars(identity.layout, identity.fonts, CSS_WEIGHTS)
    return Theme(
        id=identity.layout_id,
        display_name=identity.layout_id.replace("-", " ").title(),
        qt_palette=built.qt_palette,
        css_vars=built.css_vars,
        structure_css=identity_css(identity.layout_id),
    )


def theme_from_user(user: UserTheme, identity: Theme) -> Theme:
    """Build a :class:`Theme` from a stored user theme.

    A user theme is the identity it carries plus its own colours and, when
    it stores them, its own fonts, type scale and callouts. Whatever it
    does not store stays the identity's. It carries no structure.

    Args:
        user: The stored theme, as the export door reads it.
        identity: The :class:`Theme` of the identity ``user`` carries.

    Returns:
        The theme, with the user's id and display name.
    """
    built = user_theme_vars(
        user.palette, user.typography, user.callouts, identity.css_vars
    )
    return Theme(
        id=user.id,
        display_name=user.name,
        qt_palette=built.qt_palette,
        css_vars=built.css_vars,
    )


# ----------------------------------------------- user (custom) themes

_CATALOGUE = UserThemeCatalogue(
    app_name="epy_papers", layouts=docs_bridge.list_layouts
)


def user_themes_dir() -> Path:
    """Return the writable directory holding user-generated themes.

    Lives under ``QStandardPaths.AppConfigLocation`` so custom themes
    persist across sessions and are writable even from the frozen build
    (the bundled ``assets/themes`` are read-only).
    """
    return _CATALOGUE.directory()


def read_user_themes() -> dict[str, UserTheme]:
    """Return every readable stored user theme, by id."""
    return _CATALOGUE.read_all(user_themes_dir())


def user_theme_ids() -> set[str]:
    """Return the ids of themes that live in the user directory."""
    return set(read_user_themes())


def save_user_theme(
    name: str,
    colors: dict[str, str],
    *,
    theme_id: str | None,
    document_layout: str,
    typography: dict[str, Any] | None,
    callouts: dict[str, dict[str, str]] | None,
) -> str:
    """Persist one user theme and return its id.

    Raises:
        ThemeError: Naming what is wrong, when the name is empty, the id is
            an identity of ePy Docs, or the door refuses a value.
        OSError: When the folder cannot be written.
    """
    return _CATALOGUE.save(
        user_themes_dir(),
        name,
        colors,
        theme_id=theme_id,
        document_layout=document_layout,
        typography=typography,
        callouts=callouts,
    )


def delete_user_theme(theme_id: str) -> None:
    """Delete a user theme by id (no-op if it does not exist)."""
    _CATALOGUE.delete(user_themes_dir(), theme_id)


# ------------------------------------------------------- catalogue


def load_all_themes() -> dict[str, Theme]:
    """Return every theme, keyed by id (the identities + user themes)."""
    identities = {
        layout_id: theme_from_identity(docs_bridge.load_identity(layout_id))
        for layout_id in docs_bridge.list_layouts()
    }
    return merge_user_themes(identities, read_user_themes(), theme_from_user)


# ----------------------------------------------------- application

def apply_palette(app: QApplication, theme: Theme) -> None:
    """Apply ``theme.qt_palette`` to the running Qt application."""
    apply_qt_palette(app, theme.qt_palette)


def qss_for(theme: Theme) -> str:
    """Build a Qt stylesheet that covers widgets beyond ``QPalette``.

    Derives subtle tonal variants from the theme palette so each zone
    (toolbar, statusbar, menus, tabs, scrollbars) has a visibly distinct
    but harmonious tone.

    Raises:
        ThemeDeclarationError: Naming the theme and the palette role or
            variable, when the theme leaves one out.
    """
    return themed_qss(theme.id, theme.qt_palette, theme.css_vars)
