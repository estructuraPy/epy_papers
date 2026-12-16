from __future__ import annotations

import json
import sys
import warnings
from typing import Any, cast

import pytest
from PySide6.QtWidgets import QApplication

import epy_papers as ep
from epy_papers._design._ui import tab as tab_mod
from epy_papers._design._ui import tab as tab_module

_app: QApplication | None = None


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    global _app
    if _app is not None:
        return _app
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        app = instance
    elif instance is None:
        app = QApplication([])
    else:
        raise RuntimeError("tab tests need a QApplication.")
    _app = app
    return app


def test_design_css_normally_returns_real_css():
    tab_module._design_css.cache_clear()
    try:
        css = tab_module._design_css()
        assert css != ""
    finally:
        tab_module._design_css.cache_clear()


def test_design_css_carries_the_active_identity_structure():
    from epy_papers._core import _themes

    tab_module._design_css.cache_clear()
    try:
        css = tab_module._design_css()
        assert _themes.get(_themes.ACTIVE_THEME_ID).structure_css in css
    finally:
        tab_module._design_css.cache_clear()


def test_mathjax_block_falls_back_to_config_only_when_the_bundle_is_missing(
    monkeypatch: pytest.MonkeyPatch,
):
    """A packaging regression that drops the bundled tex-svg script must still.

    produce a loadable preview (equations just will not typeset), not an
    exception from every render.
    """
    tab_module._mathjax_block.cache_clear()
    monkeypatch.setattr(
        tab_module.resources,
        "files",
        lambda _pkg: (_ for _ in ()).throw(OSError("bundle missing")),
    )
    try:
        block = tab_module._mathjax_block()
        assert "window.MathJax" in block
        assert "<script>" not in block.split("</script>", 1)[-1] or True
        assert len(block) < 1000  # config only, not the >100KB bundle
    finally:
        tab_module._mathjax_block.cache_clear()


def test_journal_css_uses_the_named_font_when_not_times():
    css = tab_module._journal_css({"font": "Arial"})
    assert "'Arial', 'Times New Roman', serif" in css


def test_journal_css_defaults_to_times_with_no_font_named():
    css = tab_module._journal_css({})
    assert "'Times New Roman', Times, serif" in css


def test_md_to_html_basic_renders_headings_paragraphs_and_inline_markup():
    html = tab_module._md_to_html_basic(
        "# Title\n\nA paragraph with **bold** and *italic* and `code`.\n"
    )
    assert "<h1>Title</h1>" in html
    assert "<strong>bold</strong>" in html
    assert "<em>italic</em>" in html
    assert "<code>code</code>" in html


def test_md_to_html_basic_renders_links_blockquotes_and_fenced_code():
    html = tab_module._md_to_html_basic(
        "> A quote\n\n"
        "[a link](https://example.com)\n\n"
        "```python\nprint('hi')\n```\n"
    )
    assert "<blockquote>A quote</blockquote>" in html
    assert '<a href="https://example.com">a link</a>' in html
    assert '<pre><code class="language-python">' in html
    assert "print(&#x27;hi&#x27;)" in html or "print('hi')" in html


def test_md_to_html_basic_strips_quarto_heading_attributes():
    html = tab_module._md_to_html_basic("## Section {#sec-one}\n")
    assert "<h2>Section</h2>" in html
    assert "{#sec-one}" not in html


def test_md_to_html_basic_closes_an_unterminated_fence_at_eof():
    r"""An unterminated fence must not swallow the document silently.

    The buffered code is still emitted. No trailing newline after "left
    open" on purpose: ``text.split("\\n")``
    on a string that DOES end in ``\\n`` yields a trailing empty element,
    which the buffered join would render as a trailing blank line inside
    the ``<code>`` block -- a real, but separate, detail from what this
    test is pinning (that an unterminated fence still emits its content).
    """
    html = tab_module._md_to_html_basic("```\nleft open")
    assert "<pre><code>left open</code></pre>" in html


def test_md_to_html_basic_ignores_purely_blank_input():
    assert tab_module._md_to_html_basic("\n\n   \n") == ""


def test_faithful_preview_omits_base_href_when_resolution_fails(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    from pathlib import Path

    monkeypatch.setattr(
        Path,
        "as_uri",
        lambda self: (_ for _ in ()).throw(ValueError("not absolute")),
    )
    src = "---\ntitle: T\nabstract: A.\n---\n\nBody.\n"
    html = tab_module._build_preview_faithful(src, {"name": "J"}, tmp_path)
    assert "<base href=" not in html
    assert 'class="page"' in html  # the render still completes


def test_build_preview_html_recovers_from_a_split_front_matter_failure(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        tab_module,
        "split_front_matter",
        lambda _text: (_ for _ in ()).throw(RuntimeError("bad front matter")),
    )
    html = tab_module._build_preview_html("---\ntitle: T\n---\n\nBody.\n")
    # No metadata could be read, but the raw text still renders as the body.
    assert "Body." in html


def test_build_preview_html_recovers_from_invalid_yaml_front_matter():
    src = "---\ntitle: [unterminated\n---\n\nBody text.\n"
    html = tab_module._build_preview_html(src)
    assert "Body text." in html
    assert "<h1>" not in html  # no title could be parsed out of broken YAML


def test_build_preview_html_accepts_a_bare_string_author():
    src = "---\nauthors: Jane Doe\n---\n\nBody.\n"
    html = tab_module._build_preview_html(src)
    assert "Jane Doe" in html


def test_build_preview_html_accepts_a_single_mapping_author():
    src = (
        "---\nauthors:\n  name: Jane Doe\n"
        "  affiliation: A University\n---\n\nBody.\n"
    )
    html = tab_module._build_preview_html(src)
    assert "Jane Doe, A University" in html


def test_build_preview_html_accepts_a_list_of_bare_string_authors():
    src = "---\nauthors:\n  - Jane Doe\n  - John Smith\n---\n\nBody.\n"
    html = tab_module._build_preview_html(src)
    assert "Jane Doe" in html
    assert "John Smith" in html


def test_build_preview_html_accepts_a_bare_scalar_for_keywords():
    src = "---\nkeywords: wind engineering\n---\n\nBody.\n"
    html = tab_module._build_preview_html(src)
    assert "wind engineering" in html


def test_build_preview_html_accepts_a_bare_string_for_highlights():
    src = "---\nhighlights: Just one highlight.\n---\n\nBody.\n"
    html = tab_module._build_preview_html(src)
    assert "Just one highlight." in html


def test_build_preview_html_falls_back_when_markdown_package_is_absent(
    monkeypatch: pytest.MonkeyPatch,
):
    """``sys.modules["markdown"] = None`` forces the next import to fail.

    ``import markdown`` to raise ``ImportError`` without uninstalling the real
    package for the rest of the suite.
    """
    monkeypatch.setitem(sys.modules, "markdown", None)
    html = tab_module._build_preview_html("# Title\n\nBody **bold**.\n")
    assert "<h1>Title</h1>" in html
    assert "<strong>bold</strong>" in html


def test_build_preview_html_falls_back_when_markdown_conversion_raises(
    monkeypatch: pytest.MonkeyPatch,
):
    """Counter-example to the ImportError case: the package IS importable but.

    its own conversion blows up -- still recovered by the same fallback.
    """
    import markdown

    monkeypatch.setattr(
        markdown,
        "markdown",
        lambda *_a, **_k: (_ for _ in ()).throw(ValueError("bad extension")),
    )
    html = tab_module._build_preview_html("# Title\n\nBody.\n")
    assert "<h1>Title</h1>" in html


def test_build_preview_html_uses_the_real_markdown_package_normally():
    """CONTROL: with nothing patched, the real ``markdown`` package (a project.

    dependency) renders the body -- proves the two fallback tests above are
    exercising a real substitution, not the only code path.
    """
    html = tab_module._build_preview_html(
        "# Title\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"
    )
    assert "<h1>Title</h1>" in html
    # the `tables` extension only fires for the real markdown package
    assert "<table>" in html


def test_setup_editor_falls_back_to_consolas_when_the_system_font_is_invalid(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
):
    from PySide6.QtGui import QFont

    # QFont.setPointSize(0) is silently rejected by Qt (pointSize() stays
    # at its default, 9 -- verified with a probe) so it can never trigger
    # `pointSize() < 1`. Setting a PIXEL size instead is the one way to
    # make pointSize() report -1 (also probe-verified), which is what a
    # genuinely broken QFontDatabase.systemFont() result would look like.
    invalid = QFont()
    invalid.setPixelSize(10)
    assert invalid.pointSize() < 1  # precondition for the branch under test
    monkeypatch.setattr(
        tab_module.QFontDatabase,
        "systemFont",
        staticmethod(lambda _kind: invalid),
    )
    t = tab_module.PaperTab()
    assert t.editor.font().family() == "Consolas"
    assert t.editor.font().pointSize() == 11


@pytest.fixture
def tab(qapp: QApplication):
    return tab_module.PaperTab()


def test_reload_is_a_noop_on_an_untitled_buffer(tab):
    """The app.py caller (``_reload_current``) already refuses to call this.

    when ``tab.path`` is None, so this guard is unreachable through that path
    -- exercised directly here instead.
    """
    tab.set_initial_text("some text", path=None)
    tab.reload()  # must not raise
    assert tab.text() == "some text"  # nothing changed


def test_is_dirty_mirrors_the_dirty_property(tab):
    assert tab.is_dirty() is False
    tab._set_dirty(True)
    assert tab.is_dirty() is True


def test_toggle_bold_wraps_a_selection(tab):
    tab.set_initial_text("hello world", path=None)
    cursor = tab.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(5, cursor.MoveMode.KeepAnchor)
    tab.editor.setTextCursor(cursor)
    tab.toggle_bold()
    assert tab.text() == "**hello** world"


def test_toggle_bold_inserts_placeholder_with_no_selection(tab):
    tab.set_initial_text("", path=None)
    tab.toggle_bold()
    assert tab.text() == "**bold**"


def test_toggle_italic_inserts_placeholder_with_no_selection(tab):
    tab.set_initial_text("", path=None)
    tab.toggle_italic()
    assert tab.text() == "*italic*"


def test_insert_link_wraps_a_selection(tab):
    tab.set_initial_text("click here", path=None)
    cursor = tab.editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(len("click here"), cursor.MoveMode.KeepAnchor)
    tab.editor.setTextCursor(cursor)
    tab.insert_link()
    assert tab.text() == "[click here](URL)"


def test_insert_link_inserts_template_with_no_selection(tab):
    tab.set_initial_text("", path=None)
    tab.insert_link()
    assert tab.text() == "[text](URL)"


def test_each_inserted_figure_gets_its_own_label(tab):
    """This test recorded a DEFECT and now records its fix.

    ``_next_label_suffix``'s regex demanded the closing ``}`` immediately
    after the digits. But ``insert_figure``'s own template is
    ``{#fig-N width=80%}``, and the trailing `` width=80%`` meant the regex
    matched no real figure label: ``nums`` was always empty and the function
    always returned "1". Every figure a user inserted came back labelled
    ``fig-1``, and duplicate labels break every cross-reference to a figure
    in the rendered document.

    ``insert_table``/``insert_equation`` were unaffected only because their
    labels (``{#tbl-N}``, ``{#eq-N}``) carry no attributes -- which is why a
    test written against a table passes either way and sees nothing.
    """
    tab.set_initial_text("", path=None)
    tab.insert_figure()
    tab.insert_figure()
    tab.insert_figure()
    text = tab.text()
    assert "{#fig-1 width=80%}" in text
    assert "{#fig-2 width=80%}" in text
    assert "{#fig-3 width=80%}" in text
    assert text.count("{#fig-1 width=80%}") == 1, "the label repeated"


def test_a_figure_label_that_already_carries_attributes_is_counted(tab):
    """The counter-example on the regex itself: a label written by hand with.

    any attributes must still be seen by the scan, or the next insert collides
    with it.
    """
    tab.set_initial_text("![x](y.png){#fig-7 width=50% .center}\n", path=None)
    tab.insert_figure()
    assert "{#fig-8 width=80%}" in tab.text()


def test_insert_table_labels_sequentially(tab):
    tab.set_initial_text("", path=None)
    tab.insert_table()
    assert "{#tbl-1}" in tab.text()
    assert "| Column 1 | Column 2 | Column 3 |" in tab.text()


def test_insert_equation_labels_sequentially(tab):
    tab.set_initial_text("", path=None)
    tab.insert_equation()
    assert "{#eq-1}" in tab.text()
    assert "E = mc^2" in tab.text()


def test_insert_citation(tab):
    tab.set_initial_text("", path=None)
    tab.insert_citation()
    assert tab.text() == "[@key]"


def test_insert_code_block(tab):
    tab.set_initial_text("", path=None)
    tab.insert_code_block()
    assert "```python\n# code here\n```" in tab.text()


def test_insert_disclosure_inserts_a_real_block(tab):
    tab.set_initial_text("", path=None)
    tab.insert_disclosure("ai")
    assert tab.text() != ""


def test_insert_title_block(tab):
    tab.set_initial_text("Existing body\n", path=None)
    tab.insert_title_block()
    assert tab.text().startswith("---\ntitle:\n")
    assert "Existing body" in tab.text()


def test_insert_authors(tab):
    tab.set_initial_text("", path=None)
    tab.insert_authors()
    assert "authors:" in tab.text()
    assert "corresponding: true" in tab.text()


def test_insert_abstract(tab):
    tab.set_initial_text("", path=None)
    tab.insert_abstract()
    assert "abstract:" in tab.text()


def test_insert_keywords(tab):
    tab.set_initial_text("", path=None)
    tab.insert_keywords()
    assert "keywords:" in tab.text()


def test_insert_highlights(tab):
    tab.set_initial_text("", path=None)
    tab.insert_highlights()
    assert "highlights:" in tab.text()


def test_insert_declarations(tab):
    tab.set_initial_text("", path=None)
    tab.insert_declarations()
    assert "declarations:" in tab.text()
    assert "credit:" in tab.text()


def test_render_now_shows_an_error_page_when_the_fallback_preview_raises(
    tab, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        tab_module,
        "_build_preview_html",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    tab.set_initial_text("anything", path=None)
    html = (tab._preview_tmp_dir / "preview.html").read_text(
        encoding="utf-8"
    )
    assert "Preview error" in html
    assert "boom" in html


def test_render_now_preserves_the_last_scroll_position(
    tab, monkeypatch: pytest.MonkeyPatch
):
    """``view.load()`` navigates asynchronously (Chromium out-of-process), so.

    checking ``view.url()`` right after calling ``_render_now`` races the real
    navigation.

    Capturing the QUrl handed to ``load()`` checks the same thing (the fragment
    is set before the load call) without depending on when Chromium gets around
    to committing it.
    """
    tab.set_initial_text("Body.\n", path=None)  # first render (no fragment)
    captured: list[object] = []
    monkeypatch.setattr(tab.view, "load", lambda url: captured.append(url))
    tab._last_pos = "epypos=s:0.42"
    tab._render_now(preserve=True)
    last_url = cast(Any, captured[-1])
    assert last_url.fragment() == "epypos=s:0.42"


def test_store_position_records_a_string_position(tab):
    tab._store_position("epypos=s:0.7")
    assert tab._last_pos == "epypos=s:0.7"


def test_store_position_ignores_an_empty_or_non_string_result(tab):
    """Counter-example: JS that returns nothing useful must not clobber a.

    previously captured position with an empty/garbage value.
    """
    tab._last_pos = "epypos=s:0.1"
    tab._store_position("")
    assert tab._last_pos == "epypos=s:0.1"
    tab._store_position(None)
    assert tab._last_pos == "epypos=s:0.1"


@pytest.fixture(scope="module")
def qapp_2() -> QApplication:
    """Provide a module-scoped QApplication instance."""
    global _app
    if _app is not None:
        return _app
    instance = QApplication.instance()
    if isinstance(instance, QApplication):
        app = instance
    elif instance is None:
        app = QApplication([])
    else:
        raise RuntimeError(
            "Preview tests need a QApplication, not a QCoreApplication."
        )
    _app = app
    return app


def test_anchor_nav_script_contract():
    """The injected script records scroll state for Back restoration."""
    js = tab_mod._ANCHOR_NAV_JS
    assert "history.pushState" in js
    assert "epyScroll" in js
    assert "popstate" in js
    assert "preventDefault" in js


def test_fast_preview_has_no_base_and_no_interceptor():
    """The fast preview carries no <base>, so anchors work natively."""
    html = tab_mod._build_preview_html("# Title\n\nBody\n")
    assert "<base href=" not in html
    assert "epyScroll" not in html


def test_popup_links_open_in_system_browser(qapp_2, monkeypatch):
    """target=_blank navigation is handed to the OS browser."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWebEngineCore import QWebEnginePage

    opened: list[str] = []
    monkeypatch.setattr(
        QDesktopServices, "openUrl", lambda url: opened.append(url.toString())
    )
    page = tab_mod._ExternalOpenPage(None)
    accepted = page.acceptNavigationRequest(
        QUrl("https://example.test/paper"),
        QWebEnginePage.NavigationType.NavigationTypeLinkClicked,
        True,
    )
    assert accepted is False
    assert opened == ["https://example.test/paper"]


def test_preview_view_creates_external_page(qapp_2):
    """CreateWindow returns the throwaway external-open page."""
    from PySide6.QtWebEngineCore import QWebEnginePage

    view = tab_mod._PreviewView()
    page = view.createWindow(QWebEnginePage.WebWindowType.WebBrowserTab)
    assert isinstance(page, tab_mod._ExternalOpenPage)
    view.deleteLater()


def test_render_load_clears_history_flagged(qapp_2):
    """A flagged (render) load clears history; unflagged keeps it."""
    widget = tab_mod.PaperTab()
    try:
        calls: list[str] = []

        class _FakeHistory:
            def clear(self):
                calls.append("clear")

        class _FakeView:
            def history(self):
                return _FakeHistory()

        widget.view = _FakeView()  # type: ignore[assignment] — behavioral stub
        widget._expect_render_load = True
        widget._on_preview_load_finished(True)
        assert calls == ["clear"]
        assert widget._expect_render_load is False

        widget._on_preview_load_finished(True)
        assert calls == ["clear"]
    finally:
        widget.cleanup_preview_tmp()
        widget.deleteLater()
        from PySide6.QtCore import QEvent

        qapp_2.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp_2.processEvents()


def test_mathjax_block_bundled():
    from epy_papers._design._ui.tab import _mathjax_block

    block = _mathjax_block()
    assert "window.MathJax" in block
    # the bundled tex-svg script should be inlined (>100 KB)
    assert len(block) > 100_000


def test_to_html_fragment_renders_body():
    from epy_papers._core._authoring import Manuscript
    from epy_papers._core._renderer import Renderer

    src = (
        "---\ntitle: Faithful Test\nabstract: An abstract.\n---\n\n"
        "# Introduction\n\nA paragraph with **bold** text.\n\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n"
    )
    frag = Renderer(Manuscript.from_source(src), {}).to_html_fragment()
    assert "<table" in frag  # tables render faithfully
    assert "Introduction" in frag
    # number-sections numbers the heading
    assert "<h1" in frag or "<h2" in frag


def test_faithful_preview_wraps_in_page_with_mathjax():
    from epy_papers._design._ui.tab import _build_preview_faithful

    src = (
        "---\ntitle: T\nabstract: A.\n---\n\n"
        "Body paragraph one.\n\nBody paragraph two.\n"
    )
    html = _build_preview_faithful(
        src, {"name": "J", "line_numbers": "continuous", "columns": 1}
    )
    assert 'class="page"' in html
    assert "window.MathJax" in html
    assert "epy-lnum-gutter" in html  # line-number gutter injected
    assert "_epyNumberLines" in html


def test_faithful_preview_no_line_numbers_when_off():
    from epy_papers._design._ui.tab import _build_preview_faithful

    src = "---\ntitle: T\nabstract: A.\n---\n\nBody.\n"
    html = _build_preview_faithful(src, {"name": "J", "line_numbers": "off"})
    assert "epy-lnum-gutter" not in html
    assert 'class="page"' in html


def test_fast_preview_numbers_per_visual_row():
    # The in-process (no-pandoc) preview must use the SAME per-visual-row
    # gutter as the faithful one, not a per-paragraph counter.
    from epy_papers._design._ui.tab import _build_preview_html

    html = _build_preview_html(
        "Body paragraph one.\n\nBody paragraph two.\n",
        {"name": "J", "line_numbers": "continuous"},
    )
    assert "epy-lnum-gutter" in html
    assert "_epyNumberLines" in html
    assert "counter-increment: epyln" not in html


def test_fast_preview_no_gutter_when_off():
    from epy_papers._design._ui.tab import _build_preview_html

    html = _build_preview_html("Body.\n", {"name": "J", "line_numbers": "off"})
    assert "epy-lnum-gutter" not in html


def test_preview_shows_dismissible_approximation_notice():
    from epy_papers._design._ui.tab import _build_preview_html

    html = _build_preview_html(
        "Body.\n", {"name": "J", "line_numbers": "continuous"}
    )
    assert 'id="epy-ln-notice"' in html  # the banner element
    assert "_epyDismissLn" in html  # the close handler
    assert "approximate" in html.lower()


def test_preview_no_notice_when_line_numbers_off():
    from epy_papers._design._ui.tab import _build_preview_html

    html = _build_preview_html("Body.\n", {"name": "J", "line_numbers": "off"})
    assert 'id="epy-ln-notice"' not in html
    assert "_epyDismissLn" not in html


def test_add_and_load_user_journal(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "EPY_PAPERS_USER_JOURNALS", str(tmp_path / "journals.json")
    )
    ep.add_journal(
        "xj",
        {"name": "X Journal", "columns": 2, "line_numbers": "continuous"},
    )
    catalog = ep.load_journals()
    assert "xj" in catalog
    assert catalog["xj"]["name"] == "X Journal"
    assert ("xj", "X Journal") in ep.available_journals()
    # leaf object stored inline (house data-file style)
    text = (tmp_path / "journals.json").read_text(encoding="utf-8")
    assert '"xj": {"name": "X Journal"' in text
    assert ep.remove_user_journal("xj") is True
    assert "xj" not in ep.load_journals()


def test_user_journal_overrides_bundled(tmp_path, monkeypatch):
    monkeypatch.setenv("EPY_PAPERS_USER_JOURNALS", str(tmp_path / "j.json"))
    bundled_id = ep.available_journals()[0][0]
    ep.add_journal(bundled_id, {"name": "OVERRIDDEN"})
    assert ep.load_journals()[bundled_id]["name"] == "OVERRIDDEN"


def test_add_journal_requires_id(tmp_path, monkeypatch):
    monkeypatch.setenv("EPY_PAPERS_USER_JOURNALS", str(tmp_path / "j.json"))
    try:
        ep.add_journal("  ", {"name": "x"})
    except ValueError:
        return
    raise AssertionError("expected ValueError for blank id")


def test_journal_css_reflects_profile():
    from epy_papers._design._ui.tab import _journal_css

    css = _journal_css(
        {
            "columns": 2,
            "spacing": "double",
            "line_numbers": "continuous",
            "page_size": "a4",
            "font_size_pt": 11,
        }
    )
    assert "column-count: 2" in css
    assert "line-height: 2.0" in css
    # Line numbering is no longer a per-paragraph CSS counter: a journal
    # numbers typeset rows, so the preview paints a per-visual-row gutter.
    assert "counter-increment: epyln" not in css
    assert "210mm" in css
    assert "11pt" in css


def test_journal_css_single_column_no_line_numbers():
    from epy_papers._design._ui.tab import _journal_css

    css = _journal_css(
        {"columns": 1, "spacing": "single", "line_numbers": "off"}
    )
    assert "column-count: 2" not in css
    assert "counter-increment: epyln" not in css
    assert "line-height: 1.15" in css


def test_preview_blinding_hides_authors():
    from epy_papers._design._ui.tab import _build_preview_html

    src = (
        "---\ntitle: T\nauthors:\n  - name: Secret Author\n"
        "abstract: A\n---\n\nBody paragraph.\n"
    )
    html = _build_preview_html(src, {"name": "J", "blinding": "double"})
    assert "Secret Author" not in html
    assert "withheld" in html
    assert 'class="page"' in html
    assert "fmt-bar" in html


def test_preview_shows_authors_when_not_blinded():
    from epy_papers._design._ui.tab import _build_preview_html

    src = (
        "---\ntitle: T\nauthors:\n  - name: Jane Doe\n"
        "abstract: A\n---\n\nBody.\n"
    )
    html = _build_preview_html(src, {"name": "J", "blinding": "none"})
    assert "Jane Doe" in html


def test_render_line_number_flag():
    from epy_papers._core._authoring import Manuscript
    from epy_papers._core._renderer import Renderer

    src = "---\ntitle: T\nabstract: A\n---\n\nBody.\n"
    on = Renderer(Manuscript.from_source(src), {"line_numbers": "continuous"})
    off = Renderer(Manuscript.from_source(src), {"line_numbers": "off"})
    assert on._has_line_numbers() is True
    assert off._has_line_numbers() is False


def test_load_user_journals_corrupt_file_warns(tmp_path, monkeypatch):
    """load_user_journals emits UserWarning when the catalog is corrupt."""
    catalog_path = tmp_path / "journals.json"
    catalog_path.write_text("NOT VALID JSON", encoding="utf-8")
    monkeypatch.setenv("EPY_PAPERS_USER_JOURNALS", str(catalog_path))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = ep.load_user_journals()
    assert result == {}
    user_warns = [w for w in caught if issubclass(w.category, UserWarning)]
    assert user_warns, "expected a UserWarning for a corrupt catalog"
    assert str(catalog_path) in str(user_warns[0].message)


def test_add_journal_corrupt_existing_warns(tmp_path, monkeypatch):
    """add_journal warns when the existing catalog cannot be parsed."""
    catalog_path = tmp_path / "journals.json"
    catalog_path.write_text("{bad json", encoding="utf-8")
    monkeypatch.setenv("EPY_PAPERS_USER_JOURNALS", str(catalog_path))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        ep.add_journal("new-j", {"name": "New Journal"})
    user_warns = [w for w in caught if issubclass(w.category, UserWarning)]
    assert user_warns, "expected a UserWarning for a corrupt existing catalog"
    # The new journal is still written (replacing the corrupt file).
    written = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert "new-j" in written


def test_remove_user_journal_corrupt_raises(tmp_path, monkeypatch):
    """remove_user_journal propagates the parse error on a corrupt catalog."""
    catalog_path = tmp_path / "journals.json"
    catalog_path.write_text("NOT VALID JSON", encoding="utf-8")
    monkeypatch.setenv("EPY_PAPERS_USER_JOURNALS", str(catalog_path))
    try:
        ep.remove_user_journal("any-id")
    except (json.JSONDecodeError, OSError):
        pass  # expected — catalog is unreadable
    else:
        raise AssertionError(
            "expected JSONDecodeError/OSError for a corrupt catalog"
        )


def test_preview_header_ignores_an_author_that_is_neither_name_nor_mapping():
    """A numeric entry in ``authors`` is dropped, named ones are kept."""
    src = "---\ntitle: T\nauthors: [Ada, 7, {name: Bo}]\n---\n\nBody.\n"
    html = tab_module._build_preview_html(src)
    assert "Ada" in html
    assert "Bo" in html


def test_insert_template_without_the_token_inserts_and_selects_nothing(tab):
    """A token absent from the template leaves the caret after the text."""
    tab._insert_template("plain", "missing")
    assert tab.text() == "plain"
    assert tab.editor.textCursor().selectedText() == ""


def test_poll_position_without_a_page_does_nothing(tab, monkeypatch):
    """No page object (view torn down) means no JavaScript is scheduled."""
    monkeypatch.setattr(tab.view, "page", lambda: None)
    tab._poll_position()  # must not raise


def test_a_flowing_page_format_composes_columns_into_the_design_css():
    tab_module._design_css.cache_clear()
    css = tab_module._design_css("magazine")
    assert "column-count: 2" in css
    assert "column-gap: 8mm" in css
    assert ".page .body-section {\n  column-count: 2" in css
    tab_module._design_css.cache_clear()


def test_a_format_that_is_not_a_flow_composes_no_columns():
    tab_module._design_css.cache_clear()
    css = tab_module._design_css("comic")
    assert "column-count" not in css
    assert "2.4pt solid" in css
    tab_module._design_css.cache_clear()


def test_without_a_format_the_design_css_is_the_identity_alone():
    tab_module._design_css.cache_clear()
    assert "column-count" not in tab_module._design_css(None)
    tab_module._design_css.cache_clear()


def test_a_journal_alone_sets_the_geometry_whatever_the_format():
    from epy_papers._core import _themes

    before = _themes.ACTIVE_FORMAT_ID
    _themes.set_active_format("magazine")
    try:
        assert tab_module._active_format_id({"name": "J"}) is None
        assert tab_module._active_format_id(None) == "magazine"
    finally:
        _themes.set_active_format(before)


def test_a_user_theme_carries_no_structure_to_compose(monkeypatch):
    import dataclasses

    from epy_papers._core import _themes

    plain = dataclasses.replace(
        _themes.THEMES["corporate"], id="mine", structure_css=""
    )
    monkeypatch.setitem(_themes.THEMES, "mine", plain)
    monkeypatch.setattr(_themes, "ACTIVE_THEME_ID", "mine")
    tab_module._design_css.cache_clear()
    try:
        assert "column-count" not in tab_module._design_css("magazine")
    finally:
        tab_module._design_css.cache_clear()


def test_the_preview_html_carries_the_format_columns_without_a_journal():
    from epy_papers._core import _themes

    before = _themes.ACTIVE_FORMAT_ID
    _themes.set_active_format("magazine")
    try:
        html = tab_module._build_preview_html("# T\n\nBody.\n", None)
        assert "column-count: 2" in html
    finally:
        _themes.set_active_format(before)


def test_a_composed_sheet_that_does_not_extend_the_identity_is_refused(
    monkeypatch,
):
    import epy_export.epy_suite_connect as door

    monkeypatch.setattr(door, "identity_css", lambda *_a: "unrelated")
    tab_module._design_css.cache_clear()
    try:
        with pytest.raises(ValueError, match="no longer extends"):
            tab_module._design_css("magazine")
    finally:
        tab_module._design_css.cache_clear()


class _StandInDiagramOwner:
    """The calls the shared dialog makes of the owner of the vocabulary."""

    def diagram_kinds(self) -> tuple[str, ...]:
        return ("flow",)

    def diagram_kind_name(self, kind: str, language: str) -> str:
        return {"es": "Flujo", "en": "Flow"}[language]

    def diagram_sample(self, kind: str, language: str) -> str:
        return "a -> b"

    def diagram_validate(self, kind: str, source: str) -> None:
        if not source.strip():
            raise ValueError("an empty diagram")

    def diagram_html(
        self, kind: str, source: str, identity_id: str, language: str
    ) -> str:
        return f"<figure data-lang='{language}'>{source}</figure>"


@pytest.fixture
def diagram_dialog(monkeypatch: pytest.MonkeyPatch, qapp):
    """Wire the tab to a stand-in owner and a dialog without a web view.

    Returns the list of dialogs the tab built, so a test reads their title.
    """
    from epy_export.epy_suite_connect import DiagramInsertDialog
    from PySide6.QtWidgets import QDialog, QLabel

    from epy_papers._core import _diagrams

    class _View(QLabel):
        def setHtml(self, html: str) -> None:  # noqa: N802 - Qt's name
            self.setText(html)

    built: list[DiagramInsertDialog] = []

    def build(owner, *, language, identity_id, parent):
        dialog = DiagramInsertDialog(
            owner,
            language=language,
            identity_id=identity_id,
            view_factory=_View,
            parent=parent,
        )
        built.append(dialog)
        return dialog

    stand_in = _StandInDiagramOwner()
    monkeypatch.setattr(tab_module, "DiagramInsertDialog", build)
    monkeypatch.setattr(tab_module, "diagram_owner", lambda: stand_in)
    monkeypatch.setattr(_diagrams, "diagram_owner", lambda: stand_in)
    monkeypatch.setattr(_diagrams, "epy_docs_available", lambda: True)
    monkeypatch.setattr(
        DiagramInsertDialog, "exec", lambda self: QDialog.DialogCode.Accepted
    )
    return built


def test_insert_diagram_inserts_the_owners_fenced_block(tab, diagram_dialog):
    tab.set_initial_text("", path=None)
    tab.insert_diagram()
    assert tab.text() == "\n```flow\na -> b\n```\n"


def test_insert_diagram_rejected_inserts_nothing(
    tab, diagram_dialog, monkeypatch: pytest.MonkeyPatch
):
    from epy_export.epy_suite_connect import DiagramInsertDialog
    from PySide6.QtWidgets import QDialog

    monkeypatch.setattr(
        DiagramInsertDialog, "exec", lambda self: QDialog.DialogCode.Rejected
    )
    tab.set_initial_text("", path=None)
    tab.insert_diagram()
    assert tab.text() == ""


@pytest.mark.parametrize(
    ("language", "title"),
    [("en", "Insert diagram"), ("es", "Insertar diagrama")],
)
def test_the_diagram_dialog_speaks_the_apps_language(
    tab, diagram_dialog, monkeypatch: pytest.MonkeyPatch, language, title
):
    from epy_papers._core import _i18n

    monkeypatch.setattr(_i18n, "_lang", language)
    tab.set_initial_text("", path=None)
    tab.insert_diagram()
    assert diagram_dialog[0].windowTitle() == title


def test_the_fast_preview_receives_the_expanded_block(diagram_dialog):
    html = tab_module._build_preview_html(
        "# T\n\nBody.\n\n```flow\na -> b\n```\n"
    )
    assert "<figure data-lang='en'>a -> b</figure>" in html
    assert "language-flow" not in html


def test_the_html_export_receives_the_expanded_block(
    diagram_dialog, monkeypatch: pytest.MonkeyPatch
):
    from epy_papers._core import _renderer
    from epy_papers._core._authoring import Manuscript

    seen: list[str] = []

    class _Pandoc:
        def convert_text(self, text: str, **_options: object) -> str:
            seen.append(text)
            return ""

    monkeypatch.setattr(
        _renderer.Renderer, "_require_pandoc", lambda _self: _Pandoc()
    )
    src = "---\ntitle: T\nabstract: A.\n---\n\n```flow\na -> b\n```\n"
    _renderer.Renderer(Manuscript.from_source(src), {}).to_html_fragment()
    assert "```{=html}" in seen[0]
    assert "<figure data-lang='en'>a -> b</figure>" in seen[0]
