import os
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

# Keep a reference: an unreferenced QApplication is collected and Qt crashes.
_APP = QApplication.instance() or QApplication([])


def _empty_session():
    session = Mock()
    session.query.return_value.order_by.return_value.all.return_value = []
    return session


def _page():
    from ui.settings.master_elements_page import MasterElementsPage

    with patch(
        "ui.settings.master_elements_page.get_session",
        return_value=_empty_session(),
    ):
        return MasterElementsPage(Mock())


def _rows(names):
    return [
        {"itg_no": i + 1, "ele_name": name, "wavelength": ""}
        for i, name in enumerate(names)
    ]


def test_find_duplicate_element_names_ignores_case_spaces_and_blanks():
    from ui.settings.master_elements_page import find_duplicate_element_names

    rows = _rows(["FE", "C", "", "MN1", " c ", "", "MN2", "fe"])

    assert find_duplicate_element_names(rows) == {"FE": [1, 8], "C": [2, 5]}


def test_find_duplicate_element_names_empty_when_names_are_unique():
    from ui.settings.master_elements_page import find_duplicate_element_names

    assert find_duplicate_element_names(_rows(["FE", "MN1", "MN2", "", ""])) == {}


def test_save_is_refused_and_nothing_written_when_names_repeat():
    page = _page()
    page.table.item(1, 1).setText("C")
    page.table.item(36, 1).setText("C")

    with patch("ui.settings.master_elements_page.QMessageBox") as box, patch(
        "ui.settings.master_elements_page.get_session"
    ) as get_session:
        page._on_save()

    get_session.assert_not_called()
    title, message = box.warning.call_args.args[1:3]
    assert title == "Duplicate Element Name"
    assert "C: ITG 2, 37" in message


def test_save_proceeds_when_names_are_unique():
    page = _page()
    page.table.item(0, 1).setText("FE")
    page.table.item(1, 1).setText("C")

    session = Mock()
    with patch("ui.settings.master_elements_page.QMessageBox") as box, patch(
        "ui.settings.master_elements_page.get_session", return_value=session
    ):
        page._on_save()

    box.warning.assert_not_called()
    session.commit.assert_called_once()
