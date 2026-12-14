"""PyInstaller entry point: start the epy_papers GUI.

The installed application uses the gui-script instead.
"""

from epy_papers._design._ui.app import main

raise SystemExit(main())
