"""epy_papers.epy_suite_connect — ePy Suite interoperability bridge.

epy_papers is the manuscript-to-journal manuscript library (one source,
journal-compliant drafts for 50 journals). This package is the ONLY
cross-suite interconnection point for epy_papers.

App-GUI family (shared toolkit with epy_reports / epy_slides / epy_draft). It
currently exposes the suite identity contract (``get_suite_info``) and hosts
the suite registry manifest.

Importing epy_papers never pulls an optional engine in. The bridges under
``_adapters`` are the only modules that reach one, and they do it through
``epy_export``, which answers whether it can be reached at all before
anything is loaded. The kepy version history is ``epy_export``'s own: the
five functions below are the names it publishes on its door, offered here
under the names the studio already calls.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

from epy_export.epy_suite_connect import kepy_content as content
from epy_export.epy_suite_connect import kepy_diff as diff
from epy_export.epy_suite_connect import kepy_restore as restore
from epy_export.epy_suite_connect import kepy_version_diff as version_diff
from epy_export.epy_suite_connect import kepy_versions as versions

from ._studio_hooks import (
    StudioManifest,
    launch_hint,
    manifest,
    register,
    unregister,
)

SHIPPED_FIXES: tuple[dict[str, str], ...] = (
    {
        "module": "epy_papers._design._widgets.app",
        "literal": "AUTOSAVE_INTERVAL_MS",
    },
    {
        "module": "epy_papers._design._widgets.app",
        "literal": "_run_off_thread",
    },
    {"module": "epy_papers._design._widgets.tab", "literal": ")-(\\d+)[^}"},
)
"""Build probes for the frozen application: each module ships with its literal.

epy_studio reads these rows from the door, so it names no private module of
epy_papers.
"""

__all__ = [
    "available_journals",
    "content",
    "diff",
    "get_suite_info",
    "launch_hint",
    "manifest",
    "Paper",
    "register",
    "restore",
    "SHIPPED_FIXES",
    "StudioManifest",
    "unregister",
    "version_diff",
    "versions",
]

if TYPE_CHECKING:
    from epy_papers._core._catalog import available_journals
    from epy_papers.paper import Paper

_LAZY = {
    "Paper": "epy_papers.paper",
    "available_journals": "epy_papers._core._catalog",
}


def __getattr__(name: str) -> object:
    """Publish the library's public entry points on the door, lazily.

    The classes are imported on first access, so importing the door stays
    free of Qt and of the heavy modules behind them.
    """
    module = _LAZY.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(module), name)


def get_suite_info() -> dict:
    """Return package metadata for the cross-suite registry."""
    import epy_papers as _pkg

    return {
        "pkg": "epy_papers",
        "version": getattr(_pkg, "__version__", "0.0.0"),
        "author": getattr(_pkg, "__author__", ""),
    }
