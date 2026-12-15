"""Bridge module between epy_papers and the optional epy_docs package.

Independence contract
---------------------
This is the **only** module in epy_papers that may reference
``epy_docs``, and it does not reach it directly: ``epy_export`` owns the
engine catalogue, the availability route and the render, and this module
is the thin layer that speaks this application's vocabulary to it.

What it produces, and why it is a second option rather than a better
one. This editor's own engine builds a manuscript in a NAMED JOURNAL's
shape -- its class file, its citation style, its geometry. ePy Docs
builds the house document instead, with the corporate cover and the
legal note. Neither is a substitute for the other, which is exactly why
both are offered.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from epy_export import (
    DOCUMENT_TYPES,
    EngineUnavailableError,
    RenderOptions,
    appearances,
    available,
    load_backend,
    render,
)

ENGINE_ID = "docs"
"""The engine this bridge speaks for, as the shared catalogue names it."""

IDENTITY_DOOR = "epy_docs.epy_suite_connect"
"""The door through which ePy Docs publishes identities and page formats."""

STANDARD_FORMAT = "standard"
"""Id of the ordinary page: the one with no composition."""

# One condition, one name, matching the rest of the family: a caller
# cannot know which of two unrelated exception types to catch, so it
# catches one and the other escapes into a dialog unhandled.
BridgeUnavailableError = EngineUnavailableError


def epy_docs_available() -> bool:
    """Return whether this machine can render through epy_docs.

    Asks the shared route, which answers about the MACHINE rather than
    about this process's import path: inside the frozen bundle the
    engine can never be imported, and ePy Studio publishes the
    interpreter that carries it.

    Returns:
        Whether the engine can be reached. Nothing is imported and no
        subprocess is started, so this stays cheap enough to build a
        menu with.
    """
    return available(ENGINE_ID)


def list_layouts() -> list[str]:
    """Return the layout names this family publishes.

    Returns:
        The nine names, in the family's own order.
    """
    return list(appearances())


@dataclass(frozen=True)
class FontFiles:
    """The files of one font role, as the identity door resolved them.

    Attributes:
        family: CSS family name of the role's font.
        faces: Catalogue style (``regular``, ``bold``, ``italic``,
            ``bold_italic``) to the verified font file.
    """

    family: str
    faces: Mapping[str, Path]


@dataclass(frozen=True)
class LayoutIdentity:
    """One identity as its owner publishes it: layout and resolved fonts.

    Attributes:
        layout_id: The identity id.
        layout: The validated, frozen layout mapping.
        fonts: Font role to its resolved files.
    """

    layout_id: str
    layout: Mapping[str, Any]
    fonts: Mapping[str, FontFiles]


def load_identity(layout_id: str) -> LayoutIdentity:
    """Read one identity from ePy Docs, the only owner of the layouts.

    Args:
        layout_id: An id from :func:`list_layouts`.

    Returns:
        The identity, with every font role resolved to catalogue files.

    Raises:
        BridgeUnavailableError: Naming what is missing, when ePy Docs
            cannot be reached.
    """
    door = load_backend(
        IDENTITY_DOOR, why="read the paper identity (layout and fonts)"
    )
    layout = door.load_layout(layout_id)
    resolved = door.resolve_fonts(layout)
    fonts = {
        role: FontFiles(family=font.family, faces=dict(font.faces))
        for role, font in resolved.roles.items()
    }
    return LayoutIdentity(layout_id=layout_id, layout=layout, fonts=fonts)


def list_page_formats() -> list[str]:
    """Return the page formats ePy Docs publishes, standard page first.

    A page format is a document profile that carries a composition
    (``comic``, ``letter``, ``magazine``, ``memo``, ``quotation``); the
    ordinary page is :data:`STANDARD_FORMAT`.

    Returns:
        The ids, in the owner's order.

    Raises:
        BridgeUnavailableError: When ePy Docs cannot be reached.
    """
    door = load_backend(
        IDENTITY_DOOR, why="list the page formats (compositions)"
    )
    composed = [
        profile_id
        for profile_id in door.list_document_profile_ids()
        if "composition" in door.load_document_profile(profile_id)
    ]
    return [STANDARD_FORMAT, *composed]


def page_format_mode(format_id: str) -> str:
    """Return the composition mode (``flow``, ``panels``, ``form``).

    Args:
        format_id: An id from :func:`list_page_formats`.

    Returns:
        The mode, or ``"page"`` for the standard page.

    Raises:
        BridgeUnavailableError: When ePy Docs cannot be reached.
    """
    if format_id == STANDARD_FORMAT:
        return "page"
    door = load_backend(
        IDENTITY_DOOR, why="read the page format (composition)"
    )
    profile = door.load_document_profile(format_id)
    return str(profile["composition"]["mode"])


def list_document_types() -> list[str]:
    """Return the document kinds the generic writer can build.

    Returns:
        The kinds, in the family's own order.
    """
    return list(DOCUMENT_TYPES)


def render_document(
    source_path: Path,
    layout: str,
    document_type: str,
    output_dir: Path,
    pdf: bool,
    html: bool,
    docx: bool = False,
) -> list[Path]:
    """Render ``source_path`` through epy_docs and return what it made.

    Args:
        source_path: Absolute path to the manuscript source.
        layout: Layout name as returned by :func:`list_layouts`.
        document_type: Document kind as returned by
            :func:`list_document_types`.
        output_dir: Directory for the output; created when absent.
        pdf: When ``True``, request PDF output.
        html: When ``True``, request HTML output.
        docx: When ``True``, request Word (.docx) output.

    Returns:
        One path per format produced. Each is checked to exist before
        this returns: the engine reports success and writes nothing when
        Quarto is missing, so its own answer is not evidence.

    Raises:
        BridgeUnavailableError: When the engine cannot be reached.
        RenderFailedError: When it ran and produced nothing sound.
        ValueError: When no format was asked for, or the layout or the
            document kind is not one the family publishes.

    Note:
        No journal profile travels with this. It is read by ePy Papers
        alone, and the dispatcher refuses an option meant for another
        engine BY NAME rather than dropping it -- so asking the generic
        writer for a journal's shape says so instead of quietly
        returning the house document.

        ``source_kind`` is ``"markdown"``: a manuscript is Markdown with
        front matter, not a Quarto document with executable cells.
        Declared rather than guessed from the suffix, because the two
        entry points are different methods on the writer.
    """
    if not epy_docs_available():
        # Said here rather than left to the dispatcher. Its message is
        # right for a caller ("install it, or choose another engine")
        # and wrong for a reader: this engine is not something you
        # install, it is something you buy.
        raise BridgeUnavailableError(
            "ePy Docs is not available on this machine. It is a "
            "commercial add-on by ANM Ingenieria: "
            "https://www.anmingenieria.com/"
        )
    formats = [
        name
        for name, wanted in (("pdf", pdf), ("html", html), ("docx", docx))
        if wanted
    ]
    return render(
        source_path,
        output_dir,
        engine_id=ENGINE_ID,
        formats=formats,
        options=RenderOptions(
            appearance=layout,
            document_type=document_type,
            source_kind="markdown",
        ),
    )
