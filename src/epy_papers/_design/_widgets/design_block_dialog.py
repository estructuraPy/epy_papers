"""A visual picker for the shared design blocks (cards, big stats, ...)."""

from __future__ import annotations

from epy_export.epy_suite_connect import (
    DesignBlockDialog as _DesignBlockDialog,
)

from epy_papers._core import _i18n as i18n
from epy_papers._core._design import DESIGN_BLOCK_LABELS, DESIGN_BLOCKS

__all__ = ["DesignBlockDialog"]


class DesignBlockDialog(_DesignBlockDialog):
    """Pick a design block from a grid of schematic previews."""

    i18n = i18n.TRANSLATOR
    blocks = DESIGN_BLOCKS
    labels = DESIGN_BLOCK_LABELS
