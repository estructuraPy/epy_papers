"""Dialog for exporting the current manuscript through epy_docs.

Thin: the window itself is the family's, in
``epy_export.docs_export_dialog``. Only the registry scope and the
translators differ between the three editors, so those are what this
module supplies.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from epy_export.epy_suite_connect import DocsExportDialog as _Shared
from epy_export.epy_suite_connect import RenderWorker as _Worker
from PySide6.QtWidgets import QWidget

from epy_papers._core import _i18n as i18n

__all__ = ["DocsExportDialog"]


def _render(**kwargs: Any) -> Any:
    """Call this application's bridge, resolved at call time.

    Looked up when the render runs rather than bound when this module is
    imported: bound early, replacing the bridge function would have no
    effect and no signal.
    """
    from epy_papers.epy_suite_connect._adapters import (  # noqa: PLC0415
        docs_bridge,
    )

    return docs_bridge.render_document(**kwargs)


class _RenderWorker(_Worker):
    """The family's render thread, pointed at this application's bridge."""

    def __init__(
        self,
        source_path: Path,
        layout: str,
        document_type: str,
        output_dir: Path,
        pdf: bool,
        html: bool,
        docx: bool = False,
    ) -> None:
        """Store the render parameters.

        Args:
            source_path: Absolute path to the manuscript source.
            layout: Layout name.
            document_type: Document kind.
            output_dir: Destination directory.
            pdf: Request PDF output.
            html: Request HTML output.
            docx: Request Word output.
        """
        super().__init__(
            _render,
            source_path,
            layout,
            document_type,
            output_dir,
            pdf,
            html,
            docx,
        )


class DocsExportDialog(_Shared):
    """The family's export dialog, in this application's scope."""

    def __init__(
        self,
        source_path: Path,
        *,
        identity_id: str,
        page_format: str,
        language: str,
        parent: QWidget | None = None,
    ) -> None:
        """Build the dialog on the identity and page format in use.

        What the window has chosen is what the export starts from; it can
        still be changed here. The page format is the document type the
        writer is asked for.

        Args:
            source_path: Absolute path to the manuscript being exported.
            identity_id: The identity selected in the application; it is
                preselected when the gallery shows it.
            page_format: The page format selected in the application,
                passed to the writer as the document type.
            language: ``es`` or ``en``, for the names under the pages.
            parent: Optional Qt parent widget.
        """
        super().__init__(
            source_path,
            app_name="epy_papers",
            translate=i18n.TRANSLATOR.tr,
            translate_widget=i18n.TRANSLATOR.translate_widget,
            language=language,
            parent=parent,
        )
        if self._gallery is not None and identity_id in self._gallery.ids():
            self._gallery.set_current_id(identity_id)
        if (
            self._doc_gallery is not None
            and page_format in self._doc_gallery.ids()
        ):
            self._doc_gallery.set_current_id(page_format)
