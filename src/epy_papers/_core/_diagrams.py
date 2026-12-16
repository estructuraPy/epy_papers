"""Diagram fences of a manuscript, drawn by the one owner of the vocabulary.

``epy_docs`` owns the diagram kinds, their source syntax, their es/en names
and the drawing; ``epy_export`` finds the fences and asks the owner to draw
them. This module only decides which identity the drawing is themed with
and when the owner is asked at all: a machine without ePy Docs has no
diagram vocabulary, so a fence is left as the code block it is there.
"""

from __future__ import annotations

from pathlib import Path

from epy_export.epy_suite_connect import (
    diagram_image_owner,
    diagram_owner,
    expand_diagram_blocks,
    expand_diagram_blocks_as_images,
    find_diagram_blocks,
    identity_ids,
)

from epy_papers.epy_suite_connect._adapters.docs_bridge import (
    epy_docs_available,
)

DEFAULT_IDENTITY = "corporate"
"""The identity a diagram is drawn with until a theme is applied."""

_active = DEFAULT_IDENTITY


def set_identity(theme_id: str) -> None:
    """Remember the theme in force as the identity diagrams are drawn with.

    A custom theme carries no identity of its own, so it keeps the default.
    """
    global _active
    _active = theme_id if theme_id in identity_ids() else DEFAULT_IDENTITY


def diagram_identity() -> str:
    """Return the identity a diagram is drawn with."""
    return _active


def expand(markdown: str, language: str) -> str:
    """Replace every diagram fence by the owner's raw-HTML fence.

    For the Pandoc HTML paths, which pass the raw fence through.

    Args:
        markdown: The manuscript Markdown.
        language: ``"es"`` or ``"en"``, the language of the drawing's text.

    Returns:
        The Markdown with each diagram fence expanded; unchanged when ePy
        Docs is not available on this machine.

    Raises:
        DiagramError: Naming the line and kind of a fence the owner rejects.
    """
    if not epy_docs_available():
        return markdown
    return expand_diagram_blocks(
        markdown, diagram_owner(), diagram_identity(), language
    )


def inline_html(markdown: str, language: str) -> str:
    """Replace every diagram fence by the owner's HTML, as plain HTML.

    For the in-process Markdown preview, which would show a raw-HTML fence
    as code: the figure goes in as a block of its own.

    Args:
        markdown: The manuscript Markdown.
        language: ``"es"`` or ``"en"``, the language of the drawing's text.

    Returns:
        The Markdown with each diagram fence replaced by its figure;
        unchanged when ePy Docs is not available on this machine.

    Raises:
        DiagramError: Naming the line and kind of a fence the owner rejects.
    """
    if not epy_docs_available():
        return markdown
    owner = diagram_owner()
    identity = diagram_identity()
    out: list[str] = []
    cursor = 0
    for block in find_diagram_blocks(markdown, owner.diagram_kinds()):
        owner.diagram_validate(block.kind, block.source)
        html = owner.diagram_html(
            block.kind, block.source, identity, language
        )
        out.append(markdown[cursor : block.start])
        out.append(f"\n{html}\n\n")
        cursor = block.end
    out.append(markdown[cursor:])
    return "".join(out)


def expand_images(markdown: str, language: str, folder: Path) -> str:
    """Replace every diagram fence by an image link to a file in ``folder``.

    For the routes that carry no HTML (Word, LaTeX source and the PDF built
    from it): a fence would otherwise stay as the code block it is.

    Args:
        markdown: The manuscript Markdown.
        language: ``"es"`` or ``"en"``, the language of the drawing's text.
        folder: An existing folder where the images are written.

    Returns:
        The Markdown with each diagram fence an image link; unchanged when
        ePy Docs is not available on this machine.

    Raises:
        DiagramError: Naming the line and kind of a fence the owner rejects.
    """
    if not epy_docs_available():
        return markdown
    return expand_diagram_blocks_as_images(
        markdown, diagram_image_owner(), diagram_identity(), language, folder
    )
