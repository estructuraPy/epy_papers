from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from epy_export.epy_suite_connect import icon_writer
from PIL import Image

from epy_papers.epy_suite_connect._installers import make_icon as mi


def _make_source_png(path: Path, size: tuple[int, int] = (300, 100)) -> None:
    """A small non-square RGBA image, so letterboxing/centering matters."""
    img = Image.new("RGBA", size, (200, 50, 50, 255))
    img.save(path)


def test_letterbox_produces_a_square_transparent_canvas(tmp_path: Path):
    src_path = tmp_path / "src.png"
    _make_source_png(src_path, (300, 100))
    src = Image.open(src_path).convert("RGBA")
    frame = icon_writer.letterbox(src, 64)
    assert frame.size == (64, 64)
    assert frame.mode == "RGBA"
    # A corner must be fully transparent: a wide source letterboxed into a
    # square canvas cannot cover it.
    pixel = frame.getpixel((0, 0))
    assert isinstance(pixel, tuple)
    assert pixel[3] == 0


def test_letterbox_centers_the_scaled_source():
    # A square source at exactly the target size should fill it edge to
    # edge (no visible letterbox), i.e. the corner keeps the source color.
    src = Image.new("RGBA", (64, 64), (10, 20, 30, 255))
    frame = icon_writer.letterbox(src, 64)
    assert frame.getpixel((0, 0)) == (10, 20, 30, 255)


def test_write_ico_then_verify_ico_reports_every_size(tmp_path: Path):
    frames = [
        Image.new("RGBA", (s, s), (1, 2, 3, 255)) for s in icon_writer.SIZES
    ]
    ico_path = tmp_path / "out.ico"
    icon_writer.write_ico(frames, ico_path)
    assert ico_path.exists()
    assert icon_writer.verify_ico(ico_path) == len(icon_writer.SIZES)


def test_generate_raises_systemexit_when_the_source_png_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(mi, "SRC_PNG", tmp_path / "nope.png")
    monkeypatch.setattr(mi, "OUT_DIR", tmp_path)
    with pytest.raises(SystemExit, match="Source image not found"):
        mi.generate()


def test_generate_writes_a_multi_size_ico(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    src_dir = tmp_path / "assets_build"
    src_dir.mkdir()
    src_png = src_dir / "epy_papers.png"
    _make_source_png(src_png, (400, 250))
    monkeypatch.setattr(mi, "SRC_PNG", src_png)
    monkeypatch.setattr(mi, "OUT_DIR", src_dir)

    mi.generate()

    ico_path = src_dir / "epy_papers.ico"
    assert ico_path.exists()
    assert icon_writer.verify_ico(ico_path) == len(icon_writer.SIZES)
    out = capsys.readouterr().out
    assert "ICO ->" in out


def test_generate_creates_the_output_directory_if_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    src_png = tmp_path / "epy_papers.png"
    _make_source_png(src_png)
    out_dir = tmp_path / "not_yet_created"
    monkeypatch.setattr(mi, "SRC_PNG", src_png)
    monkeypatch.setattr(mi, "OUT_DIR", out_dir)

    mi.generate()

    assert (out_dir / "epy_papers.ico").exists()


def test_module_raises_systemexit_when_pillow_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
):
    """The module-level ``try: from PIL import Image`` guard.

    Pillow is installed in this environment (verified: real imports
    everywhere else in this file), so the only way to exercise the
    "Pillow is missing" branch is to force the *next* import of this
    module to fail -- blocking ``PIL`` in ``sys.modules`` (the standard
    way to make an import raise ``ImportError`` without uninstalling the
    real package) and dropping the already-imported ``make_icon`` module
    so Python re-executes its top level.
    """
    import sys

    monkeypatch.setitem(sys.modules, "PIL", None)
    monkeypatch.delitem(
        sys.modules,
        "epy_papers.epy_suite_connect._installers.make_icon",
        raising=False,
    )
    with pytest.raises(SystemExit, match="Pillow is required"):
        import epy_papers.epy_suite_connect._installers.make_icon  # noqa: F401


def test_the_main_trailer_generates_icons_under_the_fake_root(
    tmp_path, capsys, fake_tool_path, run_as_main
):
    package = Path(mi.__file__).resolve().parents[2]
    real_png = package / "_config" / "_media" / "epy_papers.png"
    real_ico = real_png.with_suffix(".ico")
    before = real_ico.stat().st_mtime_ns

    fake_file = fake_tool_path("make_icon.py")
    media = fake_file.parents[2] / "_config" / "_media"
    media.mkdir(parents=True)
    shutil.copyfile(real_png, media / "epy_papers.png")
    run_as_main(mi, fake_file)

    out = capsys.readouterr().out
    assert "Generating epy_papers icons" in out
    assert "Done." in out
    assert (media / "epy_papers.ico").is_file()
    assert real_ico.stat().st_mtime_ns == before
