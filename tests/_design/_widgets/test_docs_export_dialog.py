from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from epy_papers._design._widgets import docs_export_dialog as ded


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    """Provide a module-scoped QApplication instance."""
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        return instance
    if instance is None:
        return QApplication([])
    raise RuntimeError("these tests need a QApplication.")


@pytest.fixture
def scratch_settings(tmp_path, monkeypatch):
    """Send QSettings to an INI file so the real registry is untouched."""
    from PySide6 import QtCore

    real = QtCore.QSettings

    def scratch(organisation: str, name: str) -> object:
        return real(
            str(tmp_path / f"{organisation}__{name}.ini"),
            real.Format.IniFormat,
        )

    from epy_export import docs_export_dialog as shared

    monkeypatch.setattr(shared, "QSettings", scratch)
    return scratch


def _dialog(source: Path, **overrides):
    values = {
        "identity_id": "academic",
        "page_format": "report",
        "language": "es",
    }
    values.update(overrides)
    return ded.DocsExportDialog(source, **values)


def test_it_is_the_family_window(qapp) -> None:
    from epy_export import docs_export_dialog as shared

    assert issubclass(ded.DocsExportDialog, shared.DocsExportDialog)


def test_it_remembers_in_this_application_scope(
    qapp, scratch_settings, tmp_path: Path
) -> None:
    # Two editors on one machine must not overwrite each other's
    # choices. The scope is the only thing that keeps them apart.
    from epy_export import ORGANIZATION

    source = tmp_path / "articulo.md"
    source.write_text("# T\n", encoding="utf-8")
    dialog = _dialog(source)
    dialog._doc_gallery.set_current_id("paper")
    dialog.persist_settings()
    stored = scratch_settings(ORGANIZATION, "epy_papers")
    assert stored.value("docs_doctype") == "paper"
    assert not (tmp_path / f"{ORGANIZATION}__epy_slides.ini").exists()


def test_it_preselects_the_page_format_in_use(
    qapp, scratch_settings, tmp_path: Path
) -> None:
    source = tmp_path / "articulo.md"
    source.write_text("# T\n", encoding="utf-8")
    dialog = _dialog(source, page_format="magazine")
    assert dialog.document_type == "magazine"
    assert dialog.layout_name == "academic"


def test_it_speaks_this_application_language(
    qapp, scratch_settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The window builds its labels from the translators it is given. A
    # dialog with no translator opens in English inside a Spanish
    # application, and nothing says so.
    from epy_papers._core import _i18n as i18n

    seen: list[str] = []
    monkeypatch.setattr(
        i18n.TRANSLATOR,
        "translate_widget",
        lambda root: seen.append("translated"),
    )
    source = tmp_path / "articulo.md"
    source.write_text("# T\n", encoding="utf-8")
    _dialog(source)
    assert seen == ["translated"]


def test_the_worker_reaches_this_application_bridge(
    qapp, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Resolved at call time, so replacing the bridge function works.
    # Bound at import, this test would pass while the real render went
    # somewhere else.
    from epy_papers.epy_suite_connect._adapters import docs_bridge

    seen: dict[str, object] = {}
    monkeypatch.setattr(
        docs_bridge, "render_document", lambda **kw: seen.update(kw)
    )
    ded._RenderWorker(
        tmp_path / "articulo.md",
        "academic",
        "paper",
        tmp_path / "out",
        True,
        False,
    ).run()
    assert seen["layout"] == "academic"
    assert seen["document_type"] == "paper"
    assert seen["output_dir"] == tmp_path / "out"


def test_it_starts_on_the_identity_and_page_format_in_use(
    qapp, scratch_settings, tmp_path: Path
) -> None:
    source = tmp_path / "articulo.md"
    source.write_text("# T\n", encoding="utf-8")
    dialog = _dialog(source, identity_id="technical", page_format="memo")
    assert dialog.layout_name == "technical"
    assert dialog.document_type == "memo"


def test_an_identity_the_gallery_does_not_show_leaves_its_own_choice(
    qapp, scratch_settings, tmp_path: Path
) -> None:
    source = tmp_path / "articulo.md"
    source.write_text("# T\n", encoding="utf-8")
    dialog = _dialog(source, identity_id="a-custom-theme")
    assert dialog.layout_name != "a-custom-theme"


def test_an_unlisted_page_format_keeps_the_gallery_default(
    qapp, scratch_settings, tmp_path: Path
) -> None:
    # A format the gallery does not offer must not select anything.
    source = tmp_path / "articulo.md"
    source.write_text("# T\n", encoding="utf-8")
    dialog = _dialog(source, page_format="not-a-listed-format")
    assert dialog.document_type in dialog._doc_gallery.ids()
