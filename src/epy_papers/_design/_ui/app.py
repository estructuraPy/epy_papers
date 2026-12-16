"""epy_papers GUI: multi-tab paper authoring editor."""

from __future__ import annotations

import argparse
import importlib.resources
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

from epy_export import ORGANIZATION, apply_chrome
from epy_export.epy_suite_connect import (
    AppHeader,
    DiagramError,
    FileAssociation,
    HandoffError,
    WorkflowGuide,
    file_association,
    identity_ids,
    install_header,
    open_app,
)
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QIcon,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDockWidget,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from epy_papers._core import _i18n as i18n

# epy_papers bundles its own copy of the suite theme system, so the app keeps
# the same Fluent/WinUI appearance as epy_reports / epy_slides regardless of
# whether the sibling apps are installed alongside it.
from epy_papers._core import _themes as _themes
from epy_papers._core._themes_base import Theme
from epy_papers._design._ui.about_dialog import _load_branding_pixmap
from epy_papers.epy_suite_connect._adapters.docs_bridge import (
    DEFAULT_PAGE_FORMAT,
    applicable_page_formats,
)
from epy_papers.epy_suite_connect._adapters.docs_bridge import (
    epy_docs_available as docs_available,
)

APP_NAME = "epy_papers"

FILE_ASSOCIATION = FileAssociation(
    app_name=APP_NAME,
    display_name=APP_NAME,
    description="Academic manuscript editor with journal templates.",
    extensions=(".md", ".markdown"),
    ext_description="Markdown Document",
    launch_module="epy_papers",
)
"""What this app registers for Markdown manuscripts."""

SUPPORTED_EXTENSIONS = {".md", ".markdown", ".qmd"}

_GUIDE_STEPS = (
    ("Document", "Create or open a manuscript."),
    ("Write", "Write the paper; its preview updates on the right."),
    ("Journal", "Choose the journal profile the manuscript follows."),
    ("Review", "Run the validation and read its findings."),
    ("Export", "Export the manuscript to PDF, DOCX or LaTeX."),
)
_GUIDE_STAGES = ((0, "Start"), (1, "Write"), (2, "Journal"), (4, "Export"))

FILE_FILTER = "Markdown / Quarto paper (*.md *.markdown *.qmd);;All files (*)"

# Autosave cadence: one repeating timer on the window, not per tab, so
# an idle app costs one wake-up. Kept next to the family's other
# cadences (RENDER_DEBOUNCE_MS in _ui/tab.py).
AUTOSAVE_INTERVAL_MS = 30_000


def _load_manual_text(filename: str = "welcome.md") -> str:
    """Load a bundled manual document and resolve its image placeholders.

    The manual ships as Markdown under ``_config/_templates/`` so it can be
    edited freely. ``__EPY_LOGO__`` and ``__SHOT_*__`` are replaced
    with ``file://`` URIs to bundled images so they render even though the
    tab has no file path. The Spanish manual (``*_es``) resolves the
    ``*_es.png`` screenshot variants.

    Raises:
        FileNotFoundError: the manual or one of its images is not bundled;
            the message names the missing file. A manual with a hole in it
            is a broken install, never a document to show.
    """
    text = (
        importlib.resources.files("epy_papers._config._templates")
        .joinpath(filename)
        .read_text(encoding="utf-8")
    )
    is_es = Path(filename).stem.endswith("_es")
    media = importlib.resources.files("epy_papers._config._media")
    for placeholder, (is_shot, name) in _MANUAL_IMAGES.items():
        if is_es and is_shot:
            stem, _, ext = name.rpartition(".")
            name = f"{stem}_es.{ext}"
        image = media.joinpath(name)
        if not image.is_file():
            raise FileNotFoundError(
                f"manual {filename} needs the bundled image {name}, which "
                f"is missing from epy_papers/_config/_media"
            )
        text = text.replace(placeholder, Path(str(image)).resolve().as_uri())
    return text


#: Manual placeholder -> (is a screenshot with a Spanish twin, file name).
_MANUAL_IMAGES = {
    "__EPY_LOGO__": (False, "epy_papers.png"),
    "__SHOT_EDITOR__": (True, "editor.png"),
    "__SHOT_DESIGN_BLOCK__": (True, "dlg_design_block.png"),
    "__SHOT_THEME_GALLERY__": (True, "dlg_theme_gallery.png"),
}


def demo_paper_path() -> Path:
    """Materialize the bundled demo paper and return its writable path."""
    name = "demo_es.md" if i18n.current_language() == "es" else "demo.md"
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    target = root / "ePy Suite" / "demo" / "epy_papers" / name
    if target.is_file():
        return target
    text = (
        importlib.resources.files("epy_papers._config._templates")
        .joinpath(name)
        .read_text(encoding="utf-8")
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


WELCOME_TEXT = _load_manual_text("welcome.md")


class PaperWindow(QMainWindow):
    """Main window: holds a tab bar with one PaperTab per file."""

    def __init__(self) -> None:
        """Build the tab widget, toolbar, validation dock, welcome tab."""
        super().__init__()
        self.header: AppHeader | None = None
        self.setWindowTitle(APP_NAME)
        self.resize(1300, 840)

        logo_pix = _load_branding_pixmap("epy_papers.png")
        self.setWindowIcon(QIcon(logo_pix))

        self._settings = QSettings(ORGANIZATION, "epy_papers")

        # Autosave never writes on top of an export: every export raises
        # this counter on entry and lowers it in a ``finally`` -- including
        # the TinyTeX offer, whose progress dialog runs a nested event loop
        # in which the timer below can fire.
        self._exports_in_flight = 0
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(AUTOSAVE_INTERVAL_MS)
        self._autosave_timer.timeout.connect(self._autosave_current)

        # Lazy import to avoid Qt initialisation order issues.
        from epy_papers._design._ui.tab import PaperTab  # noqa: PLC0415

        self._PaperTab = PaperTab

        self.tabs = QTabWidget(self)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self._close_tab_at)
        self.tabs.currentChanged.connect(self._on_current_changed)
        self.setCentralWidget(self.tabs)

        self.guide = WorkflowGuide(
            _GUIDE_STEPS,
            _GUIDE_STAGES,
            self._go_to_guide_step,
            translate=i18n.tr,
            on_language_changed=i18n.on_language_changed,
            subtitle="Follow the manuscript from source to export.",
        )
        guide_dock = QDockWidget()
        guide_dock.setWindowTitle(i18n.tr("Step by step"))
        i18n.on_language_changed(
            lambda: guide_dock.setWindowTitle(
                i18n.tr("Step by step")
            )
        )
        guide_dock.setObjectName("guide")
        guide_dock.setMinimumWidth(330)
        guide_dock.setWidget(self.guide)
        self.guide_dock = guide_dock
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, guide_dock)
        self.guide.collapse_requested.connect(guide_dock.hide)

        self.setStatusBar(QStatusBar(self))

        self._build_actions()
        self._build_menu()
        self._build_toolbar()
        self.menuBar().hide()

        self._build_validation_dock()

        self.setAcceptDrops(True)

        # Optionally apply epy_reports theme
        self._current_theme = _themes.get(None)
        saved_theme = str(
            self._settings.value("theme_default", "")
            or self._settings.value(
                "theme", _themes.DEFAULT_THEME_ID
            )
        )
        self._apply_theme(saved_theme, persist=False)
        saved_format = str(
            self._settings.value("page_format", DEFAULT_PAGE_FORMAT)
        )
        self._apply_page_format(
            saved_format
            if saved_format in applicable_page_formats()
            else DEFAULT_PAGE_FORMAT,
            persist=False,
        )

        # Autosave: off by default, the choice persists. ``setChecked``
        # does not emit ``triggered``, so restoring it here neither
        # re-persists the value nor goes through the toggle slot.
        autosave_on = (
            str(self._settings.value("autosave", "false")) == "true"
        )
        self.act_autosave.setChecked(autosave_on)
        if autosave_on:
            self._autosave_timer.start()

        # Internationalization
        self._capture_i18n()
        i18n.on_language_changed(self._retranslate_ui)
        saved_lang = str(self._settings.value("language", "en"))
        if saved_lang in i18n.LANGUAGES and saved_lang != "en":
            i18n.set_language(saved_lang)
        self._sync_language_menu()

        self._open_welcome_tab()
        self._build_assistant()

    # -------------------------------------------- actions / menus

    def _build_actions(self) -> None:
        """Create all QActions used by the menus and toolbar."""
        self.act_new = QAction("New", self)
        self.act_new.setShortcut(QKeySequence.StandardKey.New)
        self.act_new.triggered.connect(self._new_tab)

        self.act_open = QAction("Open...", self)
        self.act_open.setShortcut(QKeySequence.StandardKey.Open)
        self.act_open.triggered.connect(self._open_dialog)

        self.act_save = QAction("Save", self)
        self.act_save.setShortcut(QKeySequence.StandardKey.Save)
        self.act_save.triggered.connect(self._save_current)

        self.act_save_as = QAction("Save As...", self)
        self.act_save_as.setShortcut(QKeySequence.StandardKey.SaveAs)
        self.act_save_as.triggered.connect(self._save_current_as)

        self.act_reload = QAction("Reload", self)
        self.act_reload.setShortcut("F5")
        self.act_reload.triggered.connect(self._reload_current)

        self.act_close = QAction("Close Tab", self)
        self.act_close.setShortcut(QKeySequence.StandardKey.Close)
        self.act_close.triggered.connect(self._close_current_tab)

        self.act_quit = QAction("Quit", self)
        self.act_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self.act_quit.triggered.connect(self.close)

        self.act_autosave = QAction("Autosave", self, checkable=True)
        self.act_autosave.triggered.connect(self._toggle_autosave)

        self.act_bold = QAction("Bold", self)
        self.act_bold.setShortcut(QKeySequence("Ctrl+B"))
        self.act_bold.triggered.connect(
            lambda: self._on_active_tab("toggle_bold")
        )

        self.act_italic = QAction("Italic", self)
        self.act_italic.setShortcut(QKeySequence("Ctrl+I"))
        self.act_italic.triggered.connect(
            lambda: self._on_active_tab("toggle_italic")
        )

        self.act_link = QAction("Insert Link...", self)
        self.act_link.setShortcut(QKeySequence("Ctrl+K"))
        self.act_link.triggered.connect(
            lambda: self._on_active_tab("insert_link")
        )

        self.act_ins_title = QAction("Insert Title Block", self)
        self.act_ins_title.setShortcut(QKeySequence("Ctrl+Shift+Y"))
        self.act_ins_title.triggered.connect(
            lambda: self._on_active_tab("insert_title_block")
        )

        self.act_ins_authors = QAction("Insert Authors", self)
        self.act_ins_authors.triggered.connect(
            lambda: self._on_active_tab("insert_authors")
        )

        self.act_ins_abstract = QAction("Insert Abstract", self)
        self.act_ins_abstract.triggered.connect(
            lambda: self._on_active_tab("insert_abstract")
        )

        self.act_ins_keywords = QAction("Insert Keywords", self)
        self.act_ins_keywords.triggered.connect(
            lambda: self._on_active_tab("insert_keywords")
        )

        self.act_ins_highlights = QAction("Insert Highlights", self)
        self.act_ins_highlights.triggered.connect(
            lambda: self._on_active_tab("insert_highlights")
        )

        self.act_ins_declarations = QAction(
            "Insert Declarations", self
        )
        self.act_ins_declarations.triggered.connect(
            lambda: self._on_active_tab("insert_declarations")
        )

        self.act_ins_figure = QAction("Insert Figure", self)
        self.act_ins_figure.setShortcut(QKeySequence("Ctrl+Shift+F"))
        self.act_ins_figure.triggered.connect(
            lambda: self._on_active_tab("insert_figure")
        )

        self.act_ins_table = QAction("Insert Table", self)
        self.act_ins_table.setShortcut(QKeySequence("Ctrl+Shift+T"))
        self.act_ins_table.triggered.connect(
            lambda: self._on_active_tab("insert_table")
        )

        self.act_ins_equation = QAction("Insert Equation", self)
        self.act_ins_equation.setShortcut(QKeySequence("Ctrl+Shift+Q"))
        self.act_ins_equation.triggered.connect(
            lambda: self._on_active_tab("insert_equation")
        )

        self.act_ins_citation = QAction("Insert Citation", self)
        self.act_ins_citation.setShortcut(QKeySequence("Ctrl+Shift+C"))
        self.act_ins_citation.triggered.connect(
            lambda: self._on_active_tab("insert_citation")
        )

        self.act_ins_code = QAction("Insert Code Block", self)
        self.act_ins_code.setShortcut(QKeySequence("Ctrl+Shift+K"))
        self.act_ins_code.triggered.connect(
            lambda: self._on_active_tab("insert_code_block")
        )

        # The diagram vocabulary has ONE owner (ePy Docs); the dialog is the
        # shared one from the export door.
        self.act_insert_diagram = QAction("Insert diagram…", self)
        self.act_insert_diagram.triggered.connect(self._insert_diagram)

        # Shared design blocks (cards, big stats, timelines, agendas) opened
        # through a visual picker, like the slide-layout picker in epy_slides.
        self.act_design_block = QAction("Design block…", self)
        self.act_design_block.triggered.connect(
            self._open_design_block_picker
        )

        from epy_papers._core._design import (
            DISCLOSURE_PRESETS,  # noqa: PLC0415
        )
        self.disclosure_actions: list[QAction] = []
        for d_kind, (d_label, _d_text) in DISCLOSURE_PRESETS.items():
            d_act = QAction(
                i18n.tr("Disclosure: {label}").format(
                    label=d_label
                ),
                self,
            )
            d_act.triggered.connect(
                lambda checked=False, k=d_kind: self._on_active_tab(
                    "insert_disclosure", k
                )
            )
            self.disclosure_actions.append(d_act)

        self.act_theme_gallery = QAction("Choose appearance…", self)
        self.act_theme_gallery.triggered.connect(
            self._open_appearance_gallery
        )
        self.act_new_theme = QAction("New theme.", self)
        self.act_new_theme.triggered.connect(
            lambda: self._open_theme_editor(edit_id=None)
        )
        self.act_edit_theme = QAction("Edit current theme.", self)
        self.act_edit_theme.triggered.connect(self._edit_current_theme)
        self.act_delete_theme = QAction("Delete custom theme.", self)
        self.act_delete_theme.triggered.connect(self._delete_custom_theme)
        self.act_default_theme = QAction(
            "Use current theme as default", self
        )
        self.act_default_theme.triggered.connect(self._set_default_theme)

        self.act_new_journal = QAction("Add Journal...", self)
        self.act_new_journal.triggered.connect(self._new_journal)

        self.act_export_docx = QAction("Export DOCX...", self)
        self.act_export_docx.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self.act_export_docx.triggered.connect(self._export_docx)

        self.act_export_latex = QAction("Export LaTeX...", self)
        self.act_export_latex.triggered.connect(self._export_latex)

        self.act_export_pdf = QAction("Export PDF...", self)
        self.act_export_pdf.setShortcut(QKeySequence("Ctrl+P"))
        self.act_export_pdf.triggered.connect(self._export_pdf)

        self.act_export_html = QAction("Export HTML...", self)
        self.act_export_html.triggered.connect(self._export_html)

        # The SECOND renderer. This editor's own engine builds a
        # manuscript in a NAMED JOURNAL's shape; ePy Docs builds the
        # house document instead. Neither substitutes for the other,
        # which is why both are offered.
        self.act_docs_export = QAction("Export via epy_docs...", self)
        if docs_available():
            self.act_docs_export.triggered.connect(self._export_via_docs)
        else:
            self.act_docs_export.setEnabled(False)
            self.act_docs_export.setToolTip(
                i18n.tr("Requires the epy-docs package")
            )

        self.act_manual_en = QAction("User Manual (English)", self)
        self.act_manual_en.triggered.connect(
            lambda: self._open_manual("welcome.md")
        )
        self.act_manual_es = QAction("User Manual (Spanish)", self)
        self.act_manual_es.triggered.connect(
            lambda: self._open_manual("welcome_es.md")
        )

        self.act_demo = QAction("Open demo project", self)
        self.act_demo.triggered.connect(self._open_demo_project)

        self.act_about = QAction("About epy_papers...", self)
        self.act_about.triggered.connect(self._show_about)

        # Language radio group
        self.lang_group = QActionGroup(self)
        self.lang_group.setExclusive(True)
        self.lang_actions: dict[str, QAction] = {}
        for code, name in i18n.LANGUAGES.items():
            act = QAction(name, self, checkable=True)
            act.setData(code)
            self.lang_group.addAction(act)
            self.lang_actions[code] = act
        self.lang_group.triggered.connect(
            lambda action: self._set_language(action.data())
        )

        # Theme actions, one radio action per registered theme.
        self._build_theme_actions()

    def _build_theme_actions(self) -> None:
        """(Re)create the exclusive group of custom-theme radio actions.

        The identities epy_docs publishes are chosen from the thumbnail
        gallery, never from a text list; only the user's own themes, which
        have no miniature page to draw, are listed by name.
        """
        self.theme_group = QActionGroup(self)
        self.theme_group.setExclusive(True)
        self.theme_actions = {}
        for theme_id in sorted(_themes.user_theme_ids()):
            theme = _themes.THEMES[theme_id]
            act = QAction(theme.display_name, self, checkable=True)
            act.setData(theme.id)
            self.theme_group.addAction(act)
            self.theme_actions[theme.id] = act
        self.theme_group.triggered.connect(
            lambda action: self._apply_theme(action.data())
        )

    def _build_menu(self) -> None:
        """Build popup menus for the toolbar dropdowns."""
        self.file_menu = QMenu("&File", self)
        self.file_menu.addAction(self.act_new)
        self.file_menu.addAction(self.act_open)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.act_save)
        self.file_menu.addAction(self.act_save_as)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.act_reload)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.act_close)
        self.file_menu.addAction(self.act_quit)

        self.text_menu = QMenu("&Text", self)
        self.text_menu.addAction(self.act_bold)
        self.text_menu.addAction(self.act_italic)
        self.text_menu.addSeparator()
        self.text_menu.addAction(self.act_link)

        self.paper_menu = QMenu("&Paper", self)
        self.paper_menu.addAction(self.act_ins_title)
        self.paper_menu.addAction(self.act_ins_authors)
        self.paper_menu.addAction(self.act_ins_abstract)
        self.paper_menu.addAction(self.act_ins_keywords)
        self.paper_menu.addAction(self.act_ins_highlights)
        self.paper_menu.addAction(self.act_ins_declarations)
        self.paper_menu.addSeparator()
        self.paper_menu.addAction(self.act_ins_figure)
        self.paper_menu.addAction(self.act_ins_table)
        self.paper_menu.addAction(self.act_ins_equation)
        self.paper_menu.addAction(self.act_ins_citation)
        self.paper_menu.addAction(self.act_ins_code)
        self.paper_menu.addAction(self.act_insert_diagram)
        self.paper_menu.addAction(self.act_design_block)
        self.disclosure_sub = self.paper_menu.addMenu("Disclosure")
        for act in self.disclosure_actions:
            self.disclosure_sub.addAction(act)
        self.paper_menu.addSeparator()
        self.paper_menu.addAction(self.act_new_journal)

        self.export_menu = QMenu("E&xport", self)
        self.export_menu.addAction(self.act_export_docx)
        self.export_menu.addAction(self.act_export_latex)
        self.export_menu.addAction(self.act_export_pdf)
        self.export_menu.addAction(self.act_export_html)
        self.export_menu.addSeparator()
        self.export_menu.addAction(self.act_docs_export)

        self.view_menu = QMenu("&View", self)
        self.guide_action = self.guide_dock.toggleViewAction()
        self.guide_action.setText(i18n.tr("Step by step"))
        self.view_menu.addAction(self.guide_action)
        self.theme_sub = self.view_menu.addMenu("Theme")
        self._populate_theme_menu()
        self.view_menu.addSeparator()
        self.language_menu = self.view_menu.addMenu("Language")
        for act in self.lang_group.actions():
            self.language_menu.addAction(act)
        self.view_menu.addSeparator()
        self.view_menu.addAction(self.act_autosave)

        self.help_menu = QMenu("&Help", self)
        self.help_menu.addAction(self.act_manual_en)
        self.help_menu.addAction(self.act_manual_es)
        self.file_menu.addAction(self.act_demo)
        self.act_update = QAction(i18n.tr("Check for updates..."), self)
        self.act_update.triggered.connect(self._open_updates)
        self.help_menu.addAction(self.act_update)
        self.help_menu.addSeparator()
        self.help_menu.addAction(self.act_about)

    def _populate_theme_menu(self) -> None:
        """Fill the Theme submenu: the gallery, then the custom themes."""
        self.theme_sub.clear()
        self.theme_sub.addAction(self.act_theme_gallery)
        self.theme_sub.addSeparator()
        for act in self.theme_group.actions():
            self.theme_sub.addAction(act)
        if self.theme_group.actions():
            self.theme_sub.addSeparator()
        self.theme_sub.addAction(self.act_new_theme)
        self.theme_sub.addAction(self.act_edit_theme)
        self.theme_sub.addAction(self.act_delete_theme)
        self.theme_sub.addAction(self.act_default_theme)

    def _build_toolbar(self) -> None:
        """Build the main toolbar with dropdown buttons + journal selector."""
        bar = QToolBar("Main", self)
        bar.setMovable(False)
        self.addToolBar(bar)

        self._toolbar_buttons: list[tuple[QToolButton, str]] = []

        self._add_dropdown(bar, "File", self.file_menu)
        self._add_dropdown(bar, "Text", self.text_menu)
        self._add_dropdown(bar, "Paper", self.paper_menu)
        self._add_dropdown(bar, "Export", self.export_menu)
        self._add_dropdown(bar, "View", self.view_menu)
        self._add_dropdown(bar, "Help", self.help_menu)

        bar.addSeparator()

        # Journal label + combo
        self._journal_label = QLabel(i18n.tr("Journal:") + " ")
        bar.addWidget(self._journal_label)
        self._journal_combo = self._build_journal_combo()
        bar.addWidget(self._journal_combo)

        self._add_journal_btn = QToolButton(self)
        self._add_journal_btn.setText("+")
        self._add_journal_btn.setToolTip(i18n.tr("Add a new journal"))
        self._add_journal_btn.clicked.connect(self._new_journal)
        bar.addWidget(self._add_journal_btn)

        bar.addSeparator()

        # Validate button
        self._validate_btn = QToolButton(self)
        self._validate_btn.setText(i18n.tr("Validate"))
        self._validate_btn.setShortcut("Ctrl+Shift+V")
        self._validate_btn.clicked.connect(self._run_validation)
        bar.addWidget(self._validate_btn)

    def _add_dropdown(
        self, bar: QToolBar, text: str, menu: QMenu
    ) -> None:
        """Add a popup-style QToolButton to ``bar`` that opens ``menu``."""
        btn = QToolButton(self)
        btn.setText(i18n.tr(text))
        btn.setMenu(menu)
        btn.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        bar.addWidget(btn)
        self._toolbar_buttons.append((btn, text))

    def _build_journal_combo(self) -> QComboBox:
        """Build and return a journal QComboBox populated from catalog."""
        from epy_papers import available_journals  # noqa: PLC0415

        combo = QComboBox()
        combo.setMinimumWidth(220)
        try:
            journals = available_journals()
        except Exception:
            journals = []
        for jid, jname in journals:
            combo.addItem(jname, jid)

        saved = str(self._settings.value("journal_id", ""))
        if saved:
            for i in range(combo.count()):
                if combo.itemData(i) == saved:
                    combo.setCurrentIndex(i)
                    break

        combo.currentIndexChanged.connect(self._on_journal_changed)
        return combo

    def _current_journal_id(self) -> str:
        """Return the journal id currently selected in the combo."""
        return str(self._journal_combo.currentData() or "")

    def _current_profile(self) -> dict | None:
        """Return the raw profile dict for the selected journal, or None."""
        jid = self._current_journal_id()
        if not jid:
            return None
        try:
            from epy_papers import journal_profile  # noqa: PLC0415

            return journal_profile(jid)
        except Exception:
            return None

    def _apply_journal_to_tabs(self) -> None:
        """Push the selected journal's format to every open tab's preview."""
        profile = self._current_profile()
        from epy_papers._design._ui.tab import PaperTab  # noqa: PLC0415

        for i in range(self.tabs.count()):
            widget = self.tabs.widget(i)
            if isinstance(widget, PaperTab):
                widget.set_journal(profile)

    def _on_journal_changed(self) -> None:
        """Persist the journal choice, reformat previews and re-validate."""
        jid = self._current_journal_id()
        self._settings.setValue("journal_id", jid)
        self._apply_journal_to_tabs()
        self._run_validation()

    def _refresh_journal_combo(self, select_id: str | None = None) -> None:
        """Rebuild the journal combo from the catalog, keeping a selection."""
        from epy_papers import available_journals  # noqa: PLC0415

        combo = self._journal_combo
        keep = select_id or self._current_journal_id()
        combo.blockSignals(True)
        combo.clear()
        try:
            for jid, jname in available_journals():
                combo.addItem(jname, jid)
        except Exception:
            pass
        for i in range(combo.count()):
            if combo.itemData(i) == keep:
                combo.setCurrentIndex(i)
                break
        combo.blockSignals(False)
        self._on_journal_changed()

    def _new_journal(self) -> None:
        """Open a dialog to add a journal profile to the user catalog."""
        from PySide6.QtWidgets import (  # noqa: PLC0415
            QCheckBox,
            QComboBox,
            QDialogButtonBox,
            QFormLayout,
            QHBoxLayout,
            QLineEdit,
            QSpinBox,
        )

        dlg = QDialog(self)
        dlg.setWindowTitle(i18n.tr("Add Journal"))
        dlg.setMinimumWidth(440)
        form = QFormLayout(dlg)

        ed_id = QLineEdit()
        ed_id.setPlaceholderText("my-journal")
        ed_name = QLineEdit()
        ed_publisher = QLineEdit()
        cb_columns = QComboBox()
        cb_columns.addItems(["1", "2"])
        cb_spacing = QComboBox()
        cb_spacing.addItems(["single", "1.5", "double"])
        cb_spacing.setCurrentText("double")
        ed_font = QLineEdit("Times New Roman")
        sp_size = QSpinBox()
        sp_size.setRange(8, 18)
        sp_size.setValue(12)
        cb_page = QComboBox()
        cb_page.addItems(["letter", "a4"])
        chk_lineno = QCheckBox(i18n.tr("Number lines (continuous)"))
        cb_csl = QComboBox()
        for label, stem in (
            ("IEEE", "ieee"),
            ("APA", "apa"),
            ("ASCE", "american-society-of-civil-engineers"),
            ("Vancouver", "elsevier-vancouver"),
            ("Elsevier (Harvard)", "elsevier-harvard"),
            ("Springer", "springer-basic-author-date"),
            ("Nature", "nature"),
            ("Science", "science"),
            ("Chicago", "chicago-author-date"),
            ("Harvard", "harvard-cite-them-right"),
            ("MLA", "modern-language-association"),
            ("ACS", "american-chemical-society"),
            ("AMA", "american-medical-association"),
        ):
            cb_csl.addItem(label, stem)
        sp_abs = QSpinBox()
        sp_abs.setRange(50, 1000)
        sp_abs.setSingleStep(10)
        sp_abs.setValue(250)
        chk_docx = QCheckBox("DOCX")
        chk_docx.setChecked(True)
        chk_tex = QCheckBox("LaTeX")
        chk_pdf = QCheckBox("PDF")
        fmt_row = QHBoxLayout()
        for box in (chk_docx, chk_tex, chk_pdf):
            fmt_row.addWidget(box)
        fmt_widget = QWidget()
        fmt_widget.setLayout(fmt_row)

        form.addRow(i18n.tr("Journal ID") + " *", ed_id)
        form.addRow(i18n.tr("Name") + " *", ed_name)
        form.addRow(i18n.tr("Publisher"), ed_publisher)
        form.addRow(i18n.tr("Columns"), cb_columns)
        form.addRow(i18n.tr("Line spacing"), cb_spacing)
        form.addRow(i18n.tr("Font"), ed_font)
        form.addRow(i18n.tr("Font size (pt)"), sp_size)
        form.addRow(i18n.tr("Page size"), cb_page)
        form.addRow(i18n.tr("Line numbers"), chk_lineno)
        form.addRow(i18n.tr("Citation style"), cb_csl)
        form.addRow(i18n.tr("Abstract max words"), sp_abs)
        form.addRow(i18n.tr("Export formats"), fmt_widget)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        jid = ed_id.text().strip()
        name = ed_name.text().strip()
        if not jid or not name:
            QMessageBox.warning(
                self, APP_NAME, i18n.tr("Journal ID and Name are required.")
            )
            return
        formats = [
            fmt
            for box, fmt in (
                (chk_docx, "docx"),
                (chk_tex, "tex"),
                (chk_pdf, "pdf"),
            )
            if box.isChecked()
        ] or ["docx"]
        profile = {
            "name": name,
            "publisher": ed_publisher.text().strip(),
            "columns": int(cb_columns.currentText()),
            "spacing": cb_spacing.currentText(),
            "font": ed_font.text().strip() or "Times New Roman",
            "font_size_pt": sp_size.value(),
            "page_size": cb_page.currentText(),
            "line_numbers": (
                "continuous" if chk_lineno.isChecked() else "off"
            ),
            "csl": cb_csl.currentData(),
            "citation": cb_csl.currentData(),
            "abstract_words": sp_abs.value(),
            "formats": formats,
            "latex_class": "",
        }
        try:
            from epy_papers import add_journal  # noqa: PLC0415

            add_journal(jid, profile)
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, str(exc))
            return
        self._refresh_journal_combo(select_id=jid)
        self.statusBar().showMessage(
            i18n.tr("Journal added: {name}").format(name=name), 4000
        )

    # ------------------------------------------ validation dock

    def _build_validation_dock(self) -> None:
        """Create and add the validation results dock widget."""
        dock = QDockWidget(i18n.tr("Validation"), self)
        dock.setObjectName("ValidationDock")
        dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)

        validate_btn = QPushButton(i18n.tr("Validate"))
        validate_btn.setShortcut("Ctrl+Shift+V")
        validate_btn.clicked.connect(self._run_validation)
        layout.addWidget(validate_btn)

        self._validation_list = QListWidget()
        layout.addWidget(self._validation_list)

        dock.setWidget(container)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self._validation_dock = dock

    def _run_validation(self) -> None:
        """Validate the current paper against the selected journal."""
        tab = self._current_tab()
        lw = self._validation_list
        lw.clear()
        if tab is None:
            return
        text = tab.text()
        journal_id = self._current_journal_id()
        if not journal_id:
            return
        try:
            from epy_papers import Paper  # noqa: PLC0415

            base_dir = tab.path.parent if tab.path else None
            paper = Paper(text, base_dir)
            result = paper.validate(journal_id)
            warnings = list(result)
            if not warnings:
                item = QListWidgetItem(i18n.tr("No issues found"))
                item.setForeground(QColor("#008800"))
                lw.addItem(item)
            else:
                sev_colors = {
                    "ERROR": "#cc0000",
                    "WARNING": "#e07000",
                    "INFO": "#0066cc",
                }
                for w in warnings:
                    sev = str(w.severity).upper()
                    color = sev_colors.get(sev, "#333333")
                    severity = i18n.tr(sev)
                    detail = i18n.tr("[{severity}] {message}").format(
                        severity=severity, message=w.message
                    )
                    item = QListWidgetItem(detail)
                    item.setForeground(QColor(color))
                    lw.addItem(item)
        except Exception as exc:
            item = QListWidgetItem(
                i18n.tr("Validation error: {message}").format(
                    message=str(exc)
                )
            )
            item.setForeground(QColor("#cc0000"))
            lw.addItem(item)

    # ------------------------------------------ themes

    def _apply_theme(
        self, theme_id: str, *, persist: bool = True
    ) -> None:
        """Apply a theme from epy_reports (if available)."""
        try:
            theme = _themes.get(theme_id)
        except Exception:
            return
        if theme_id and theme_id not in _themes.THEMES:
            self._announce_stale_theme(theme_id, theme)
            persist = True
        self._current_theme = theme
        _themes.set_active(theme.id)
        qapp = cast("QApplication", QApplication.instance())
        _themes.apply_palette(qapp, theme)
        qapp.setStyleSheet(_themes.qss_for(theme))
        apply_chrome(qapp)
        for custom_id, action in self.theme_actions.items():
            action.setChecked(custom_id == theme.id)
        if persist:
            self._settings.setValue("theme", theme.id)
        from epy_papers._design._ui.tab import _design_css  # noqa: PLC0415

        _design_css.cache_clear()
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)
            if isinstance(widget, self._PaperTab):
                widget.refresh_theme()

    def _announce_stale_theme(self, stale_id: str, applied: Theme) -> None:
        """Tell the user a saved theme is gone and which one replaces it."""
        QMessageBox.information(
            self,
            i18n.tr("Theme not found"),
            i18n.tr(
                "The saved theme '{saved}' no longer exists. "
                "The theme '{applied}' is applied instead."
            ).format(saved=stale_id, applied=applied.display_name),
        )

    def _apply_page_format(
        self, format_id: str, *, persist: bool = True
    ) -> None:
        """Apply a page format to the preview tabs and keep it for export."""
        _themes.set_active_format(format_id)
        self._page_format = format_id
        if persist:
            self._settings.setValue("page_format", format_id)
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)
            if isinstance(widget, self._PaperTab):
                widget.refresh_theme()

    def _open_appearance_gallery(self) -> None:
        """Choose the identity and the page format from thumbnails."""
        from epy_papers._design._ui.appearance_dialog import (  # noqa: PLC0415
            AppearanceDialog,
        )

        journal_id = self._current_journal_id()
        current = self._current_theme.id
        dialog = AppearanceDialog(
            self,
            identity_id=current if current in identity_ids() else None,
            format_id=self._page_format,
            journal_name=(
                self._journal_combo.currentText() if journal_id else None
            ),
            language=i18n.current_language(),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._apply_theme(dialog.identity_id())
        self._apply_page_format(dialog.format_id())

    def _refresh_themes(self, select_id: str | None = None) -> None:
        """Reload bundled and custom themes and rebuild the menu."""
        _themes.reload()
        self._build_theme_actions()
        self._populate_theme_menu()
        self._capture_i18n()
        if i18n.current_language() != "en":
            self._retranslate_ui()
        if select_id:
            self._apply_theme(select_id)

    def _open_theme_editor(self, edit_id: str | None = None) -> None:
        """Create or edit a document theme."""
        from epy_papers._design._ui.theme_editor_dialog import (  # noqa: PLC0415
            ThemeEditorDialog,
        )

        current = self._current_theme.id
        dialog = ThemeEditorDialog(
            self, base_theme_id=current, edit_id=edit_id
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            theme_id = _themes.save_user_theme(dialog.epyson_payload())
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))
            return
        self._refresh_themes(select_id=theme_id)
        self.statusBar().showMessage(
            i18n.tr("Theme saved: {name}").format(
                name=dialog.theme_name()
            ),
            3000,
        )

    def _edit_current_theme(self) -> None:
        """Edit the active custom theme, or clone a bundled one."""
        current = self._current_theme
        edit_id = (
            current.id
            if current.id in _themes.user_theme_ids()
            else None
        )
        self._open_theme_editor(edit_id=edit_id)

    def _delete_custom_theme(self) -> None:
        """Delete one custom document theme."""
        from PySide6.QtWidgets import QInputDialog  # noqa: PLC0415

        user_ids = sorted(_themes.user_theme_ids())
        if not user_ids:
            QMessageBox.information(
                self,
                APP_NAME,
                i18n.tr("No custom themes to delete."),
            )
            return
        names = [_themes.THEMES[i].display_name for i in user_ids]
        choice, accepted = QInputDialog.getItem(
            self,
            i18n.tr("Delete custom theme?"),
            i18n.tr("Theme:"),
            names,
            0,
            False,
        )
        if not accepted or not choice:
            return
        theme_id = user_ids[names.index(choice)]
        if (
            QMessageBox.question(
                self,
                APP_NAME,
                i18n.tr("Delete the custom theme {name}?").format(
                    name=choice
                ),
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        _themes.delete_user_theme(theme_id)
        current = self._current_theme.id
        fallback = (
            _themes.DEFAULT_THEME_ID
            if current == theme_id
            else current
        )
        self._refresh_themes(select_id=fallback)

    def _set_default_theme(self) -> None:
        """Remember the active document theme as the startup default."""
        self._settings.setValue("theme_default", self._current_theme.id)

    def _insert_diagram(self) -> None:
        """Open the shared diagram dialog on the active tab."""
        try:
            self._on_active_tab("insert_diagram")
        except DiagramError as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))

    def _open_design_block_picker(self) -> None:
        """Open the design-block picker; insert the chosen block on accept."""
        from epy_papers._design._ui.design_block_dialog import (  # noqa: PLC0415
            DesignBlockDialog,
        )

        dialog = DesignBlockDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        kind = dialog.selected_kind()
        if kind:
            self._on_active_tab("insert_design_block", kind)

    # ------------------------------------------ i18n

    def _capture_i18n(self) -> None:
        """Snapshot English text of every stable action/menu."""
        self._tr_actions: dict[QAction, str] = {}
        self._tr_menus: dict[QMenu, str] = {}
        for obj in vars(self).values():
            if isinstance(obj, QAction):
                if obj.text():
                    self._tr_actions[obj] = obj.text()
            elif isinstance(obj, QMenu):
                if obj.title():
                    self._tr_menus[obj] = obj.title()
            elif isinstance(obj, QActionGroup):
                for act in obj.actions():
                    if act.text():
                        self._tr_actions[act] = act.text()
            elif isinstance(obj, dict):
                for act in obj.values():
                    if isinstance(act, QAction) and act.text():
                        self._tr_actions[act] = act.text()

    def _retranslate_ui(self) -> None:
        """Re-apply translations to every captured widget."""
        for action, english in self._tr_actions.items():
            action.setText(i18n.tr(english))
        for menu, english in self._tr_menus.items():
            menu.setTitle(i18n.tr(english))
        for btn, english in self._toolbar_buttons:
            btn.setText(i18n.tr(english))
        self._journal_label.setText(i18n.tr("Journal:") + " ")
        self._validate_btn.setText(i18n.tr("Validate"))
        self._sync_language_menu()

    def _set_language(self, code: str) -> None:
        """Persist the chosen UI language and relabel the UI live."""
        self._settings.setValue("language", code)
        i18n.set_language(code)
        header = self.header
        if header is not None:
            header.set_language(code)
            header.set_texts(
                "ePy Papers",
                i18n.tr("Journal manuscripts from one source."),
            )

    def _sync_language_menu(self) -> None:
        """Tick the radio item matching the active language."""
        self.lang_actions[i18n.current_language()].setChecked(True)

    # ------------------------------------------ on-active-tab helper

    def _on_active_tab(self, fn_name: str, *args) -> None:
        """Forward an action to the active tab if one is open."""
        tab = self._current_tab()
        if tab is None:
            return
        method = getattr(tab, fn_name, None)
        if method is not None:
            method(*args)

    # ------------------------------------------ export handlers

    def _export_docx(self) -> None:
        """Export the current paper as a DOCX draft."""
        tab = self._current_tab()
        if tab is None:
            return
        default = (
            str(tab.path.with_suffix(".docx"))
            if tab.path
            else "draft.docx"
        )
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export DOCX", default, "Word document (*.docx)"
        )
        if not filename:
            return
        target = Path(filename)
        if not target.suffix:
            target = target.with_suffix(".docx")
        self._do_export(tab, target, "docx")

    def _export_latex(self) -> None:
        """Export the current paper as a LaTeX source file."""
        tab = self._current_tab()
        if tab is None:
            return
        default = (
            str(tab.path.with_suffix(".tex"))
            if tab.path
            else "draft.tex"
        )
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export LaTeX", default, "LaTeX (*.tex)"
        )
        if not filename:
            return
        target = Path(filename)
        if not target.suffix:
            target = target.with_suffix(".tex")
        self._do_export(tab, target, "tex")

    def _export_pdf(self) -> None:
        """Export the current paper as a PDF via LaTeX."""
        tab = self._current_tab()
        if tab is None:
            return
        default = (
            str(tab.path.with_suffix(".pdf"))
            if tab.path
            else "draft.pdf"
        )
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export PDF", default, "PDF (*.pdf)"
        )
        if not filename:
            return
        target = Path(filename)
        if not target.suffix:
            target = target.with_suffix(".pdf")
        self._do_export(tab, target, "pdf")

    def _export_html(self) -> None:
        """Save the current preview HTML to a file."""
        tab = self._current_tab()
        if tab is None:
            return
        default = (
            str(tab.path.with_suffix(".html"))
            if tab.path
            else "draft.html"
        )
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export HTML", default, "HTML (*.html)"
        )
        if not filename:
            return
        target = Path(filename)
        if not target.suffix:
            target = target.with_suffix(".html")
        from epy_papers._design._ui.tab import (
            _build_preview_html,  # noqa: PLC0415
        )

        self._exports_in_flight += 1
        try:
            html = _build_preview_html(tab.text(), self._current_profile())
            target.write_text(html, encoding="utf-8")
            self.statusBar().showMessage(
                i18n.tr("Exported: {name}").format(name=target.name), 5000
            )
        except Exception as exc:
            QMessageBox.critical(
                self, i18n.tr("Export HTML failed"), str(exc)
            )
        finally:
            self._exports_in_flight -= 1

    def _run_off_thread(
        self, title: str, label: str, work: Callable[[], None]
    ) -> Exception | None:
        """Run ``work`` on a worker thread behind a busy dialog.

        Two things in this application are slow enough to matter: the
        LaTeX compile and the one-time TinyTeX download. Run on the GUI
        thread either of them stops the window repainting for as long as
        it takes -- on a long paper the application looks hung, and a
        person who clicks it again gets Windows offering to close it.

        The dialog's own event loop is what keeps the window alive, so
        ``work`` runs in another thread and MUST NOT touch a Qt object;
        it takes what it needs as plain values and returns nothing.

        Args:
            title: Window title of the progress dialog.
            label: The line shown inside it.
            work: The callable to run off the GUI thread.

        Returns:
            The exception ``work`` raised, or ``None`` when it finished.
        """
        from PySide6.QtCore import Qt, QThread, Signal  # noqa: PLC0415
        from PySide6.QtWidgets import QProgressDialog  # noqa: PLC0415

        failure: dict[str, Exception] = {}

        class _Worker(QThread):
            done = Signal()

            def run(self) -> None:
                try:
                    work()
                except Exception as exc:  # noqa: BLE001 - reported by caller
                    failure["error"] = exc
                self.done.emit()

        dialog = QProgressDialog(label, "", 0, 0, self)
        dialog.setWindowTitle(title)
        dialog.setCancelButton(None)  # pyright: ignore[reportArgumentType] - Qt hides the button on None; the stub types it non-optional
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumDuration(0)

        worker = _Worker()
        # Queued across threads, so a worker that finishes before the
        # dialog opens still closes it: the signal waits in the GUI
        # thread's queue until exec() starts running the loop.
        worker.done.connect(dialog.close)
        worker.start()
        dialog.exec()
        worker.wait()
        return failure.get("error")

    def _do_export(
        self, tab, target: Path, fmt: str
    ) -> None:
        """Write the paper in ``fmt``, off the GUI thread, and report.

        PDF is the only format that needs a LaTeX engine. When none is
        installed the export raises :class:`LatexMissingError`; we offer to
        download a private TinyTeX on demand (LaTeX is never bundled) and, if
        the user accepts and it installs, retry the export once.
        """
        from epy_papers import Paper  # noqa: PLC0415
        from epy_papers._core._latex import LatexMissingError  # noqa: PLC0415

        if self._exports_in_flight:
            self.statusBar().showMessage(
                i18n.tr("An export is already running."), 5000
            )
            return

        # Read on the GUI thread: the worker may not touch the widget.
        text = tab.text()
        base_dir = tab.path.parent if tab.path else None
        journal_id = self._current_journal_id()

        def _write() -> None:
            Paper(text, base_dir).to_draft(journal_id, target, fmt=fmt)

        title = i18n.tr("Exporting {format}").format(format=fmt.upper())
        label = i18n.tr("Writing {name}…").format(name=target.name)
        # Raised for the whole export, INCLUDING the TinyTeX offer and
        # both progress dialogs: each runs a nested event loop in which
        # the autosave timer can fire while the paper is being written.
        self._exports_in_flight += 1
        try:
            error = self._run_off_thread(title, label, _write)
            if isinstance(error, LatexMissingError):
                if not self._offer_install_latex():
                    return
                # Once. A loop here would reinstall on every failure.
                error = self._run_off_thread(title, label, _write)
            if error is not None:
                QMessageBox.critical(
                    self,
                    i18n.tr("Export {format} failed").format(
                        format=fmt.upper()
                    ),
                    str(error),
                )
                self.statusBar().showMessage(
                    i18n.tr("Export failed: {name}").format(
                        name=target.name
                    ),
                    5000,
                )
                return
            self.statusBar().showMessage(
                i18n.tr("Exported: {name}").format(name=target.name), 5000
            )
        finally:
            self._exports_in_flight -= 1

    def _offer_install_latex(self) -> bool:
        """Offer to download + install a private TinyTeX; return success.

        LaTeX is optional and never bundled — PDF export downloads it on
        demand only if the user agrees. The question is asked on the GUI
        thread, where a modal belongs; only the download runs elsewhere.
        """
        from epy_papers._core._latex import DOWNLOAD_MB  # noqa: PLC0415

        answer = QMessageBox.question(
            self,
            i18n.tr("Install LaTeX for PDF export"),
            i18n.tr(
                "PDF export needs a LaTeX engine, which is not installed."
                "\n\nepy_papers can download and install a private TinyTeX "
                "(~{download_mb} MB) now — a one-time download reused on "
                "later exports. Word, LaTeX and HTML export never need it."
                "\n\nDownload and install TinyTeX now?"
            ).format(download_mb=DOWNLOAD_MB),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False

        def _install() -> None:
            from epy_papers._core._latex import (  # noqa: PLC0415
                install_tinytex,
            )

            install_tinytex()

        error = self._run_off_thread(
            i18n.tr("Installing LaTeX"),
            i18n.tr("Downloading and installing TinyTeX…"),
            _install,
        )
        if error is not None:
            QMessageBox.critical(
                self, i18n.tr("TinyTeX install failed"), str(error)
            )
            return False
        return True

    # ------------------------------------------ About dialog

    def _open_updates(self) -> None:
        """Open the release page for this application."""
        from epy_export import open_releases  # noqa: PLC0415

        open_releases("epy_papers", self)

    def _show_about(self) -> None:
        """Open the About epy_papers dialog modally."""
        from epy_papers._design._ui.about_dialog import (
            AboutDialog,  # noqa: PLC0415
        )

        dlg = AboutDialog(self)
        dlg.exec()

    # ------------------------------------------ Help / manuals

    def _open_demo_project(self) -> None:
        """Open the bundled worked example as an editable manuscript."""
        try:
            self.open_path(demo_paper_path())
        except (FileNotFoundError, OSError) as exc:
            QMessageBox.warning(
                self,
                i18n.tr("Demo unavailable"),
                i18n.tr(
                    "Could not load the bundled demo: {why}"
                ).format(why=exc),
            )

    def _open_manual(self, filename: str) -> None:
        """Open the bundled manual in its single tab."""
        try:
            text = _load_manual_text(filename)
        except FileNotFoundError as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))
            return
        existing = getattr(self, "_manual_tab", None)
        if existing is not None and self.tabs.indexOf(existing) >= 0:
            if not getattr(existing, "_dirty", False):
                existing.set_initial_text(text, path=None)
            self.tabs.setCurrentWidget(existing)
            return
        tab = self._create_tab()
        tab.set_initial_text(text, path=None)
        self._manual_tab = tab

    # ------------------------------------------ tab management

    def _open_welcome_tab(self) -> None:
        """Create the one manual tab shown at startup."""
        tab = self._create_tab()
        tab.set_initial_text(WELCOME_TEXT, path=None)
        self._manual_tab = tab

    def _create_tab(self):
        """Instantiate a new PaperTab and wire its signals."""
        tab = self._PaperTab(self)
        tab.dirtyChanged.connect(
            lambda _flag, t=tab: self._refresh_tab_title(t)
        )
        tab.pathChanged.connect(
            lambda t=tab: self._refresh_tab_title(t)
        )
        index = self.tabs.addTab(tab, tab.title())
        self.tabs.setCurrentIndex(index)
        tab.set_journal(self._current_profile())
        return tab

    def _refresh_tab_title(self, tab) -> None:
        """Update the tab label and window title for ``tab``."""
        index = self.tabs.indexOf(tab)
        if index < 0:
            return
        self.tabs.setTabText(index, tab.title())
        if tab.path is not None:
            self.tabs.setTabToolTip(index, str(tab.path))
        if tab is self._current_tab():
            self._update_window_title()

    def _update_window_title(self) -> None:
        """Reflect the current tab's title in the main window title."""
        tab = self._current_tab()
        if tab is None:
            self.setWindowTitle(APP_NAME)
            return
        self.setWindowTitle(f"{APP_NAME} — {tab.title()}")
        if tab.path is not None:
            self.statusBar().showMessage(str(tab.path))
        else:
            self.statusBar().clearMessage()

    def _export_via_docs(self) -> None:
        """Open the ePy Docs export dialog and render off the thread."""
        from epy_papers._design._ui.docs_export_dialog import (  # noqa: PLC0415
            DocsExportDialog,
            _RenderWorker,
        )

        tab = self._current_tab()
        if tab is None:
            return
        # The engine reads a FILE, so an unsaved buffer has nothing to
        # give it. Asked rather than assumed: saving somebody's
        # manuscript because they opened an export dialog is not the
        # export they asked for.
        if tab.path is None or tab.dirty:
            choice = QMessageBox.question(
                self,
                APP_NAME,
                i18n.tr(
                    "The manuscript must be saved before exporting via "
                    "epy_docs. Save now?"
                ),
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if choice != QMessageBox.StandardButton.Save:
                return
            if not self._save_current():
                return
        if tab.path is None:
            return

        dialog = DocsExportDialog(
            tab.path,
            identity_id=self._current_theme.id,
            page_format=self._page_format,
            language=i18n.current_language(),
            parent=self,
        )
        if dialog.exec() != DocsExportDialog.DialogCode.Accepted:
            return
        dialog.persist_settings()

        self.statusBar().showMessage(i18n.tr("Exporting via epy_docs..."), 0)
        self._docs_worker = _RenderWorker(
            source_path=tab.path,
            layout=dialog.layout_name,
            document_type=dialog.document_type,
            output_dir=dialog.output_dir,
            pdf=dialog.export_pdf,
            html=dialog.export_html,
            docx=dialog.export_docx,
        )
        self._docs_worker.finished_ok.connect(self._on_docs_done_ok)
        self._docs_worker.finished_err.connect(self._on_docs_done_err)
        self._docs_worker.start()

    def _on_docs_done_ok(self, out_dir: str) -> None:
        """Report where the documents were written."""
        self.statusBar().showMessage(
            i18n.tr("Exported to {path}").format(path=out_dir), 5000
        )

    def _on_docs_done_err(self, message: str) -> None:
        """Show the engine's own diagnosis, which is the actionable one."""
        self.statusBar().clearMessage()
        QMessageBox.critical(
            self,
            APP_NAME,
            i18n.tr("epy_docs export failed:") + "\n\n" + message,
        )


    def _build_assistant(self) -> None:
        """Add the shared assistant beside the step guide."""
        from epy_papers.epy_suite_connect._studio.assistant import (
            available,
            create_panel,
        )

        if not available():
            return
        panel = create_panel(
            app_id="epy_papers",
            profile="You edit an academic manuscript. Preserve its "
            "journal structure, citations, captions and formal "
            "register. Never invent references or results.",
            context_provider=self._assistant_context,
            apply_callback=self._assistant_apply,
            language=i18n.current_language(),
        )
        dock = QDockWidget(i18n.tr("Assistant"), self)
        dock.setObjectName("assistant")
        dock.setMinimumWidth(330)
        dock.setWidget(panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.guide_dock, dock)
        self.guide_dock.raise_()
        self.assistant = panel
        self.assistant_dock = dock
        action = dock.toggleViewAction()
        action.setText("Assistant")
        self.view_menu.addAction(action)

    def _assistant_context(self) -> dict[str, object]:
        """Return the active document context for the assistant."""
        tab = self._current_tab()
        if tab is None:
            return {
                "title": "",
                "document": "",
                "selection": "",
                "language": i18n.current_language(),
            }
        cursor = tab.editor.textCursor()
        return {
            "title": tab.title(),
            "document": tab.editor.toPlainText(),
            "selection": cursor.selectedText().replace("\u2029", "\n"),
            "language": i18n.current_language(),
            "notes": str(tab.path) if tab.path is not None else "",
        }

    def _assistant_apply(self, text: str) -> bool:
        """Replace the selection, or insert at the caret, with the proposal."""
        tab = self._current_tab()
        if tab is None:
            return False
        cursor = tab.editor.textCursor()
        cursor.insertText(text)
        tab.editor.setTextCursor(cursor)
        tab.editor.setFocus()
        return True

    def _current_tab(self):
        """Return the currently visible PaperTab, if any."""
        from epy_papers._design._ui.tab import PaperTab  # noqa: PLC0415

        widget = self.tabs.currentWidget()
        if isinstance(widget, PaperTab):
            return widget
        return None

    def _on_current_changed(self, _index: int) -> None:
        """Refresh window title and re-run validation on tab switch."""
        self._update_window_title()
        self._run_validation()

    # ------------------------------------------ file actions

    def _go_to_guide_step(self, index: int) -> None:
        """Run the action named by one guide step."""
        if index == 0:
            self._new_tab()
        elif index == 1:
            self._focus_active_editor()
        elif index == 2:
            self._focus_journal()
        elif index == 3:
            self._run_validation()
        else:
            self._export_pdf()
        self.guide.set_current(index)

    def _focus_active_editor(self) -> None:
        """Put the caret in the active manuscript's editor."""
        tab = self._current_tab()
        if tab is not None:
            tab.editor.setFocus()

    def _focus_journal(self) -> None:
        """Focus the journal selector."""
        self._journal_combo.setFocus()

    def _new_tab(self):
        """Create an empty untitled tab and focus it."""
        tab = self._create_tab()
        tab.set_initial_text("", path=None)
        return tab

    def _open_dialog(self) -> None:
        """Show an open-file dialog and load selected files in tabs."""
        current = self._current_tab()
        start = (
            str(current.path.parent)
            if current is not None and current.path is not None
            else ""
        )
        filenames, _ = QFileDialog.getOpenFileNames(
            self, "Open paper", start, FILE_FILTER
        )
        for filename in filenames:
            self.open_path(Path(filename))

    def open_path(self, path: Path) -> None:
        """Open a Markdown document, or the Markdown inside a .zepy package."""
        if path.suffix.lower() == ".zepy":
            try:
                from epy_export import zepy  # noqa: PLC0415

                path = zepy.first_markdown(path)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, APP_NAME, str(exc))
                return
        """Open ``path`` in a new tab, or focus the existing tab."""
        if not path.is_file():
            QMessageBox.warning(
                self,
                APP_NAME,
                i18n.tr("Not a file:\n{path}").format(path=path),
            )
            return
        path = path.resolve()
        from epy_papers._design._ui.tab import PaperTab  # noqa: PLC0415

        for i in range(self.tabs.count()):
            existing = self.tabs.widget(i)
            if (
                isinstance(existing, PaperTab)
                and existing.path is not None
                and existing.path.resolve() == path
            ):
                self.tabs.setCurrentIndex(i)
                return
        target = self._current_tab()
        if (
            target is None
            or target.path is not None
            or target.dirty
            or target.text().strip()
        ):
            target = self._create_tab()
        target.load_file(path)
        self._refresh_tab_title(target)
        self._run_validation()

    def _save_current(self) -> bool:
        """Save the current tab, falling back to Save As if needed."""
        tab = self._current_tab()
        if tab is None:
            return False
        if tab.path is None:
            return self._save_current_as()
        tab.save()
        self._refresh_tab_title(tab)
        self.statusBar().showMessage(
            i18n.tr("Saved: {path}").format(path=str(tab.path)), 3000
        )
        self._run_validation()
        return True

    def _toggle_autosave(self, checked: bool) -> None:
        """Persist the autosave choice and start or stop its timer."""
        self._settings.setValue("autosave", "true" if checked else "false")
        if checked:
            self._autosave_timer.start()
        else:
            self._autosave_timer.stop()

    def _autosave_current(self) -> None:
        """Write the current tab when autosave is on and it is safe.

        Goes through ``tab.save()`` and never ``_save_current``: a buffer
        without a path returns ``False`` and nothing happens, whereas the
        manual path falls back to a modal Save As dialog that would
        interrupt the person typing. Validation is not re-run here: it is
        what a person asked for on an explicit save, not something to
        repeat every 30 s on a paper mid-edit.
        """
        if not self.act_autosave.isChecked():
            return
        if self._exports_in_flight > 0:
            return
        tab = self._current_tab()
        if tab is None or not tab.dirty:
            return
        if not tab.save():
            return
        self._refresh_tab_title(tab)
        self.statusBar().showMessage(
            i18n.tr("Autosaved: {path}").format(path=str(tab.path)), 3000
        )

    def _save_current_as(self) -> bool:
        """Prompt for a target path and write the current tab there."""
        tab = self._current_tab()
        if tab is None:
            return False
        default = (
            str(tab.path) if tab.path is not None else "paper.md"
        )
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save As", default, FILE_FILTER
        )
        if not filename:
            return False
        target = Path(filename)
        if not target.suffix:
            target = target.with_suffix(".md")
        tab.save_as(target)
        self._refresh_tab_title(tab)
        self.statusBar().showMessage(
            i18n.tr("Saved: {path}").format(path=str(target)), 3000
        )
        self._run_validation()
        return True

    def _reload_current(self) -> None:
        """Discard buffer changes and reload the current tab from disk."""
        tab = self._current_tab()
        if tab is None or tab.path is None:
            return
        if tab.dirty:
            choice = QMessageBox.question(
                self,
                i18n.tr("Reload"),
                i18n.tr("Discard unsaved changes and reload from disk?"),
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if choice != QMessageBox.StandardButton.Yes:
                return
        tab.reload()
        self.statusBar().showMessage(
            i18n.tr("Reloaded: {path}").format(path=str(tab.path)), 2000
        )
        self._run_validation()

    # ------------------------------------------ closing logic

    def _confirm_close(self, tab) -> bool:
        """Prompt how to handle a dirty tab. Returns False to abort."""
        if not tab.dirty:
            return True
        name = (
            tab.path.name
            if tab.path is not None
            else "untitled.md"
        )
        choice = QMessageBox.question(
            self,
            i18n.tr("Unsaved changes"),
            i18n.tr(
                "'{name}' has unsaved changes. Save before closing?"
            ).format(name=name),
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Save:
            self.tabs.setCurrentWidget(tab)
            return self._save_current()
        return choice == QMessageBox.StandardButton.Discard

    def _close_tab_at(self, index: int) -> None:
        """Handle the close button on a specific tab."""
        from epy_papers._design._ui.tab import PaperTab  # noqa: PLC0415

        widget = self.tabs.widget(index)
        if not isinstance(widget, PaperTab):
            return
        if not self._confirm_close(widget):
            return
        self.tabs.removeTab(index)
        widget.cleanup_preview_tmp()
        widget.deleteLater()
        if self.tabs.count() == 0:
            self._open_welcome_tab()

    def _close_current_tab(self) -> None:
        """Close the active tab via keyboard shortcut."""
        index = self.tabs.currentIndex()
        if index >= 0:
            self._close_tab_at(index)

    def closeEvent(self, event) -> None:  # noqa: N802
        """Prompt to save every dirty tab, then drop their preview dirs."""
        from epy_papers._design._ui.tab import PaperTab  # noqa: PLC0415

        paper_tabs = [
            widget
            for i in range(self.tabs.count())
            if isinstance(widget := self.tabs.widget(i), PaperTab)
        ]
        for widget in paper_tabs:
            if not self._confirm_close(widget):
                event.ignore()
                return
        for widget in paper_tabs:
            widget.cleanup_preview_tmp()
        event.accept()

    # ------------------------------------------ drag & drop

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        """Accept drags that carry file URLs."""
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        """Open every dropped Markdown file in its own tab."""
        for url in event.mimeData().urls():
            path = Path(url.toLocalFile())
            if path.suffix.lower() in SUPPORTED_EXTENSIONS:
                self.open_path(path)


def _run_register(make_default: bool) -> int:
    """Register the app for ``.md`` / ``.markdown`` on Windows."""
    try:
        changes = file_association.register(
            FILE_ASSOCIATION, make_default=make_default
        )
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for line in changes:
        print(line)
    print(
        "\nDone. You can right-click a .md / .markdown file > "
        f"Open with > {APP_NAME}."
    )
    if make_default:
        print(
            f"\nOpening Settings -> Default apps for {APP_NAME}.\n"
            "Pick each extension (.md, .markdown) and select\n"
            f"{APP_NAME} from the list."
        )
        file_association.open_default_apps_settings(FILE_ASSOCIATION)
    return 0


def _run_set_default() -> int:
    """Open Settings -> Default apps so the user can pick this app."""
    if not file_association.open_default_apps_settings(FILE_ASSOCIATION):
        print(
            "Could not open the Settings page. Open it manually: "
            f"Settings -> Apps -> Default apps -> search {APP_NAME}.",
            file=sys.stderr,
        )
        return 2
    return 0


def _run_unregister() -> int:
    """Remove the file-association keys created by ``--register``."""
    try:
        changes = file_association.unregister(FILE_ASSOCIATION)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not changes:
        print("Nothing to remove.")
        return 0
    for line in changes:
        print(line)
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for the epy_papers console/GUI script."""
    parser = argparse.ArgumentParser(
        prog="epy_papers",
        description="Paper authoring editor.",
    )
    parser.add_argument(
        "files", nargs="*", help="Paper files to open."
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Show version and exit.",
    )
    parser.add_argument(
        "--register",
        action="store_true",
        help=(
            f"Add an 'Open with {APP_NAME}' entry for .md and "
            ".markdown on Windows (HKCU, no admin)."
        ),
    )
    parser.add_argument(
        "--as-default",
        action="store_true",
        help=(
            f"With --register, also set {APP_NAME} as the default "
            "program for the supported extensions."
        ),
    )
    parser.add_argument(
        "--unregister",
        action="store_true",
        help="Remove the keys created by --register.",
    )
    parser.add_argument(
        "--set-default",
        action="store_true",
        help=(
            "Open Settings -> Default apps so you can pick "
            f"{APP_NAME} as the handler. Use this after --register "
            "since Windows requires user confirmation."
        ),
    )
    args = parser.parse_args(argv)

    if args.version:
        try:
            from epy_papers import __version__  # noqa: PLC0415
        except Exception:
            __version__ = "0.1.0"
        print(f"epy_papers {__version__}")
        return 0

    if args.unregister:
        return _run_unregister()
    if args.register:
        return _run_register(make_default=args.as_default)
    if args.set_default:
        return _run_set_default()

    app: QApplication
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        app = instance
    elif instance is None:  # pragma: no cover - a second QApplication aborts
        # Unreachable under pytest, and not merely awkward: the suite builds a
        # QApplication before any test reaches main(), Qt allows exactly one
        # per process, and constructing a second raises at the shiboken layer
        # ("Please destroy the QApplication singleton before creating a new
        # QApplication instance"). Faking instance() as None to reach this
        # line would take the whole session down with it.
        #
        app = QApplication(sys.argv)
    else:  # pragma: no cover - reaching it means calling main(), which blocks
        # MEASURED: substituting a non-QApplication for QApplication.instance()
        # and calling main() does not take this branch quickly -- it runs on
        # and enters the event loop, and the test hung until it was killed.
        # The same substitution DOES work for the sibling bootstrap in
        # capture_screenshots.main(), which is covered by a real test, so this
        # exemption is about THIS entry point rather than about the pattern.
        raise SystemExit(
            "The epy_papers GUI needs a QApplication; a bare "
            "QCoreApplication cannot own a QMainWindow."
        )
    from epy_export import apply_theme  # noqa: PLC0415

    apply_theme(app)
    logo_pix = _load_branding_pixmap("epy_papers.png")
    app.setWindowIcon(QIcon(logo_pix))
    win = PaperWindow()
    def _studio() -> None:
        try:
            open_app("epy_studio")
        except HandoffError as exc:
            QMessageBox.warning(win, "ePy Studio", str(exc))

    win.header = install_header(
        win,
        title="ePy Papers",
        subtitle=i18n.tr("Journal manuscripts from one source."),
        logo_path=Path(__file__).resolve().parents[2]
        / "_config"
        / "_media"
        / "epy_papers.png",
        guide_dock=getattr(win, "guide_dock", None),
        assistant_dock=getattr(win, "assistant_dock", None),
        on_studio=_studio,
        language=i18n.current_language(),
    )
    win.show()
    for f in args.files:
        p = Path(f)
        if p.exists():
            win.open_path(p)
    return app.exec()

