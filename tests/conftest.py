r"""Shared pytest fixtures.

``epy_papers`` is imported here -- before any test module -- so its
``_pin_system_icu()`` bootstrap runs ahead of every ``PySide6`` import.
Test files that import ``PySide6.QtWidgets`` at module level before
importing the package die with a DLL load error in conda environments
otherwise (conda's ``Library\\bin`` ICU shadows the Windows system ICU
that Qt links against); this mirrors epy_reports' conftest.py fix.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Force headless Qt before any QApplication is built (dialog/preview tests).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import epy_papers  # noqa: E402, F401 — must precede any PySide6 import (ICU pin)

_HERE = Path(__file__).parent

@pytest.fixture
def fixtures_dir() -> Path:
    """Return the test fixtures directory.

    The replication fixtures (``navarro_*.md`` / ``.bib``) live directly in
    ``tests/`` as siblings of ``test_replication.py``, their sole consumer
    (no ``tests/fixtures/`` folder — forbidden non-mirror layout).
    """
    return _HERE


@pytest.fixture(autouse=True)
def _temp_files_live_under_tmp_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Redirect every ``tempfile`` call of a test under its ``tmp_path``.

    The preview tab creates a scratch directory per window; left on the
    system temp folder, thousands of them filled the drive. Under
    ``tmp_path`` (itself under ``--basetemp``) nothing can outlive the run.
    """
    scratch = tmp_path / "_tempfile_root"
    scratch.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(scratch))
    yield scratch


@pytest.fixture(autouse=True)
def _no_real_modal(monkeypatch: pytest.MonkeyPatch):
    """No test may open a real message box: an unexpected one fails loudly.

    Offscreen Qt still runs a modal's event loop, and nothing ever clicks
    it, so a message box a test did not plan for blocks the run forever
    (the full run hung 14443 s inside ``_new_journal`` on a write error).
    Every static ``QMessageBox`` call raises instead, naming its text; a
    test that expects a modal records it with its own patch, applied after
    this one. Inert where Qt was never loaded.
    """
    if "PySide6.QtWidgets" not in sys.modules:
        yield
        return
    from PySide6.QtWidgets import QMessageBox  # noqa: PLC0415

    def _refuse(*args: object, **_kwargs: object):
        text = args[2] if len(args) > 2 else args  # noqa: PLR2004
        raise AssertionError(f"unexpected modal: {text}")

    for name in ("critical", "warning", "information", "question", "about"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(_refuse))
    yield


@pytest.fixture(autouse=True)
def _destroy_windows_after_each_test():
    """Destroy every window a test leaves behind.

    Closing a window hides it and keeps its widgets alive. Each new window
    restyles the whole application, so the cost of building one grows with
    every widget still alive: after a few hundred windows a single
    ``app.setStyle`` ran past the 15 minute test timeout.
    """
    yield
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent  # noqa: PLC0415
    from PySide6.QtWidgets import QApplication  # noqa: PLC0415

    if not isinstance(QCoreApplication.instance(), QApplication):
        return
    for widget in QApplication.topLevelWidgets():
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(scope="session", autouse=True)
def _qt_session_teardown():
    """Destroy the QApplication before interpreter shutdown.

    Test modules keep module-global ``QApplication`` instances alive until
    process exit; Qt's native teardown then races Python finalization and
    dies with an access violation (0xC0000005) after all tests have passed.
    Destroying the objects while the interpreter is still healthy avoids
    the crash. No-op when Qt was never loaded.

    The windows are destroyed through ``deleteLater`` plus an explicit
    delivery of the ``DeferredDelete`` events, never through
    ``shiboken6.delete``: a direct C++ ``delete`` of a window that owns a
    ``QWebEngineView`` runs the view's destructor outside the order the web
    engine needs (page before profile) and dies with an access violation,
    reproduced with one ``MarkdownWindow`` and nothing else. This is the
    same release ``epy_export``'s ``release_view`` performs. ``close()`` is
    not used either: it runs Python ``closeEvent`` handlers (e.g. the main
    window's confirm-on-close logic) against test state that is already
    torn down.
    """
    yield
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent  # noqa: PLC0415
    from PySide6.QtWidgets import QApplication  # noqa: PLC0415

    app = QApplication.instance()
    if app is None:
        return
    import shiboken6  # noqa: PLC0415

    for widget in QApplication.topLevelWidgets():
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    app.processEvents()
    shiboken6.delete(app)
    # The web engine is gone now, so the preview files it held open can be
    # removed: collecting the closed tabs runs their finalizers.
    import gc  # noqa: PLC0415

    gc.collect()


@pytest.fixture(autouse=True, scope="session")
def _never_open_a_browser():
    """No test may open a browser tab, whatever it passes for display.

    Plotly's ``fig.show()`` outside a notebook does not draw anything locally:
    it starts an ephemeral HTTP server on 127.0.0.1, points the default
    browser at it, and blocks until that one request arrives. A test run that
    opens tabs is a test run nobody can leave unattended.

    Installed in EVERY repo rather than only where a scan found display calls.
    Going by scan is what let the tabs come back twice: a regex missed six
    repos because it could not cross a line end, and the AST scan that
    replaced it still only sees a display keyword passed as a literal ``True``
    -- one passed positionally, through a variable or from a parametrize list
    is invisible to both. The fixture is inert where nothing displays, so
    predicting which repos need it buys nothing and costs a recurrence.

    The branch under test still executes and still counts as covered; it just
    cannot reach a browser. This is the half the housekeeper's Rule 14 audits
    cannot see -- they read library ``src/``, and this lives in ``tests/``.
    """
    try:
        import plotly.graph_objects as go
    except ImportError:
        yield
        return

    original = go.Figure.show
    go.Figure.show = lambda self, *args, **kwargs: None
    try:
        yield
    finally:
        go.Figure.show = original
