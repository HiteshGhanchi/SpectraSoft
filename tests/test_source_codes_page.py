import os
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QMessageBox

# Keep a reference: an unreferenced QApplication is collected and Qt crashes.
_APP = QApplication.instance() or QApplication([])


def _page():
    from ui.settings.source_codes_page import SourceCodesPage

    session = Mock()
    session.query.return_value.order_by.return_value.all.return_value = []
    with patch("ui.settings.source_codes_page.get_session", return_value=session):
        return SourceCodesPage(Mock())


def test_shipped_source_codes_follow_manual_table():
    """Manual 11.6, figure 11.13: the hex code is what the source unit receives."""
    from core.persistence.reference_data import load_source_code_rows

    named = {row["entry_no"]: row["name"] for row in load_source_code_rows() if row["name"]}

    assert named == {
        0x0: "Fatigue Lamp",
        0x8: "Combined Spark",
        0x9: "Normal Spark",
        0xA: "High Power Spark",
        0xC: "Cleaning Spark",
        0xF: "Oscillation Spark",
    }


def test_page_shows_do_not_change_warning():
    page = _page()

    assert "Do not change these codes" in page.warning_label.text()


def test_save_does_nothing_when_operator_declines():
    page = _page()

    with patch("ui.settings.source_codes_page.QMessageBox") as box, patch(
        "ui.settings.source_codes_page.get_session"
    ) as get_session:
        box.StandardButton = QMessageBox.StandardButton
        box.question.return_value = QMessageBox.StandardButton.No
        page._on_save()

    box.question.assert_called_once()
    get_session.assert_not_called()


def test_save_writes_when_operator_confirms():
    page = _page()
    session = Mock()

    with patch("ui.settings.source_codes_page.QMessageBox") as box, patch(
        "ui.settings.source_codes_page.get_session", return_value=session
    ):
        box.StandardButton = QMessageBox.StandardButton
        box.question.return_value = QMessageBox.StandardButton.Yes
        page._on_save()

    session.commit.assert_called_once()
