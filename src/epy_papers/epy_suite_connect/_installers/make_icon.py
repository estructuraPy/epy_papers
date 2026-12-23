"""Generate epy_papers application icons.

Produces:
  _config/_media/epy_papers.ico  — multi-size ICO (16, 32, 48, 256 px)

The source image is _config/_media/epy_papers.png (user-supplied logo).
Each ICO frame letterboxes the logo onto a square transparent canvas,
preserving aspect ratio (centered).  epy_papers.png is NOT overwritten.

Run from the project root:
    python src/epy_papers/epy_suite_connect/_installers/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from epy_export.epy_suite_connect import icon_writer

try:
    from PIL import Image  # noqa: F401 - the guard only checks Pillow exists
except ImportError as exc:
    raise SystemExit("Pillow is required: pip install pillow") from exc

SIZES = icon_writer.SIZES

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "_config" / "_media"
SRC_PNG = OUT_DIR / "epy_papers.png"


# The frame builder, the ICO writer and its reader live once in epy_export.
_letterbox = icon_writer.letterbox
_write_ico = icon_writer.write_ico
_verify_ico = icon_writer.verify_ico


def generate() -> None:
    """Load the source PNG and produce a multi-size ICO."""
    ico_path = OUT_DIR / "epy_papers.ico"
    try:
        count = icon_writer.generate(SRC_PNG, ico_path)
    except FileNotFoundError as exc:
        raise SystemExit(str(exc)) from exc
    print(
        f"  ICO -> {ico_path}  "
        f"({ico_path.stat().st_size:,} bytes, {count} sizes: {SIZES})"
    )


if __name__ == "__main__":
    print("Generating epy_papers icons...")
    generate()
    print("Done.")
