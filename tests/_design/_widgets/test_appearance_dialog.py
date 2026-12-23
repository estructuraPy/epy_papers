from __future__ import annotations

import pytest
from epy_export.epy_suite_connect import format_ids, identity_ids

from epy_papers._design._widgets.appearance_dialog import AppearanceDialog


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _dialog(**overrides):
    values = {
        "identity_id": None,
        "format_id": format_ids()[0],
        "journal_name": None,
        "language": "es",
    }
    values.update(overrides)
    return AppearanceDialog(**values)


def test_both_galleries_show_every_published_choice(qapp):
    dialog = _dialog()
    assert dialog.identity_gallery.ids() == identity_ids()
    assert dialog.format_gallery.ids() == format_ids()


def test_the_format_gallery_lists_only_what_the_app_can_apply(
    qapp, monkeypatch
):
    from epy_papers.epy_suite_connect._adapters import docs_bridge

    monkeypatch.setattr(
        docs_bridge, "applicable_page_formats", lambda: ["report", "comic"]
    )
    dialog = _dialog(format_id="comic")
    assert set(dialog.format_gallery.ids()) == {"report", "comic"}
    assert dialog.format_id() == "comic"


def test_the_current_choices_are_preselected(qapp):
    dialog = _dialog(identity_id="technical", format_id="comic")
    assert dialog.identity_id() == "technical"
    assert dialog.format_id() == "comic"


def test_no_identity_selects_the_first(qapp):
    assert _dialog().identity_id() == identity_ids()[0]


def test_the_names_are_localized(qapp):
    es = _dialog(language="es").identity_gallery.item(0).text()
    en = _dialog(language="en").identity_gallery.item(0).text()
    assert es and en


def test_every_thumbnail_is_drawn(qapp):
    dialog = _dialog()
    for gallery in (dialog.identity_gallery, dialog.format_gallery):
        for row in range(gallery.count()):
            assert not gallery.item(row).icon().isNull()


def test_with_no_journal_there_is_no_notice(qapp):
    assert _dialog().journal_notice.isHidden()


def test_a_selected_journal_is_named_in_the_notice(qapp):
    dialog = _dialog(journal_name="Test Journal")
    assert not dialog.journal_notice.isHidden()
    assert "Test Journal" in dialog.journal_notice.text()
    assert "epy_docs" in dialog.journal_notice.text()


def test_the_notice_is_in_spanish_when_the_language_is(qapp):
    from epy_papers._core import _i18n

    _i18n.TRANSLATOR.set_language("es")
    try:
        dialog = _dialog(journal_name="Test Journal")
        assert "Se seleccion\u00f3 la revista Test Journal" in (
            dialog.journal_notice.text()
        )
    finally:
        _i18n.TRANSLATOR.set_language("en")


def test_activating_a_thumbnail_accepts_the_dialog(qapp):
    dialog = _dialog()
    dialog.identity_gallery.activated_id.emit("academic")
    assert dialog.result() == dialog.DialogCode.Accepted
