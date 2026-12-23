from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

#: Where a packaging tool sits under the repository root. ``parents[4]`` of a
#: file here lands on the temporary root rather than on the real repository.
_DEPTH = ("src", "epy_papers", "epy_suite_connect", "_installers")


@pytest.fixture
def fake_tool_path(tmp_path: Path) -> Callable[[str], Path]:
    """Return a path for a tool under a repository-shaped temporary root."""

    def _path(filename: str) -> Path:
        target = tmp_path.joinpath(*_DEPTH, filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    return _path


@pytest.fixture
def run_as_main() -> Callable[[ModuleType, Path], None]:
    """Execute a tool's real source as ``__main__`` with a redirected path.

    The source is compiled under its REAL path (so coverage attributes the
    lines to the file) and executed with ``__file__`` set to the fake path,
    so every output location the tool derives from ``__file__`` resolves
    under the temporary root and nothing in the repository is touched.
    """

    def _run(module: ModuleType, fake_file: Path) -> None:
        assert module.__file__ is not None
        real = Path(module.__file__)
        code = compile(real.read_text(encoding="utf-8"), str(real), "exec")
        exec(code, {"__name__": "__main__", "__file__": str(fake_file)})

    return _run
