from __future__ import annotations

import pytest


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_window_title_and_modality(qapp):
    from epy_papers._design._widgets.about_dialog import AboutDialog

    dlg = AboutDialog()
    assert dlg.windowTitle() == "About epy_papers"
    from PySide6.QtCore import Qt

    assert dlg.windowModality() == Qt.WindowModality.ApplicationModal


def test_version_label_shows_package_version(qapp):
    from PySide6.QtWidgets import QLabel

    import epy_papers
    from epy_papers._design._widgets.about_dialog import AboutDialog

    dlg = AboutDialog()
    labels = dlg.findChildren(QLabel)
    texts = " ".join(lbl.text() for lbl in labels)
    assert epy_papers.__version__ in texts


def test_project_link_present(qapp):
    from PySide6.QtWidgets import QLabel

    from epy_papers._design._widgets.about_dialog import AboutDialog

    dlg = AboutDialog()
    labels = dlg.findChildren(QLabel)
    texts = " ".join(lbl.text() for lbl in labels)
    assert "github.com/estructuraPy/epy_papers" in texts
    assert "@" not in texts


def test_close_button_rejects_dialog(qapp):
    from PySide6.QtWidgets import QDialogButtonBox

    from epy_papers._design._widgets.about_dialog import AboutDialog

    dlg = AboutDialog()
    buttons = dlg.findChild(QDialogButtonBox)
    assert buttons is not None
    closed: list[bool] = []
    dlg.rejected.connect(lambda: closed.append(True))
    buttons.rejected.emit()
    assert closed == [True]


def test_branding_pixmap_refuses_a_missing_image_naming_it(qapp):
    from epy_papers._design._widgets import about_dialog

    with pytest.raises(FileNotFoundError, match="does_not_exist.png"):
        about_dialog._load_branding_pixmap("does_not_exist.png")


def test_branding_pixmap_refuses_bytes_that_are_not_an_image(qapp):
    from epy_papers._design._widgets import about_dialog

    with pytest.raises(ValueError, match="media_assets.epyson"):
        about_dialog._load_branding_pixmap("media_assets.epyson")
