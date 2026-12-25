r"""Rendering of the submission manuscript, in process.

One universal manuscript template (single column, double spaced, continuous
line numbers, 12 pt serif, Letter/A4) is parameterised per journal profile.
The Markdown is converted by the ``epy_export`` engine (HTML, DOCX and the
LaTeX body); no external converter runs:

- **DOCX** uses a generated reference document
  (``_config/_templates/submission.docx``) for the page geometry,
  double spacing and Times New Roman body.
- **LaTeX / PDF** fill the bundled template
  (``_config/_templates/manuscript.latex``) around the engine's LaTeX body,
  with the journal's official class (``elsarticle`` / ``IEEEtran`` /
  ``ascelike``) when the profile names one and the class file is bundled;
  otherwise a generic ``article`` fallback is used and the gap is recorded on
  the renderer. The PDF is the LaTeX compiled by an engine found on the
  machine or a private TinyTeX.
- **HTML** is a self-contained page (images embedded) around the same body
  the preview uses.

Layout overrides driven by the profile:

- ``spacing`` -> line stretch (single / 1.5 / double).
- ``line_numbers`` -> ``lineno`` package (LaTeX) / reference document (DOCX).
- ``page_size`` -> ``letterpaper`` / ``a4paper``.
- ``figures``/``tables`` == ``end`` -> ``endfloat`` (LaTeX).
- ``font_size_pt`` -> base font size.

Declared differences from the converter this module used before: citations
and the reference list follow the engine's 14 declared styles (the profile's
``csl`` names one); the standalone HTML shows equations as their TeX source
in a styled span (it carries no script); the LaTeX body holds the formatted
citations, not ``\cite`` keys, so no BibTeX run is needed.
"""

from __future__ import annotations

import base64
import html
import mimetypes
import re
import shutil
import subprocess
import tempfile
from importlib import resources
from pathlib import Path
from string import Template
from urllib.parse import unquote

from epy_export.epy_suite_connect import (
    CitationStyleError,
    citation_style,
    latex_support_preamble,
    markdown_to_docx,
    markdown_to_html,
    markdown_to_latex,
    require_latex_fits,
)

from epy_papers._core import _i18n as i18n
from epy_papers._core._authoring import Manuscript
from epy_papers._core._blocks import compose_manuscript
from epy_papers._core._diagrams import expand, expand_images
from epy_papers._core._latex import LatexBuildError
from epy_papers.epy_suite_connect._adapters.docs_bridge import docs_asset

__all__ = ["Renderer"]

# LaTeX classes we bundle and can therefore select faithfully.
_BUNDLED_CLASSES = {"elsarticle", "IEEEtran", "ascelike"}

# Map profile spacing tokens to LaTeX setspace stretch values.
_SPACING = {"single": "1", "1.5": "1.5", "double": "2"}

# A LaTeX run repeats while the log asks for it (references, line numbers).
_MAX_LATEX_PASSES = 3
_RERUN = "Rerun to get"
_IMG_SRC = re.compile(r'(<img\b[^>]*?\bsrc=")([^"]+)(")')
_TITLE_FRAGMENT = re.compile(r"<[^>]+>")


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
        anchor = resources.files("epy_papers._config._vendors")
        with resources.as_file(anchor) as p:
            if not Path(p).is_dir():
                raise FileNotFoundError(
                    "_config/_vendors is not bundled with epy_papers; "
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

    # -- conversion plumbing ---------------------------------------------

    def _bibliography_path(
        self, output_dir: Path | None = None
    ) -> Path | None:
        """Resolve the bibliography file against the source and output dirs.

        An unsaved manuscript has no ``base_dir``; the directory of the file
        being written then stands in, so a ``refs.bib`` the user keeps next to
        the export is still found.
        """
        bib = self.ms.bibliography
        if not bib:
            return None
        path = Path(bib)
        if path.is_absolute():
            return path
        for root in (self.ms.base_dir, output_dir):
            if root is not None and (Path(root) / path).is_file():
                return Path(root) / path
        base = self.ms.base_dir or output_dir
        return Path(base) / path if base is not None else path

    def _csl(self) -> str | Path | None:
        """Return the citation style the profile names, for the engine.

        The family's one reading (``citation_style`` of epy_export) turns a
        short name, a style id or a ``.csl`` file into what the engine
        takes; a style it refuses (``CitationStyleError``) is read from ePy
        Docs, the owner of the styles, and passed as a path so the engine
        picks the nearest declared style.

        Raises:
            AssetError: ePy Docs publishes no style of that name.
        """
        name = str(self.profile.get("csl", "") or "")
        if not name:
            return None
        try:
            return citation_style(name, self.ms.base_dir)
        except CitationStyleError:
            return docs_asset(f"csl_{name.replace('-', '_')}")

    def _citation_options(self, output_dir: Path | None = None) -> dict:
        """Bibliography, style and language shared by every output format."""
        return {
            "bibliography": self._bibliography_path(output_dir),
            "csl": self._csl(),
            "lang": self.ms.language,
        }

    def _figures_at_end(self) -> bool:
        """Whether the profile wants figures and tables at the end."""
        return (
            str(self.profile.get("figures", "inline")) == "end"
            or str(self.profile.get("tables", "inline")) == "end"
        )

    def _has_line_numbers(self) -> bool:
        """Whether the profile asks for numbered manuscript lines."""
        return str(self.profile.get("line_numbers", "off")).lower() not in (
            "off",
            "",
            "false",
            "no",
            "none",
            "0",
        )

    # -- outputs --------------------------------------------------------

    def to_docx(self, out: Path) -> Path:
        """Render a Word submission manuscript."""
        ref_name = (
            "submission_lineno.docx"
            if self._has_line_numbers()
            else "submission.docx"
        )
        ref = self._asset("epy_papers._config._templates", ref_name)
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
        if ref is None:
            self.notes.append(
                "Reference DOCX not bundled; using the engine default styles."
            )
        with tempfile.TemporaryDirectory(prefix="epy_papers_diag_") as tmp:
            markdown_to_docx(
                expand_images(
                    self._doc.markdown,
                    i18n.TRANSLATOR.current_language(),
                    Path(tmp),
                ),
                out,
                base_dir=self.ms.base_dir or out.parent,
                reference_doc=ref,
                **self._citation_options(out.parent),
            )
        return out

    def _latex_document(self, body: str) -> str:
        """Fill the bundled template with the profile's layout and ``body``."""
        cls, _ = self.latex_class()
        paper = _geometry(self.profile)
        options = ",".join(
            (f"{self.profile.get('font_size_pt', 12)}pt", paper)
        )
        template = self._required_asset(
            "epy_papers._config._templates", "manuscript.latex"
        )
        return Template(template.read_text(encoding="utf-8")).substitute(
            class_options=options,
            documentclass=cls,
            geometry=paper,
            linestretch=_spacing_value(self.profile),
            lineno_flag=str(self._has_line_numbers()).lower(),
            figsatend_flag=str(self._figures_at_end()).lower(),
            support=latex_support_preamble(),
            body=body,
        )

    def _latex_body(self, out_dir: Path, folder: Path) -> str:
        """Convert the manuscript to a LaTeX body; drawings go in a folder."""
        return markdown_to_latex(
            expand_images(
                self._doc.markdown, i18n.TRANSLATOR.current_language(), folder
            ),
            base_dir=self.ms.base_dir or out_dir,
            **self._citation_options(out_dir),
        )

    def to_html_fragment(self) -> str:
        """Render the composed manuscript to an HTML fragment for preview.

        Uses the same engine as the exports: the journal's citation style
        resolves the references and sections are numbered, so the live
        preview is a faithful rendering of the submission body, not an
        approximation. Equations are left as TeX for MathJax to typeset in the
        preview.
        """
        return markdown_to_html(
            expand(self._doc.markdown, i18n.TRANSLATOR.current_language()),
            section_divs=False,
            number_sections=True,
            **self._citation_options(),
        )

    def _embedded_images(self, fragment: str, root: Path) -> str:
        """Replace local ``<img>`` sources of ``fragment`` by data URIs."""

        def embed(found: re.Match) -> str:
            src = found.group(2)
            target = root / unquote(html.unescape(src))
            if "://" in src or src.startswith("data:") or not target.is_file():
                return found.group(0)
            mime = mimetypes.guess_type(target.name)[0] or (
                "application/octet-stream"
            )
            data = base64.b64encode(target.read_bytes()).decode("ascii")
            return f"{found.group(1)}data:{mime};base64,{data}{found.group(3)}"

        return _IMG_SRC.sub(embed, fragment)

    def to_html(self, out: Path) -> Path:
        """Render a standalone, self-contained HTML manuscript.

        Same engine as the preview (journal style resolves the references,
        sections numbered), wrapped in the bundled page template with the
        images embedded, so the file renders offline without scripts.
        """
        fragment = markdown_to_html(
            expand(self._doc.markdown, i18n.TRANSLATOR.current_language()),
            section_divs=False,
            number_sections=True,
            **self._citation_options(out.parent),
        )
        body = self._embedded_images(
            fragment, Path(self.ms.base_dir or out.parent)
        )
        template = self._required_asset(
            "epy_papers._config._templates", "manuscript.html"
        )
        title = html.escape(
            self.ms.title.get(self.ms.language) or out.stem, quote=False
        )
        out.write_text(
            Template(template.read_text(encoding="utf-8")).substitute(
                lang=self.ms.language, title=title, body=body
            ),
            encoding="utf-8",
        )
        return out

    def to_latex(self, out: Path) -> Path:
        """Render a LaTeX submission manuscript."""
        folder = out.parent / f"{out.stem}_diagrams"
        folder.mkdir(parents=True, exist_ok=True)
        out.write_text(
            self._latex_document(self._latex_body(out.parent, folder)),
            encoding="utf-8",
        )
        if not any(folder.iterdir()):
            folder.rmdir()
        return out

    def to_pdf(self, out: Path) -> Path:
        """Render a PDF submission manuscript via LaTeX.

        Resolves a LaTeX engine -- one on ``PATH`` or a private TinyTeX the app
        manages -- and compiles the manuscript with it, so the engine works
        even when it is not on ``PATH``. Raises
        :class:`epy_papers._core._latex.LatexMissingError` when none is
        available, so the caller can offer to download one (PDF is the only
        format that needs LaTeX; DOCX / LaTeX-source / HTML never do), and
        :class:`epy_papers._core._latex.LatexBuildError` when LaTeX fails and
        ``LayoutOverflowError`` when a box is left wider or taller than the
        page holds.
        """
        from epy_papers._core._latex import (  # noqa: PLC0415
            LatexMissingError,
            find_engine,
            texinputs,
        )

        engine = find_engine()
        if engine is None:
            raise LatexMissingError(
                "PDF export needs a LaTeX engine; none was found."
            )
        with tempfile.TemporaryDirectory(prefix="epy_papers_pdf_") as tmp:
            work = Path(tmp)
            source = work / "manuscript.tex"
            source.write_text(
                self._latex_document(self._latex_body(out.parent, work)),
                encoding="utf-8",
            )
            env_inputs = texinputs(self._latex_dir())
            for _ in range(_MAX_LATEX_PASSES):
                log = self._run_engine(engine, source, work, env_inputs)
                if _RERUN not in log:
                    break
            require_latex_fits(log, source=out.name)
            shutil.copyfile(work / "manuscript.pdf", out)
        return out

    @staticmethod
    def _run_engine(
        engine: Path, source: Path, work: Path, env_inputs: dict[str, str]
    ) -> str:
        r"""Run one LaTeX pass; return its log or raise on failure.

        The engine resolves ``\documentclass{ascelike|elsarticle|IEEEtran}``
        through ``TEXINPUTS`` (set in ``env_inputs`` for this child process
        only), so the bundled class directory is searched.
        """
        done = subprocess.run(  # noqa: S603 - engine resolved by find_engine
            [
                str(engine),
                "-interaction=nonstopmode",
                "-halt-on-error",
                source.name,
            ],
            cwd=work,
            env=env_inputs,
            capture_output=True,
            text=True,
            check=False,
        )
        log_file = source.with_suffix(".log")
        log = (
            log_file.read_text(encoding="utf-8", errors="replace")
            if log_file.is_file()
            else done.stdout
        )
        if done.returncode != 0:
            first = next(
                (line for line in log.splitlines() if line.startswith("!")),
                f"{engine.name} exited with code {done.returncode}",
            )
            raise LatexBuildError(f"LaTeX failed: {first}")
        return log
