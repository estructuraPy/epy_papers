"""Lightweight in-app internationalization (English / Spanish).

English is the source language and the lookup key; Spanish strings live in
``_ES``. Missing keys fall back to the English text. Widgets register a
relabel callback via :func:`on_language_changed`, so switching the language
re-applies every callback and the running UI updates live, with no restart.

The product name ``epy_papers``, code identifiers, keyboard shortcuts and
journal/format names stay in English.
"""

from __future__ import annotations

from collections.abc import Callable

#: Supported languages: code -> endonym shown in the Language menu.
LANGUAGES: dict[str, str] = {"en": "English", "es": "Español"}

_lang = "en"
_observers: list[Callable[[], None]] = []

# English -> Spanish. Neutral / professional Spanish (no regional voseo).
# Keys MUST match the source strings exactly (including trailing "..."
# vs "…" ellipsis and Qt "&" menu accelerators).
_ES: dict[str, str] = {
    "Journal manuscripts from one source.":
        "Manuscritos de revista desde una sola fuente.",
    "app.subtitle": "Manuscritos de revista desde una sola fuente.",
    "Hide guide": "Ocultar guia",
    "Step by step": "Paso a paso",
    "GUIDED WORKFLOW": "FLUJO GUIADO",
    "Step {current} of {total}": "Paso {current} de {total}",
    "Back": "Atras",
    "Next: {step}": "Siguiente: {step}",
    "End of the guide": "Fin de la guia",
    "Start": "Inicio",
    "Document": "Documento",
    "Write": "Escribir",
    "Journal": "Revista",
    "Review": "Revisar",
    "Follow the manuscript from source to export.":
        "Siga el manuscrito desde el origen hasta la exportacion.",
    "Create or open a manuscript.":
        "Cree o abra un manuscrito.",
    "Write the paper; its preview updates on the right.":
        "Escriba el articulo; su vista previa se actualiza a la derecha.",
    "Choose the journal profile the manuscript follows.":
        "Elija el perfil de revista que sigue el manuscrito.",
    "Run the validation and read its findings.":
        "Ejecute la validacion y lea sus resultados.",
    "Export the manuscript to PDF, DOCX or LaTeX.":
        "Exporte el manuscrito a PDF, DOCX o LaTeX.",
    # --- top-level menus (with & accelerator) ---
    "&File": "&Archivo",
    "&Text": "&Texto",
    "&Paper": "&Artículo",
    "E&xport": "E&xportar",
    "&View": "&Ver",
    "&Help": "&Ayuda",
    "Check for updates...": "Buscar actualizaciones...",
    # --- toolbar dropdown buttons (no accelerator) ---
    "File": "Archivo",
    "Text": "Texto",
    "Paper": "Artículo",
    "Export": "Exportar",
    "View": "Ver",
    "Help": "Ayuda",
    "Language": "Idioma",
    # --- submenu titles ---
    "Theme": "Tema",
    "Disclosure: {label}": "Declaración: {label}",
    # --- the journal editor ---
    "Abstract max words": "Máximo de palabras del resumen",
    "Add Journal": "Agregar revista",
    "Add a new journal": "Agregar una revista nueva",
    "Citation style": "Estilo de cita",
    "Columns": "Columnas",
    "Export formats": "Formatos de exportación",
    "Font": "Tipografía",
    "Font size (pt)": "Tamaño de letra (pt)",
    "Journal ID": "Identificador de la revista",
    "Journal ID and Name are required.":
        "El identificador y el nombre de la revista son obligatorios.",
    "Line numbers": "Números de línea",
    "Line spacing": "Interlineado",
    "Name": "Nombre",
    "Number lines (continuous)": "Numerar líneas (continuo)",
    "Page size": "Tamaño de página",
    "Publisher": "Editorial",
    "Autosave": "Guardado automático",
    "Autosaved: {path}": "Guardado automático: {path}",
    "Disclosure": "Declaración",
    # --- File menu ---
    "New": "Nuevo",
    "Open...": "Abrir...",
    "Save": "Guardar",
    "Save As...": "Guardar como...",
    "Reload": "Recargar",
    "Close Tab": "Cerrar pestaña",
    "Quit": "Salir",
    # --- Text menu ---
    "Bold": "Negrita",
    "Italic": "Cursiva",
    "Insert Link...": "Insertar enlace...",
    # --- Paper menu ---
    "Insert Title Block": "Insertar bloque de título",
    "Insert Authors": "Insertar autores",
    "Insert Abstract": "Insertar resumen",
    "Insert Keywords": "Insertar palabras clave",
    "Insert Highlights": "Insertar destacados",
    "Insert Declarations": "Insertar declaraciones",
    "Insert Figure": "Insertar figura",
    "Insert Table": "Insertar tabla",
    "Insert Equation": "Insertar ecuación",
    "Insert Citation": "Insertar cita",
    "Insert Code Block": "Insertar bloque de código",
    "Design block…": "Bloque de diseño…",
    "Insert diagram…": "Insertar diagrama…",
    "Add Journal...": "Agregar revista...",
    # --- Export menu ---
    "Export DOCX...": "Exportar DOCX...",
    "Export LaTeX...": "Exportar LaTeX...",
    "Export PDF...": "Exportar PDF...",
    "Export HTML...": "Exportar HTML...",
    # --- the second renderer: ePy Docs ---
    "Export via epy_docs...": "Exportar con epy_docs...",
    "Export via epy_docs": "Exportar con epy_docs",
    "Requires the epy-docs package": "Requiere el paquete epy-docs",
    "The manuscript must be saved before exporting via epy_docs. Save now?":
        "El manuscrito debe guardarse antes de exportar con epy_docs. "
        "\u00bfGuardar ahora?",
    "Exporting via epy_docs...": "Exportando con epy_docs...",
    "Exported to {path}": "Exportado a {path}",
    "epy_docs export failed:": "Error al exportar con epy_docs:",
    # --- its dialog ---
    "Layout:": "Dise\u00f1o:",
    "Document type:": "Tipo de documento:",
    "Output directory:": "Directorio de salida:",
    "Output formats:": "Formatos de salida:",
    "Select output directory": "Seleccione el directorio de salida",
    # --- View menu ---
    "Page View": "Vista de página",
    "Choose appearance…": "Elegir apariencia…",
    "Appearance": "Apariencia",
    "Theme not found": "Tema no encontrado",
    "The saved theme '{saved}' no longer exists. "
    "The theme '{applied}' is applied instead.": (
        "El tema guardado '{saved}' ya no existe. "
        "Se aplica el tema '{applied}' en su lugar."
    ),
    "Identity": "Identidad",
    "Page format": "Formato de página",
    (
        "The journal {name} is selected: its profile alone sets the "
        "geometry of the journal draft (DOCX, LaTeX). The identity and "
        "the page format apply to the live preview and to the epy_docs "
        "export."
    ): (
        "Se seleccionó la revista {name}: solo su perfil define la "
        "geometría del borrador de la revista (DOCX, LaTeX). La identidad "
        "y el formato de página se aplican a la vista previa y a la "
        "exportación con epy_docs."
    ),
    # --- Help menu ---
    "User Manual (English)": "Manual de usuario (Inglés)",
    "User Manual (Spanish)": "Manual de usuario (Español)",
    "Open demo project": "Abrir proyecto de demostración",
    "Demo unavailable": "Demostración no disponible",
    "Could not load the bundled demo: {why}":
        "No se pudo cargar la demostración incluida: {why}",
    "About epy_papers...": "Acerca de epy_papers...",
    # --- Journal selector / toolbar ---
    "Journal:": "Revista:",
    "Validate": "Validar",
    # --- Validation dock ---
    "Validation": "Validación",
    "No issues found": "No se encontraron problemas",
    "Validation error: {message}": "Error de validación: {message}",
    "[{severity}] {message}": "[{severity}] {message}",
    # --- Severity labels ---
    "ERROR": "ERROR",
    "WARNING": "ADVERTENCIA",
    "INFO": "INFO",
    # --- Dialog labels ---
    "About epy_papers": "Acerca de epy_papers",
    "Design block": "Bloque de diseño",
    "Choose a design block:": "Elija un bloque de diseño:",
    "Close": "Cerrar",
    "OK": "Aceptar",
    "Cancel": "Cancelar",
    # --- About dialog ---
    "Paper authoring editor with live preview":
        "Editor de artículos científicos con vista previa en vivo",
    # --- editor placeholder ---
    "Type paper Markdown here. Preview updates on the right.": (
        "Escriba aquí el Markdown del artículo. "
        "La vista previa se actualiza a la derecha."
    ),
    # --- status messages ---
    "Exported: {name}": "Exportado: {name}",
    "Export failed: {name}": "Error al exportar: {name}",
    "Exporting {format}": "Exportando {format}",
    "Writing {name}…": "Escribiendo {name}…",
    "Saved: {path}": "Guardado: {path}",
    "Reloaded: {path}": "Recargado: {path}",
    "Journal added: {name}": "Revista agregada: {name}",
    "An export is already running.": "Ya hay una exportación en curso.",
    # --- message boxes ---
    "Install LaTeX for PDF export": "Instalar LaTeX para exportar a PDF",
    "Installing LaTeX": "Instalando LaTeX",
    "Downloading and installing TinyTeX…": (
        "Descargando e instalando TinyTeX…"
    ),
    "Unsaved changes": "Cambios sin guardar",
    "TinyTeX install failed": "Error al instalar TinyTeX",
    "Export HTML failed": "Error al exportar HTML",
    "Export {format} failed": "Error al exportar {format}",
    "Not a file:\n{path}": "No es un archivo:\n{path}",
    "Could not load manual '{filename}'.": (
        "No se pudo cargar el manual '{filename}'."
    ),
    "'{name}' has unsaved changes. Save before closing?": (
        "'{name}' tiene cambios sin guardar. "
        "¿Guardar antes de cerrar?"
    ),
    "Discard unsaved changes and reload from disk?":
        "¿Descartar los cambios sin guardar y recargar desde el disco?",
    (
        "PDF export needs a LaTeX engine, which is not installed.\n\n"
        "epy_papers can download and install a private TinyTeX "
        "(~{download_mb} MB) now — a one-time download reused on later "
        "exports. Word, LaTeX and HTML export never need it.\n\n"
        "Download and install TinyTeX now?"
    ): (
        "La exportación a PDF necesita un motor LaTeX, "
        "que no está instalado.\n\n"
        "epy_papers puede descargar e instalar un TinyTeX privado "
        "(~{download_mb} MB) ahora, una descarga única que se reutiliza "
        "en exportaciones posteriores. La exportación a Word, LaTeX y "
        "HTML no lo necesita.\n\n"
        "¿Descargar e instalar TinyTeX ahora?"
    ),

    "Background": "Fondo",
    "Based on:": "Basado en:",
    "Border": "Borde",
    "Callout colors": "Colores de avisos",
    "Code background": "Fondo de código",
    "Code font:": "Fuente de código:",
    "Colors": "Colores",
    "Delete custom theme?": "¿Eliminar tema personalizado?",
    "Delete the custom theme {name}?":
        "¿Eliminar el tema personalizado {name}?",
    "Fonts": "Fuentes",
    "Heading 1": "Encabezado 1",
    "Heading 2": "Encabezado 2",
    "Heading 3": "Encabezado 3",
    "Heading 4": "Encabezado 4",
    "Heading 5": "Encabezado 5",
    "Heading 6": "Encabezado 6",
    "Headings": "Encabezados",
    "Highlight": "Resaltado",
    "Important": "Importante",
    "Link / secondary": "Enlace / secundario",
    "Name:": "Nombre:",
    "No custom themes to delete.":
        "No hay temas personalizados para eliminar.",
    "Note": "Nota",
    "Note callout": "Aviso de nota",
    "Page background": "Fondo de página",
    "Pick a color": "Elegir un color",
    "Please enter a name for the theme.": "Escriba un nombre para el tema.",
    "Preview": "Vista previa",
    "Primary / accent": "Primario / acento",
    "Text font:": "Fuente del texto:",
    "Theme editor": "Editor de temas",
    "Theme saved: {name}": "Tema guardado: {name}",
    "Theme:": "Tema:",
    "Tip": "Consejo",
    "Typography (pt)": "Tipografía (pt)",
    "Warning": "Advertencia",
    "Caution": "Precaución",
    "Body": "Cuerpo",
    "Caption": "Pie de figura",

    "New theme.": "Nuevo tema.",
    "Edit current theme.": "Editar tema actual.",
    "Delete custom theme.": "Eliminar tema personalizado.",

    "Use current theme as default":
        "Usar el tema actual como predeterminado",

    "My theme":
        "Mi tema",
    "Heading":
        "Encabezado",
    "Assistant":
        "Asistente",
    "Body text with a <a href='#'>link</a> and <code>inline code</code>.":
        "Texto de cuerpo con un <a href='#'>enlace</a> y "
        "<code>código en línea</code>.",
}


def tr(text: str) -> str:
    """Return ``text`` in the current language (English is the identity)."""
    if _lang == "en":
        return text
    return _ES.get(text, text)


def set_language(lang: str) -> None:
    """Switch the active language and relabel every registered widget."""
    global _lang
    if lang not in LANGUAGES or lang == _lang:
        return
    _lang = lang
    for callback in list(_observers):
        callback()


def current_language() -> str:
    """Return the active language code."""
    return _lang


def on_language_changed(callback: Callable[[], None]) -> None:
    """Register a relabel callback fired on every language change."""
    _observers.append(callback)


def translate_widget(root) -> None:
    """Translate the window title and labelled children of a widget tree.

    Reads the current language at call time, so it is meant to be called
    at the end of a modal dialog's ``__init__``. Only strings present in
    ``_ES`` change; user data and untranslated labels pass through unchanged.
    """
    if _lang == "en":
        return
    from PySide6.QtWidgets import (
        QAbstractButton,
        QGroupBox,
        QLabel,
        QLineEdit,
        QPlainTextEdit,
    )

    title = root.windowTitle()
    if title:
        root.setWindowTitle(tr(title))
    for label in root.findChildren(QLabel):
        text = label.text()
        if text:
            label.setText(tr(text))
    for button in root.findChildren(QAbstractButton):
        text = button.text()
        if text:
            button.setText(tr(text))
    for box in root.findChildren(QGroupBox):
        text = box.title()
        if text:
            box.setTitle(tr(text))
    for field in root.findChildren(QLineEdit):
        placeholder = field.placeholderText()
        if placeholder:
            field.setPlaceholderText(tr(placeholder))
    for area in root.findChildren(QPlainTextEdit):
        placeholder = area.placeholderText()
        if placeholder:
            area.setPlaceholderText(tr(placeholder))
