import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from ui.analysis import analysis_run_jobx, analysis_run_joby

_app = QApplication.instance() or QApplication([])

CHANNELS = [
    {"ar_no": 1, "itg": 1, "name": "FE", "ele": "FE"},
    {"ar_no": 3, "itg": 4, "name": "MN", "ele": "MN"},
    {"ar_no": 4, "itg": 4, "name": "MN", "ele": "MN"},
]
GROUP_DATA = {
    "page_03_channel": CHANNELS,
    "page_05_wc": {"coefficients": [
        {"ar_no": 1, "itg": 1, "name": "FE", "a": 0, "b": 0, "c": 0, "d": 0, "skip": ""},
        {"ar_no": 3, "itg": 4, "name": "MN", "a": 0, "b": 0, "c": 1, "d": 0, "skip": "+", "point": "1.0"},
        {"ar_no": 4, "itg": 4, "name": "MN", "a": 0, "b": 0, "c": 10, "d": 0, "skip": ""},
    ]},
}


class FakeSession:
    def get(self, *_):
        return Mock(page_03_channel=CHANNELS)

    def close(self):
        pass


def make(module, cls_name):
    with patch.object(module, "get_session", lambda: FakeSession()), \
         patch.object(getattr(module, cls_name), "_load_products", lambda self: [], create=True),          patch.object(getattr(module, cls_name), "_load_group_data_for_correction",
                      lambda self: GROUP_DATA):
        page = getattr(module, cls_name)(Mock(), 1, "G")
    page._load_group_data_for_correction = lambda: GROUP_DATA
    return page


class JobXYChannelTests(unittest.TestCase):
    def check(self, module, cls_name):
        page = make(module, cls_name)
        self.assertEqual(page.element_names, ["FE", "MN"])  # skip pair is one row
        low = page._apply_content_pipeline(
            {"channel_intensities": {"AR:1": 5.0, "AR:3": 0.5, "AR:4": 0.5}}
        )
        high = page._apply_content_pipeline(
            {"channel_intensities": {"AR:1": 5.0, "AR:3": 2.0, "AR:4": 2.0}}
        )
        self.assertEqual(low["MN"], 0.5)   # low curve, content <= POINT
        self.assertEqual(high["MN"], 20.0)  # high curve above POINT

    def test_job_x(self):
        self.check(analysis_run_jobx, "JobXRunPage")

    def test_job_y(self):
        self.check(analysis_run_joby, "JobYRunPage")


if __name__ == "__main__":
    unittest.main()
