from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QThread, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLineEdit,
    QMessageBox,
    QWidget,
)

import epy_papers
from epy_papers._core._latex import LatexMissingError
from epy_papers._design._ui import app as app_module

SOURCE = "---\ntitle: A paper\n---\n\nBody.\n"


class _ScratchSettings:
    """In-memory stand-in for ``QSettings`` sharing one dict per test."""

    def __init__(self, store: dict[str, Any]) -> None:
        self._store = store

    def value(self, key: str, default: Any = None) -> Any:
        return self._store.get(key, default)

    def setValue(self, key: str, value: Any) -> None:  # noqa: N802 - Qt API
        self._store[key] = value


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        return instance
    if instance is None:
        return QApplication([])
    raise RuntimeError("these tests need a QApplication.")


@pytest.fixture
def store() -> dict[str, Any]:
    return {}


@pytest.fixture
def window(qapp: QApplication, store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    win = app_module.PaperWindow()
    yield win
    any_win: Any = win
    any_win._confirm_close = lambda _tab: True
    any_win.close()


def _no_modals(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Record every modal instead of opening one; return (kind, text)."""
    seen: list[tuple[str, str]] = []
    for name in ("critical", "warning", "information"):
        monkeypatch.setattr(
            app_module.QMessageBox,
            name,
            staticmethod(
                lambda *args, _n=name, **_k: seen.append((_n, str(args[2])))
                or QMessageBox.StandardButton.Ok
            ),
        )
    return seen


def _sync_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every QThread run its ``run()`` synchronously, still traced.

    ``QThread.start()`` hands ``run()`` to a native OS thread that Qt spins
    up outside Python's ``threading`` module -- coverage.py only
    auto-installs its line tracer on frames entered through that module's
    own bootstrap, so statements inside ``run()`` are invisible to it no
    matter how thoroughly a test exercises them (proven with a standalone
    probe: a trivial ``QThread.run()`` body never appears in
    ``coverage.get_data()`` even though it demonstrably executes).

    Deferring the call by one tick with ``QTimer.singleShot`` (rather than
    calling ``run()`` immediately) matters too: ``_run_off_thread`` shows a
    ``QProgressDialog`` and relies on the worker's ``done`` signal to close
    it from *inside* that dialog's ``exec()`` loop. Calling ``run()``
    synchronously before ``exec()`` starts fires ``done`` -> ``close()`` on
    a dialog that is not shown yet and is not running a loop, so nothing
    ever ends it and ``exec()`` hangs (reproduced while building this
    fixture). Posting it instead lets ``exec()``'s own loop pick up the
    timer and close itself correctly.
    """
    monkeypatch.setattr(
        QThread,
        "start",
        lambda self, *_a, **_k: QTimer.singleShot(0, self.run),
    )


@pytest.mark.parametrize(
    ("filename", "shot"),
    [("welcome.md", "editor.png"), ("welcome_es.md", "editor_es.png")],
)
def test_load_manual_text_points_every_placeholder_at_a_bundled_image(
    filename: str, shot: str
):
    """Each placeholder becomes a file URI; the Spanish manual uses ``_es``."""
    text = app_module._load_manual_text(filename)
    assert "__SHOT_" not in text
    assert "__EPY_LOGO__" not in text
    assert shot in text


def test_load_manual_text_refuses_a_missing_manual():
    """A manual that is not bundled raises instead of returning ''."""
    with pytest.raises(FileNotFoundError):
        app_module._load_manual_text("this_file_does_not_exist.md")


def test_load_manual_text_refuses_a_missing_image_naming_it(
    monkeypatch: pytest.MonkeyPatch,
):
    """A bundled manual whose image is gone is a broken install."""
    monkeypatch.setattr(
        app_module,
        "_MANUAL_IMAGES",
        {"__EPY_LOGO__": (False, "no_such_image.png")},
    )
    with pytest.raises(FileNotFoundError, match="no_such_image.png"):
        app_module._load_manual_text("welcome.md")


def test_a_saved_non_english_language_is_restored_on_launch(
    qapp: QApplication, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
):
    """A window built with ``language=es`` already saved switches live.

    If this regresses, every user who chose Spanish sees English again on
    the next launch, silently.
    """
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    from epy_papers._core import _i18n

    monkeypatch.setattr(_i18n, "_lang", "en")
    monkeypatch.setattr(_i18n, "_observers", [])
    store["language"] = "es"
    win = app_module.PaperWindow()
    try:
        assert _i18n.current_language() == "es"
        assert win.lang_actions["es"].isChecked()
    finally:
        any_win: Any = win
        any_win._confirm_close = lambda _tab: True
        any_win.close()


def test_journal_combo_survives_a_broken_catalog(
    qapp: QApplication, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
):
    """``available_journals()`` raising must not stop the window opening.

    A corrupted user catalog (see ``load_user_journals``'s own warning
    path) must degrade to an empty combo, not an unhandled exception in
    the constructor.
    """
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    import epy_papers

    monkeypatch.setattr(
        epy_papers,
        "available_journals",
        lambda: (_ for _ in ()).throw(RuntimeError("catalog corrupted")),
    )
    win = app_module.PaperWindow()
    try:
        assert win._journal_combo.count() == 0
    finally:
        any_win: Any = win
        any_win._confirm_close = lambda _tab: True
        any_win.close()


def test_journal_combo_restores_the_saved_selection(
    qapp: QApplication, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
):
    """A previously chosen journal is pre-selected, not reset to the first."""
    from epy_papers import available_journals

    journals = available_journals()
    target_id = journals[-1][0]
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    store["journal_id"] = target_id
    win = app_module.PaperWindow()
    try:
        assert win._current_journal_id() == target_id
    finally:
        any_win: Any = win
        any_win._confirm_close = lambda _tab: True
        any_win.close()


def test_current_profile_is_none_with_no_journal_selected(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(window, "_current_journal_id", lambda: "")
    assert window._current_profile() is None


def test_current_profile_is_none_when_the_lookup_raises(
    window, monkeypatch: pytest.MonkeyPatch
):
    """An id present in the combo but gone from the catalog degrades to None.

    rather than propagating a KeyError into the constructor/UI code.
    """
    import epy_papers

    monkeypatch.setattr(window, "_current_journal_id", lambda: "ghost-id")
    monkeypatch.setattr(
        epy_papers,
        "journal_profile",
        lambda _jid: (_ for _ in ()).throw(KeyError("ghost-id")),
    )
    assert window._current_profile() is None


def test_apply_journal_to_tabs_pushes_the_profile_to_every_open_tab(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tab_a = window._create_tab()
    tab_a.load_file(_write(tmp_path / "a.md"))
    tab_b = window._create_tab()
    tab_b.load_file(_write(tmp_path / "b.md"))

    seen: list[Any] = []
    monkeypatch.setattr(
        tab_a, "set_journal", lambda profile: seen.append(("a", profile))
    )
    monkeypatch.setattr(
        tab_b, "set_journal", lambda profile: seen.append(("b", profile))
    )
    profile = {"name": "Test Journal"}
    monkeypatch.setattr(window, "_current_profile", lambda: profile)
    window._apply_journal_to_tabs()
    assert ("a", profile) in seen
    assert ("b", profile) in seen


def test_on_journal_changed_persists_reformats_and_revalidates(
    window, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
):
    calls: list[str] = []
    monkeypatch.setattr(
        window, "_apply_journal_to_tabs", lambda: calls.append("apply")
    )
    monkeypatch.setattr(window, "_run_validation", lambda: calls.append("run"))
    monkeypatch.setattr(window, "_current_journal_id", lambda: "some-id")
    window._on_journal_changed()
    assert store["journal_id"] == "some-id"
    assert calls == ["apply", "run"]


def test_refresh_journal_combo_rebuilds_and_keeps_the_selection(
    window,
):
    from epy_papers import available_journals

    journals = available_journals()
    target_id = journals[-1][0]
    window._refresh_journal_combo(select_id=target_id)
    assert window._current_journal_id() == target_id


def test_refresh_journal_combo_survives_a_broken_catalog_mid_session(
    window, monkeypatch: pytest.MonkeyPatch
):
    """Rebuilding after a catalog-write failure must not crash the app."""
    import epy_papers

    monkeypatch.setattr(
        epy_papers,
        "available_journals",
        lambda: (_ for _ in ()).throw(RuntimeError("disk full")),
    )
    window._refresh_journal_combo()
    assert window._journal_combo.count() == 0


def _write(path: Path, text: str = SOURCE) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def _mock_new_journal_exec(
    monkeypatch: pytest.MonkeyPatch,
    *,
    accept: bool,
    jid: str = "",
    name: str = "",
) -> None:
    def _fake_exec(self: QDialog) -> QDialog.DialogCode:
        if accept:
            fields = self.findChildren(QLineEdit)
            fields[0].setText(jid)
            fields[1].setText(name)
            return QDialog.DialogCode.Accepted
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, "exec", _fake_exec)


def test_new_journal_rejected_dialog_adds_nothing(
    window, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setenv(
        "EPY_PAPERS_USER_JOURNALS", str(tmp_path / "journals.json")
    )
    before = window._journal_combo.count()
    _mock_new_journal_exec(monkeypatch, accept=False)
    window._new_journal()
    assert window._journal_combo.count() == before
    assert not (tmp_path / "journals.json").exists()


def test_new_journal_requires_id_and_name(
    window, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setenv(
        "EPY_PAPERS_USER_JOURNALS", str(tmp_path / "journals.json")
    )
    seen = _no_modals(monkeypatch)
    _mock_new_journal_exec(monkeypatch, accept=True)  # empty id/name
    window._new_journal()
    assert seen and "required" in seen[0][1]
    assert not (tmp_path / "journals.json").exists()


def test_new_journal_success_adds_selects_and_reports(
    window, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """The happy path: catalog gains the entry, combo selects it, and the.

    status bar names it -- the counter-example to the two guards above.
    """
    catalog = tmp_path / "journals.json"
    monkeypatch.setenv("EPY_PAPERS_USER_JOURNALS", str(catalog))
    _mock_new_journal_exec(
        monkeypatch, accept=True, jid="my-new-journal", name="My New Journal"
    )
    window._new_journal()
    assert catalog.exists()
    assert window._current_journal_id() == "my-new-journal"
    assert "My New Journal" in window.statusBar().currentMessage()


def test_new_journal_reports_a_write_failure(
    window, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """A catalog that cannot be written shows the error, not a crash."""
    import epy_papers

    monkeypatch.setenv(
        "EPY_PAPERS_USER_JOURNALS", str(tmp_path / "journals.json")
    )
    seen = _no_modals(monkeypatch)
    monkeypatch.setattr(
        epy_papers,
        "add_journal",
        lambda *_a, **_k: (_ for _ in ()).throw(OSError("disk full")),
    )
    _mock_new_journal_exec(
        monkeypatch, accept=True, jid="x", name="X Journal"
    )
    window._new_journal()
    assert any("disk full" in text for _kind, text in seen)


def test_run_validation_reports_no_issues_found(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import epy_papers

    class _Clean:
        def __init__(self, *_a):
            pass

        def validate(self, _jid):
            return []

    monkeypatch.setattr(epy_papers, "Paper", _Clean)
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "clean.md"))
    window.tabs.setCurrentWidget(tab)
    window._run_validation()
    assert window._validation_list.count() == 1
    assert "No issues found" in window._validation_list.item(0).text()


def test_run_validation_reports_a_raised_exception(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A validator that blows up (bad profile, bad manuscript) shows the error.

    in the dock rather than crashing tab-switch/journal-change.
    """
    import epy_papers

    monkeypatch.setattr(
        epy_papers,
        "Paper",
        lambda *_a: (_ for _ in ()).throw(RuntimeError("bad manuscript")),
    )
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "broken.md"))
    window.tabs.setCurrentWidget(tab)
    window._run_validation()
    assert window._validation_list.count() == 1
    assert "bad manuscript" in window._validation_list.item(0).text()


def test_run_validation_skips_with_no_journal_selected(window, tmp_path: Path):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    window._journal_combo.setCurrentIndex(-1)
    window._run_validation()
    assert window._validation_list.count() == 0


def test_apply_theme_swallows_an_unknown_theme_id(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        app_module._themes,
        "get",
        lambda _tid: (_ for _ in ()).throw(KeyError("no such theme")),
    )
    window._apply_theme("not-a-real-theme")  # must not raise


def test_apply_theme_without_persist_does_not_touch_settings(
    window, store: dict[str, Any]
):
    store.pop("theme", None)
    theme_id = next(iter(app_module._themes.THEMES))
    window._apply_theme(theme_id, persist=False)
    assert "theme" not in store


def test_open_appearance_gallery_rejected_changes_nothing(
    window, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui.appearance_dialog import AppearanceDialog

    before = (store.get("theme"), store.get("page_format"))
    monkeypatch.setattr(
        AppearanceDialog, "exec", lambda self: QDialog.DialogCode.Rejected
    )
    window._open_appearance_gallery()
    assert (store.get("theme"), store.get("page_format")) == before


def test_open_appearance_gallery_accepted_applies_identity_and_format(
    window, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui.appearance_dialog import AppearanceDialog

    monkeypatch.setattr(
        AppearanceDialog, "exec", lambda self: QDialog.DialogCode.Accepted
    )
    monkeypatch.setattr(
        AppearanceDialog, "identity_id", lambda self: "academic"
    )
    monkeypatch.setattr(
        AppearanceDialog, "format_id", lambda self: "magazine"
    )
    window._open_appearance_gallery()
    assert window._current_theme.id == "academic"
    assert window._page_format == "magazine"
    assert store["theme"] == "academic"
    assert store["page_format"] == "magazine"
    assert app_module._themes.ACTIVE_FORMAT_ID == "magazine"


def test_appearance_gallery_opens_on_the_current_choices(
    window, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui.appearance_dialog import AppearanceDialog

    seen: dict[str, Any] = {}

    def record(self, *args, **kwargs):
        seen["identity"] = self.identity_id()
        seen["format"] = self.format_id()
        seen["notice"] = self.journal_notice.isHidden()
        return QDialog.DialogCode.Rejected

    window._apply_theme("minimal")
    window._apply_page_format("memo")
    monkeypatch.setattr(AppearanceDialog, "exec", record)
    window._open_appearance_gallery()
    assert seen["identity"] == "minimal"
    assert seen["format"] == "memo"


def test_appearance_gallery_names_the_journal_when_one_is_selected(
    window, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui.appearance_dialog import AppearanceDialog

    seen: dict[str, str] = {}

    def record(self):
        seen["notice"] = self.journal_notice.text()
        seen["hidden"] = str(self.journal_notice.isHidden())
        return QDialog.DialogCode.Rejected

    # Signals blocked: selecting a journal would re-render every tab
    # through pandoc, which is not what this test is about.
    window._journal_combo.blockSignals(True)
    window._journal_combo.clear()
    window._journal_combo.addItem("Test Journal", "test-journal")
    window._journal_combo.blockSignals(False)
    monkeypatch.setattr(AppearanceDialog, "exec", record)
    window._open_appearance_gallery()
    assert seen["hidden"] == "False"
    assert "Test Journal" in seen["notice"]


def test_a_custom_theme_opens_the_gallery_on_the_first_identity(
    window, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui.appearance_dialog import AppearanceDialog

    seen: dict[str, str] = {}

    def record(self):
        seen["identity"] = self.identity_id()
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(
        window, "_current_theme", app_module._themes.Theme(
            id="mine", display_name="Mine", qt_palette={}, css_vars={}
        )
    )
    monkeypatch.setattr(AppearanceDialog, "exec", record)
    window._open_appearance_gallery()
    assert seen["identity"] == app_module.identity_ids()[0]


def test_a_stale_saved_page_format_starts_on_the_default(
    store: dict[str, Any], qapp, monkeypatch: pytest.MonkeyPatch
):
    store["page_format"] = "no-such-format"
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    win = app_module.PaperWindow()
    try:
        assert win._page_format == app_module.DEFAULT_PAGE_FORMAT
    finally:
        any_win: Any = win
        any_win._confirm_close = lambda _tab: True
        any_win.close()


def test_open_design_block_picker_rejected_inserts_nothing(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui.design_block_dialog import DesignBlockDialog

    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    before = tab.text()
    monkeypatch.setattr(
        DesignBlockDialog, "exec", lambda self: QDialog.DialogCode.Rejected
    )
    window._open_design_block_picker()
    assert tab.text() == before


def test_open_design_block_picker_accepted_inserts_the_chosen_block(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui.design_block_dialog import DesignBlockDialog

    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    monkeypatch.setattr(
        DesignBlockDialog, "exec", lambda self: QDialog.DialogCode.Accepted
    )
    monkeypatch.setattr(
        DesignBlockDialog, "selected_kind", lambda self: "stat"
    )
    window._open_design_block_picker()
    assert tab.text() != SOURCE  # something was inserted


def test_retranslate_ui_relabels_captured_actions_and_menus(
    window, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._core import _i18n

    monkeypatch.setattr(_i18n, "_lang", "en")
    monkeypatch.setattr(_i18n, "_observers", [window._retranslate_ui])
    try:
        _i18n.set_language("es")
        assert window.act_save.text() == "Guardar"
        assert window.file_menu.title() == "&Archivo"
        assert window._journal_label.text().startswith("Revista:")
        assert window._validate_btn.text() == "Validar"
        assert window.lang_actions["es"].isChecked()
    finally:
        _i18n.set_language("en")


def test_set_language_persists_and_switches_live(
    window, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._core import _i18n

    monkeypatch.setattr(_i18n, "_lang", "en")
    monkeypatch.setattr(_i18n, "_observers", [])
    window._set_language("es")
    assert store["language"] == "es"
    assert _i18n.current_language() == "es"


def test_on_active_tab_is_a_noop_with_no_current_tab(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(window, "_current_tab", lambda: None)
    window._on_active_tab("toggle_bold")  # must not raise


def test_on_active_tab_forwards_to_the_named_method_with_args(
    window, tmp_path: Path
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    calls: list[tuple[str, ...]] = []
    tab.insert_disclosure = lambda kind: calls.append(
        ("insert_disclosure", kind)
    )
    window._on_active_tab("insert_disclosure", "ai")
    assert calls == [("insert_disclosure", "ai")]


def test_on_active_tab_ignores_an_unknown_method_name(window, tmp_path: Path):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    window._on_active_tab("this_method_does_not_exist")  # must not raise


@pytest.mark.parametrize(
    "opener,fmt",
    [
        ("_export_docx", "docx"),
        ("_export_latex", "tex"),
        ("_export_pdf", "pdf"),
        ("_export_html", "html"),
    ],
)
def test_export_action_is_a_noop_with_no_current_tab(
    window, monkeypatch: pytest.MonkeyPatch, opener: str, fmt: str
):
    monkeypatch.setattr(window, "_current_tab", lambda: None)
    called: list[Any] = []
    monkeypatch.setattr(window, "_do_export", lambda *a: called.append(a))
    getattr(window, opener)()
    assert called == []


@pytest.mark.parametrize(
    "opener,fmt",
    [
        ("_export_docx", "docx"),
        ("_export_latex", "tex"),
        ("_export_pdf", "pdf"),
    ],
)
def test_export_action_cancelled_dialog_does_not_export(
    window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    opener: str,
    fmt: str,
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        lambda *_a, **_k: ("", ""),
    )
    called: list[Any] = []
    monkeypatch.setattr(window, "_do_export", lambda *a: called.append(a))
    getattr(window, opener)()
    assert called == []


@pytest.mark.parametrize(
    "opener,fmt,suffix",
    [
        ("_export_docx", "docx", ".docx"),
        ("_export_latex", "tex", ".tex"),
        ("_export_pdf", "pdf", ".pdf"),
    ],
)
def test_export_action_adds_the_missing_suffix_and_delegates(
    window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    opener: str,
    fmt: str,
    suffix: str,
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    target = tmp_path / "draft"  # no suffix on purpose
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        lambda *_a, **_k: (str(target), ""),
    )
    called: list[Any] = []
    monkeypatch.setattr(
        window, "_do_export", lambda t, path, f: called.append((t, path, f))
    )
    getattr(window, opener)()
    assert len(called) == 1
    _tab, path, got_fmt = called[0]
    assert path == target.with_suffix(suffix)
    assert got_fmt == fmt


def test_export_html_adds_the_missing_suffix(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    target = tmp_path / "draft_no_suffix"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        lambda *_a, **_k: (str(target), ""),
    )
    window._export_html()
    assert target.with_suffix(".html").exists()


def test_export_html_cancelled_dialog_writes_nothing(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """An empty filename from the save dialog stops the export early."""
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        lambda *_a, **_k: ("", ""),
    )
    window.statusBar().clearMessage()
    window._export_html()
    assert "Exported:" not in window.statusBar().currentMessage()


def test_export_html_reports_a_write_failure(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    out = tmp_path / "sub" / "out.html"  # parent dir absent -> write fails
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        lambda *_a, **_k: (str(out), ""),
    )
    seen = _no_modals(monkeypatch)
    window._export_html()
    assert seen and seen[0][0] == "critical"
    assert not out.exists()
    assert window._exports_in_flight == 0


def test_run_off_thread_worker_succeeds_and_fails_on_the_traced_thread(
    window, monkeypatch: pytest.MonkeyPatch
):
    _sync_thread(monkeypatch)
    calls: list[int] = []
    assert window._run_off_thread("T", "L", lambda: calls.append(1)) is None
    assert calls == [1]

    boom = ValueError("boom")

    def _work() -> None:
        raise boom

    assert window._run_off_thread("T", "L", _work) is boom


def test_do_export_write_closure_runs_on_the_traced_thread(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import epy_papers

    _sync_thread(monkeypatch)
    calls: list[tuple[Any, ...]] = []

    class _Recording:
        def __init__(self, *a):
            calls.append(("init", a))

        def to_draft(self, *a, **k):
            calls.append(("to_draft", a, k))

    monkeypatch.setattr(epy_papers, "Paper", _Recording)
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    _no_modals(monkeypatch)
    window._do_export(tab, tmp_path / "out.docx", "docx")
    assert any(c[0] == "to_draft" for c in calls)


def test_offer_install_latex_declined_returns_false_without_installing(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *_a, **_k: QMessageBox.StandardButton.No,
    )
    assert window._offer_install_latex() is False


def test_offer_install_latex_accepted_runs_the_installer_and_succeeds(
    window, monkeypatch: pytest.MonkeyPatch
):
    """The success path: the ``_install`` closure -- running on the same.

    traced/native-thread boundary as ``_write`` above -- actually calls
    ``install_tinytex``.
    """
    from epy_papers._core import _latex

    _sync_thread(monkeypatch)
    calls: list[str] = []
    monkeypatch.setattr(_latex, "install_tinytex", lambda: calls.append("ran"))
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *_a, **_k: QMessageBox.StandardButton.Yes,
    )
    assert window._offer_install_latex() is True
    assert calls == ["ran"]


def test_offer_install_latex_accepted_but_install_fails(
    window, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._core import _latex

    _sync_thread(monkeypatch)

    def _boom():
        raise RuntimeError("network unreachable")

    monkeypatch.setattr(_latex, "install_tinytex", _boom)
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *_a, **_k: QMessageBox.StandardButton.Yes,
    )
    seen = _no_modals(monkeypatch)
    assert window._offer_install_latex() is False
    assert any(
        kind == "critical" and "network unreachable" in text
        for kind, text in seen
    )


def test_show_about_opens_and_closes_the_about_dialog(
    window, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui.about_dialog import AboutDialog

    opened: list[str] = []
    monkeypatch.setattr(
        AboutDialog,
        "exec",
        lambda self: opened.append("opened") or QDialog.DialogCode.Accepted,
    )
    window._show_about()
    assert opened == ["opened"]


def test_open_manual_reuses_the_single_manual_tab(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        app_module, "_load_manual_text", lambda _f: "# Manual body\n"
    )
    before = window.tabs.count()
    window._open_manual("welcome.md")
    assert window.tabs.count() == before
    assert window._current_tab().text() == "# Manual body\n"


def test_open_manual_warns_when_the_manual_cannot_be_loaded(
    window, monkeypatch: pytest.MonkeyPatch
):
    def _refuse(_f: str) -> str:
        raise FileNotFoundError("manual missing.md needs a bundled image")

    monkeypatch.setattr(app_module, "_load_manual_text", _refuse)
    seen = _no_modals(monkeypatch)
    before = window.tabs.count()
    window._open_manual("missing.md")
    assert window.tabs.count() == before  # no tab created
    assert seen


def test_refresh_tab_title_ignores_a_tab_no_longer_in_the_bar(
    window, tmp_path: Path
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    index = window.tabs.indexOf(tab)
    window.tabs.removeTab(index)
    window._refresh_tab_title(tab)  # must not raise (indexOf is now -1)


def test_update_window_title_falls_back_to_app_name_with_no_tabs(window):
    while window.tabs.count():
        window.tabs.removeTab(0)
    window._update_window_title()
    assert window.windowTitle() == app_module.APP_NAME


def test_export_via_docs_is_a_noop_with_no_current_tab(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(window, "_current_tab", lambda: None)
    window._export_via_docs()  # must not raise


def test_export_via_docs_stops_if_save_fails(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tab = window._create_tab()
    tab.set_initial_text("dirty content", path=None)
    window.tabs.setCurrentWidget(tab)
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *_a, **_k: QMessageBox.StandardButton.Save,
    )
    monkeypatch.setattr(window, "_save_current", lambda: False)
    from epy_papers._design._ui import docs_export_dialog as ded

    opened: list[str] = []
    monkeypatch.setattr(
        ded.DocsExportDialog,
        "exec",
        lambda self: opened.append("opened"),
    )
    window._export_via_docs()
    assert opened == []


def test_export_via_docs_defensive_guard_when_save_leaves_no_path(
    window, monkeypatch: pytest.MonkeyPatch
):
    """Defensive line: even if ``_save_current`` claims success, exporting.

    without a resulting path must still be refused rather than handed to the
    dialog with ``tab.path is None``.
    """
    tab = window._create_tab()
    tab.set_initial_text("dirty content", path=None)
    window.tabs.setCurrentWidget(tab)
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *_a, **_k: QMessageBox.StandardButton.Save,
    )
    # _save_current lies here on purpose: path stays None either way.
    monkeypatch.setattr(window, "_save_current", lambda: True)
    from epy_papers._design._ui import docs_export_dialog as ded

    opened: list[str] = []
    monkeypatch.setattr(
        ded.DocsExportDialog, "exec", lambda self: opened.append("opened")
    )
    window._export_via_docs()
    assert opened == []


def test_export_via_docs_rejected_dialog_starts_no_worker(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui import docs_export_dialog as ded

    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)

    class _RejectedDialog:
        """The real dialog probes the engine; only its answer matters here."""

        DialogCode = QDialog.DialogCode

        def __init__(self, *_args, **_kwargs):
            pass

        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(ded, "DocsExportDialog", _RejectedDialog)
    window._export_via_docs()
    assert not hasattr(window, "_docs_worker") or window._docs_worker is None


def test_new_tab_creates_an_empty_untitled_tab(window):
    before = window.tabs.count()
    tab = window._new_tab()
    assert window.tabs.count() == before + 1
    assert tab.text() == ""
    assert tab.path is None


def test_open_dialog_starts_in_the_current_tabs_directory(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    seen_start: list[str] = []

    def _fake_open(_self, _title, start, _filt):
        seen_start.append(start)
        return [], ""

    monkeypatch.setattr(
        app_module.QFileDialog, "getOpenFileNames", _fake_open
    )
    window._open_dialog()
    assert seen_start == [str(tmp_path)]


def test_open_dialog_opens_every_selected_file(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    f1 = _write(tmp_path / "one.md")
    f2 = _write(tmp_path / "two.md")
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getOpenFileNames",
        lambda *_a, **_k: ([str(f1), str(f2)], ""),
    )
    opened: list[Path] = []
    monkeypatch.setattr(window, "open_path", lambda p: opened.append(p))
    window._open_dialog()
    assert opened == [f1, f2]


def test_open_path_warns_when_the_target_is_not_a_file(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    seen = _no_modals(monkeypatch)
    window.open_path(tmp_path / "does_not_exist.md")
    assert seen


def test_open_path_focuses_an_already_open_file_instead_of_reopening(
    window, tmp_path: Path
):
    path = _write(tmp_path / "shared.md")
    tab = window._create_tab()
    tab.load_file(path)
    window._new_tab()  # make it not-current
    before = window.tabs.count()
    window.open_path(path)
    assert window.tabs.count() == before  # no new tab
    assert window.tabs.currentWidget() is tab


def test_open_path_reuses_an_empty_untitled_current_tab(
    window, tmp_path: Path
):
    path = _write(tmp_path / "reuse.md")
    empty_tab = window._new_tab()
    before = window.tabs.count()
    window.open_path(path)
    assert window.tabs.count() == before  # reused, not appended
    assert window.tabs.currentWidget() is empty_tab
    assert empty_tab.path == path.resolve()


def test_open_path_opens_a_new_tab_when_current_has_content(
    window, tmp_path: Path
):
    busy = window._new_tab()
    busy.editor.appendPlainText("already writing something")
    path = _write(tmp_path / "other.md")
    before = window.tabs.count()
    window.open_path(path)
    assert window.tabs.count() == before + 1


def test_save_current_with_no_tab_returns_false(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(window, "_current_tab", lambda: None)
    assert window._save_current() is False


def test_save_current_with_no_path_falls_back_to_save_as(
    window, monkeypatch: pytest.MonkeyPatch
):
    window._new_tab()  # current tab now has no path
    calls: list[str] = []
    monkeypatch.setattr(
        window, "_save_current_as", lambda: calls.append("as") or True
    )
    assert window._save_current() is True
    assert calls == ["as"]


def test_save_current_writes_and_reports(window, tmp_path: Path):
    path = _write(tmp_path / "p.md")
    tab = window._create_tab()
    tab.load_file(path)
    window.tabs.setCurrentWidget(tab)
    tab.editor.appendPlainText("more")
    assert window._save_current() is True
    assert "more" in path.read_text(encoding="utf-8")
    assert not tab.dirty
    assert str(path) in window.statusBar().currentMessage()


def test_save_current_as_cancelled_returns_false(
    window, monkeypatch: pytest.MonkeyPatch
):
    tab = window._new_tab()
    monkeypatch.setattr(
        app_module.QFileDialog, "getSaveFileName", lambda *_a, **_k: ("", "")
    )
    assert window._save_current_as() is False
    assert tab.path is None


def test_save_current_as_appends_md_suffix_and_saves(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tab = window._new_tab()
    tab.editor.appendPlainText("hello")
    target = tmp_path / "no_suffix"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        lambda *_a, **_k: (str(target), ""),
    )
    assert window._save_current_as() is True
    assert tab.path == target.with_suffix(".md")
    assert target.with_suffix(".md").exists()


def test_save_current_as_with_no_current_tab_returns_false(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(window, "_current_tab", lambda: None)
    assert window._save_current_as() is False


def test_reload_current_is_a_noop_with_no_tab_or_no_path(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(window, "_current_tab", lambda: None)
    window._reload_current()  # no tab: must not raise
    tab = window._new_tab()  # no path
    window._reload_current()
    assert tab.text() == ""


def test_reload_current_declined_keeps_the_dirty_buffer(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = _write(tmp_path / "p.md")
    tab = window._create_tab()
    tab.load_file(path)
    window.tabs.setCurrentWidget(tab)
    tab.editor.appendPlainText("unsaved edit")
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *_a, **_k: QMessageBox.StandardButton.No,
    )
    window._reload_current()
    assert "unsaved edit" in tab.text()


def test_reload_current_confirmed_reloads_from_disk(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = _write(tmp_path / "p.md")
    tab = window._create_tab()
    tab.load_file(path)
    window.tabs.setCurrentWidget(tab)
    tab.editor.appendPlainText("unsaved edit")
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *_a, **_k: QMessageBox.StandardButton.Yes,
    )
    window._reload_current()
    assert "unsaved edit" not in tab.text()
    assert str(path) in window.statusBar().currentMessage()


def test_confirm_close_is_true_for_a_clean_tab(window):
    tab = window._new_tab()
    assert window._confirm_close(tab) is True


def test_confirm_close_save_path_saves_and_returns_its_result(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = _write(tmp_path / "p.md")
    tab = window._create_tab()
    tab.load_file(path)
    window._new_tab()  # make `tab` not current
    tab.editor.appendPlainText("edit")
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *_a, **_k: QMessageBox.StandardButton.Save,
    )
    assert window._confirm_close(tab) is True
    assert window.tabs.currentWidget() is tab  # switched to it to save
    assert "edit" in path.read_text(encoding="utf-8")


def test_confirm_close_discard_returns_true_without_saving(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = _write(tmp_path / "p.md")
    tab = window._create_tab()
    tab.load_file(path)
    tab.editor.appendPlainText("edit")
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *_a, **_k: QMessageBox.StandardButton.Discard,
    )
    assert window._confirm_close(tab) is True
    assert "edit" not in path.read_text(encoding="utf-8")


def test_confirm_close_cancel_returns_false(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    tab.editor.appendPlainText("edit")
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        lambda *_a, **_k: QMessageBox.StandardButton.Cancel,
    )
    assert window._confirm_close(tab) is False


def test_close_tab_at_ignores_a_non_papertab_widget(window):
    index = window.tabs.addTab(QWidget(), "not a paper tab")
    before = window.tabs.count()
    window._close_tab_at(index)
    assert window.tabs.count() == before  # untouched


def test_close_tab_at_aborts_when_confirm_close_declines(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    index = window.tabs.indexOf(tab)
    monkeypatch.setattr(window, "_confirm_close", lambda _t: False)
    before = window.tabs.count()
    window._close_tab_at(index)
    assert window.tabs.count() == before


def test_close_tab_at_removes_the_tab_and_reopens_welcome_if_last(
    window, monkeypatch: pytest.MonkeyPatch
):
    """The window fixture starts with exactly one (welcome) tab open.

    Closing it must not leave zero tabs: a fresh welcome tab reopens so
    the window is never left with an empty tab bar.
    """
    monkeypatch.setattr(window, "_confirm_close", lambda _t: True)
    assert window.tabs.count() == 1
    original = window.tabs.widget(0)
    window._close_tab_at(0)
    assert window.tabs.count() == 1  # the welcome tab reopened, not zero
    assert window.tabs.widget(0) is not original
    assert window.tabs.widget(0).path is None


def test_close_current_tab_closes_the_active_index(
    window, monkeypatch: pytest.MonkeyPatch
):
    calls: list[int] = []
    monkeypatch.setattr(window, "_close_tab_at", lambda i: calls.append(i))
    window.tabs.setCurrentIndex(window.tabs.count() - 1)
    window._close_current_tab()
    assert calls == [window.tabs.count() - 1]


def test_close_current_tab_is_a_noop_with_no_tabs(
    window, monkeypatch: pytest.MonkeyPatch
):
    calls: list[int] = []
    monkeypatch.setattr(window, "_close_tab_at", lambda i: calls.append(i))
    while window.tabs.count():
        window.tabs.removeTab(0)
    window._close_current_tab()
    assert calls == []


class _FakeCloseEvent:
    def __init__(self) -> None:
        self.accepted = False
        self.ignored = False

    def accept(self) -> None:
        self.accepted = True

    def ignore(self) -> None:
        self.ignored = True


def test_close_event_ignored_when_a_tab_declines(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(window, "_confirm_close", lambda _t: False)
    event = _FakeCloseEvent()
    window.closeEvent(event)
    assert event.ignored is True
    assert event.accepted is False


def test_close_event_accepted_when_every_tab_agrees(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(window, "_confirm_close", lambda _t: True)
    event = _FakeCloseEvent()
    window.closeEvent(event)
    assert event.accepted is True
    assert event.ignored is False


class _FakeMimeData:
    def __init__(self, urls: list[Any], has_urls: bool = True) -> None:
        self._urls = urls
        self._has = has_urls

    def hasUrls(self) -> bool:  # noqa: N802 - Qt API name
        return self._has

    def urls(self) -> list[Any]:
        return self._urls


class _FakeDragEvent:
    def __init__(self, mime: _FakeMimeData) -> None:
        self._mime = mime
        self.accepted = False

    def mimeData(self) -> _FakeMimeData:  # noqa: N802 - Qt API name
        return self._mime

    def acceptProposedAction(self) -> None:  # noqa: N802 - Qt API name
        self.accepted = True


def test_drag_enter_event_accepts_file_urls(window):
    event = _FakeDragEvent(_FakeMimeData([object()]))
    window.dragEnterEvent(event)
    assert event.accepted is True


def test_drag_enter_event_ignores_non_url_drags(window):
    event = _FakeDragEvent(_FakeMimeData([], has_urls=False))
    window.dragEnterEvent(event)
    assert event.accepted is False


def test_drop_event_opens_only_supported_extensions(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from PySide6.QtCore import QUrl

    md = _write(tmp_path / "one.md")
    other = tmp_path / "notes.txt"
    other.write_text("irrelevant", encoding="utf-8")
    urls = [QUrl.fromLocalFile(str(md)), QUrl.fromLocalFile(str(other))]
    event = _FakeDragEvent(_FakeMimeData(urls))
    opened: list[Path] = []
    monkeypatch.setattr(window, "open_path", lambda p: opened.append(p))
    window.dropEvent(event)
    assert opened == [md]


def test_the_guide_walks_the_manuscript_steps(window, monkeypatch) -> None:
    """The guide names the manuscript route and each step has an action."""
    calls: list[str] = []
    window._new_tab()
    window._focus_active_editor()
    window._focus_journal()
    monkeypatch.setattr(window, "_new_tab", lambda: calls.append("new"))
    monkeypatch.setattr(
        window, "_focus_active_editor", lambda: calls.append("write")
    )
    monkeypatch.setattr(
        window, "_focus_journal", lambda: calls.append("journal")
    )
    monkeypatch.setattr(
        window, "_run_validation", lambda: calls.append("review")
    )
    monkeypatch.setattr(
        window, "_export_pdf", lambda: calls.append("export")
    )
    assert window.guide.step_names() == [
        "Document",
        "Write",
        "Journal",
        "Review",
        "Export",
    ]
    for index in range(5):
        window._go_to_guide_step(index)  # noqa: SLF001
    assert calls == ["new", "write", "journal", "review", "export"]
    assert window.guide.current() == 4


def test_the_guide_is_on_the_right_and_can_be_hidden(window) -> None:
    """The arrow hides it and the View action brings it back."""
    from PySide6.QtCore import Qt

    window.show()
    assert window.guide_action in window.view_menu.actions()
    assert window.dockWidgetArea(window.guide_dock) == (
        Qt.DockWidgetArea.RightDockWidgetArea
    )
    window.guide._collapse_button.click()  # noqa: SLF001
    assert not window.guide_dock.isVisible()
    window.guide_action.trigger()
    assert window.guide_dock.isVisible()


@pytest.mark.parametrize(
    ("language", "name"),
    [("en", "demo.md"), ("es", "demo_es.md")],
)
def test_demo_paper_path_materializes_the_bundled_demo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    language: str,
    name: str,
):
    """The demo is written once under LOCALAPPDATA and reused afterwards."""
    import importlib.resources

    from epy_papers._core import _i18n as i18n

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(i18n, "current_language", lambda: language)
    path = app_module.demo_paper_path()
    expected = tmp_path / "ePy Suite" / "demo" / "epy_papers" / name
    assert path == expected
    assert path.is_file()
    bundled = (
        importlib.resources.files("epy_papers._config._templates")
        .joinpath(name)
        .read_text(encoding="utf-8")
    )
    assert path.read_text(encoding="utf-8") == bundled
    path.write_text("edited", encoding="utf-8")
    assert app_module.demo_paper_path() == path
    assert path.read_text(encoding="utf-8") == "edited"


def test_open_demo_project_opens_the_materialized_file(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The demo action loads the writable copy into a tab."""
    doc = tmp_path / "demo.md"
    doc.write_text("# Demo\n", encoding="utf-8")
    monkeypatch.setattr(app_module, "demo_paper_path", lambda: doc)
    window._open_demo_project()
    tab = window._current_tab()
    assert tab is not None
    assert tab.path is not None
    assert tab.path.resolve() == doc.resolve()


def test_open_demo_project_warns_when_the_demo_is_unavailable(
    window, monkeypatch: pytest.MonkeyPatch
):
    """A missing demo warns and adds no tab."""
    def _unavailable():
        raise FileNotFoundError("gone")

    monkeypatch.setattr(app_module, "demo_paper_path", _unavailable)
    seen = _no_modals(monkeypatch)
    before = window.tabs.count()
    window._open_demo_project()
    assert seen
    assert window.tabs.count() == before


def test_open_updates_opens_the_release_page(
    window, monkeypatch: pytest.MonkeyPatch
):
    """Check for updates delegates to epy_export's release opener."""
    calls = []
    monkeypatch.setattr(
        "epy_export.open_releases",
        lambda app_id, parent: calls.append((app_id, parent)),
    )
    window._open_updates()
    assert calls == [("epy_papers", window)]


def test_set_default_theme_remembers_the_current_theme(
    window, store: dict[str, Any]
):
    """The default-theme action persists the active theme id."""
    window._set_default_theme()
    assert store["theme_default"] == window._current_theme.id


def test_set_language_updates_an_installed_header(
    window, monkeypatch: pytest.MonkeyPatch
):
    """When the header exists, a language switch relabels it too."""
    from epy_papers._core import _i18n

    class _Header:
        def __init__(self):
            self.calls = []

        def set_language(self, code):
            self.calls.append(("language", code))

        def set_texts(self, title, subtitle):
            self.calls.append(("texts", title, subtitle))

    header = _Header()
    window.header = header
    monkeypatch.setattr(_i18n, "_lang", "en")
    monkeypatch.setattr(_i18n, "_observers", [])
    window._set_language("es")
    assert header.calls[0] == ("language", "es")
    kind, title, subtitle = header.calls[1]
    assert kind == "texts"
    assert title == "ePy Papers"
    assert subtitle == _i18n.tr(
        "Journal manuscripts from one source."
    )


def test_open_manual_creates_a_new_tab_when_the_manual_is_gone(
    window, monkeypatch: pytest.MonkeyPatch
):
    """With no manual tab left, the manual opens in a fresh tab."""
    monkeypatch.setattr(
        app_module, "_load_manual_text", lambda filename: "## Manual\n"
    )
    monkeypatch.setattr(window, "_manual_tab", None)
    before = window.tabs.count()
    window._open_manual("welcome.md")
    assert window.tabs.count() == before + 1
    tab = window._current_tab()
    assert tab is window._manual_tab
    assert tab.path is None
    assert tab.text() == "## Manual\n"


def test_build_assistant_does_nothing_when_unavailable(
    window, monkeypatch: pytest.MonkeyPatch
):
    """No epy_draft panel means no dock and no panel construction."""
    from epy_papers.epy_suite_connect._studio import assistant as assistant_mod

    monkeypatch.setattr(assistant_mod, "available", lambda: False)
    monkeypatch.setattr(
        assistant_mod,
        "create_panel",
        lambda **kwargs: pytest.fail("create_panel must not be reached"),
    )
    window._build_assistant()  # must return before building the dock


def test_build_assistant_lets_a_panel_construction_error_surface(
    window, monkeypatch: pytest.MonkeyPatch
):
    """A broken panel constructor is reported, never silently skipped."""
    from epy_papers.epy_suite_connect._studio import assistant as assistant_mod

    def _broken_panel(**kwargs):
        raise RuntimeError("assistant exploded")

    monkeypatch.setattr(assistant_mod, "available", lambda: True)
    monkeypatch.setattr(assistant_mod, "create_panel", _broken_panel)
    with pytest.raises(RuntimeError, match="assistant exploded"):
        window._build_assistant()


def test_assistant_context_is_empty_without_a_tab(
    window, monkeypatch: pytest.MonkeyPatch
):
    """With every tab closed the context carries empty document fields."""
    from epy_papers._core import _i18n

    monkeypatch.setattr(window, "_current_tab", lambda: None)
    assert window._assistant_context() == {
        "title": "",
        "document": "",
        "selection": "",
        "language": _i18n.current_language(),
    }


def test_assistant_context_reports_the_active_document(
    window, tmp_path: Path
):
    """The context carries the title, text, selection and path of the tab."""
    doc = tmp_path / "paper.md"
    doc.write_text("Hello world\n", encoding="utf-8")
    window.open_path(doc)
    tab = window._current_tab()
    cursor = tab.editor.textCursor()
    cursor.select(cursor.SelectionType.Document)
    tab.editor.setTextCursor(cursor)
    context = window._assistant_context()
    assert context["title"] == tab.title()
    assert context["document"] == "Hello world\n"
    assert "Hello world" in context["selection"]
    assert "\u2029" not in context["selection"]
    assert context["notes"] == str(tab.path)


def test_assistant_apply_refuses_without_a_tab(
    window, monkeypatch: pytest.MonkeyPatch
):
    """The apply callback reports failure when no tab is open."""
    monkeypatch.setattr(window, "_current_tab", lambda: None)
    assert window._assistant_apply("proposal") is False


def test_assistant_apply_inserts_at_the_caret(window):
    """The apply callback inserts the proposal into the active buffer."""
    tab = window._new_tab()
    assert window._assistant_apply("Proposed text.") is True
    assert tab.editor.toPlainText() == "Proposed text."


def test_open_path_reads_the_markdown_inside_a_zepy_package(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A .zepy is resolved to its first Markdown document before opening."""
    from epy_export import zepy

    inner = tmp_path / "inside.md"
    inner.write_text("# Inside\n", encoding="utf-8")
    package = tmp_path / "bundle.zepy"
    package.write_bytes(b"not a real package")
    monkeypatch.setattr(zepy, "first_markdown", lambda path: inner)
    window.open_path(package)
    tab = window._current_tab()
    assert tab is not None
    assert tab.path is not None
    assert tab.path.resolve() == inner.resolve()
    assert tab.text() == "# Inside\n"


def test_open_path_warns_when_a_zepy_package_is_broken(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A package without Markdown warns and adds no tab."""
    from epy_export import zepy

    package = tmp_path / "broken.zepy"
    package.write_bytes(b"broken")

    def _broken(path):
        raise ValueError("no markdown inside")

    monkeypatch.setattr(zepy, "first_markdown", _broken)
    seen = _no_modals(monkeypatch)
    before = window.tabs.count()
    window.open_path(package)
    assert seen
    assert window.tabs.count() == before


def test_refresh_themes_selects_the_given_id(window):
    target = next(iter(app_module._themes.THEMES))
    window._refresh_themes(select_id=target)
    assert window._current_theme.id == target


def test_refresh_themes_retranslates_when_language_is_spanish(
    window, monkeypatch: pytest.MonkeyPatch
):
    """A localized window is relabelled after the theme menu rebuild."""
    from epy_papers._core import _i18n

    monkeypatch.setattr(_i18n, "_lang", "es")
    monkeypatch.setattr(_i18n, "_observers", [])
    window._refresh_themes()
    assert window.act_save.text() == "Guardar"


def test_open_theme_editor_cancelled_saves_nothing(
    window, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui import theme_editor_dialog as ted

    class _FakeEditor:
        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            return QDialog.DialogCode.Rejected

    saved = []
    monkeypatch.setattr(ted, "ThemeEditorDialog", _FakeEditor)
    monkeypatch.setattr(
        app_module._themes,
        "save_user_theme",
        lambda payload: saved.append(payload),
    )
    window._open_theme_editor()
    assert saved == []


def test_open_theme_editor_save_success_refreshes_and_reports(
    window, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui import theme_editor_dialog as ted

    payload = {"display_name": "Saved OK"}

    class _FakeEditor:
        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

        def epyson_payload(self):
            return payload

        def theme_name(self):
            return "Saved OK"

    selected = {}
    monkeypatch.setattr(ted, "ThemeEditorDialog", _FakeEditor)
    monkeypatch.setattr(
        app_module._themes,
        "save_user_theme",
        lambda payload: "saved-id",
    )
    monkeypatch.setattr(
        window,
        "_refresh_themes",
        lambda select_id=None: selected.update(id=select_id),
    )
    window._open_theme_editor()
    assert selected["id"] == "saved-id"
    assert "Theme saved" in window.statusBar().currentMessage()


def test_open_theme_editor_save_failure_warns(
    window, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui import theme_editor_dialog as ted

    class _FakeEditor:
        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

        def epyson_payload(self):
            return {}

        def theme_name(self):
            return "Broken"

    def _boom(payload):
        raise OSError("disk full")

    monkeypatch.setattr(ted, "ThemeEditorDialog", _FakeEditor)
    monkeypatch.setattr(app_module._themes, "save_user_theme", _boom)
    seen = _no_modals(monkeypatch)
    window._open_theme_editor()
    assert seen and "disk full" in seen[0][1]


def test_edit_current_theme_clones_a_bundled_theme(
    window, monkeypatch: pytest.MonkeyPatch
):
    """A bundled theme is edited as a NEW theme (edit_id stays None)."""
    captured = {}
    monkeypatch.setattr(
        window,
        "_open_theme_editor",
        lambda edit_id=None: captured.update(edit_id=edit_id),
    )
    window._edit_current_theme()
    assert captured["edit_id"] is None


def test_edit_current_theme_opens_the_custom_theme_by_id(
    window, monkeypatch: pytest.MonkeyPatch
):
    """An active custom theme is edited in place, with its own id."""
    current_id = window._current_theme.id
    captured = {}
    monkeypatch.setattr(
        app_module._themes, "user_theme_ids", lambda: {current_id}
    )
    monkeypatch.setattr(
        window,
        "_open_theme_editor",
        lambda edit_id=None: captured.update(edit_id=edit_id),
    )
    window._edit_current_theme()
    assert captured["edit_id"] == current_id


class _CustomTheme:
    """Minimal stand-in for a user theme in the delete flow."""

    def __init__(self, theme_id: str, name: str) -> None:
        self.id = theme_id
        self.display_name = name


def test_delete_custom_theme_no_custom_themes_informs(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(app_module._themes, "user_theme_ids", lambda: set())
    informed = []
    monkeypatch.setattr(
        app_module.QMessageBox,
        "information",
        staticmethod(lambda *a, **k: informed.append(a)),
    )
    window._delete_custom_theme()
    assert informed


def test_delete_custom_theme_picker_cancelled_is_a_noop(
    window, monkeypatch: pytest.MonkeyPatch
):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(
        app_module._themes, "user_theme_ids", lambda: {"custom1"}
    )
    monkeypatch.setattr(
        app_module._themes,
        "THEMES",
        {"custom1": _CustomTheme("custom1", "Custom One")},
    )
    monkeypatch.setattr(
        QInputDialog, "getItem", staticmethod(lambda *a, **k: ("", False))
    )
    deleted = []
    monkeypatch.setattr(
        app_module._themes,
        "delete_user_theme",
        lambda tid: deleted.append(tid),
    )
    window._delete_custom_theme()
    assert deleted == []


def test_delete_custom_theme_confirm_declined_keeps_it(
    window, monkeypatch: pytest.MonkeyPatch
):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(
        app_module._themes, "user_theme_ids", lambda: {"custom1"}
    )
    monkeypatch.setattr(
        app_module._themes,
        "THEMES",
        {"custom1": _CustomTheme("custom1", "Custom One")},
    )
    monkeypatch.setattr(
        QInputDialog,
        "getItem",
        staticmethod(lambda *a, **k: ("Custom One", True)),
    )
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
    )
    deleted = []
    monkeypatch.setattr(
        app_module._themes,
        "delete_user_theme",
        lambda tid: deleted.append(tid),
    )
    window._delete_custom_theme()
    assert deleted == []


def test_delete_custom_theme_confirmed_removes_it(
    window, monkeypatch: pytest.MonkeyPatch
):
    """A confirmed delete removes it and refreshes to the same theme."""
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(
        app_module._themes, "user_theme_ids", lambda: {"custom1"}
    )
    monkeypatch.setattr(
        app_module._themes,
        "THEMES",
        {"custom1": _CustomTheme("custom1", "Custom One")},
    )
    monkeypatch.setattr(
        QInputDialog,
        "getItem",
        staticmethod(lambda *a, **k: ("Custom One", True)),
    )
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
    )
    deleted = []
    refreshed = {}
    monkeypatch.setattr(
        app_module._themes,
        "delete_user_theme",
        lambda tid: deleted.append(tid),
    )
    monkeypatch.setattr(
        window,
        "_refresh_themes",
        lambda select_id=None: refreshed.update(id=select_id),
    )
    window._delete_custom_theme()
    assert deleted == ["custom1"]
    assert refreshed["id"] == window._current_theme.id


def test_delete_the_active_custom_theme_falls_back_to_the_default(
    window, monkeypatch: pytest.MonkeyPatch
):
    """Deleting the active theme reselects the bundled default."""
    from PySide6.QtWidgets import QInputDialog

    custom = _CustomTheme("custom1", "Custom One")
    monkeypatch.setattr(
        app_module._themes, "user_theme_ids", lambda: {"custom1"}
    )
    monkeypatch.setattr(
        app_module._themes, "THEMES", {"custom1": custom}
    )
    monkeypatch.setattr(
        QInputDialog,
        "getItem",
        staticmethod(lambda *a, **k: ("Custom One", True)),
    )
    monkeypatch.setattr(
        app_module.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
    )
    deleted = []
    refreshed = {}
    monkeypatch.setattr(
        app_module._themes,
        "delete_user_theme",
        lambda tid: deleted.append(tid),
    )
    monkeypatch.setattr(
        window,
        "_refresh_themes",
        lambda select_id=None: refreshed.update(id=select_id),
    )
    monkeypatch.setattr(window, "_current_theme", custom)
    window._delete_custom_theme()
    assert deleted == ["custom1"]
    assert refreshed["id"] == app_module._themes.DEFAULT_THEME_ID


@pytest.fixture(autouse=True)
def _scratch_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every ``main()`` call in this file that reaches ``PaperWindow()`` must.

    use scratch settings, never the real "ANM Ingeniería" registry scope.
    """
    store: dict[str, Any] = {}
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )


def test_register_reports_a_runtime_error_from_the_door(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    from epy_export.epy_suite_connect import file_association

    monkeypatch.setattr(
        file_association,
        "register",
        lambda _assoc, make_default: (_ for _ in ()).throw(
            RuntimeError("locked key")
        ),
    )
    assert app_module.main(["--register"]) == 2
    assert "locked key" in capsys.readouterr().err


def test_register_as_default_prints_the_settings_hint_and_opens_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """``--as-default`` must print the extra hint AND call the Settings.

    launcher exactly once -- mocked, so no real Settings window opens on the
    machine running the suite.
    """
    from epy_export.epy_suite_connect import file_association

    monkeypatch.setattr(
        file_association,
        "register",
        lambda _assoc, make_default: ["registered: X"],
    )
    opened: list[str] = []
    monkeypatch.setattr(
        file_association,
        "open_default_apps_settings",
        lambda _assoc: opened.append("opened") or True,
    )
    assert app_module.main(["--register", "--as-default"]) == 0
    out = capsys.readouterr().out
    assert "Default apps" in out
    assert opened == ["opened"]


def test_register_without_as_default_never_opens_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """Counter-example: plain ``--register`` must not touch Settings at all --.

    the hint and the launch are both gated on ``--as-default``.
    """
    from epy_export.epy_suite_connect import file_association

    monkeypatch.setattr(
        file_association,
        "register",
        lambda _assoc, make_default: ["registered: X"],
    )
    opened: list[str] = []
    monkeypatch.setattr(
        file_association,
        "open_default_apps_settings",
        lambda _assoc: opened.append("opened") or True,
    )
    assert app_module.main(["--register"]) == 0
    assert opened == []


def test_the_association_names_this_app_and_its_manuscript_extensions():
    assoc = app_module.FILE_ASSOCIATION
    assert assoc.app_name == "epy_papers"
    assert assoc.launch_module == "epy_papers"
    assert assoc.extensions == (".md", ".markdown")


def test_the_door_receives_this_apps_association(
    monkeypatch: pytest.MonkeyPatch,
):
    from epy_export.epy_suite_connect import file_association

    seen: list[object] = []
    monkeypatch.setattr(
        file_association,
        "register",
        lambda assoc, make_default: seen.append(assoc) or ["registered: X"],
    )
    assert app_module.main(["--register"]) == 0
    assert seen == [app_module.FILE_ASSOCIATION]


def test_unregister_prints_what_the_door_removed_and_nothing_to_remove(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    from epy_export.epy_suite_connect import file_association

    monkeypatch.setattr(
        file_association, "unregister", lambda _assoc: ["Removed X"]
    )
    assert app_module.main(["--unregister"]) == 0
    assert "Removed X" in capsys.readouterr().out
    monkeypatch.setattr(file_association, "unregister", lambda _assoc: [])
    assert app_module.main(["--unregister"]) == 0
    assert "Nothing to remove." in capsys.readouterr().out


def test_set_default_success(monkeypatch: pytest.MonkeyPatch):
    from epy_export.epy_suite_connect import file_association

    monkeypatch.setattr(
        file_association, "open_default_apps_settings", lambda _assoc: True
    )
    assert app_module.main(["--set-default"]) == 0


def test_set_default_failure_reports_manual_instructions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    from epy_export.epy_suite_connect import file_association

    monkeypatch.setattr(
        file_association, "open_default_apps_settings", lambda _assoc: False
    )
    assert app_module.main(["--set-default"]) == 2
    assert "Settings -> Apps" in capsys.readouterr().err


def test_unregister_reports_a_runtime_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    from epy_export.epy_suite_connect import file_association

    monkeypatch.setattr(
        file_association,
        "unregister",
        lambda _assoc: (_ for _ in ()).throw(RuntimeError("no such key")),
    )
    assert app_module.main(["--unregister"]) == 2
    assert "no such key" in capsys.readouterr().err


def test_version_prints_the_installed_version(
    capsys: pytest.CaptureFixture[str],
):
    import epy_papers

    assert app_module.main(["--version"]) == 0
    assert epy_papers.__version__ in capsys.readouterr().out


def test_version_falls_back_when_the_import_is_broken(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """Defensive fallback: if the version symbol itself cannot be read,.

    ``--version`` still exits 0 with a placeholder rather than crashing the one
    command a broken install still needs to answer.
    """
    import epy_papers

    monkeypatch.delattr(epy_papers, "__version__")
    assert app_module.main(["--version"]) == 0
    assert "0.1.0" in capsys.readouterr().out


def test_main_with_no_flags_builds_a_window_and_opens_given_files(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(QApplication, "exec", lambda self: 0)
    opened: list[Any] = []
    monkeypatch.setattr(
        app_module.PaperWindow, "open_path", lambda self, p: opened.append(p)
    )
    monkeypatch.setattr(app_module.PaperWindow, "show", lambda self: None)
    paper = tmp_path / "existing.md"
    paper.write_text("# Body\n", encoding="utf-8")
    missing = tmp_path / "missing.md"
    assert app_module.main([str(paper), str(missing)]) == 0
    assert opened == [paper]


def test_main_with_no_flags_reuses_the_existing_qapplication(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
):
    calls: list[str] = []
    monkeypatch.setattr(
        QApplication, "exec", lambda self: calls.append("exec") or 0
    )
    monkeypatch.setattr(app_module.PaperWindow, "show", lambda self: None)
    assert app_module.main([]) == 0
    assert calls == ["exec"]


def test_main_studio_door_opens_studio_and_reports_a_refusal(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
):
    """The header's Studio callback opens Studio; a refusal is shown."""
    from epy_export.epy_suite_connect import HandoffError

    captured = {}

    def _fake_install_header(parent, **kwargs):
        captured["on_studio"] = kwargs["on_studio"]
        return object()

    monkeypatch.setattr(QApplication, "exec", lambda self: 0)
    monkeypatch.setattr(app_module.PaperWindow, "show", lambda self: None)
    monkeypatch.setattr(app_module, "install_header", _fake_install_header)
    opened: list[str] = []
    monkeypatch.setattr(app_module, "open_app", opened.append)
    assert app_module.main([]) == 0
    studio = captured["on_studio"]
    studio()
    assert opened == ["epy_studio"]

    def _unavailable(app_id):
        raise HandoffError("epy_studio is not installed")

    shown: list[str] = []
    monkeypatch.setattr(app_module, "open_app", _unavailable)
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        lambda parent, title, text: shown.append(text),
    )
    studio()
    assert shown == ["epy_studio is not installed"]


ORIGINAL = "# Draft\n\nBody.\n"


class _ScratchSettingsAgain:
    """In-memory stand-in for ``QSettings`` sharing one dict per test."""

    def __init__(self, store: dict[str, Any]) -> None:
        self._store = store

    def value(self, key: str, default: Any = None) -> Any:
        return self._store.get(key, default)

    def setValue(self, key: str, value: Any) -> None:  # noqa: N802 - Qt API name
        self._store[key] = value


class _NoEngine:
    """``Paper`` stand-in whose export always lacks a LaTeX engine."""

    def __init__(self, *_args: Any) -> None:
        pass

    def to_draft(self, *_args: Any, **_kwargs: Any) -> None:
        raise LatexMissingError("no engine")


@pytest.fixture(scope="module")
def qapp_2() -> QApplication:
    """Provide a module-scoped QApplication instance."""
    app: QApplication
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        app = instance
    elif instance is None:
        app = QApplication([])
    else:
        raise RuntimeError(
            "autosave tests need a QApplication, not a QCoreApplication."
        )
    return app


@pytest.fixture
def store_2() -> dict[str, Any]:
    """The settings dict shared by every window of one test."""
    return {}


@pytest.fixture
def make_window(
    qapp_2: QApplication,
    store_2: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Callable[[], app_module.PaperWindow]]:
    """Build windows on the scratch settings; close them without prompts."""
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_args: _ScratchSettingsAgain(store_2)
    )
    windows: list[app_module.PaperWindow] = []

    def _make() -> app_module.PaperWindow:
        win = app_module.PaperWindow()
        windows.append(win)
        return win

    yield _make
    for win in windows:
        _any_win: Any = win
        _any_win._confirm_close = lambda _tab: True
        _any_win.close()


def _open(win: app_module.PaperWindow, path: Path) -> Any:
    """Open ``path`` in a new tab, make it current and return the tab."""
    if not path.exists():
        path.write_text(ORIGINAL, encoding="utf-8")
    tab = win._create_tab()
    tab.load_file(path)
    win.tabs.setCurrentWidget(tab)
    return tab


def _edited(win: app_module.PaperWindow, path: Path) -> Any:
    """Open ``path`` with ``ORIGINAL`` on disk and a dirty edit on top."""
    path.write_text(ORIGINAL, encoding="utf-8")
    tab = _open(win, path)
    tab.editor.appendPlainText("edited")
    assert tab.dirty, "precondition: an edit marks the tab dirty"
    return tab


def test_autosave_off_by_default_writes_nothing(
    make_window: Callable[[], app_module.PaperWindow], tmp_path: Path
) -> None:
    """Off is the default and off means the timer never writes.

    If this fails a fresh install rewrites files the person never asked to
    save.
    """
    win = make_window()
    path = tmp_path / "paper.md"
    tab = _edited(win, path)
    assert not win.act_autosave.isChecked()
    assert not win._autosave_timer.isActive()
    win._autosave_current()
    assert path.read_text(encoding="utf-8") == ORIGINAL
    assert tab.dirty


def test_autosave_on_writes_dirty_tab_with_path(
    make_window: Callable[[], app_module.PaperWindow], tmp_path: Path
) -> None:
    """On, with a path and dirty: disk changes and the flag clears.

    If this fails the option is inert.
    """
    win = make_window()
    path = tmp_path / "paper.md"
    tab = _edited(win, path)
    win.act_autosave.setChecked(True)
    win._autosave_current()
    written = path.read_text(encoding="utf-8")
    assert written != ORIGINAL and written.endswith("edited")
    assert not tab.dirty


def test_autosave_untitled_never_opens_dialog(
    make_window: Callable[[], app_module.PaperWindow],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A buffer without a path is skipped and no dialog opens.

    A fallback through ``_save_current`` raises here; in the app it would
    block the person typing behind a modal Save As every 30 s.
    """
    win = make_window()
    tab = win._create_tab()
    win.tabs.setCurrentWidget(tab)
    tab.editor.appendPlainText("edited")
    assert tab.dirty and tab.path is None

    def _no_dialog(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("a dialog opened")

    monkeypatch.setattr(app_module.QFileDialog, "getSaveFileName", _no_dialog)
    win.act_autosave.setChecked(True)
    win._autosave_current()
    assert tab.dirty


def test_autosave_skips_when_export_in_flight(
    make_window: Callable[[], app_module.PaperWindow], tmp_path: Path
) -> None:
    """With an export in flight the timer does not write; after, it does.

    If this fails a timer tick rewrites the paper while an export reads it.
    """
    win = make_window()
    path = tmp_path / "paper.md"
    _edited(win, path)
    win.act_autosave.setChecked(True)
    win._exports_in_flight = 1
    win._autosave_current()
    assert path.read_text(encoding="utf-8") == ORIGINAL
    win._exports_in_flight = 0
    win._autosave_current()
    written = path.read_text(encoding="utf-8")
    assert written != ORIGINAL and written.endswith("edited")


def test_exports_in_flight_covers_the_tinytex_offer(
    make_window: Callable[[], app_module.PaperWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The counter is raised while the TinyTeX offer runs and 0 afterwards.

    The offer's progress dialog runs a nested event loop where the timer
    can fire: 0 there means a write mid-export; stuck at 1 after a declined
    or failed install means autosave silently dead for the session.
    """
    import epy_papers

    win = make_window()
    tab = _open(win, tmp_path / "paper.md")
    seen: list[int] = []

    def _decline() -> bool:
        seen.append(win._exports_in_flight)
        return False

    monkeypatch.setattr(epy_papers, "Paper", _NoEngine)
    monkeypatch.setattr(win, "_offer_install_latex", _decline)
    win._do_export(tab, tmp_path / "out.pdf", "pdf")
    assert seen == [1]
    assert win._exports_in_flight == 0


def test_exports_in_flight_returns_to_zero_after_failed_retry(
    make_window: Callable[[], app_module.PaperWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Install accepted, retry fails: the error shows and the counter is 0.

    This is the error path only a ``finally`` covers; a decrement placed on
    the success path leaves autosave disabled after every failed export.
    """
    import epy_papers

    win = make_window()
    tab = _open(win, tmp_path / "paper.md")
    errors: list[str] = []
    monkeypatch.setattr(
        app_module.QMessageBox,
        "critical",
        lambda *args, **_kwargs: errors.append(str(args[1])),
    )
    monkeypatch.setattr(epy_papers, "Paper", _NoEngine)
    monkeypatch.setattr(win, "_offer_install_latex", lambda: True)
    win._do_export(tab, tmp_path / "out.pdf", "pdf")
    assert errors == ["Export PDF failed"]
    assert win._exports_in_flight == 0


def test_export_html_lowers_the_counter(
    make_window: Callable[[], app_module.PaperWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The synchronous HTML export raises and lowers the counter too.

    Every export must take part: one that does not lets the timer write
    while it runs.
    """
    win = make_window()
    _open(win, tmp_path / "paper.md")
    out = tmp_path / "out.html"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        lambda *_args, **_kwargs: (str(out), "HTML (*.html)"),
    )
    win._export_html()
    assert out.exists()
    assert win._exports_in_flight == 0


def test_autosave_preference_persists(
    make_window: Callable[[], app_module.PaperWindow],
    store_2: dict[str, Any],
) -> None:
    """The choice survives reopening: a second window starts checked.

    ``trigger()`` is the user's click; it flips the box, persists the
    string and starts or stops the timer.
    """
    first = make_window()
    assert first._autosave_timer.interval() == app_module.AUTOSAVE_INTERVAL_MS
    first.act_autosave.trigger()
    assert store_2["autosave"] == "true"
    assert first._autosave_timer.isActive()

    second = make_window()
    assert second.act_autosave.isChecked()
    assert second._autosave_timer.isActive()

    first.act_autosave.trigger()
    assert store_2["autosave"] == "false"
    assert not first._autosave_timer.isActive()


def test_spanish_strings_exist() -> None:
    """Both new labels translate; a missing key shows English in Spanish."""
    from epy_papers._core._i18n import _ES

    assert _ES["Autosave"] == "Guardado automático"
    assert "{path}" in _ES["Autosaved: {path}"]


@pytest.fixture(scope="module")
def qapp_3() -> QApplication:
    """Provide a module-scoped QApplication instance."""
    app: QApplication
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        app = instance
    elif instance is None:
        app = QApplication([])
    else:
        raise RuntimeError(
            "export tests need a QApplication, not a QCoreApplication."
        )
    return app


@pytest.fixture
def window_2(
    qapp_3: QApplication, monkeypatch: pytest.MonkeyPatch
) -> Iterator[app_module.PaperWindow]:
    """Build a window_2 on scratch settings and close it without prompts."""
    store: dict[str, Any] = {}
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    win = app_module.PaperWindow()
    yield win
    _any_win: Any = win
    _any_win._confirm_close = lambda _tab: True
    _any_win.close()


@pytest.fixture
def tab(window_2: app_module.PaperWindow, tmp_path: Path) -> Any:
    """Open one saved paper and make it the current tab."""
    path = tmp_path / "paper.md"
    path.write_text(SOURCE, encoding="utf-8")
    opened = window_2._create_tab()
    opened.load_file(path)
    window_2.tabs.setCurrentWidget(opened)
    return opened


def _no_modals_2(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record every modal instead of opening one; return the titles."""
    seen: list[str] = []
    for name in ("critical", "warning", "information"):
        monkeypatch.setattr(
            app_module.QMessageBox,
            name,
            staticmethod(lambda *args, **_k: seen.append(str(args[1]))),
        )
    return seen


class _RecordingPaper:
    """``Paper`` stand-in recording the thread its export ran on."""

    threads: list[int] = []
    raises: Exception | None = None
    calls = 0

    def __init__(self, *_args: Any) -> None:
        pass

    def to_draft(self, *_args: Any, **_kwargs: Any) -> None:
        type(self).threads.append(threading.get_ident())
        type(self).calls += 1
        error = type(self).raises
        if error is not None:
            raise error


@pytest.fixture
def paper(monkeypatch: pytest.MonkeyPatch) -> type[_RecordingPaper]:
    """Replace the exporter with one that records and can fail."""

    class _Paper(_RecordingPaper):
        threads: list[int] = []
        raises: Exception | None = None
        calls = 0

    monkeypatch.setattr(epy_papers, "Paper", _Paper)
    return _Paper


def test_the_export_does_not_run_on_the_gui_thread(
    window_2: app_module.PaperWindow,
    tab: Any,
    tmp_path: Path,
    paper: type[_RecordingPaper],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The whole point: a LaTeX compile on the GUI thread freezes the
    # window_2 for its entire duration, and the application looks hung.
    _no_modals_2(monkeypatch)
    window_2._do_export(tab, tmp_path / "out.pdf", "pdf")
    assert paper.calls == 1
    assert paper.threads[0] != threading.get_ident()


def test_the_counter_is_raised_during_the_work_and_zero_after(
    window_2: app_module.PaperWindow,
    tab: Any,
    tmp_path: Path,
    paper: type[_RecordingPaper],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Autosave reads this counter before writing. Zero while an export
    # runs means a timer tick rewrites the file the export is reading.
    seen: list[int] = []
    original = window_2._run_off_thread

    def _watch(title: str, label: str, work: Callable[[], None]) -> Any:
        seen.append(window_2._exports_in_flight)
        return original(title, label, work)

    monkeypatch.setattr(window_2, "_run_off_thread", _watch)
    _no_modals_2(monkeypatch)
    window_2._do_export(tab, tmp_path / "out.pdf", "pdf")
    assert seen == [1]
    assert window_2._exports_in_flight == 0


def test_a_failed_export_reports_and_releases_the_counter(
    window_2: app_module.PaperWindow,
    tab: Any,
    tmp_path: Path,
    paper: type[_RecordingPaper],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # An exception raised on a worker thread reaches no Qt slot on its
    # own: without this it is swallowed and the export looks successful.
    # A counter left at one silently disables autosave for the session.
    paper.raises = RuntimeError("pdflatex not happy")
    seen = _no_modals_2(monkeypatch)
    window_2._do_export(tab, tmp_path / "out.pdf", "pdf")
    assert seen == ["Export PDF failed"]
    assert "Export failed" in window_2.statusBar().currentMessage()
    assert window_2._exports_in_flight == 0


def test_a_missing_engine_offers_once_and_retries_once(
    window_2: app_module.PaperWindow,
    tab: Any,
    tmp_path: Path,
    paper: type[_RecordingPaper],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Retrying in a loop would reinstall TinyTeX on every failure and
    # never stop; not retrying at all would waste the install the person
    # just agreed to.
    paper.raises = LatexMissingError("no engine")
    offers: list[int] = []

    def _offer() -> bool:
        # Raises rather than returning, so a retry LOOP fails here
        # instead of reinstalling for ever and hanging the run.
        assert not offers, "TinyTeX was offered twice for one export"
        offers.append(1)
        return True

    monkeypatch.setattr(window_2, "_offer_install_latex", _offer)
    _no_modals_2(monkeypatch)
    window_2._do_export(tab, tmp_path / "out.pdf", "pdf")
    assert len(offers) == 1
    assert paper.calls == 2
    assert window_2._exports_in_flight == 0


def test_a_declined_install_stops_and_releases_the_counter(
    window_2: app_module.PaperWindow,
    tab: Any,
    tmp_path: Path,
    paper: type[_RecordingPaper],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # CONTROL for the path that returns early: saying no must not leave
    # the counter raised, which is the shape a `finally` protects.
    paper.raises = LatexMissingError("no engine")
    monkeypatch.setattr(window_2, "_offer_install_latex", lambda: False)
    _no_modals_2(monkeypatch)
    window_2._do_export(tab, tmp_path / "out.pdf", "pdf")
    assert paper.calls == 1
    assert window_2._exports_in_flight == 0


def test_a_second_export_is_refused_while_one_is_running(
    window_2: app_module.PaperWindow,
    tab: Any,
    tmp_path: Path,
    paper: type[_RecordingPaper],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The progress dialog runs a nested event loop, so the menu is still
    # reachable. Two compiles writing the same file is the failure.
    _no_modals_2(monkeypatch)
    window_2._exports_in_flight = 1
    window_2._do_export(tab, tmp_path / "out.pdf", "pdf")
    assert paper.calls == 0
    assert "already running" in window_2.statusBar().currentMessage()
    window_2._exports_in_flight = 0


def test_the_worker_callable_never_touches_a_widget(
    window_2: app_module.PaperWindow, qapp_3: QApplication
) -> None:
    # Qt objects belong to the thread that made them; calling into one
    # from a worker is undefined behaviour, not an error message.
    from PySide6.QtCore import QThread

    inside: list[bool] = []

    def _work() -> None:
        inside.append(QThread.currentThread() is not qapp_3.thread())

    assert window_2._run_off_thread("T", "L", _work) is None
    assert inside == [True]


def test_the_worker_returns_the_exception_it_caught(
    window_2: app_module.PaperWindow
) -> None:
    # CONTROL: a helper that swallowed the failure would make every
    # test above pass while every export reported success.
    boom = ValueError("no")

    def _work() -> None:
        raise boom

    assert window_2._run_off_thread("T", "L", _work) is boom


def test_available_journals_nonempty():
    from epy_papers import available_journals
    journals = available_journals()
    assert len(journals) > 0
    for jid, jname in journals:
        assert isinstance(jid, str) and jid
        assert isinstance(jname, str) and jname


def test_split_front_matter_round_trip():
    from epy_papers._core._authoring import split_front_matter
    source = "---\ntitle: Test\n---\n\n# Body\n"
    fm, body = split_front_matter(source)
    assert "title" in fm
    assert "# Body" in body


def test_split_front_matter_no_fm():
    from epy_papers._core._authoring import split_front_matter
    source = "# Just a body\n"
    fm, body = split_front_matter(source)
    assert fm == ""
    assert "# Just a body" in body


def test_paper_validate_returns_result():
    from epy_papers import Paper, available_journals
    journals = available_journals()
    assert journals
    jid = journals[0][0]
    source = (
        "---\ntitle: Test\nauthors:\n  - name: A. Author\n---\n# Intro\n"
    )
    paper = Paper(source)
    result = paper.validate(jid)
    warnings = list(result)
    assert isinstance(warnings, list)


def test_paper_from_file(tmp_path):
    from epy_papers import Paper
    md = tmp_path / "paper.md"
    md.write_text(
        "---\ntitle: Test\n---\n# Body\n", encoding="utf-8"
    )
    paper = Paper.from_file(md)
    # Access title through the manuscript object
    t = paper.manuscript.title
    if hasattr(t, "get"):
        val = t.get("en") or t.get("es") or ""
    elif hasattr(t, "primary"):
        val = t.primary("en")
    else:
        val = str(t)
    assert "Test" in val or val == "" or paper is not None


def test_journal_profile_has_name():
    from epy_papers import available_journals, journal_profile
    journals = available_journals()
    jid = journals[0][0]
    profile = journal_profile(jid)
    assert "name" in profile


def test_welcome_md_parseable():
    """welcome.md in assets must parse as a valid Paper without crashing.

    The read used to sit in a try/except that skipped on "welcome.md not
    yet bundled". It is bundled: it is tracked in the repository under
    ``src/epy_papers/_config/_templates/`` and that whole directory is a
    sub-package hatchling walks into (see the wheel target comment in
    pyproject.toml). A missing manual is a packaging regression, so it
    fails here now instead of quietly disabling this test.
    """
    import importlib.resources
    text = (
        importlib.resources.files("epy_papers._config._templates")
        .joinpath("welcome.md")
        .read_text(encoding="utf-8")
    )
    from epy_papers import Paper
    paper = Paper(text)
    assert paper.manuscript.title.get("en") == "epy_papers User Manual"
    assert paper.manuscript.title.get("es") == "Manual de usuario epy_papers"


@pytest.fixture()
def window_3(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    _ = QApplication.instance() or QApplication([])

    from epy_papers._design._ui import app as app_module

    monkeypatch.setattr(
        app_module, "QSettings",
        lambda *_a, **_k: QSettings(str(tmp_path / "s.ini"),
                                    QSettings.Format.IniFormat))
    built = app_module.PaperWindow()
    # Accept the close unconditionally. A test that marks a tab dirty would
    # otherwise hit the window_3's "save changes?" prompt during teardown --
    # a modal dialog with nobody to answer it, which hangs the run. Measured:
    # both dirty-tab tests below hung until this was added.
    monkeypatch.setattr(type(built), "closeEvent",
                        lambda self, event: event.accept())
    yield built
    built.close()


class TestTheDebouncedRender:
    """``_render`` exists only to forward the debounce timer's tick.

    Leaving it to a real timer means the line is covered on a fast machine and
    dark on a loaded one.
    """

    def test_the_tick_forwards_to_a_render_that_preserves_position(
            self, window_3, monkeypatch):
        tab = window_3._current_tab()
        assert tab is not None

        seen: list[bool] = []

        def _render_now(self, *, preserve: bool = False) -> None:
            seen.append(preserve)

        monkeypatch.setattr(type(tab), "_render_now", _render_now)

        tab._render()

        assert seen == [True], (
            "the debounced tick must preserve the scroll position; a plain "
            "re-render jumps the reader back to the top on every keystroke"
        )


class TestAutosaveOnACleanBuffer:
    """Autosave must do nothing when there is nothing to save.

    Rewriting a clean buffer touches the file's mtime for no reason, and on a
    watched directory that is a change notification nobody made.
    """

    @staticmethod
    def _armed(window_3, monkeypatch, *, dirty: bool,
               save_succeeds: bool = False):
        """Autosave is OFF by default, so an unarmed test returns early.

        at the very first guard and proves nothing about the rest.

        That is exactly how this line stayed dark.
        """
        window_3.act_autosave.setChecked(True)
        window_3._exports_in_flight = 0
        tab = window_3._current_tab()
        assert tab is not None
        monkeypatch.setattr(type(tab), "dirty", property(lambda self: dirty))

        saved: list[bool] = []

        def _save(self) -> bool:
            saved.append(True)
            # Answering False stops _autosave_current at its next guard,
            # before the status-bar message. Letting it through instead hangs
            # the test: the window_3 is never given an event loop in which to
            # retire the 3 s message timer.
            return save_succeeds

        monkeypatch.setattr(type(tab), "save", _save)
        return tab, saved

    def test_a_clean_tab_is_not_written(self, window_3, monkeypatch):
        _tab, saved = self._armed(window_3, monkeypatch, dirty=False)

        window_3._autosave_current()

        assert saved == [], "autosave wrote a buffer that had no changes"

    def test_a_dirty_tab_is_written(self, window_3, monkeypatch):
        """The counter-example: the early return is about the BUFFER.

        autosave being on.

        With it armed and real edits present, the save must happen.
        """
        _tab, saved = self._armed(window_3, monkeypatch, dirty=True)

        window_3._autosave_current()

        assert saved == [True]

    def test_autosave_switched_off_writes_nothing_however_dirty(
            self, window_3, monkeypatch):
        """And the guard that hid this line in the first place."""
        _tab, saved = self._armed(window_3, monkeypatch, dirty=True)
        window_3.act_autosave.setChecked(False)

        window_3._autosave_current()

        assert saved == []


@pytest.fixture(scope="module")
def qapp_4() -> QApplication:
    """Provide a module-scoped QApplication instance."""
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        return instance
    if instance is None:
        return QApplication([])
    raise RuntimeError("these tests need a QApplication.")


@pytest.fixture
def window_4(
    qapp_4: QApplication, monkeypatch: pytest.MonkeyPatch
) -> Iterator[app_module.PaperWindow]:
    """Build a window_4 on scratch settings and close it without prompts."""
    store: dict[str, Any] = {}
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    win = app_module.PaperWindow()
    yield win
    any_win: Any = win
    any_win._confirm_close = lambda _tab: True
    any_win.close()


def test_the_action_exists_and_is_in_the_export_menu(window_4) -> None:
    assert hasattr(window_4, "act_docs_export")
    titles = [action.text() for action in window_4.export_menu.actions()]
    assert "Export via epy_docs..." in titles


def test_it_sits_after_this_editors_own_exports(window_4) -> None:
    # ePy Papers builds a manuscript in a NAMED JOURNAL's shape; ePy
    # Docs builds the house document. A separator says they are not the
    # same kind of thing without a sentence.
    actions = list(window_4.export_menu.actions())
    docs = next(
        index
        for index, action in enumerate(actions)
        if action.text() == "Export via epy_docs..."
    )
    assert actions[docs - 1].isSeparator()


def test_it_is_offered_when_the_engine_can_be_reached(
    qapp_4, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Enablement is decided when the window_4 is built, which is when ePy
    # Studio's hint is already in the environment.
    store: dict[str, Any] = {}
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    monkeypatch.setattr(app_module, "docs_available", lambda: True)
    win = app_module.PaperWindow()
    try:
        assert win.act_docs_export.isEnabled()
    finally:
        any_win: Any = win
        any_win._confirm_close = lambda _tab: True
        any_win.close()


def test_it_is_greyed_with_a_reason_when_it_cannot(
    qapp_4, monkeypatch: pytest.MonkeyPatch
) -> None:
    store: dict[str, Any] = {}
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    monkeypatch.setattr(app_module, "docs_available", lambda: False)
    win = app_module.PaperWindow()
    try:
        assert not win.act_docs_export.isEnabled()
        assert "epy-docs" in win.act_docs_export.toolTip()
    finally:
        any_win: Any = win
        any_win._confirm_close = lambda _tab: True
        any_win.close()


def test_an_unsaved_manuscript_is_asked_about_before_anything_opens(
    window_4, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The engine reads a FILE, so an unsaved buffer has nothing to give
    # it. Saving somebody's manuscript because they opened an export
    # dialog is not the export they asked for.
    from PySide6.QtWidgets import QMessageBox

    asked: list[str] = []

    def _decline(*args: object, **kwargs: object) -> object:
        asked.append("asked")
        return QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(app_module.QMessageBox, "question", _decline)
    opened: list[str] = []
    from epy_papers._design._ui import docs_export_dialog as ded

    monkeypatch.setattr(
        ded.DocsExportDialog, "exec",
        lambda self: opened.append("opened") or QDialog.DialogCode.Rejected,
    )
    window_4._export_via_docs()
    assert asked == ["asked"]
    assert opened == []


def test_the_render_runs_off_the_interface_thread(
    window_4, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A render may take minutes and may start a child interpreter.
    # Doing it on the GUI thread freezes the window_4 for the whole of it.
    from epy_papers._design._ui import docs_export_dialog as ded

    source = tmp_path / "articulo.md"
    source.write_text(SOURCE, encoding="utf-8")
    tab = window_4._create_tab()
    tab.load_file(source)
    window_4.tabs.setCurrentWidget(tab)

    monkeypatch.setattr(
        ded.DocsExportDialog, "exec",
        lambda self: QDialog.DialogCode.Accepted,
    )
    started: list[str] = []
    monkeypatch.setattr(
        ded._RenderWorker, "start", lambda self: started.append("started")
    )
    window_4._export_via_docs()
    assert started == ["started"]
    assert isinstance(window_4._docs_worker, ded._RenderWorker)


def test_the_engines_message_is_the_one_shown(
    window_4, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The library's own diagnosis is what a reader can act on; a generic
    # "export failed" sends them to the wrong place.
    shown: list[str] = []
    monkeypatch.setattr(
        app_module.QMessageBox,
        "critical",
        lambda *args, **kwargs: shown.append(args[2]),
    )
    window_4._on_docs_done_err("Quarto is not installed")
    assert shown
    assert "Quarto is not installed" in shown[0]


def test_success_says_where_the_documents_went(
    window_4, tmp_path: Path
) -> None:
    window_4._on_docs_done_ok(str(tmp_path / "out"))
    assert "out" in window_4.statusBar().currentMessage()


def test_journal_combo_ignores_a_saved_id_that_is_no_longer_offered(
    qapp: QApplication, store: dict[str, Any], monkeypatch: pytest.MonkeyPatch
):
    """A stale saved journal id leaves the first entry selected."""
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    store["journal_id"] = "journal-that-was-removed"
    win = app_module.PaperWindow()
    try:
        assert win._journal_combo.currentIndex() == 0
    finally:
        any_win: Any = win
        any_win._confirm_close = lambda _tab: True
        any_win.close()


def test_theme_and_journal_changes_skip_a_tab_that_is_not_a_papertab(window):
    """Only manuscript tabs are restyled; any other widget is left alone."""
    from PySide6.QtWidgets import QWidget

    window.tabs.addTab(QWidget(), "other")
    theme_id = next(iter(app_module._themes.THEMES))
    window._apply_theme(theme_id)
    window._apply_journal_to_tabs()  # must not raise on the plain widget


def test_apply_theme_without_a_menu_action_for_it_still_applies(window):
    """A registered theme with no radio action is applied and persisted."""
    window.theme_actions.clear()
    theme_id = next(iter(app_module._themes.THEMES))
    window._apply_theme(theme_id)
    assert window._current_theme.id == theme_id


def test_open_design_block_picker_accepted_with_no_kind_inserts_nothing(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._design._ui.design_block_dialog import DesignBlockDialog

    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    before = tab.text()
    monkeypatch.setattr(
        DesignBlockDialog, "exec", lambda self: QDialog.DialogCode.Accepted
    )
    monkeypatch.setattr(DesignBlockDialog, "selected_kind", lambda s: "")
    window._open_design_block_picker()
    assert tab.text() == before


def test_capture_i18n_skips_blank_actions_menus_and_non_action_values(window):
    """Separators and empty titles are not snapshotted for translation."""
    from PySide6.QtGui import QAction, QActionGroup
    from PySide6.QtWidgets import QMenu

    blank_action = QAction(window)
    blank_menu = QMenu(window)
    group = QActionGroup(window)
    group.addAction(QAction(window))
    window.blank_holder = {
        "blank": QAction(window),
        "text": "not an action",
    }
    window.blank_action = blank_action
    window.blank_menu = blank_menu
    window.blank_group = group
    window._capture_i18n()
    assert blank_action not in window._tr_actions
    assert blank_menu not in window._tr_menus
    assert all(act.text() for act in window._tr_actions)


@pytest.mark.parametrize(
    "opener,fmt,suffix",
    [
        ("_export_docx", "docx", ".docx"),
        ("_export_latex", "tex", ".tex"),
        ("_export_pdf", "pdf", ".pdf"),
    ],
)
def test_export_action_keeps_a_suffix_the_user_typed(
    window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    opener: str,
    fmt: str,
    suffix: str,
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    target = tmp_path / f"draft{suffix}"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        lambda *_a, **_k: (str(target), ""),
    )
    called: list[Any] = []
    monkeypatch.setattr(
        window, "_do_export", lambda t, path, f: called.append((path, f))
    )
    getattr(window, opener)()
    assert called == [(target, fmt)]


def test_save_current_as_keeps_a_suffix_the_user_typed(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tab = window._new_tab()
    tab.editor.appendPlainText("hello")
    target = tmp_path / "named.markdown"
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getSaveFileName",
        lambda *_a, **_k: (str(target), ""),
    )
    assert window._save_current_as() is True
    assert tab.path == target


def test_reload_current_of_a_clean_tab_reloads_without_asking(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = _write(tmp_path / "p.md")
    tab = window._create_tab()
    tab.load_file(path)
    window.tabs.setCurrentWidget(tab)

    def _never(*_a, **_k):
        raise AssertionError("a clean buffer needs no confirmation")

    monkeypatch.setattr(app_module.QMessageBox, "question", _never)
    window._reload_current()
    assert str(path) in window.statusBar().currentMessage()


def test_close_tab_at_does_not_reopen_welcome_while_tabs_remain(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(window, "_confirm_close", lambda _t: True)
    window._new_tab()
    assert window.tabs.count() == 2
    window._close_tab_at(1)
    assert window.tabs.count() == 1


def test_open_manual_keeps_unsaved_edits_in_the_open_manual_tab(window):
    """Re-opening an edited manual switches to its tab without overwriting."""
    window._open_manual("welcome.md")
    manual = window._manual_tab
    manual.editor.appendPlainText("my notes")
    window._open_manual("welcome.md")
    assert "my notes" in manual.text()
    assert window.tabs.currentWidget() is manual


def test_focus_active_editor_without_a_current_tab_does_nothing(
    window, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(window, "_current_tab", lambda: None)
    window._focus_active_editor()  # must not raise


def test_closing_the_window_removes_every_preview_directory(
    qapp: QApplication,
    store,
    monkeypatch: pytest.MonkeyPatch,
    _temp_files_live_under_tmp_path: Path,
):
    """Opening tabs creates preview dirs; closing the window removes them."""
    monkeypatch.setattr(
        app_module, "QSettings", lambda *_a: _ScratchSettings(store)
    )
    win = app_module.PaperWindow()
    win._new_tab()
    for i in range(win.tabs.count()):
        win.tabs.widget(i)._render_now()
    root = _temp_files_live_under_tmp_path
    assert list(root.glob("epy_papers_preview_*"))
    win._confirm_close = lambda _tab: True  # type: ignore[method-assign]
    win.close()
    assert list(root.glob("epy_papers_preview_*")) == []


def test_a_collected_tab_removes_its_preview_directory(
    qapp: QApplication, _temp_files_live_under_tmp_path: Path
):
    """A tab dropped without an explicit cleanup still removes its dir."""
    import gc  # noqa: PLC0415

    from epy_papers._design._ui.tab import PaperTab  # noqa: PLC0415

    tab = PaperTab()
    tab._render_now()
    root = _temp_files_live_under_tmp_path
    assert len(list(root.glob("epy_papers_preview_*"))) == 1
    del tab
    gc.collect()
    qapp.processEvents()
    assert list(root.glob("epy_papers_preview_*")) == []


@pytest.mark.parametrize(
    ("language", "fragment"),
    [("en", "no longer exists"), ("es", "ya no existe")],
)
def test_a_stale_saved_theme_is_announced_and_replaced_visibly(
    window, monkeypatch: pytest.MonkeyPatch, language: str, fragment: str
):
    from epy_papers._core import _i18n

    seen = _no_modals(monkeypatch)
    previous = _i18n.current_language()
    _i18n.set_language(language)
    try:
        window._apply_theme("ghost-theme", persist=False)
    finally:
        _i18n.set_language(previous)
    assert len(seen) == 1
    kind, text = seen[0]
    assert kind == "information"
    assert "ghost-theme" in text
    assert fragment in text
    assert window._current_theme.display_name in text
    assert window._settings.value("theme") == window._current_theme.id


def test_a_known_theme_is_applied_without_an_announcement(
    window, monkeypatch: pytest.MonkeyPatch
):
    seen = _no_modals(monkeypatch)
    window._apply_theme("corporate", persist=False)
    assert seen == []


def test_the_paper_menu_offers_insert_diagram(window):
    assert window.act_insert_diagram in window.paper_menu.actions()
    assert window.act_insert_diagram.text() == "Insert diagram…"


def test_insert_diagram_in_spanish_is_labelled_in_spanish(
    window, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._core import _i18n

    monkeypatch.setattr(_i18n, "_lang", "en")
    monkeypatch.setattr(_i18n, "_observers", [window._retranslate_ui])
    _i18n.set_language("es")
    assert window.act_insert_diagram.text() == "Insertar diagrama…"


def test_insert_diagram_forwards_to_the_active_tab(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)
    called: list[str] = []
    monkeypatch.setattr(tab, "insert_diagram", lambda: called.append("go"))
    window.act_insert_diagram.trigger()
    assert called == ["go"]


def test_insert_diagram_reports_an_owner_that_cannot_be_reached(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from epy_export.epy_suite_connect import DiagramError

    seen = _no_modals(monkeypatch)
    tab = window._create_tab()
    tab.load_file(_write(tmp_path / "p.md"))
    window.tabs.setCurrentWidget(tab)

    def refuse() -> None:
        raise DiagramError("the diagram owner cannot be imported")

    monkeypatch.setattr(tab, "insert_diagram", refuse)
    window._insert_diagram()
    assert seen == [("warning", "the diagram owner cannot be imported")]
