"""Capture the epy_papers user-manual screenshots.

Renders the real Fluent-styled UI (main window + the dialogs the manual
walks through) to PNGs under
``src/epy_papers/_config/_media/`` so the bundled
``welcome.md`` / ``welcome_es.md`` manuals show the actual program.

Run it headlessly::

    QT_QPA_PLATFORM=offscreen python \
        src/epy_papers/epy_suite_connect/_packaging/capture_screenshots.py

It writes both the English files (``editor.png`` …) and the Spanish
variants (``editor_es.png`` …) by toggling the live UI language.
"""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path

# The native Windows platform is used on purpose: the ``offscreen`` plugin
# ships an empty font database on Windows and renders every Qt-native glyph
# as .notdef tofu. ``WA_DontShowOnScreen`` (set in ``grab_widget``) keeps the
# windows off the desktop while still laying them out for ``grab()``.
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
os.environ.setdefault("QT_SCALE_FACTOR", "2")
os.environ.setdefault(
    "QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu"
)

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "src"))

from epy_export import pin_system_icu  # noqa: E402

pin_system_icu()

from PySide6.QtCore import (  # noqa: E402
    QElapsedTimer,
    QEventLoop,
    Qt,
    QTimer,
)
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from epy_papers._core import _i18n as i18n  # noqa: E402
from epy_papers._core import _themes as themes  # noqa: E402
from epy_papers._design._ui.design_block_dialog import DesignBlockDialog  # noqa: E402
from epy_papers._design._ui.appearance_dialog import (
    AppearanceDialog,  # noqa: E402
)
from epy_papers._design._ui.app import PaperWindow  # noqa: E402

OUT = (
    REPO_ROOT / "src" / "epy_papers" / "_config" / "_media"
)

# A compact manuscript that exercises the front matter, a citation, an
# equation and a table so the editor screenshot shows representative
# journal Markdown next to its live preview.
DEMO_PAPER = """\
---
title:
  en: "Wind-Induced Response of Slender Towers"
  es: "Respuesta al viento de torres esbeltas"
authors:
  - name: Angel Navarro-Mora
    affiliation: ANM Ingeniería, Cartago, Costa Rica
    email: name@example.com
    orcid: 0000-0002-0539-7014
    corresponding: true
abstract:
  en: "For a slender tower the wind, not gravity, governs the lateral
    design. This note summarizes the dynamic-pressure argument and its
    consequences for the bracing system."
  es: "En una torre esbelta el viento, no la gravedad, gobierna el diseño
    lateral. Esta nota resume el argumento de la presión dinámica y sus
    consecuencias para el sistema de arriostramiento."
keywords:
  en: [wind, slender towers, lateral design, bracing]
  es: [viento, torres esbeltas, diseño lateral, arriostramiento]
bibliography: refs.bib
---

# Introduction

Tall, slender towers are governed by wind rather than gravity
[@newmark1982]. The dynamic pressure the wind exerts on the facade scales
with the square of its speed,

$$ q = \\tfrac{1}{2}\\,\\rho\\,V^{2} $$

so gusts, not self-weight, size the lateral system.

| Property      | Value   |
| ------------- | ------- |
| Height        | 443 m   |
| Floors        | 102     |
| Steel frame   | 57,000 t|
"""


def pump(app: QApplication, ms: int) -> None:
    """Spin the event loop for ``ms`` so async painting/rendering settles."""
    timer = QElapsedTimer()
    timer.start()
    while timer.elapsed() < ms:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)


def grab_widget(app: QApplication, widget, path: Path, settle: int) -> None:
    """Lay a widget out offscreen, let it settle, then save a grab."""
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    widget.show()
    pump(app, settle)
    pix = widget.grab()
    path.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(path))
    size = path.stat().st_size if path.exists() else 0
    print(f"  {path.name:32s} {pix.width()}x{pix.height()}  {size:,} B")


def capture_dialogs(app: QApplication, win: PaperWindow, suffix: str) -> None:
    """Capture every manual dialog for the active language."""
    specs = [
        ("dlg_design_block", lambda: DesignBlockDialog(win), None),
        (
            "dlg_theme_gallery",
            lambda: AppearanceDialog(
                win,
                identity_id="corporate",
                format_id=win._page_format,
                journal_name=None,
                language=i18n.current_language(),
            ),
            (1040, 620),
        ),
    ]
    for stem, factory, size in specs:
        dlg: QDialog = factory()
        dlg.setModal(False)
        if size is not None:
            dlg.resize(*size)
        grab_widget(app, dlg, OUT / f"{stem}{suffix}.png", settle=250)
        dlg.close()
        dlg.deleteLater()
        pump(app, 50)


def capture_language(app: QApplication, win: PaperWindow, suffix: str) -> None:
    """Capture the editor and dialogs for whichever language is active."""
    # Refresh the validation dock so it reflects the loaded demo paper
    # (and the active language) rather than the empty initial state.
    with contextlib.suppress(Exception):
        win._run_validation()
    pump(app, 500)
    grab_widget(app, win, OUT / f"editor{suffix}.png", settle=1500)
    capture_dialogs(app, win, suffix)


def main() -> int:
    """Boot the app offscreen and capture every manual screenshot."""
    app: QApplication
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        app = instance
    elif instance is None:  # pragma: no cover - a second QApplication aborts
        # Unreachable under pytest, and not merely awkward: the suite builds a
        # QApplication before any test reaches here, Qt allows exactly one per
        # process, and constructing a second raises at the shiboken layer
        # ("Please destroy the QApplication singleton before creating a new
        # QApplication instance"). Faking instance() as None to reach this line
        # would take the whole session down with it.
        app = QApplication(sys.argv)
    else:
        raise SystemExit(
            "capture_screenshots needs a QApplication; a bare "
            "QCoreApplication cannot style or own the widgets."
        )
    theme = themes.get("corporate")
    themes.apply_palette(app, theme)
    app.setStyleSheet(themes.qss_for(theme))

    win = PaperWindow()
    win.resize(1280, 800)
    win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    tab = win._current_tab()
    if tab is not None:
        tab.set_initial_text(DEMO_PAPER, path=None)
    win.show()
    # Let the Pandoc-driven preview paint before the first grab.
    pump(app, 3500)

    print("English:")
    capture_language(app, win, "")

    print("Spanish:")
    i18n.set_language("es")
    pump(app, 300)
    capture_language(app, win, "_es")

    QTimer.singleShot(0, app.quit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
