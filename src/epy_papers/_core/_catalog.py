"""Journal catalogue: bundled + user journal profiles.

Moved out of the package facade (which is a wrap): the catalogue and its
typed view are domain logic, not re-exports.
"""

from __future__ import annotations

import os
import warnings
from pathlib import Path
from typing import Any

from epy_kepygit.epy_suite_connect import (
    ConfigStore,
        read_epyson,
    write_epyson,
)

_CONFIG = Path(__file__).resolve().parents[1] / "_config"
_STORE = ConfigStore("epy_papers", _CONFIG)
_BUNDLED = _CONFIG / "_catalogs" / "journals.epyson"


def user_journals_path() -> Path:
    """Return the writable catalog where user-added journals are stored.

    Defaults to ``~/.epy_papers/journals.epyson``; override with the
    ``EPY_PAPERS_USER_JOURNALS`` environment variable. User journals persist
    across app updates and merge on top of the bundled catalog.
    """
    override = os.environ.get("EPY_PAPERS_USER_JOURNALS")
    if override:
        return Path(override)
    return Path.home() / ".epy_papers" / "journals.epyson"


def load_user_journals() -> dict[str, dict[str, Any]]:
    """Return user-added journal profiles (empty dict if none).

    When the catalog file exists but cannot be read or parsed, a
    ``UserWarning`` is emitted and an empty dict is returned so the bundled
    journals remain usable.  Callers that need to distinguish "no user
    journals" from "catalog corrupted" should catch the warning via
    ``warnings.catch_warnings`` or check the file directly.
    """
    path = user_journals_path()
    if not path.is_file():
        return {}
    try:
        data = read_epyson(path)
    except (ValueError, OSError) as exc:
        warnings.warn(
            f"User journal catalog at {path} could not be read and will be "
            f"ignored: {exc}",
            UserWarning,
            stacklevel=2,
        )
        return {}
    return {k: v for k, v in data.items() if not k.startswith("_")}


def load_journals() -> dict[str, dict[str, Any]]:
    """Return the full journal catalog (bundled + user), id -> profile dict.

    User journals (see :func:`add_journal`) extend and override the bundled
    catalog, so a user can add new venues or tweak an existing profile without
    touching the shipped data.
    """
    data = _STORE.read_file(_BUNDLED)
    catalog = {
        k: v
        for k, v in data.items()
        if not k.startswith("_") and k != "catalog_id"
    }
    catalog.update(load_user_journals())
    return catalog


def add_journal(journal_id: str, profile: dict[str, Any]) -> Path:
    """Add or update a user journal profile; return the catalog path.

    The profile is written to the user catalog (see
    :func:`user_journals_path`) and immediately available from
    :func:`load_journals` / :func:`available_journals`.
    """
    journal_id = str(journal_id).strip()
    if not journal_id:
        raise ValueError("journal_id must be a non-empty string")
    path = user_journals_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    current: dict[str, Any] = {}
    if path.is_file():
        try:
            current = read_epyson(path)
        except (ValueError, OSError) as exc:
            warnings.warn(
                f"User journal catalog at {path} is unreadable; existing "
                f"entries will be lost when the new journal is written: {exc}",
                UserWarning,
                stacklevel=2,
            )
            current = {}
    current[journal_id] = dict(profile)
    return write_epyson(path, current)


def remove_user_journal(journal_id: str) -> bool:
    """Delete a user journal profile; return ``True`` if one was removed.

    Raises ``OSError`` or ``ValueError`` when the catalog file
    exists but cannot be read or parsed, so callers can distinguish between
    "journal not in catalog" (``False`` return) and "catalog is unreadable"
    (exception).
    """
    path = user_journals_path()
    if not path.is_file():
        return False
    current = read_epyson(path)
    if journal_id not in current:
        return False
    del current[journal_id]
    write_epyson(path, current)
    return True


def available_journals() -> list[tuple[str, str]]:
    """Return ``(id, display name)`` for every journal in the catalog."""
    return [
        (jid, prof.get("name", jid))
        for jid, prof in load_journals().items()
    ]


def journal_profile(journal_id: str) -> dict[str, Any]:
    """Return one journal's raw profile dict (raises KeyError if unknown)."""
    return load_journals()[journal_id]


class JournalProfile:
    """A typed view over one journal's submission requirements."""

    def __init__(self, journal_id: str, data: dict[str, Any]) -> None:
        """Wrap the raw catalog record for ``journal_id``."""
        self.id = journal_id
        self._d = data

    def __getattr__(self, name: str) -> Any:
        """Expose profile fields as attributes (e.g. ``profile.columns``)."""
        try:
            return self._d[name]
        except KeyError as exc:  # pragma: no cover - attribute miss
            raise AttributeError(name) from exc

    @property
    def name(self) -> str:
        """Human-readable journal name."""
        return self._d.get("name", self.id)

    def get(self, key: str, default: Any = None) -> Any:
        """Dict-style access with a default."""
        return self._d.get(key, default)
