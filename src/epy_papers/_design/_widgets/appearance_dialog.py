"""Choose how a document looks, from thumbnails of its pages.

Two independent axes decide the look of a document: its identity
(palette, fonts, headings, tables) and its page format (the ordinary
page, a magazine, a comic, a letter...). Each is chosen from the shared
gallery epy_export publishes, a grid of miniature pages with the
localized name under each one. A text-only list is not offered: what a
document will look like is seen, not read.

A journal draft takes its geometry from the journal's own profile and
from nothing else. When a journal is selected the dialog says so, so a
choice made here is never silently ignored by that output.
"""

from __future__ import annotations

from epy_export.epy_suite_connect import AppearanceGallery
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from epy_papers._core import _i18n as i18n
from epy_papers.epy_suite_connect._adapters import docs_bridge

__all__ = ["AppearanceDialog"]


class AppearanceDialog(QDialog):
    """Pick an identity and a page format from two thumbnail galleries."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        identity_id: str | None,
        format_id: str,
        journal_name: str | None,
        language: str,
    ) -> None:
        """Build both galleries and select the current choices.

        Args:
            parent: Optional Qt parent.
            identity_id: The identity in use, or ``None`` when it is not
                one the gallery shows (a custom theme).
            format_id: The page format in use.
            journal_name: The selected journal's name, or ``None`` when
                no journal is selected.
            language: ``es`` or ``en``, for the names under the pages.
        """
        super().__init__(parent)
        self.setWindowTitle(i18n.TRANSLATOR.tr("Appearance"))
        self.setMinimumSize(1040, 620)

        self.identity_gallery = AppearanceGallery(
            "identity", language=language, current_id=identity_id
        )
        self.format_gallery = AppearanceGallery(
            "format",
            language=language,
            current_id=format_id,
            ids=docs_bridge.applicable_page_formats(),
        )
        self.journal_notice = QLabel()
        self.journal_notice.setWordWrap(True)
        self.journal_notice.setVisible(journal_name is not None)
        if journal_name is not None:
            self.journal_notice.setText(
                i18n.TRANSLATOR.tr(
                    "The journal {name} is selected: its profile alone "
                    "sets the geometry of the journal draft (DOCX, "
                    "LaTeX). The identity and the page format apply to "
                    "the live preview and to the epy_docs export."
                ).format(name=journal_name)
            )

        columns = QHBoxLayout()
        columns.addLayout(
            self._column(
                i18n.TRANSLATOR.tr("Identity"), self.identity_gallery
            ),
            3,
        )
        columns.addLayout(
            self._column(
                i18n.TRANSLATOR.tr("Page format"), self.format_gallery
            ),
            2,
        )
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.identity_gallery.activated_id.connect(lambda _id: self.accept())
        self.format_gallery.activated_id.connect(lambda _id: self.accept())

        root = QVBoxLayout(self)
        root.addWidget(self.journal_notice)
        root.addLayout(columns, 1)
        root.addWidget(buttons)
        i18n.TRANSLATOR.translate_widget(self)

    @staticmethod
    def _column(title: str, gallery: AppearanceGallery) -> QVBoxLayout:
        """Return a titled column holding one gallery."""
        column = QVBoxLayout()
        column.addWidget(QLabel(title))
        column.addWidget(gallery, 1)
        return column

    def identity_id(self) -> str:
        """Return the identity selected in the gallery."""
        return self.identity_gallery.current_id()

    def format_id(self) -> str:
        """Return the page format selected in the gallery."""
        return self.format_gallery.current_id()
