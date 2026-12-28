"""Startpunkt der Windows-Anwendung.

``Allokations-Navigator.exe`` (ohne Konsole) öffnet das Fenster; ``navigator-cli.exe`` (mit
Konsole) ist die Kommandozeile und führt auch die Rechenläufe im Hintergrund aus.
"""

import multiprocessing
import os
import sys
from pathlib import Path


def main() -> int:
    multiprocessing.freeze_support()
    if Path(sys.executable).stem.lower() == "navigator-cli":
        from navigator.cli import app
        from navigator.setup_app import bundle_dir, prepare_home, user_home

        if "--root" not in sys.argv and "NAVIGATOR_HOME" not in os.environ:
            home = user_home()
            prepare_home(home, bundle_dir())
            os.environ["NAVIGATOR_HOME"] = str(home)
        app()
        return 0
    from navigator.desktop import run_window

    return run_window(demo="--demo" in sys.argv)


if __name__ == "__main__":
    sys.exit(main())
