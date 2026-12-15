"""The structure of an identity as CSS: headings, tables, callouts, fonts.

An identity is more than a palette. The owner (ePy Docs) declares how a
heading is ruled and aligned, how a table is ruled and headed, how a
callout is drawn and which font files each role is set in. This module
turns those declarations into one stylesheet, so a paper shown or
exported under an identity carries its structure and not just its
colours. It reads only the validated layout mapping and the resolved
font files it is given; it holds no value of its own.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: Catalogue face name -> (CSS weight, CSS style).
FACE_STYLES: dict[str, tuple[int, str]] = {
    "regular": (400, "normal"),
    "bold": (700, "normal"),
    "italic": (400, "italic"),
    "bold_italic": (700, "italic"),
}

#: Layout heading weight name -> CSS weight.
WEIGHTS: dict[str, int] = {"regular": 400, "bold": 700}

#: Font role -> CSS selector the role's family is applied to.
_ROLE_SELECTORS = {
    "body": "body",
    "heading": "h1, h2, h3, h4, h5, h6",
    "table": "table, th, td",
    "code": "pre, code, kbd, samp",
}

_LEVELS = ("h1", "h2", "h3", "h4")


class StructureError(ValueError):
    """An identity declares a treatment this module cannot draw."""


def _hex(rgb: Any) -> str:
    """Return ``#RRGGBB`` for an ``(r, g, b)`` triplet."""
    return "#{:02X}{:02X}{:02X}".format(*(int(v) for v in rgb))


def _color(layout: Mapping[str, Any], name: str) -> str:
    """Resolve a palette role name to ``#RRGGBB``."""
    return _hex(layout["palette"][name])


def font_face_css(fonts: Mapping[str, Any]) -> str:
    """Declare every resolved font file once, as ``@font-face``.

    Args:
        fonts: Role -> object with ``family`` and ``faces`` (style name
            -> file path), as the identity door resolved them.

    Returns:
        The ``@font-face`` rules; faces without a CSS meaning (the math
        face) are skipped.
    """
    seen: set[tuple[str, str]] = set()
    rules: list[str] = []
    for font in fonts.values():
        for name, path in font.faces.items():
            if name not in FACE_STYLES or (font.family, name) in seen:
                continue
            seen.add((font.family, name))
            weight, style = FACE_STYLES[name]
            rules.append(
                f'@font-face {{ font-family: "{font.family}"; '
                f"font-weight: {weight}; font-style: {style}; "
                f'src: url("{path.as_uri()}"); }}'
            )
    return "\n".join(rules)


def _role_css(fonts: Mapping[str, Any]) -> str:
    """Apply each role's family to the elements that role sets."""
    return "\n".join(
        f'{selector} {{ font-family: "{fonts[role].family}"; }}'
        for role, selector in _ROLE_SELECTORS.items()
    )


def _rule_css(rule: str, pt: float, color: str) -> str:
    """Return the declarations for a heading rule treatment."""
    if rule == "none":
        return ""
    line = f"{pt:g}pt solid {color}"
    if rule == "below":
        return f"border-bottom: {line}; padding-bottom: 2pt;"
    if rule == "above":
        return f"border-top: {line}; padding-top: 2pt;"
    if rule == "double_below":
        return (
            f"border-bottom: {pt * 2.5:g}pt double {color}; "
            "padding-bottom: 2pt;"
        )
    raise StructureError(f"unknown heading rule treatment {rule!r}")


def heading_css(layout: Mapping[str, Any]) -> str:
    """Draw the heading treatment: colour, weight, alignment, rule, number."""
    heads = layout["headings"]
    scale = layout["type_scale"]
    lines: list[str] = []
    for level in _LEVELS:
        spec = heads[level]
        lines.append(
            f"{level} {{ color: {_color(layout, spec['color'])}; "
            f"font-weight: {WEIGHTS[spec['weight']]}; "
            f"font-style: {spec['style']}; text-align: {spec['align']}; "
            f"font-size: {float(scale[level]['size_pt']):g}pt; "
            + _rule_css(
                spec["rule"],
                float(spec["rule_pt"]),
                _color(layout, spec["rule_color"]),
            )
            + " }"
        )
    if heads["numbering"]:
        lines.append("body { counter-reset: s1 s2; }")
        lines.append("h1 { counter-reset: s2; counter-increment: s1; }")
        lines.append("h2 { counter-increment: s2; }")
        lines.append('h1::before { content: counter(s1) ". "; }')
        lines.append(
            'h2::before { content: counter(s1) "." counter(s2) " "; }'
        )
    return "\n".join(lines)


def table_css(layout: Mapping[str, Any]) -> str:
    """Draw the table treatment: ruling, head style, stripes, rule weights."""
    spec = layout["tables"]
    pens = spec["rule_pt"]
    rule = _color(layout, "table_rule")
    ink = _color(layout, "ink")
    head_fill = _color(layout, "table_head_fill")
    head_ink = _color(layout, "table_head_ink")
    pad = spec["cell_pad_pt"]
    lines = [
        "table { border-collapse: collapse; "
        f"border-top: {pens['outer']:g}pt solid {ink}; "
        f"border-bottom: {pens['outer']:g}pt solid {ink}; }}",
        f"td, th {{ padding: {pad['y']:g}pt {pad['x']:g}pt; }}",
    ]
    ruling = spec["rules"]
    if ruling == "horizontal" or ruling == "booktabs":
        lines.append(
            f"tbody tr {{ border-bottom: {pens['inner']:g}pt solid {rule}; }}"
        )
    elif ruling == "grid":
        lines.append(f"td, th {{ border: {pens['inner']:g}pt solid {rule}; }}")
    else:
        raise StructureError(f"unknown table ruling {ruling!r}")
    weight = WEIGHTS[spec["head_weight"]]
    if spec["head_style"] == "fill":
        lines.append(
            f"th {{ background: {head_fill}; color: {head_ink}; "
            f"font-weight: {weight}; }}"
        )
    elif spec["head_style"] == "rule":
        lines.append(
            f"th {{ font-weight: {weight}; "
            f"border-bottom: {pens['head']:g}pt solid {ink}; }}"
        )
    else:
        raise StructureError(
            f"unknown table head style {spec['head_style']!r}"
        )
    if spec["stripe"]:
        lines.append(
            "tbody tr:nth-child(even) "
            f"{{ background: {_color(layout, 'table_stripe')}; }}"
        )
    return "\n".join(lines)


def callout_css(layout: Mapping[str, Any]) -> str:
    """Draw the callout treatment: bar, box or label, radius, fill."""
    spec = layout["callouts"]
    style = spec["style"]
    alpha = float(spec["fill_alpha"])
    lines: list[str] = []
    for kind, rgb in spec["colors"].items():
        colour = _hex(rgb)
        base = f".callout-{kind} {{ padding: 6pt 9pt; margin: 8pt 0; "
        fill = (
            f"background: color-mix(in srgb, {colour} "
            f"{alpha * 100:g}%, transparent); "
        )
        if style == "bar":
            body = f"border-left: {float(spec['bar_pt']):g}pt solid {colour}; "
        elif style == "box":
            body = (
                f"border: 1pt solid {colour}; "
                f"border-radius: {float(spec['radius_pt']):g}pt; "
            )
        elif style == "label":
            body = f"border-top: {float(spec['bar_pt']):g}pt solid {colour}; "
        else:
            raise StructureError(f"unknown callout style {style!r}")
        lines.append(base + fill + body + "}")
    return "\n".join(lines)


def structure_css(layout: Mapping[str, Any], fonts: Mapping[str, Any]) -> str:
    """Return the whole structural stylesheet of one identity.

    Args:
        layout: The validated layout mapping from the owner.
        fonts: Role -> resolved font files (``family`` and ``faces``).

    Returns:
        Fonts, then headings, tables and callouts, as one stylesheet.

    Raises:
        StructureError: When the layout declares a treatment this module
            cannot draw; it is refused rather than drawn as the default.
    """
    return "\n".join(
        (
            font_face_css(fonts),
            _role_css(fonts),
            heading_css(layout),
            table_css(layout),
            callout_css(layout),
        )
    )
