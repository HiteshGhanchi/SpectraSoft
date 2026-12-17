import os
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from ui.analysis import analysis_run_job5

_app = QApplication.instance() or QApplication([])

PAGE3 = [
    {"ar_no": 1, "itg": "17", "ele": "TI", "name": "TI", "seq": "1", "ise_ref": 0},
    {"ar_no": 2, "itg": "3", "ele": "SI", "name": "SI", "seq": "1", "ise_ref": 17},
    {"ar_no": 3, "itg": "3", "ele": "SI", "name": "SI", "seq": "2", "ise_ref": 17},
    {"ar_no": 4, "itg": "13", "ele": "AL", "name": "", "seq": "3", "ise_ref": 0},
]


class FakeSession:
    def get(self, *_):
        return type("Group", (), {"page_03_channel": PAGE3})()

    def close(self):
        pass


def make_page():
    with patch.object(analysis_run_job5, "get_session", lambda: FakeSession()):
        return analysis_run_job5.Job5RunPage(Mock(), 1, "G", "5")


def cells(page, row):
    return [page.table.item(row, col).text() if page.table.item(row, col) else None
            for col in range(page.table.columnCount())]


def test_headers_start_with_ar_itg_ele_name():
    page = make_page()
    page.results.append({"AR:1": 1360, "AR:2": 240, "AR:3": 240, "AR:4": 1040})
    page._update_table()

    headers = [page.table.horizontalHeaderItem(c).text() for c in range(page.table.columnCount())]
    assert headers == ["AR-No.", "ITG", "ELE", "NAME", "AVE", "N=1"]


def test_each_page_3_row_has_its_own_row_with_autofilled_cells():
    page = make_page()
    page.results.append({"AR:1": 1360, "AR:2": 240, "AR:3": 480, "AR:4": 1040})
    page._update_table()

    assert page.table.rowCount() == 4
    assert cells(page, 1)[:4] == ["2", "3", "SI", "SI"]
    assert cells(page, 2)[:4] == ["3", "3", "SI", "SI"]       # same ITG, own row
    assert cells(page, 3)[:4] == ["4", "13", "AL", ""]        # blank NAME stays blank
    assert cells(page, 1)[4:] == ["240.00000", "240.00000"]
    assert cells(page, 2)[4:] == ["480.00000", "480.00000"]   # not merged with AR 2


def test_a_channel_with_no_reading_is_blank_and_not_averaged_as_zero():
    page = make_page()
    page.results.append({"AR:1": 100.0, "AR:2": 50.0})                 # AR 3 and 4 missing
    page.results.append({"AR:1": 300.0, "AR:2": 70.0, "AR:3": 90.0})   # AR 3 only second burn
    page._update_table()

    assert cells(page, 2)[4:] == ["90.00000", None, "90.00000"]   # AVE of the one reading
    assert cells(page, 3)[4:] == [None, None, None]               # never read: all blank
    assert cells(page, 0)[4:] == ["200.00000", "100.00000", "300.00000"]
