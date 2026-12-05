"""
SpectraSoft — Main Entry Point
Run:  python main.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication
from core.persistence.database import init_db
from ui.main_window import MainWindow
from core.resources import resource_path
from ui.theme import apply_theme


def main():
    init_db()

    if sys.platform.startswith("win"):
        # Own taskbar identity so Windows shows the SpectraSoft icon, not Python's.
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SpectraSoft.App")

    app = QApplication(sys.argv)
    app.setApplicationName("SpectraSoft")
    app.setWindowIcon(QIcon(str(resource_path("assets/spectrasoft.ico"))))
    apply_theme(app)

    window = MainWindow()
    window.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
