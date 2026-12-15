"""Theme dataclass shared between the theme catalogue and its loader."""

from __future__ import annotations

from dataclasses import dataclass


class ThemeDeclarationError(LookupError):
    """A theme leaves out a value that something cannot be built without."""


@dataclass(frozen=True)
class Theme:
    """A named visual theme covering both the Qt chrome and the HTML.

    Attributes:
        id: Stable identifier persisted in ``QSettings``.
        display_name: Label shown in the Theme menu.
        qt_palette: ``QPalette.ColorRole`` name → hex color.
        css_vars: ``--name`` (without dashes) → CSS value.
        structure_css: The identity's structure (font files, heading,
            table and callout treatments) as a stylesheet; empty for a
            user theme, which carries colours and fonts only.
    """

    id: str
    display_name: str
    qt_palette: dict[str, str]
    css_vars: dict[str, str]
    structure_css: str = ""

    def css_var(self, key: str) -> str:
        """Return the CSS variable ``key`` the theme declares.

        Raises:
            ThemeDeclarationError: Naming the theme and the variable, when
                the theme does not declare it.
        """
        if key not in self.css_vars:
            raise ThemeDeclarationError(
                f"theme {self.id!r} declares no CSS variable {key!r}"
            )
        return self.css_vars[key]

    def palette_color(self, role: str) -> str:
        """Return the Qt palette colour of ``role`` the theme declares.

        Raises:
            ThemeDeclarationError: Naming the theme and the role, when the
                theme does not declare it.
        """
        if role not in self.qt_palette:
            raise ThemeDeclarationError(
                f"theme {self.id!r} declares no palette role {role!r}"
            )
        return self.qt_palette[role]

    def to_css(self) -> str:
        """Serialise ``css_vars`` as a ``:root { … }`` block."""
        if not self.css_vars:
            return ""
        lines = [":root {"]
        for name, value in self.css_vars.items():
            lines.append(f"    --{name}: {value};")
        lines.append("}")
        return "\n".join(lines)
