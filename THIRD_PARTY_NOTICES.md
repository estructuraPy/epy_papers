# Third-Party Notices and Asset Licensing

epy_papers's **source code** is licensed under the MIT License (see
[LICENSE](LICENSE)). The distributed application bundles or links the
following third-party components, each governed by its own license.

## Bundled / linked components

| Component | License | Notes |
|---|---|---|
| [Qt for Python (PySide6)](https://www.qt.io/qt-for-python) | LGPL-3.0 | Dynamically linked. The frozen distribution keeps the Qt shared libraries as separate files (PyInstaller onedir layout), so they can be replaced as required by the LGPL. Source: <https://code.qt.io/> |
| [markdown-it-py](https://github.com/executablebooks/markdown-it-py), [mdit-py-plugins](https://github.com/executablebooks/mdit-py-plugins), [linkify-it-py](https://github.com/tsutsu3/linkify-it-py) | MIT | The Markdown engine of `epy_export` (parsing). |
| [Pygments](https://pygments.org/) | BSD-2-Clause | Code highlighting in the Markdown engine. |
| [PyYAML](https://pyyaml.org/) | MIT | Parses the manuscript YAML front matter. |
| [python-docx](https://github.com/python-openxml/python-docx) | MIT | Writes the Word draft and generates the submission reference document. |
| [PyInstaller](https://pyinstaller.org/) | GPL-2.0 with bootloader exception | Build-time only; the exception explicitly permits distributing frozen applications under any license. |
| [Inno Setup](https://jrsoftware.org/isinfo.php) | Inno Setup License | Build-time only (Windows installer compiler). |

## Bundled citation and typesetting resources (each under its own license)

These files are redistributed **unmodified** for the user's convenience and
remain the property of their respective authors. They are **not** covered by
the MIT license above:

| Resource | License | Source |
|---|---|---|
| `_config/_citations/*.csl` — Citation Style Language styles | CC BY-SA 3.0 | <https://github.com/citation-style-language/styles> |
| `_config/_vendors/elsarticle.cls`, `elsarticle-*.bst` (Elsevier) | LaTeX Project Public License (LPPL) | <https://ctan.org/pkg/elsarticle> |
| `_config/_vendors/IEEEtran.cls` (IEEE) | LaTeX Project Public License (LPPL) | <https://ctan.org/pkg/ieeetran> |
| `_config/_vendors/ascelike.cls`, `ascelike.bst` (ASCE community class) | see the package's own terms on CTAN | <https://ctan.org/pkg/ascelike> |

## Proprietary assets (NOT covered by the MIT license)

The following bundled assets are Copyright (c) 2026
**Ing. Angel Navarro-Mora M.Sc. / ANM Ingeniería (estructuraPy)** —
**all rights reserved**:

- `src/epy_papers/_config/_templates/submission.docx` — the Word
  submission reference (style) template.
- `src/epy_papers/_config/_media/` — source image(s) for the
  application icon and any ANM Ingeniería / estructuraPy brand images.

These assets are licensed to you **only for use as an integral part of
unmodified epy_papers distributions**. Extracting, modifying, rebranding, or
redistributing them separately — in particular for use with other
manuscript-generation products — requires prior written permission from
ANM Ingeniería (<https://www.anmingenieria.com/>).
