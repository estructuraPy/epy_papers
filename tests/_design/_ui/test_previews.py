from __future__ import annotations

import pytest


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_layout_preview_for_every_design_block(qapp):
    from epy_papers._core._design import DESIGN_BLOCKS
    from epy_papers._design._ui._previews import LAYOUT_THUMB, layout_preview

    for kind in DESIGN_BLOCKS:
        pix = layout_preview(kind)
        assert not pix.isNull(), kind
        assert pix.size() == LAYOUT_THUMB


# ``DESIGN_BLOCKS`` (epy_papers's own insertable blocks) covers only
# lead/badge/card/cards/stat/stats/timeline/agenda. ``_draw_layout_body``
# also draws schematics for slide-layout kinds this app never inserts
# itself (shared code with the family's slide-layout pickers), plus the
# "unknown id" fallback -- none of which the test above ever reaches.
_OTHER_LAYOUT_IDS = (
    "section",
    "two-column",
    "comparison",
    "image-caption",
    "image-fullbleed",
    "quote",
    "code",
    "blank",
    "image-left",
    "image-right",
    "quote-portrait",
    "some-unknown-layout-id",  # exercises the else fallback
)


def test_layout_preview_for_every_other_schematic(qapp):
    from epy_papers._design._ui._previews import LAYOUT_THUMB, layout_preview

    for kind in _OTHER_LAYOUT_IDS:
        pix = layout_preview(kind)
        assert not pix.isNull(), kind
        assert pix.size() == LAYOUT_THUMB


def test_design_block_dialog_lists_all_blocks(qapp):
    from epy_papers._core._design import DESIGN_BLOCKS
    from epy_papers._design._ui.design_block_dialog import DesignBlockDialog

    dlg = DesignBlockDialog()
    assert dlg._list.count() == len(DESIGN_BLOCKS)
    assert dlg.selected_kind() in DESIGN_BLOCKS
