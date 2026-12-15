"""Canonical reader and writer of user-saved theme ``.epyson`` files.

The bundled identities are not read here: ePy Docs owns them and they
arrive through the docs bridge. Business logic (Theme construction,
color math, Qt styling) lives in ``epy_papers._core._epyson``.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def read_user_theme_json(path: Path) -> dict[str, Any]:
    """Load and parse a user theme ``.epyson`` file from disk.

    Args:
        path: Path to the user theme file.

    Returns:
        Parsed JSON content.

    Raises:
        OSError: If ``path`` cannot be read.
        json.JSONDecodeError: If ``path`` does not contain valid JSON.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def write_user_theme_json(path: Path, payload: dict[str, Any]) -> None:
    """Serialize ``payload`` as pretty JSON and write it to ``path``."""
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def list_user_theme_files(directory: Path) -> list[Path]:
    """Return user theme ``.epyson`` file paths under ``directory``.

    Returns an empty list (not an error) when ``directory`` does not
    exist yet -- "no user themes saved" is a genuinely optional state,
    unlike a missing bundled asset.
    """
    if not directory.is_dir():
        return []
    return sorted(directory.glob("*.epyson"))
