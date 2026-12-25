import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QMessageBox
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.database import Base
from core.persistence.models import AnalysisResult, AnalyticalGroup, ProductSpecification
from ui.analysis import analysis_run_jobx, analysis_run_joby
from ui.anainf import page_10_result_settings as module

_APP = QApplication.instance() or QApplication([])

CHANNELS = [
    {"ar_no": 1, "itg": "1", "ele": "FE", "name": "Fe"},
    {"ar_no": 2, "itg": "4", "ele": "MN1", "name": "MN"},
    {"ar_no": 3, "itg": "5", "ele": "MN2", "name": "MN"},
]


class Case(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.addCleanup(engine.dispose)
        self.Session = sessionmaker(bind=engine)
        with self.Session() as s:
            group = AnalyticalGroup(name="STEEL", page_03_channel=CHANNELS)
            s.add(group)
            s.commit()
            self.group_id = group.id
        for target in (module, analysis_run_jobx, analysis_run_joby):
            patcher = patch.object(target, "get_session", self.Session)
            patcher.start()
            self.addCleanup(patcher.stop)

    def open(self):
        page = module.ResultSettingsPage(Mock(), self.group_id, "STEEL")
        self.messages = []
        page._show_msg = lambda title, text, icon=None: self.messages.append((title, text))
        return page

    def limits(self, *rows):
        with self.Session() as s:
            for product, element, lower, upper, trace in rows:
                s.add(ProductSpecification(
                    analytical_group_id=self.group_id, product_name=product,
                    element_key=element, lower_limit=lower, upper_limit=upper,
                    trace_limit=trace))
            s.commit()


class PageTests(Case):
    def test_tabs_and_one_r_control_row_per_element(self):
        page = self.open()
        self.assertEqual([page.tabs.tabText(i) for i in range(page.tabs.count())],
                         ["Product Limits", "R Control"])
        self.assertEqual([page.r_table.item(r, 0).text() for r in range(page.r_table.rowCount())],
                         ["Fe", "MN"])

    def test_blank_limits_stay_blank_and_can_be_saved_again(self):
        self.limits(("SCM", "FE", None, 12.0, None))
        page = self.open()
        self.assertEqual([page._text(page.product_table, 0, c) for c in (2, 3, 4)],
                         ["", "12", ""])
        self.assertTrue(page._save(), self.messages)
        with self.Session() as s:
            row = s.query(ProductSpecification).one()
            self.assertEqual((row.element_key, row.lower_limit, row.upper_limit),
                             ("FE", None, 12.0))

    def test_wrong_rows_are_refused_and_nothing_is_lost(self):
        self.limits(("SCM", "FE", 8.0, 12.0, None))
        cases = {
            "not a number": ("A", "FE", "abc", "2"),
            "is not a number": ("A", "FE", "nan", "2"),
            "Lower must be below": ("A", "FE", "3", "2"),
            "product name": ("", "FE", "1", "2"),
            "choose the element": ("A", "", "1", "2"),
            "already has limits": ("scm", "FE", "1", "2"),
            "longer than 10": ("ABCDEFGHIJK", "FE", "1", "2"),
            "at least one limit": ("A", "FE", "", ""),
        }
        for text, (product, element, lower, upper) in cases.items():
            with self.subTest(text):
                page = self.open()
                page._add_product_row(product, element)
                page.product_table.item(1, 2).setText(lower)
                page.product_table.item(1, 3).setText(upper)
                self.assertFalse(page._save())
                self.assertIn(text, self.messages[0][1])
                page._on_previous()
                page.main_window.set_right_widget.assert_not_called()
                with self.Session() as s:
                    self.assertEqual(s.query(ProductSpecification).one().upper_limit, 12.0)

    def test_r_control_round_trip(self):
        page = self.open()
        page.r_table.item(0, 2).setText("0.05")
        self.assertTrue(page._save())
        page = self.open()
        self.assertEqual([page._text(page.r_table, 0, c) for c in range(4)],
                         ["Fe", "0", "0.05", "0"])

    def test_delete_removes_the_row(self):
        self.limits(("SCM", "FE", 1.0, 2.0, None))
        page = self.open()
        page.product_table.setCurrentCell(0, 0)
        page._on_delete_product()
        page._save()
        with self.Session() as s:
            self.assertEqual(s.query(ProductSpecification).count(), 0)


class JobsUseTheSettingsTests(Case):
    def job(self, mod, name, *burns):
        page = getattr(mod, name)(Mock(), self.group_id, "STEEL")
        page.sample_name.setText("S1")
        values = iter(burns)
        page._apply_content_pipeline = lambda _results: next(values)
        for _ in burns:
            page._on_result({})
        return page

    def set_r(self, b):
        page = self.open()
        page.r_table.item(0, 2).setText(str(b))
        self.assertTrue(page._save())

    @staticmethod
    def ave(page):
        return [page.table.item(r, 4).text() for r in range(page.table.rowCount())]

    def filed(self):
        with self.Session() as s:
            return [(r.job, r.flags, r.method_snapshot["product_name"])
                    for r in s.query(AnalysisResult)]

    def test_limits_of_the_chosen_product_mark_the_average(self):
        self.limits(("SCM", "FE", 8.0, 12.0, None), ("SCM", "MN", None, None, 0.1),
                    ("OTHER", "FE", 0.0, 99.0, None))
        for mod, name in ((analysis_run_jobx, "JobXRunPage"), (analysis_run_joby, "JobYRunPage")):
            with self.subTest(name):
                # the last burn alone is inside the limits, the average is not
                page = self.job(mod, name, {"Fe": 20.0, "MN": 0.05}, {"Fe": 10.0, "MN": 0.05})
                self.assertEqual(self.ave(page), ["15", "0.05", "0.05"])
                page.product_combo.setCurrentText("SCM")
                self.assertEqual(self.ave(page), ["15 H", "Tr", "Tr"])
                page.product_combo.setCurrentText("OTHER")
                self.assertEqual(self.ave(page)[0], "15")

    def test_filing_keeps_marks_and_product_and_only_happens_once(self):
        self.limits(("SCM", "FE", 8.0, 12.0, None))
        page = self.job(analysis_run_jobx, "JobXRunPage", {"Fe": 20.0, "MN": 1.0})
        page.product_combo.setCurrentText("SCM")
        with patch.object(QMessageBox, "information") as info:
            page._on_file_result()
            page._on_file_result()
        info.assert_called_once()
        self.assertEqual(self.filed(), [("X", {"Fe": "H", "MN": "OK"}, "SCM")])

    def test_r_control_marks_only_elements_with_a_control_value(self):
        burns = ({"Fe": 10.0, "MN": 1.0}, {"Fe": 12.0, "MN": 5.0})
        page = self.job(analysis_run_jobx, "JobXRunPage", *burns)
        self.assertEqual(self.ave(page)[:2], ["11", "3"])
        self.set_r(0.05)
        page = self.job(analysis_run_jobx, "JobXRunPage", *burns)
        self.assertEqual(self.ave(page)[:2], ["11 R", "3"])

    def test_job_y_asks_for_the_third_burn_and_then_judges_the_best_two(self):
        self.set_r(0.05)
        page = self.job(analysis_run_joby, "JobYRunPage",
                        {"Fe": 10.0, "MN": 1.0}, {"Fe": 12.0, "MN": 1.0})
        self.assertIn("No good: out of R control for Fe", page.status_label.text())
        page._apply_content_pipeline = lambda _r: {"Fe": 10.2, "MN": 1.0}
        page._on_result({})
        self.assertEqual(self.ave(page)[0], "10.1")
        self.assertNotIn("Out of R control", page.status_label.text())


if __name__ == "__main__":
    unittest.main()
