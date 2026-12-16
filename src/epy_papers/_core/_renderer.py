"""Pandoc-driven rendering of the submission manuscript.

One universal manuscript template (single column, double spaced, continuous
line numbers, 12 pt serif, Letter/A4) is parameterised per journal profile:

- **DOCX** uses a generated reference document
  (``_config/_templates/submission.docx``) for the page geometry,
  double spacing and Times New Roman body; per-profile spacing / page size are
  passed as Pandoc metadata that the reference doc respects.
- **LaTeX / PDF** use a bundled Pandoc template
  (``_config/_templates/manuscript.latex``) plus the journal's
  official class (``elsarticle`` / ``IEEEtran`` / ``ascelike``) when the
  profile names one and the class file is bundled; otherwise a generic
  ``article`` fallback is used and the gap is recorded on the renderer.

Layout overrides driven by the profile:

- ``spacing`` -> line stretch (single / 1.5 / double).
- ``line_numbers`` -> ``lineno`` package (LaTeX) / metadata (DOCX).
- ``page_size`` -> ``letterpaper`` / ``a4paper``.
- ``figures``/``tables`` == ``end`` -> ``endfloat`` (LaTeX) + a metadata flag.
- ``font_size_pt`` -> base font size.
"""

from __future__ import annotations

import os
import tempfile
from importlib import resources
from pathlib import Path

from epy_papers._core import _i18n as i18n
from epy_papers._core._authoring import Manuscript
from epy_papers._core._blocks import compose_manuscript
from epy_papers._core._diagrams import expand, expand_images

__all__ = ["Renderer", "PandocMissingError"]

# LaTeX classes we bundle and can therefore select faithfully.
_BUNDLED_CLASSES = {"elsarticle", "IEEEtran", "ascelike"}

# Map profile spacing tokens to LaTeX setspace stretch values.
_SPACING = {"single": "1", "1.5": "1.5", "double": "2"}


class PandocMissingError(RuntimeError):
    """Raised when Pandoc is required but not installed."""


def _spacing_value(profile) -> str:
    """Return the LaTeX line-stretch value for the profile's spacing."""
    return _SPACING.get(str(profile.get("spacing", "double")), "2")


def _geometry(profile) -> str:
    """Return the geometry paper option for the profile's page size."""
    return (
        "letterpaper"
        if str(profile.get("page_size", "letter")) == "letter"
        else "a4paper"
    )


class Renderer:
    """Render a manuscript to DOCX / LaTeX / PDF for a journal profile."""

    def __init__(self, manuscript: Manuscript, profile) -> None:
        """Bind the manuscript and its target journal profile."""
        self.ms = manuscript
        self.profile = profile
        self.notes: list[str] = []
        self._doc = compose_manuscript(manuscript, profile)

    # -- asset resolution ----------------------------------------------

    def _asset(self, package: str, filename: str) -> Path | None:
        """Resolve a bundled asset file to a real path, or ``None``."""
        anchor = resources.files(package).joinpath(filename)
        with resources.as_file(anchor) as p:
            return Path(p) if Path(p).is_file() else None

    def _csl_path(self) -> Path | None:
        """Resolve the profile's bundled CSL file, if present."""
        name = self.profile.get("csl", "")
        if not name:
            return None
        return self._asset("epy_papers._config._citations", f"{name}.csl")

    def _required_asset(self, package: str, filename: str) -> Path:
        """Resolve a bundled asset the export cannot run without.

        Raises:
            FileNotFoundError: the asset is not bundled; the message names it.
        """
        found = self._asset(package, filename)
        if found is None:
            raise FileNotFoundError(
                f"{package.rpartition('.')[2]}/{filename} is not bundled "
                "with epy_papers; the install is incomplete"
            )
        return found

    def _latex_dir(self) -> Path:
        """Resolve the bundled LaTeX assets dir (for the class search).

        Raises:
            FileNotFoundError: the vendor directory is not bundled.
        """
        anchor = resources.files("epy_papers._config._vendor")
        with resources.as_file(anchor) as p:
            if not Path(p).is_dir():
                raise FileNotFoundError(
                    "_config/_vendor is not bundled with epy_papers; "
                    "the install is incomplete"
                )
            return Path(p)

    def latex_class(self) -> tuple[str, bool]:
        """Return ``(class_name, is_bundled)`` for this profile.

        Falls back to ``article`` when the profile names no class or names one
        epy_papers does not bundle; the fallback is recorded in ``notes``.
        """
        requested = str(self.profile.get("latex_class", "") or "")
        if requested in _BUNDLED_CLASSES:
            return requested, True
        if requested:
            self.notes.append(
                f"LaTeX class '{requested}' is not bundled; "
                "falling back to the generic 'article' template."
            )
        return "article", False

    # -- pandoc plumbing -----------------------------------------------

    def _bibliography_path(self) -> str | None:
        """Resolve the bibliography file relative to the source dir."""
        bib = self.ms.bibliography
        if not bib:
            return None
        base = self.ms.base_dir
        return str(base / bib if base else bib)

    def _common_args(self, output_dir: Path | None = None) -> list[str]:
        """Pandoc args shared by every output format.

        ``output_dir`` is the directory of the file being written. When the
        manuscript is unsaved (no ``base_dir``) it is used as the Pandoc
        resource path so a relative ``bibliography:`` / image that the user
        keeps next to the export is still found, instead of Pandoc dying with
        "File refs.bib not found in resource path".
        """
        args = ["--wrap=preserve"]
        csl = self._csl_path()
        bib = self._bibliography_path()
        if bib and csl is not None:
            args += ["--citeproc", f"--csl={csl}"]
            args.append(f"--bibliography={bib}")
        elif bib:
            args += ["--citeproc", f"--bibliography={bib}"]
        resource_dir = self.ms.base_dir or output_dir
        if resource_dir is not None:
            args.append(f"--resource-path={resource_dir}")
        return args

    def _figures_at_end(self) -> bool:
        """Whether the profile wants figures and tables at the end."""
        return (
            str(self.profile.get("figures", "inline")) == "end"
            or str(self.profile.get("tables", "inline")) == "end"
        )

    def _has_line_numbers(self) -> bool:
        """Whether the profile asks for numbered manuscript lines."""
        return str(self.profile.get("line_numbers", "off")).lower() not in (
            "off", "", "false", "no", "none", "0"
        )

    def _require_pandoc(self):
        """Import pypandoc, raising :class:`PandocMissingError` if absent."""
        try:
            # Lazy import: the library imports without the heavy pandoc
            # dependency; it is only needed when actually rendering.
            import pypandoc  # noqa: PLC0415 - lazy render-time dependency
        except ImportError as exc:  # pragma: no cover - env guard
            raise PandocMissingError(
                "pypandoc is required to render drafts."
            ) from exc
        try:
            pypandoc.get_pandoc_version()
        except OSError as exc:  # pragma: no cover - env guard
            raise PandocMissingError(
                "Pandoc binary is not available."
            ) from exc
        return pypandoc

    # -- outputs --------------------------------------------------------

    def to_docx(self, out: Path) -> Path:
        """Render a Word submission manuscript."""
        pypandoc = self._require_pandoc()
        args = self._common_args(output_dir=out.parent)
        ref_name = (
            "submission_lineno.docx"
            if self._has_line_numbers()
            else "submission.docx"
        )
        ref = self._asset(
            "epy_papers._config._templates", ref_name
        )
        if ref is None and self._has_line_numbers():
            # Fall back to the plain reference if the line-numbered variant
            # is not bundled; line numbers are then dropped for this draft.
            ref = self._asset(
                "epy_papers._config._templates",
                "submission.docx",
            )
            self.notes.append(
                "Line-numbered reference DOCX not bundled; "
                "exporting without line numbers."
            )
        if ref is not None:
            args.append(f"--reference-doc={ref}")
        else:
            self.notes.append(
                "Reference DOCX not bundled; using Pandoc default styles."
            )
        with tempfile.TemporaryDirectory(prefix="epy_papers_diag_") as tmp:
            pypandoc.convert_text(
                expand_images(
                    self._doc.markdown, i18n.current_language(), Path(tmp)
                ),
                to="docx",
                format="markdown",
                outputfile=str(out),
                extra_args=args,
            )
        return out

    def _latex_args(self, output_dir: Path | None = None) -> list[str]:
        """Build the metadata/variable args for LaTeX and PDF output."""
        cls, _ = self.latex_class()
        paper = (
            "letterpaper"
            if str(self.profile.get("page_size", "letter")) == "letter"
            else "a4paper"
        )
        args = self._common_args(output_dir=output_dir) + [
            "--standalone",
            f"--variable=documentclass:{cls}",
            f"--variable=geometry:{_geometry(self.profile)}",
            f"--variable=papersize:{paper}",
            f"--variable=linestretch:{_spacing_value(self.profile)}",
            f"--variable=fontsize:{self.profile.get('font_size_pt', 12)}pt",
        ]
        template = self._required_asset(
            "epy_papers._config._templates", "manuscript.latex"
        )
        args.append(f"--template={template}")
        if self._has_line_numbers():
            args.append("--variable=linenumbers:true")
        if self._figures_at_end():
            args.append("--variable=figsatend:true")
        # Let LaTeX find the bundled classes.
        args.append(f"--resource-path={self._latex_dir()}")
        return args

    def to_html_fragment(self) -> str:
        """Render the composed manuscript to an HTML fragment for preview.

        Uses the same Pandoc pipeline as the exports — the journal's citation
        style (CSL) resolves the references and sections are numbered — so the
        live preview is a faithful rendering of the submission body, not an
        approximation. Equations are left as TeX for MathJax to typeset in the
        preview.
        """
        pypandoc = self._require_pandoc()
        args = self._common_args() + ["--number-sections"]
        return pypandoc.convert_text(
            expand(self._doc.markdown, i18n.current_language()),
            to="html5",
            format="markdown",
            extra_args=args,
        )

    def to_html(self, out: Path) -> Path:
        """Render a standalone, self-contained HTML manuscript.

        Same Pandoc pipeline as the preview (journal CSL resolves the
        references, sections numbered), wrapped as a self-contained page with
        equations as MathML so the file renders offline without scripts.
        """
        pypandoc = self._require_pandoc()
        args = self._common_args(output_dir=out.parent) + [
            "--standalone",
            "--embed-resources",
            "--number-sections",
            "--mathml",
        ]
        pypandoc.convert_text(
            expand(self._doc.markdown, i18n.current_language()),
            to="html5",
            format="markdown",
            outputfile=str(out),
            extra_args=args,
        )
        return out

    def to_latex(self, out: Path) -> Path:
        """Render a LaTeX submission manuscript."""
        pypandoc = self._require_pandoc()
        folder = out.parent / f"{out.stem}_diagrams"
        folder.mkdir(parents=True, exist_ok=True)
        pypandoc.convert_text(
            expand_images(self._doc.markdown, i18n.current_language(), folder),
            to="latex",
            format="markdown",
            outputfile=str(out),
            extra_args=self._latex_args(output_dir=out.parent),
        )
        if not any(folder.iterdir()):
            folder.rmdir()
        return out

    def to_pdf(self, out: Path) -> Path:
        """Render a PDF submission manuscript via LaTeX.

        Resolves a LaTeX engine — one on ``PATH`` or a private TinyTeX the app
        manages — and passes it to Pandoc explicitly, so the engine works even
        when it is not on ``PATH``. Raises
        :class:`epy_papers._core._latex.LatexMissingError` when none is
        available, so
        the caller can offer to download one (PDF is the only format that needs
        LaTeX; DOCX / LaTeX-source / HTML never do).
        """
        from epy_papers._core._latex import (  # noqa: PLC0415
            LatexMissingError,
            find_engine,
        )

        pypandoc = self._require_pandoc()
        engine = find_engine()
        if engine is None:
            raise LatexMissingError(
                "PDF export needs a LaTeX engine; none was found."
            )
        args = self._latex_args(output_dir=out.parent) + [
            f"--pdf-engine={engine}",
            "--pdf-engine-opt=-interaction=nonstopmode",
        ]
        # The engine resolves ``\documentclass{ascelike|elsarticle|IEEEtran}``
        # via TEXINPUTS, not Pandoc's --resource-path (which only feeds the
        # Markdown->LaTeX pass), so point TEXINPUTS at the bundled class dir.
        # The trailing path separator keeps the standard texmf trees in the
        # search path (TinyTeX then auto-installs any missing CTAN packages).
        latex_dir = self._latex_dir()
        previous = os.environ.get("TEXINPUTS")
        os.environ["TEXINPUTS"] = f"{latex_dir}{os.pathsep}{previous or ''}"
        try:
            with tempfile.TemporaryDirectory(
                prefix="epy_papers_diag_"
            ) as tmp:
                pypandoc.convert_text(
                    expand_images(
                        self._doc.markdown, i18n.current_language(), Path(tmp)
                    ),
                    to="pdf",
                    format="markdown",
                    outputfile=str(out),
                    extra_args=args,
                )
        finally:
            if previous is None:
                os.environ.pop("TEXINPUTS", None)
            else:
                os.environ["TEXINPUTS"] = previous
        return out
