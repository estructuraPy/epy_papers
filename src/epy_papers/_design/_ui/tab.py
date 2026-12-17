"""A single editor/preview tab for epy_papers."""

from __future__ import annotations

import html as _html
import re
import shutil
import tempfile
import weakref
from functools import lru_cache
from importlib import resources
from pathlib import Path

import epy_export
from epy_export.epy_suite_connect import DiagramInsertDialog, diagram_owner
from PySide6.QtCore import (
    QCoreApplication,
    QElapsedTimer,
    QEventLoop,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QDesktopServices,
    QFont,
    QFontDatabase,
    QKeySequence,
    QShortcut,
    QTextCursor,
)
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QDialog,
    QPlainTextEdit,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from epy_papers._core import _i18n as i18n
from epy_papers._core._authoring import split_front_matter
from epy_papers._core._diagrams import diagram_identity, inline_html

RENDER_DEBOUNCE_MS = 250
POS_POLL_MS = 400
UNTITLED = "untitled.md"

# In-page anchor navigation for previews that carry a <base href>. A plain
# href="#id" resolves AGAINST THE BASE (the manuscript's directory), so
# clicking a citation, footnote or section link would navigate the preview
# away instead of jumping. The hook intercepts anchor-only links, scrolls to
# the target and records each jump (with the scroll offset it left from) in
# the session history, so Back returns to the exact previous position.
# Mirrors epy_reports._core.template._ANCHOR_NAV.
_ANCHOR_NAV_JS = """
<script>
(function () {
  function scrollingEl() {
    return document.scrollingElement || document.documentElement;
  }
  function targetFor(id) {
    var el = document.getElementById(id);
    if (el) return el;
    var byName = document.getElementsByName(id);
    return byName.length ? byName[0] : null;
  }
  function selfUrl(hash) {
    return location.href.split('#')[0] + (hash ? '#' + hash : '');
  }
  document.addEventListener('click', function (ev) {
    var node = ev.target;
    while (node && node.nodeType === 1 && node.tagName !== 'A') {
      node = node.parentNode;
    }
    if (!node || node.nodeType !== 1) return;
    var href = node.getAttribute('href') || '';
    if (href.charAt(0) !== '#') return;
    ev.preventDefault();
    var id = decodeURIComponent(href.slice(1));
    var el = targetFor(id);
    if (!el) return;
    try {
      history.replaceState({ epyScroll: scrollingEl().scrollTop }, '',
                           selfUrl(location.hash.slice(1)));
      history.pushState({ epyAnchor: id }, '', selfUrl(id));
    } catch (e) { /* degraded: jump without history */ }
    el.scrollIntoView({ block: 'start' });
  }, true);
  window.addEventListener('popstate', function (ev) {
    var st = ev.state || {};
    if (typeof st.epyScroll === 'number') {
      scrollingEl().scrollTop = st.epyScroll;
      return;
    }
    if (st.epyAnchor) {
      var el = targetFor(st.epyAnchor);
      if (el) el.scrollIntoView({ block: 'start' });
    }
  });
})();
</script>
"""


_RELEASE_TIMEOUT_MS = 1_000

class _ExternalOpenPage(QWebEnginePage):
    """Throwaway page that redirects any load to the system browser.

    ``QWebEngineView`` swallows ``target="_blank"`` links unless
    ``createWindow`` returns a page; this stand-in receives the popup
    navigation and hands the URL to the OS instead.
    """

    def acceptNavigationRequest(  # noqa: N802 (Qt override)
        self,
        url: QUrl | str,
        _type: QWebEnginePage.NavigationType,
        _is_main_frame: bool,
    ) -> bool:
        # Qt declares this virtual with a url that may arrive as a
        # string; narrowing the parameter to QUrl would have refused
        # exactly the calls the base class promises to make.
        QDesktopServices.openUrl(QUrl(url) if isinstance(url, str) else url)
        self.deleteLater()
        return False


class _PreviewView(QWebEngineView):
    """Preview view: popup links go to the system browser."""

    # OPEN, and deliberately not silenced away: Qt declares this
    # virtual on the VIEW as returning a QWebEngineView, and this
    # returns a page. The documented hook for target="_blank" is
    # the PAGE's createWindow; moving it there is a behaviour
    # change in the preview, which is why it is recorded rather
    # than done in a typing pass. Popup handling has no live test.
    def createWindow(  # noqa: N802 (Qt override)  # pyright: ignore[reportIncompatibleMethodOverride] - see the note above
        self, _window_type: QWebEnginePage.WebWindowType
    ) -> QWebEnginePage:
        return _ExternalOpenPage(self)

_CAPTURE_POS_JS = (
    "(function () {"
    "  try {"
    "    var el = document.scrollingElement || document.documentElement;"
    "    if (!el) return '';"
    "    var d = el.scrollHeight - el.clientHeight;"
    "    return d > 0 ? 'epypos=s:' + (el.scrollTop / d) : '';"
    "  } catch (e) { return ''; }"
    "})()"
)

# Structural CSS shared by every preview. The journal-specific page metrics
# (font family, size, line spacing, columns, line numbers, page width) are
# layered on top by _journal_css() so the preview matches the manuscript the
# selected journal would receive.
_BASE_CSS = """
.page h1, .page h2, .page h3, .page h4 {
    font-family: inherit; color: #111;
    margin-top: 1.3em; margin-bottom: 0.4em; line-height: 1.3;
}
.page h1 { font-size: 1.5em; text-align: center; margin-top: 0; }
.byline { text-align: center; color: #333; margin-bottom: 1em; }
.abstract-block {
    border-left: 3px solid #999; margin: 1.2em 0;
    padding: 0.5em 1em; background: #f8f8f8;
}
.abstract-block h4 {
    font-size: 0.85em; text-transform: uppercase; letter-spacing: 0.08em;
    color: #555; margin: 0 0 0.4em 0;
}
.lang-tag {
    font-size: 0.75em; color: #888; font-style: italic;
    text-transform: uppercase; letter-spacing: 0.05em;
}
.keywords-block { color: #444; margin: 0.8em 0; }
.highlights-block {
    background: #f0f4f8; border: 1px solid #ccd; border-radius: 3px;
    padding: 0.6em 1em; margin: 0.8em 0;
}
.highlights-block ul { margin: 0.3em 0; padding-left: 1.4em; }
.declarations-block {
    color: #666; border-top: 1px solid #ddd;
    margin-top: 1.5em; padding-top: 0.8em; font-size: 0.85em;
}
.body-section { margin-top: 2em; }
pre, code { font-family: 'Courier New', monospace; background: #f5f5f5; }
pre { padding: 0.8em 1em; overflow-x: auto; border-radius: 2px; }
code { padding: 0.1em 0.3em; border-radius: 2px; }
blockquote {
    border-left: 3px solid #bbb; margin: 1em 0;
    padding: 0.3em 1em; color: #555;
}
table { border-collapse: collapse; width: 100%; margin: 1em 0; }
th, td { border: 1px solid #ccc; padding: 0.4em 0.8em; text-align: left; }
th { background: #f0f0f0; font-weight: bold; }
img { max-width: 100%; height: auto; }
.fmt-bar {
    font-family: 'Segoe UI', Arial, sans-serif; font-size: 12px;
    color: #44505f; background: #eef2f6; border: 1px solid #d7e0ea;
    border-radius: 4px; padding: 7px 14px; margin: 18px auto 0 auto;
}
.fmt-bar b { color: #243b53; }
"""


@lru_cache(maxsize=4)
def _design_css(format_id: str | None = None) -> str:
    """Theme-driven CSS for the shared design blocks (cards, stats, ...).

    Derived from the active identity, structure included, so a big stat,
    card, timeline or agenda inserted in a paper renders with the same
    vocabulary the slides and reports apps use. With ``format_id`` the
    identity's stylesheet is composed with that page format (its margins
    and body composition) by the export door. Cleared on every theme
    change.
    """
    from epy_export.epy_suite_connect import identity_css  # noqa: PLC0415

    from epy_papers._core import _themes as _t  # noqa: PLC0415
    from epy_papers._core._design import design_css  # noqa: PLC0415

    theme = _t.get(_t.ACTIVE_THEME_ID)
    structure = theme.structure_css
    if structure and format_id is not None:
        composed = identity_css(theme.id, format_id)
        if not composed.startswith(structure):
            raise ValueError(
                "the door's composed stylesheet no longer extends the "
                f"identity stylesheet of {theme.id!r}"
            )
        # The door writes the page composition for a standalone document
        # (``body``); the preview keeps the sheet inside ``.page``, so the
        # body rules are scoped to the page body or the shell itself would
        # split into columns.
        structure += re.sub(
            r"(?m)^body\s*\{",
            ".page .body-section {",
            composed[len(structure) :],
        )
    return design_css(theme, scope="") + "\n" + structure


def _active_format_id(profile: dict | None) -> str | None:
    """Return the page format the preview composes, if no journal is set.

    A journal selected means the journal's profile alone sets the page
    geometry, so the page format adds nothing then.
    """
    from epy_papers._core import _themes as _t  # noqa: PLC0415

    return None if profile else _t.ACTIVE_FORMAT_ID


def _journal_css(profile: dict | None) -> str:
    """Build page CSS from a journal profile.

    Translates the profile's submission requirements (font, size, line
    spacing, single/double column, line numbers, page size) into the CSS so
    the live preview looks like the manuscript that journal would receive.
    """
    p = profile or {}
    font_pt = p.get("font_size_pt", 12) or 12
    spacing = str(p.get("spacing", "double")).lower()
    line_height = {"single": "1.15", "1.5": "1.6", "double": "2.0"}.get(
        spacing, "2.0"
    )
    font_name = str(p.get("font", "") or "")
    if not font_name or "times" in font_name.lower():
        family = "'Times New Roman', Times, serif"
    else:
        family = f"'{font_name}', 'Times New Roman', serif"
    page_w = (
        "8.5in" if str(p.get("page_size", "letter")) == "letter" else "210mm"
    )
    try:
        columns = int(p.get("columns", 1) or 1)
    except (TypeError, ValueError):
        columns = 1
    col_css = "column-count: 2; column-gap: 0.4in;" if columns >= 2 else ""
    # Line numbering is NOT done here. A per-block CSS counter would number
    # paragraphs, not the typeset rows a journal numbers; the preview instead
    # paints a per-visual-row gutter (see _LINE_NUMBER_JS), which matches what
    # the DOCX (w:lnNumType) and LaTeX (lineno) exports actually produce.
    return (
        "html, body { margin: 0; padding: 0; background: #e9edf1; }"
        f"body {{ font-family: {family}; font-size: {font_pt}pt;"
        f" line-height: {line_height}; color: #111; }}"
        ".page {"
        f" width: {page_w}; box-sizing: border-box; background: #fff;"
        " margin: 14px auto 28px auto; padding: 1in 1in 1in 1.6in;"
        " box-shadow: 0 1px 8px rgba(0,0,0,0.18); }"
        f".page .body-section {{ {col_css} }}"
        f".fmt-bar {{ width: {page_w}; box-sizing: border-box; }}"
        f".epy-ln-notice {{ width: {page_w}; box-sizing: border-box; }}"
    )


def _format_summary(profile: dict | None) -> str:
    """Return a one-line, human-readable summary of the journal format."""
    p = profile or {}
    name = str(p.get("name", "")) or "no journal selected"
    try:
        columns = int(p.get("columns", 1) or 1)
    except (TypeError, ValueError):
        columns = 1
    col = "double column" if columns >= 2 else "single column"
    spacing = {"single": "single", "1.5": "1.5", "double": "double"}.get(
        str(p.get("spacing", "double")).lower(), "double"
    )
    font_pt = p.get("font_size_pt", 12) or 12
    page = str(p.get("page_size", "letter")).upper()
    ln = str(p.get("line_numbers", "off")).lower() not in (
        "off", "", "false", "no", "none", "0"
    )
    return (
        f"Formatted for <b>{_html.escape(name)}</b> &middot; {col} &middot; "
        f"{spacing} spaced &middot; {font_pt} pt &middot; {page} &middot; "
        f"line numbers {'on' if ln else 'off'}"
    )


def _md_to_html_basic(text: str) -> str:
    """Convert Markdown to HTML without external dependencies.

    Handles headings, bold, italic, code blocks, fenced code, inline
    code, blockquotes, and paragraphs. Used when the ``markdown`` package
    is not installed.
    """
    lines = text.split("\n")
    out: list[str] = []
    in_code = False
    code_buf: list[str] = []
    code_lang = ""
    para_buf: list[str] = []

    def flush_para() -> None:
        if para_buf:
            out.append(f"<p>{' '.join(para_buf).strip()}</p>")
            para_buf.clear()

    def inline(s: str) -> str:
        s = _html.escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\*(.+?)\*", r"<em>\1</em>", s)
        s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
        s = re.sub(
            r"\[([^\]]+)\]\(([^)]+)\)",
            r'<a href="\2">\1</a>',
            s,
        )
        return s

    for line in lines:
        # Fenced code block toggle
        fence = re.match(r"^```(\w*)", line)
        if fence:
            if not in_code:
                flush_para()
                in_code = True
                code_lang = fence.group(1)
                code_buf = []
            else:
                lang_cls = (
                    f' class="language-{code_lang}"' if code_lang else ""
                )
                body = _html.escape("\n".join(code_buf))
                out.append(
                    f"<pre><code{lang_cls}>{body}</code></pre>"
                )
                in_code = False
                code_buf = []
            continue
        if in_code:
            code_buf.append(line)
            continue

        # Headings
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            flush_para()
            level = len(m.group(1))
            # Strip Quarto attributes {#id ...}
            heading = re.sub(r"\{[^}]+\}", "", m.group(2)).strip()
            out.append(f"<h{level}>{inline(heading)}</h{level}>")
            continue

        # Blockquote
        m = re.match(r"^>\s?(.*)", line)
        if m:
            flush_para()
            out.append(f"<blockquote>{inline(m.group(1))}</blockquote>")
            continue

        # Blank line → paragraph boundary
        if not line.strip():
            flush_para()
            continue

        para_buf.append(inline(line))

    flush_para()
    if in_code and code_buf:
        body = _html.escape("\n".join(code_buf))
        out.append(f"<pre><code>{body}</code></pre>")

    return "\n".join(out)


@lru_cache(maxsize=1)
def _mathjax_block() -> str:
    """Return the MathJax v3 config + bundled tex-svg script (cached)."""
    cfg = (
        "<script>window.MathJax={tex:{inlineMath:[['$','$'],"
        "['\\\\(','\\\\)']],displayMath:[['$$','$$'],['\\\\[','\\\\]']],"
        "processEscapes:true,tags:'none'},svg:{fontCache:'global'},"
        "startup:{ready(){MathJax.startup.defaultReady();"
        "MathJax.startup.promise.then(function(){"
        "window._mathjax_done=true;});}}};</script>"
    )
    try:
        js = (
            resources.files("epy_papers._config._vendor")
            .joinpath("tex-svg-full.js")
            .read_text(encoding="utf-8")
        )
    except (FileNotFoundError, ModuleNotFoundError, OSError):
        return cfg
    return cfg + f"<script>{js}</script>"


_LINE_NUMBER_CSS = (
    ".page { position: relative; }"
    ".epy-lnum-gutter { position: absolute; top: 0; left: 0;"
    " width: 1.4in; height: 100%; pointer-events: none; }"
    ".epy-lnum { position: absolute; left: 0.35in; width: 0.8in;"
    " text-align: right; color: #b6b6b6;"
    " font: 0.66em/1 'Segoe UI', Arial, sans-serif; }"
)

_LINE_NUMBER_JS = """
<script>
(function () {
  function number() {
    var page = document.querySelector('.page'); if (!page) return;
    var body = page.querySelector('.body-section') || page;
    var old = page.querySelector('.epy-lnum-gutter'); if (old) old.remove();
    var g = document.createElement('div'); g.className = 'epy-lnum-gutter';
    page.appendChild(g);
    var base = page.getBoundingClientRect(), n = 0, seen = {};
    var blocks = body.querySelectorAll(
      'p, li, h2, h3, h4, blockquote, figcaption, dd, dt');
    blocks.forEach(function (b) {
      var rng = document.createRange(); rng.selectNodeContents(b);
      var rects = rng.getClientRects();
      for (var i = 0; i < rects.length; i++) {
        var r = rects[i];
        if (r.width < 2 || r.height < 2) continue;
        var k = Math.round(r.top); if (seen[k]) continue; seen[k] = 1;
        n++;
        var d = document.createElement('div');
        d.className = 'epy-lnum'; d.textContent = n;
        d.style.top = (r.top - base.top) + 'px';
        g.appendChild(d);
      }
    });
  }
  window._epyNumberLines = number;
  var tries = 0;
  function wait() {
    tries++;
    if (window._mathjax_done === true || tries > 50 || !window.MathJax) {
      try { number(); } catch (e) {}
    } else { setTimeout(wait, 80); }
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', wait);
  } else { wait(); }
  var t;
  window.addEventListener('resize', function () {
    clearTimeout(t);
    t = setTimeout(function () { try { number(); } catch (e) {} }, 150);
  });
})();
</script>
"""


_LINE_NUMBER_NOTICE_CSS = (
    ".epy-ln-notice {"
    " font-family: 'Segoe UI', Arial, sans-serif; font-size: 12px;"
    " color: #7a5b00; background: #fff7e0; border: 1px solid #f0d488;"
    " border-radius: 4px; padding: 7px 34px 7px 12px;"
    " margin: 10px auto 0 auto; position: relative; }"
    ".epy-ln-notice b { color: #5a4400; }"
    ".epy-ln-close {"
    " position: absolute; right: 5px; top: 3px; border: none;"
    " background: transparent; color: #9a7b1a; font-size: 16px;"
    " line-height: 1; cursor: pointer; padding: 2px 7px; }"
    ".epy-ln-close:hover { color: #5a4400; }"
)

# A dismissible banner warning that preview line numbers approximate the
# final typeset document. The dismissal is remembered via localStorage so it
# does not reappear on every debounced re-render.
_LINE_NUMBER_NOTICE_HTML = """
<div id="epy-ln-notice" class="epy-ln-notice">
  <b>Preview line numbers are approximate.</b>
  The exported DOCX / PDF carries the exact, journal-counted lines.
  <button type="button" class="epy-ln-close" title="Dismiss"
    onclick="window._epyDismissLn&&window._epyDismissLn()">&times;</button>
</div>
<script>
(function () {
  function rm() {
    var n = document.getElementById('epy-ln-notice'); if (n) n.remove();
  }
  window._epyDismissLn = function () {
    try { localStorage.setItem('epyLnNoticeDismissed', '1'); } catch (e) {}
    rm();
  };
  try {
    if (localStorage.getItem('epyLnNoticeDismissed') === '1') { rm(); }
  } catch (e) {}
})();
</script>
"""


def _wants_line_numbers(profile: dict | None) -> bool:
    """Whether the profile asks for numbered manuscript lines."""
    return str((profile or {}).get("line_numbers", "off")).lower() not in (
        "off", "", "false", "no", "none", "0"
    )


def _build_preview_faithful(
    text: str, profile: dict | None, base_dir: Path | None = None
) -> str:
    """Render a WYSIWYG preview through the export's Pandoc pipeline.

    The body is rendered by Pandoc exactly as it would be exported — citations
    resolved with the journal's CSL, numbered sections, double-blind author
    stripping — wrapped in the journal's page geometry, with MathJax
    typesetting equations and real per-visual-line numbering when the journal
    requires it. Raises when Pandoc is unavailable so the caller can fall back
    to the fast preview.
    """
    from epy_papers import Paper  # noqa: PLC0415
    from epy_papers._core._renderer import Renderer  # noqa: PLC0415

    paper = Paper(text, base_dir)
    fragment = Renderer(paper.manuscript, profile or {}).to_html_fragment()
    css = (
        _journal_css(profile)
        + _BASE_CSS
        + _design_css(_active_format_id(profile))
    )
    if _wants_line_numbers(profile):
        ln_css = _LINE_NUMBER_CSS + _LINE_NUMBER_NOTICE_CSS
        ln_js = _LINE_NUMBER_JS
        ln_notice = _LINE_NUMBER_NOTICE_HTML
    else:
        ln_css = ln_js = ln_notice = ""
    base_href = ""
    if base_dir is not None:
        try:
            base_href = f'<base href="{base_dir.resolve().as_uri()}/">'
        except (ValueError, OSError):
            base_href = ""
    fmt_bar = f'<div class="fmt-bar">{_format_summary(profile)}</div>'
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"{base_href}"
        f"<style>{css}{ln_css}.page .body-section{{margin-top:0;}}</style>"
        f"{_mathjax_block()}"
        "</head><body>"
        f"{fmt_bar}"
        f"{ln_notice}"
        f'<div class="page"><div class="body-section">{fragment}</div></div>'
        f"{ln_js}"
        f"{_ANCHOR_NAV_JS if base_href else ''}"
        "</body></html>"
    )


def _build_preview_html(text: str, profile: dict | None = None) -> str:
    """Generate a journal-formatted HTML preview from paper Markdown source.

    When a journal ``profile`` is supplied, the page metrics (font, line
    spacing, columns, line numbers, page size) and submission rules (author
    blinding) match the manuscript that journal would receive.
    """
    profile = profile or {}
    blinded = str(profile.get("blinding", "")).lower() in (
        "double", "double-blind", "double_blind"
    )
    try:
        fm_text, body_text = split_front_matter(text)
    except Exception:
        fm_text, body_text = "", text

    meta: dict = {}
    try:
        import yaml
        if fm_text.strip():
            meta = yaml.safe_load(fm_text) or {}
    except Exception:
        pass

    # --- title ---
    title_raw = meta.get("title", "")
    if isinstance(title_raw, dict):
        title_str = (
            title_raw.get("en")
            or title_raw.get("es")
            or next(iter(title_raw.values()), "")
        )
    else:
        title_str = str(title_raw) if title_raw else ""

    # --- authors ---
    authors_raw = meta.get("authors", meta.get("author", []))
    if isinstance(authors_raw, str):
        authors_raw = [{"name": authors_raw}]
    elif isinstance(authors_raw, dict):
        authors_raw = [authors_raw]
    author_names: list[str] = []
    for a in (authors_raw or []):
        if isinstance(a, dict):
            n = a.get("name", "")
            aff = a.get("affiliation", "")
            author_names.append(
                f"{n}, {aff}" if aff else n
            )
        elif isinstance(a, str):
            author_names.append(a)

    # --- abstract ---
    abstract_raw = meta.get("abstract", "")
    if isinstance(abstract_raw, dict):
        abstract_str = (
            abstract_raw.get("en")
            or abstract_raw.get("es")
            or next(iter(abstract_raw.values()), "")
        )
    else:
        abstract_str = str(abstract_raw) if abstract_raw else ""

    # --- keywords ---
    kw_raw = meta.get("keywords", [])
    if isinstance(kw_raw, dict):
        kw_list = kw_raw.get("en") or kw_raw.get("es") or []
    elif isinstance(kw_raw, list):
        kw_list = kw_raw
    else:
        kw_list = [str(kw_raw)] if kw_raw else []
    keywords_str = ", ".join(str(k) for k in kw_list)

    # --- highlights ---
    highlights = meta.get("highlights", [])
    if isinstance(highlights, str):
        highlights = [highlights]

    # --- declarations ---
    decl_raw = meta.get("declarations", {})
    decl_items = (
        list(decl_raw.items()) if isinstance(decl_raw, dict) else []
    )

    # --- body HTML ---
    body_text = inline_html(body_text, i18n.current_language())
    try:
        import markdown
        body_html = markdown.markdown(
            body_text,
            extensions=["tables", "fenced_code"],
        )
    except ImportError:
        body_html = _md_to_html_basic(body_text)
    except Exception:
        body_html = _md_to_html_basic(body_text)

    # --- assemble ---
    parts: list[str] = []

    if title_str:
        parts.append(f"<h1>{_html.escape(title_str)}</h1>")

    if author_names and not blinded:
        byline = "; ".join(_html.escape(n) for n in author_names)
        parts.append(f'<p class="byline">{byline}</p>')
    elif author_names and blinded:
        parts.append(
            '<p class="byline"><em>[author identities withheld '
            "&mdash; double-blind submission]</em></p>"
        )

    if abstract_str:
        parts.append(
            '<div class="abstract-block">'
            "<h4>Abstract</h4>"
            f"<p>{_html.escape(abstract_str.strip())}</p>"
            "</div>"
        )

    if keywords_str:
        parts.append(
            f'<p class="keywords-block">'
            f"<strong>Keywords:</strong> {_html.escape(keywords_str)}"
            f"</p>"
        )

    if highlights:
        items = "".join(
            f"<li>{_html.escape(str(h))}</li>" for h in highlights
        )
        parts.append(
            '<div class="highlights-block">'
            "<strong>Highlights</strong>"
            f"<ul>{items}</ul>"
            "</div>"
        )

    if decl_items:
        decl_html = " &bull; ".join(
            f"<em>{_html.escape(str(k))}:</em> {_html.escape(str(v))}"
            for k, v in decl_items
        )
        parts.append(
            f'<div class="declarations-block">{decl_html}</div>'
        )

    if body_html:
        parts.append(f'<div class="body-section">{body_html}</div>')

    page_title = _html.escape(title_str) if title_str else "epy_papers"
    body_content = "\n".join(parts)
    css = (
        _journal_css(profile)
        + _BASE_CSS
        + _design_css(_active_format_id(profile))
    )
    fmt_bar = f'<div class="fmt-bar">{_format_summary(profile)}</div>'
    if _wants_line_numbers(profile):
        ln_css = _LINE_NUMBER_CSS + _LINE_NUMBER_NOTICE_CSS
        ln_js = _LINE_NUMBER_JS
        ln_notice = _LINE_NUMBER_NOTICE_HTML
    else:
        ln_css = ln_js = ln_notice = ""

    return (
        "<!DOCTYPE html><html><head>"
        f"<meta charset='utf-8'><title>{page_title}</title>"
        f"<style>{css}{ln_css}</style>"
        "</head><body>"
        f"{fmt_bar}"
        f"{ln_notice}"
        f'<div class="page">{body_content}</div>'
        f"{ln_js}"
        "</body></html>"
    )


class PaperTab(QWidget):
    """Editor + live preview for one paper Markdown buffer.

    Signals:
        pathChanged: Emitted when the on-disk path is set or changed.
        dirtyChanged: Emitted with the new dirty flag when it flips.
    """

    pathChanged = Signal()  # noqa: N815
    dirtyChanged = Signal(bool)  # noqa: N815

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the editor, the web preview and the debounce timer."""
        super().__init__(parent)

        self._path: Path | None = None
        self._dirty = False
        self._suppress_change = False
        self._render_seq = 0
        self._last_pos = ""
        self._preview_tmp_dir: Path | None = None
        self._preview_tmp_finalizer: weakref.finalize | None = None
        self._journal_profile: dict | None = None

        self.editor = QPlainTextEdit(self)
        self._setup_editor()

        self.view = _PreviewView(self)
        # A fresh render must not leave stale history entries behind:
        # Back should mean "return from a link jump", never "step through
        # old debounce renders". Loads issued by _render_now are flagged;
        # navigation loads (Back from a web page) keep their history.
        self._expect_render_load = False
        self.view.loadFinished.connect(self._on_preview_load_finished)
        back = QShortcut(QKeySequence("Alt+Left"), self.view)
        back.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        back.activated.connect(self.view.back)
        forward = QShortcut(QKeySequence("Alt+Right"), self.view)
        forward.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        forward.activated.connect(self.view.forward)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.addWidget(self.editor)
        splitter.addWidget(self.view)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([520, 600])

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(RENDER_DEBOUNCE_MS)
        self._render_timer.timeout.connect(self._render)

        self._pos_timer = QTimer(self)
        self._pos_timer.setInterval(POS_POLL_MS)
        self._pos_timer.timeout.connect(self._poll_position)
        self._pos_timer.start()

        self.editor.textChanged.connect(self._on_text_changed)

    def _setup_editor(self) -> None:
        """Configure the editor with monospace font and 4-space tabs."""
        font = QFontDatabase.systemFont(
            QFontDatabase.SystemFont.FixedFont
        )
        if font.pointSize() < 1:
            font = QFont("Consolas")
        font.setPointSize(11)
        self.editor.setFont(font)
        metrics = self.editor.fontMetrics()
        self.editor.setTabStopDistance(
            4 * metrics.horizontalAdvance(" ")
        )
        self.editor.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth
        )
        self.editor.setPlaceholderText(
            i18n.tr(
                "Type paper Markdown here. "
                "Preview updates on the right."
            )
        )

    # ---------------------------------------------------------------- API

    @property
    def path(self) -> Path | None:
        """Return the on-disk path, or ``None`` for unsaved buffers."""
        return self._path

    @property
    def dirty(self) -> bool:
        """Return ``True`` if the buffer has unsaved changes."""
        return self._dirty

    def is_dirty(self) -> bool:
        """Alias for the ``dirty`` property."""
        return self._dirty

    def title(self) -> str:
        """Return the tab title, suffixed with ``*`` when dirty."""
        base = self._path.name if self._path is not None else UNTITLED
        return f"{base} *" if self._dirty else base

    def text(self) -> str:
        """Return the current editor text."""
        return self.editor.toPlainText()

    def set_initial_text(
        self, text: str, path: Path | None = None
    ) -> None:
        """Populate the buffer from a string, then render.

        Args:
            text: Initial buffer contents.
            path: Optional path that ``text`` was loaded from.
        """
        self._suppress_change = True
        self.editor.setPlainText(text)
        self._suppress_change = False
        self._path = path
        self._set_dirty(False)
        self._render_now()
        self.pathChanged.emit()

    def load_file(self, path: Path) -> None:
        """Load a Markdown file from disk into this tab."""
        text = path.read_text(encoding="utf-8")
        self.set_initial_text(text, path)

    def save(self) -> bool:
        """Save the buffer to its current path.

        Returns:
            ``True`` if the buffer was written, ``False`` when no path
            is associated (caller should fall back to Save As).
        """
        if self._path is None:
            return False
        # Atomic: a save that dies mid-write must not truncate the only
        # copy, and the autosave timer makes that write far more frequent.
        epy_export.write_text_atomic(
            self._path, self.editor.toPlainText()
        )
        self._set_dirty(False)
        return True

    def save_as(self, path: Path) -> None:
        """Save the buffer to ``path`` and adopt it as current path."""
        path.write_text(
            self.editor.toPlainText(), encoding="utf-8"
        )
        self._path = path
        self._set_dirty(False)
        self.pathChanged.emit()
        self._render_now()

    def reload(self) -> None:
        """Reload the buffer from disk, discarding in-memory changes."""
        if self._path is None:
            return
        self.load_file(self._path)

    def _remove_preview_dir(self, folder: Path) -> bool:
        """Remove ``folder``, waiting for the web view to let go of its file.

        A loaded page keeps ``preview.html`` open, and on Windows that file
        cannot be deleted while it does. The view is sent to a blank page,
        its history is cleared, and the removal is retried between
        event-loop turns until it succeeds or ``_RELEASE_TIMEOUT_MS`` has
        passed. Returns whether the directory is gone.
        """
        self.view.setUrl(QUrl("about:blank"))
        self.view.history().clear()
        clock = QElapsedTimer()
        clock.start()
        while True:
            try:
                shutil.rmtree(folder)
            except FileNotFoundError:
                return True
            except OSError:
                if clock.elapsed() >= _RELEASE_TIMEOUT_MS:
                    return False
                QCoreApplication.processEvents(
                    QEventLoop.ProcessEventsFlag.AllEvents, 20
                )
            else:
                return True

    def cleanup_preview_tmp(self) -> None:
        """Delete the temp dir backing the live preview (call on close).

        When the web engine still holds the file after the wait, the
        finalizer stays armed and removes the directory once the engine is
        gone, at the latest when the interpreter exits.
        """
        folder = self._preview_tmp_dir
        finalizer = self._preview_tmp_finalizer
        if folder is not None and self._remove_preview_dir(folder):
            if finalizer is not None:
                finalizer.detach()
            self._preview_tmp_finalizer = None
        self._preview_tmp_dir = None

    def set_journal(self, profile: dict | None) -> None:
        """Set the active journal profile and re-render to match its format."""
        self._journal_profile = profile
        self._render_now(preserve=True)

    # ----------------------------------------------- insert helpers

    def toggle_bold(self) -> None:
        """Wrap the current selection (or caret) in ``**...**``."""
        self._wrap_selection("**", "**", placeholder="bold")

    def toggle_italic(self) -> None:
        """Wrap the current selection (or caret) in ``*...*``."""
        self._wrap_selection("*", "*", placeholder="italic")

    def insert_link(self) -> None:
        """Insert ``[text](URL)`` at the cursor."""
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            sel = cursor.selectedText()
            cursor.insertText(f"[{sel}](URL)")
        else:
            self._insert_template("[text](URL)", "URL")
        self.editor.setFocus()

    def insert_figure(self) -> None:
        """Insert a figure template with sequential label."""
        n = self._next_label_suffix("fig")
        tmpl = (
            f"\n![Figure {n}: Caption]"
            f"(figures/figure-{n}.png)"
            f"{{#fig-{n} width=80%}}\n"
        )
        self._insert_raw(tmpl)

    def insert_table(self) -> None:
        """Insert a pipe table template with sequential label."""
        n = self._next_label_suffix("tbl")
        tmpl = (
            f"\n: Table {n}: Caption {{#tbl-{n}}}\n\n"
            "| Column 1 | Column 2 | Column 3 |\n"
            "|----------|----------|----------|\n"
            "| Cell     | Cell     | Cell     |\n"
        )
        self._insert_raw(tmpl)

    def insert_equation(self) -> None:
        """Insert a display equation with sequential label."""
        n = self._next_label_suffix("eq")
        tmpl = f"\n$$\nE = mc^2\n$$ {{#eq-{n}}}\n"
        self._insert_raw(tmpl)

    def insert_citation(self) -> None:
        """Insert a citation placeholder at the cursor."""
        self._insert_template("[@key]", "key")

    def insert_code_block(self) -> None:
        """Insert a fenced Python code block skeleton."""
        tmpl = "\n```python\n# code here\n```\n"
        self._insert_raw(tmpl)

    def insert_diagram(self) -> None:
        """Insert a diagram fence drawn by the one owner of the vocabulary.

        The owner is ePy Docs, reached through ``epy_export``; the dialog
        is the shared one, themed with the identity the preview uses.
        """
        dialog = DiagramInsertDialog(
            diagram_owner(),
            language=i18n.current_language(),
            identity_id=diagram_identity(),
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._insert_raw("\n" + dialog.markdown())

    def insert_design_block(self, kind: str = "stat") -> None:
        """Insert a shared design block (card, big stat, timeline, ...)."""
        from epy_papers._core._design import design_block  # noqa: PLC0415

        skeleton, token = design_block(kind)
        self._insert_template(skeleton, token)

    def insert_disclosure(self, kind: str = "ai") -> None:
        """Insert a disclosure note (AI use, document integrity, ...)."""
        from epy_papers._core._design import disclosure_block  # noqa: PLC0415

        skeleton, token = disclosure_block(kind)
        self._insert_template(skeleton, token)

    def insert_title_block(self) -> None:
        """Insert a YAML front matter template at the cursor."""
        tmpl = (
            "---\n"
            "title:\n"
            '  en: "Title in English"\n'
            '  es: "Título en Español"\n'
            "language: en\n"
            "authors:\n"
            "  - name: Author Name\n"
            "    affiliation: Institution\n"
            "    email: name@example.com\n"
            "    corresponding: true\n"
            "abstract:\n"
            '  en: "Abstract in English."\n'
            '  es: "Resumen en Español."\n'
            "keywords:\n"
            "  en: [keyword1, keyword2]\n"
            "  es: [palabra1, palabra2]\n"
            "bibliography: refs.bib\n"
            "---\n"
        )
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        self.editor.setTextCursor(cursor)
        cursor.insertText(tmpl)
        self.editor.setFocus()

    def insert_authors(self) -> None:
        """Insert an authors YAML block at the cursor."""
        tmpl = (
            "\nauthors:\n"
            "  - name: Author Name\n"
            "    affiliation: Institution\n"
            "    email: name@example.com\n"
            "    orcid: 0000-0000-0000-0000\n"
            "    corresponding: true\n"
        )
        self._insert_raw(tmpl)

    def insert_abstract(self) -> None:
        """Insert an abstract YAML block at the cursor."""
        tmpl = (
            "\nabstract:\n"
            '  en: "Abstract text in English."\n'
            '  es: "Texto del resumen en Español."\n'
        )
        self._insert_raw(tmpl)

    def insert_keywords(self) -> None:
        """Insert a keywords YAML block at the cursor."""
        tmpl = (
            "\nkeywords:\n"
            "  en: [keyword1, keyword2, keyword3]\n"
            "  es: [palabra1, palabra2, palabra3]\n"
        )
        self._insert_raw(tmpl)

    def insert_highlights(self) -> None:
        """Insert a highlights YAML block at the cursor."""
        tmpl = (
            "\nhighlights:\n"
            "  - First highlight (max 85 characters per item).\n"
            "  - Second highlight.\n"
            "  - Third highlight.\n"
        )
        self._insert_raw(tmpl)

    def insert_declarations(self) -> None:
        """Insert a declarations YAML block at the cursor."""
        tmpl = (
            "\ndeclarations:\n"
            '  credit: "Author: conceptualization, writing."\n'
            '  competing-interests: "No competing interests."\n'
            '  data-availability: "Data available at repository."\n'
            '  funding: "No external funding."\n'
        )
        self._insert_raw(tmpl)

    # -------------------------------------------------- internals

    def _next_label_suffix(self, kind: str) -> str:
        """Return the next sequential integer suffix for ``kind`` labels."""
        text = self.editor.toPlainText()
        # `[^}]*` because a label may carry ATTRIBUTES after its number.
        # insert_figure writes `{#fig-N width=80%}`, and a pattern demanding
        # `}` immediately after the digits matched none of them -- so the scan
        # found no figures, and every figure inserted came back labelled
        # fig-1. Duplicate labels break every cross-reference to a figure in
        # the rendered document. insert_table and insert_equation were
        # unaffected only because their labels carry no attributes.
        pattern = rf"\{{#(?:{kind})-(\d+)[^}}]*\}}"
        nums = [int(m) for m in re.findall(pattern, text)]
        return str(max(nums) + 1) if nums else "1"

    def _insert_raw(self, tmpl: str) -> None:
        """Insert ``tmpl`` at the cursor position."""
        cursor = self.editor.textCursor()
        cursor.insertText(tmpl)
        self.editor.setFocus()

    def _insert_template(
        self, template: str, select_token: str
    ) -> None:
        """Insert ``template`` and select ``select_token`` inside it."""
        cursor = self.editor.textCursor()
        start = cursor.position()
        cursor.insertText(template)
        index = template.find(select_token)
        if index >= 0:
            cursor.setPosition(start + index)
            cursor.setPosition(
                start + index + len(select_token),
                QTextCursor.MoveMode.KeepAnchor,
            )
            self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    def _wrap_selection(
        self, left: str, right: str, placeholder: str = ""
    ) -> None:
        """Wrap the selection in ``left``/``right`` or insert markers."""
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            text = cursor.selectedText()
            cursor.insertText(f"{left}{text}{right}")
        else:
            cursor.insertText(f"{left}{placeholder}{right}")
            end = cursor.position()
            cursor.setPosition(end - len(right) - len(placeholder))
            cursor.setPosition(
                end - len(right),
                QTextCursor.MoveMode.KeepAnchor,
            )
            self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    def _set_dirty(self, value: bool) -> None:
        """Update the dirty flag and notify listeners on change."""
        if self._dirty != value:
            self._dirty = value
            self.dirtyChanged.emit(value)

    def _on_text_changed(self) -> None:
        """React to user edits: flag dirty and schedule a re-render."""
        if self._suppress_change:
            return
        if not self._dirty:
            self._set_dirty(True)
        self._render_timer.start()

    def _render(self) -> None:
        """Debounced re-render after an edit."""
        self._render_now(preserve=True)

    def refresh_theme(self) -> None:
        """Repaint the preview after the window changes theme."""
        _design_css.cache_clear()
        self._render_now(preserve=True)

    def _render_now(self, *, preserve: bool = False) -> None:
        """Render the buffer into the preview view.

        With a journal selected, the preview is rendered through the export's
        Pandoc pipeline (faithful WYSIWYG); if Pandoc is unavailable or the
        render fails, it falls back to the fast in-process preview.
        """
        text = self.editor.toPlainText()
        base_dir = self._path.parent if self._path is not None else None
        html = None
        if self._journal_profile:
            try:
                html = _build_preview_faithful(
                    text, self._journal_profile, base_dir
                )
            except Exception:
                html = None
        if html is None:
            try:
                html = _build_preview_html(text, self._journal_profile)
            except Exception as exc:
                msg = str(exc).replace("&", "&amp;").replace("<", "&lt;")
                html = (
                    "<!doctype html><html><head><meta charset='utf-8'>"
                    "</head><body style="
                    "'font-family:monospace;padding:1em;color:#c00'>"
                    f"<b>Preview error</b><pre>{msg}</pre>"
                    "</body></html>"
                )
        if self._preview_tmp_dir is None:
            self._preview_tmp_dir = Path(
                tempfile.mkdtemp(prefix="epy_papers_preview_")
            )
            # Removed on explicit cleanup, on garbage collection of the tab
            # or at interpreter exit, whichever comes first.
            self._preview_tmp_finalizer = weakref.finalize(
                self,
                shutil.rmtree,
                self._preview_tmp_dir,
                ignore_errors=True,
            )
        preview_path = self._preview_tmp_dir / "preview.html"
        preview_path.write_text(html, encoding="utf-8")
        url = QUrl.fromLocalFile(str(preview_path.resolve()))
        self._render_seq += 1
        url.setQuery(f"r={self._render_seq}")
        if preserve and self._last_pos:
            url.setFragment(self._last_pos)
        self._expect_render_load = True
        self.view.load(url)

    def _on_preview_load_finished(self, _ok: bool) -> None:
        """Drop stale history after render loads (keep it for navigation)."""
        if self._expect_render_load:
            self._expect_render_load = False
            self.view.history().clear()

    def _poll_position(self) -> None:
        """Cache the preview scroll position for the next render."""
        page = self.view.page()
        if page is not None:
            page.runJavaScript(
                _CAPTURE_POS_JS, self._store_position
            )

    def _store_position(self, pos: object) -> None:
        """Record a captured ``epypos=…`` token."""
        if isinstance(pos, str) and pos:
            self._last_pos = pos
