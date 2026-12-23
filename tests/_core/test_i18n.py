from __future__ import annotations

import ast
import re
from importlib.resources import files
from pathlib import Path

import pytest
from PySide6.QtWidgets import (
    QGroupBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QWidget,
)

from epy_papers._core import _i18n

# Keys added by the Spanish UI sweep; all are English-only source strings.
_SPANISH_SWEEP_KEYS = (
    "Design block…",
    "Choose appearance…",
    "Appearance",
    "Identity",
    "Page format",
    "Add Journal...",
    "Disclosure",
    "Install LaTeX for PDF export",
    "Unsaved changes",
    "An export is already running.",
    "TinyTeX install failed",
    "Discard unsaved changes and reload from disk?",
    "Export HTML failed",
    "Design block",
    "Choose a design block:",
    "Type paper Markdown here. Preview updates on the right.",
)


def test_spanish_sweep_keys_are_present_and_translated() -> None:
    """Every new key must exist in _ES and map to Spanish, not itself."""
    for key in _SPANISH_SWEEP_KEYS:
        assert key in _i18n._ES
        assert _i18n._ES[key] != key


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _isolated_i18n_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run every test in this file on a private language and observer list.

    Without this, calling ``set_language`` here would also fire every
    ``_retranslate_ui`` callback any earlier test's ``PaperWindow`` left
    registered, and a later test module would inherit whatever language
    this file leaves active.
    """
    monkeypatch.setattr(_i18n.TRANSLATOR, "language", "en")
    monkeypatch.setattr(_i18n.TRANSLATOR, "observers", [])


def test_tr_is_the_identity_in_english():
    """English is the source language: tr() never looks at _ES."""
    assert _i18n.TRANSLATOR.tr("Save") == "Save"
    assert _i18n.TRANSLATOR.tr("some string not in the dict at all") == (
        "some string not in the dict at all"
    )


def test_tr_returns_the_spanish_entry_once_switched():
    """The whole point of _ES: a known key comes back translated."""
    _i18n.TRANSLATOR.set_language("es")
    assert _i18n.TRANSLATOR.tr("Save") == "Guardar"


def test_tr_falls_back_to_english_for_an_unmapped_key():
    """A key with no Spanish entry is not an error: it shows English.

    Counter-example to the translated-lookup test above: switching
    languages must not turn every UNKNOWN string into a KeyError or an
    empty string.
    """
    _i18n.TRANSLATOR.set_language("es")
    assert _i18n.TRANSLATOR.tr("nobody translated this literal") == (
        "nobody translated this literal"
    )


def test_set_language_rejects_an_unknown_code():
    """An unrecognized code is refused, not silently adopted.

    If this guard did not fire, a typo'd language code would leave the
    UI's ``current_language()`` reporting something nothing in
    ``LANGUAGES`` recognizes, and every future retranslation would be a
    silent no-op (``_ES`` is keyed by English source strings only).
    """
    _i18n.TRANSLATOR.set_language("fr")
    assert _i18n.TRANSLATOR.current_language() == "en"


def test_set_language_is_a_noop_when_already_active():
    """Setting the current language again must not re-fire observers.

    The guard is ``language == current``, not just membership: a callback fired
    twice on select would double-apply anything non-idempotent.
    """
    calls: list[str] = []
    _i18n.TRANSLATOR.on_language_changed(lambda: calls.append("fired"))
    _i18n.TRANSLATOR.set_language("en")  # already active
    assert calls == []


def test_set_language_fires_every_registered_observer():
    """The mechanism PaperWindow relies on to relabel live, with no restart."""
    calls: list[str] = []
    _i18n.TRANSLATOR.on_language_changed(lambda: calls.append("a"))
    _i18n.TRANSLATOR.on_language_changed(lambda: calls.append("b"))
    _i18n.TRANSLATOR.set_language("es")
    assert calls == ["a", "b"]
    assert _i18n.TRANSLATOR.current_language() == "es"


def test_translate_widget_is_a_noop_in_english(qapp):
    """English never runs the widget walk -- there is nothing to translate."""
    label = QLabel("Save")
    translated: list[str] = []
    # A translate that ran here would call setText; watch for that.
    label.setText = lambda *_a, **_k: translated.append("called")  # type: ignore[method-assign]
    _i18n.TRANSLATOR.translate_widget(label)
    assert translated == []


def test_translate_widget_relabels_every_supported_child(qapp):
    """Every widget kind the manual dialogs use gets its text swapped.

    ``Save`` / ``OK`` / ``Cancel`` are real ``_ES`` keys, so this is a
    genuine translation, not a check that some setter merely got called.
    """
    _i18n.TRANSLATOR.set_language("es")
    root = QWidget()
    root.setWindowTitle("Save")
    label = QLabel("OK", root)
    button = QPushButton("Cancel", root)
    box = QGroupBox("Save", root)
    line = QLineEdit(root)
    line.setPlaceholderText("OK")
    area = QPlainTextEdit(root)
    area.setPlaceholderText("Cancel")

    _i18n.TRANSLATOR.translate_widget(root)

    assert root.windowTitle() == "Guardar"
    assert label.text() == "Aceptar"
    assert button.text() == "Cancelar"
    assert box.title() == "Guardar"
    assert line.placeholderText() == "Aceptar"
    assert area.placeholderText() == "Cancelar"


def test_translate_widget_leaves_untranslated_text_and_empty_fields_alone(
    qapp,
):
    """Counter-example: user data and blank fields must survive untouched.

    A widget walk that blindly called ``tr()`` on empty strings or on a
    reader's own text (e.g. a typed journal name) would corrupt it; both
    must pass through unchanged.
    """
    _i18n.TRANSLATOR.set_language("es")
    root = QWidget()
    root.setWindowTitle("")  # falsy: must be skipped, not translated to ""
    label = QLabel("My Custom Journal Name", root)
    line = QLineEdit(root)
    line.setPlaceholderText("")

    _i18n.TRANSLATOR.translate_widget(root)

    assert root.windowTitle() == ""
    assert label.text() == "My Custom Journal Name"
    assert line.placeholderText() == ""


REPO = Path(__file__).resolve().parents[2]


SRC = REPO / "src"


PACKAGE = next(
    p for p in SRC.iterdir() if p.is_dir() and p.name.startswith("epy_")
)


#: Call name -> the argument positions a reader actually sees.
VISIBLE: dict[str, tuple[int, ...]] = {
    "QAction": (0,),
    "QLabel": (0,),
    "QPushButton": (0,),
    "QCheckBox": (0,),
    "QGroupBox": (0,),
    "addMenu": (0,),
    "setText": (0,),
    "setTitle": (0,),
    "setToolTip": (0,),
    "setStatusTip": (0,),
    "setPlaceholderText": (0,),
    "setWindowTitle": (0,),
    "setLabelText": (0,),
    "showMessage": (0,),
    "addTab": (1,),
    "setTabText": (1,),
    "critical": (1, 2),
    "warning": (1, 2),
    "information": (1, 2),
    "question": (1, 2),
}


#: Literal -> why it is not translated. Reviewed with the gate itself.
ALLOWED: dict[str, str] = {
    "<b>Ing. Angel Navarro-Mora M.Sc.</b>": "a person's name",
    '<a href="https://github.com/estructuraPy/epy_papers">'
    "github.com/estructuraPy/epy_papers</a>": "a link",
    '<a href="https://www.linkedin.com/in/ahnavarro">'
    "linkedin.com/in/ahnavarro</a>": "a link",
    '<a href="https://www.anmingenieria.com/">ANM Ingeniería</a>'
    " / estructuraPy © 2026, Costa Rica": "a company name and a notice",
    "def f(x): return x": "a code sample, rendered as code",
    "PDF": "a format name, the same in both languages",
    "HTML": "a format name, the same in both languages",
    "DOCX": "a format name, the same in both languages",
    "LaTeX": "a format name, the same in both languages",
    "PowerPoint": "a product name",
    "ePy Studio": "a product name",
    "<b>epy_reports</b> &nbsp; v": "a product name and a version",
    "<b>epy_slides</b> &nbsp; v": "a product name and a version",
    "<b>epy_papers</b> &nbsp; v": "a product name and a version",
}


_FSTRING = "an f-string in a visible position; use tr('...{x}')"


_FILE_FILTER = re.compile(r"^[^()]+ \(\*\.[A-Za-z0-9]+( \*\.[A-Za-z0-9]+)*\)$")


def _is_prose(text: str) -> bool:
    """Whether a literal is text a reader reads, rather than a token."""
    if text in ALLOWED or not text.strip():
        return False
    if not re.search(r"[A-Za-z]{3,}", text):
        return False
    if _FILE_FILTER.match(text):
        return False
    if text.startswith(("epy_", "http://", "https://", ".", "/")):
        return False
    return " " in text or text[0].isupper()


def _ui_files() -> list[Path]:
    return sorted((PACKAGE / "_design" / "_widgets").glob("*.py"))


def _i18n_source() -> str:
    for candidate in (
        PACKAGE / "_core" / "_i18n" / "__init__.py",
        PACKAGE / "_core" / "_i18n.py",
    ):
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8")
    raise AssertionError(f"no _i18n module under {PACKAGE}")


def _es_keys() -> set[str]:
    keys: set[str] = set()
    for node in ast.walk(ast.parse(_i18n_source())):
        if not isinstance(node, ast.Dict):
            continue
        for key in node.keys:
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                keys.add(key.value)
    return keys


def _called(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    return getattr(func, "id", "")


def _translated_literals(tree: ast.AST) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and _called(node) == "tr"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            found.add(node.args[0].value)
    return found


def _bare_visible(tree: ast.AST) -> list[tuple[int, str]]:
    bare: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        positions = VISIBLE.get(_called(node))
        if positions is None:
            continue
        for index in positions:
            if index >= len(node.args):
                continue
            arg = node.args[index]
            if isinstance(arg, ast.JoinedStr):
                # Only the LITERAL parts decide. `f"{app} - {title}"`
                # composes two already-translated pieces and carries no
                # sentence of its own; `f"Not a file: {path}"` does, and
                # that sentence can never be a key.
                literal = "".join(
                    part.value
                    for part in arg.values
                    if isinstance(part, ast.Constant)
                    and isinstance(part.value, str)
                )
                if _is_prose(literal):
                    bare.append((arg.lineno, _FSTRING))
            elif isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if _is_prose(arg.value):
                    bare.append((arg.lineno, arg.value))
    return bare


def test_every_visible_literal_has_a_spanish_entry() -> None:
    # The one rule. A literal that is not a key reads English whatever
    # language the reader chose, and nothing reports it -- tr() returns
    # its argument unchanged, so the code looks finished either way.
    keys = _es_keys()
    offenders: list[str] = []
    for path in _ui_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for line, text in _bare_visible(tree):
            if text not in keys:
                offenders.append(f"{path.name}:{line}  {text!r}")
    assert not offenders, "visible text with no Spanish entry: " + "; ".join(
        offenders
    )


def test_every_translated_literal_has_a_spanish_entry() -> None:
    # The other direction: a tr() whose literal is not a key is the same
    # bug wearing a disguise, and it is the one a reviewer cannot see,
    # because the call site looks exactly right.
    keys = _es_keys()
    missing: list[str] = []
    for path in _ui_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for literal in sorted(_translated_literals(tree)):
            if literal not in keys:
                missing.append(f"{path.name}: {literal!r}")
    assert not missing, "tr() with no _ES entry: " + "; ".join(missing)


def test_the_scan_reaches_the_calls_it_is_meant_to_guard() -> None:
    # The control. A walker that found nothing -- a wrong root, a changed
    # call shape -- would pass both tests above over any amount of
    # untranslated text.
    seen = 0
    for path in _ui_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        seen += len(_translated_literals(tree))
    assert seen >= 10, f"only {seen} translated literal(s) seen"


def test_the_prose_filter_can_tell_text_from_a_token() -> None:
    # The second control: the filter is what decides whether anything is
    # checked at all, so it is asserted directly.
    assert _is_prose("Browse themes…")
    assert _is_prose("Export DOCX failed")
    assert not _is_prose("")
    assert not _is_prose("…")
    assert not _is_prose("epy_reports")
    assert not _is_prose("Markdown (*.md *.markdown)")
    assert not _is_prose("PDF")


@pytest.mark.parametrize(
    "build",
    [
        lambda root: QLabel("", root),
        lambda root: QPushButton("", root),
        lambda root: QGroupBox("", root),
        lambda root: QPlainTextEdit(root),
    ],
    ids=["label", "button", "group_box", "plain_text_edit"],
)
def test_translate_widget_skips_every_blank_child_kind(qapp, build):
    """A blank label, button, group title or placeholder stays blank."""
    _i18n.TRANSLATOR.set_language("es")
    root = QWidget()
    child = build(root)
    _i18n.TRANSLATOR.translate_widget(root)
    assert not getattr(child, "text", lambda: "")()
    assert not getattr(child, "title", lambda: "")()
    assert not getattr(child, "placeholderText", lambda: "")()


# Owner rule: no spelling mistakes in any UI string, accents included.
# These are unaccented spellings of Spanish words that need an accent.
_UNACCENTED_FORMS = frozenset(
    {
        "ademas", "analisis", "analitico", "angulo", "ano", "anos",
        "aplicacion", "aqui", "articulo", "atras", "basico",
        "calculo", "capitulo", "capitulos", "codigo", "composicion",
        "configuracion", "contrasena", "creacion", "decision",
        "declaracion", "descripcion", "dialogo", "dialogos", "dias",
        "disenar", "diseno", "disenos", "ecuacion", "edicion",
        "ejecucion", "espanol", "exportacion", "facil", "formula",
        "funcion", "grafico", "graficos", "guia", "indice",
        "informacion", "ingenieria", "margenes", "maximo", "metodo",
        "metrica", "metricas", "minimo", "numero", "opcion",
        "operacion", "paginas", "practico", "presentacion",
        "produccion", "publicacion", "raiz", "rapido", "relacion",
        "revision", "seccion", "seleccion", "simbolo", "solucion",
        "tamano", "tambien", "tecnica", "tecnico", "titulo",
        "titulos", "ultima", "ultimo", "util", "vacio", "validacion",
    }
)  # fmt: skip
_PLACEHOLDER = re.compile(r"\{[^}]*\}")
_WORD = re.compile(r"[^\W\d_]+")
_LOST_ACCENT = re.compile(r"[A-Za-z]\?[A-Za-z]|\ufffd")


def _orthography_offenders(text: str) -> list[str]:
    """Return the unaccented forms (or lost-accent marks) found in ``text``."""
    found = sorted(
        {w.lower() for w in _WORD.findall(_PLACEHOLDER.sub(" ", text))}
        & _UNACCENTED_FORMS
    )
    if _LOST_ACCENT.search(text):
        found.append("?")
    return found


def test_spanish_catalogue_has_no_unaccented_forms() -> None:
    offenders = {
        key: bad
        for key, value in _i18n._ES.items()
        if isinstance(value, str) and (bad := _orthography_offenders(value))
    }
    assert offenders == {}


def test_spanish_templates_have_no_unaccented_forms() -> None:
    folder = files("epy_papers") / "_config" / "_templates"
    offenders = {
        entry.name: bad
        for entry in folder.iterdir()
        if "_es" in entry.name and entry.name.endswith((".md", ".json"))
        if (bad := _orthography_offenders(entry.read_text(encoding="utf-8")))
    }
    assert offenders == {}
