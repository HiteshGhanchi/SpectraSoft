import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QLabel
from PyQt6.QtCore import Qt


def test_main_window_is_resizable_and_uses_themed_shell():
    from ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow()

    assert not window.isMinimized()
    assert window.minimumSize().width() >= 1200
    assert window.minimumSize().height() >= 720
    assert window.objectName() == "mainWindow"
    assert window.menuBar().objectName() == "topMenuBar"
    # The old "Not Connected" label never changed state, so it was removed.
    assert window.findChild(QLabel, "connectionStatusLabel") is None
    assert not window.statusBar().isVisible()
    assert window._group_panel.objectName() == "navigationRail"
    assert window._group_panel.testAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    assert window._right.objectName() == "contentSurface"
    assert not window._group_panel.isHidden()


def test_main_window_content_layout_has_expanding_right_panel():
    from ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow()

    assert window._right.sizePolicy().horizontalPolicy().name == "Expanding"
    assert window._right_layout.count() == 1
    assert window._right_layout.itemAt(0).widget() is not None


def test_f11_toggles_full_screen_and_main_starts_maximised():
    from ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow()

    window.toggle_fullscreen()
    assert window.isFullScreen()
    window.toggle_fullscreen()
    assert not window.isFullScreen()

    with open("main.py", encoding="utf-8") as source:
        assert "window.showMaximized()" in source.read()
