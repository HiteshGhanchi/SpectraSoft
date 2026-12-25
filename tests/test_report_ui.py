import os
import unittest
from datetime import datetime, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.database import Base
from core.persistence.models import AnalyticalGroup, ProductSpecification
from core.persistence.result_repository import file_analysis_result


class ReportPageUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine)
        session = self.factory()
        group = AnalyticalGroup(name="STEEL")
        session.add(group)
        session.commit()
        self.group_id = group.id
        session.add(ProductSpecification(
            analytical_group_id=group.id, product_name="P-1", element_key="FE",
            lower_limit=5.0, upper_limit=11.0,
        ))
        for index, (sample, value, product, flag) in enumerate(
            [("SAMPLE-1", 10.0, "P-1", "OK"), ("SAMPLE-2", 12.0, "P-1", "H"),
             ("OTHER", 7.0, "", "OK")]
        ):
            result = file_analysis_result(
                session, self.group_id, "X", sample,
                [{"FE": value - 1}, {"FE": value + 1}], {"FE": value}, {"FE": value},
                {"FE": flag}, {"product_name": product, "method": "v1"},
            )
            result.occurred_at = (
                datetime(2026, 1, 1 + index, 8).astimezone(timezone.utc).replace(tzinfo=None)
            )
        session.commit()
        session.close()

        import ui.report.result_report_page as page_module
        self.page_module = page_module
        self.original_session = page_module.get_session
        page_module.get_session = lambda: self.factory()

    def tearDown(self):
        self.page_module.get_session = self.original_session
        self.engine.dispose()

    def page(self, mode=None, product=None, **edits):
        page = self.page_module.ResultReportPage(None, self.group_id, "STEEL")
        for name, text in edits.items():
            getattr(page, name).setText(text)
        if product:
            page.product_combo.setCurrentText(product)
        if mode:
            page.mode_combo.setCurrentText(mode)
        page.refresh_button.click()
        return page

    @staticmethod
    def cells(page):
        return [[page.table.item(r, c).text() for c in range(page.table.columnCount())]
                for r in range(page.table.rowCount())]

    def test_daily_report_lists_every_result_with_contents_marks_and_local_time(self):
        self.assertEqual(self.cells(self.page()), [
            ["2026-01-01 08:00", "X", "SAMPLE-1", "P-1", "10"],
            ["2026-01-02 08:00", "X", "SAMPLE-2", "P-1", "12 H"],
            ["2026-01-03 08:00", "X", "OTHER", "-", "7"],
        ])
        by_sample = self.cells(self.page("Daily by sample"))
        self.assertEqual([row[2] for row in by_sample], ["OTHER", "SAMPLE-1", "SAMPLE-2"])

    def test_period_is_inclusive_and_a_wrong_date_is_reported(self):
        page = self.page(start_date_edit="2026-01-01", end_date_edit="2026-01-02")
        self.assertEqual(page.table.rowCount(), 2)
        page = self.page(start_date_edit="01/02/2026")
        self.assertEqual(page.table.rowCount(), 1)
        page = self.page(start_date_edit="2026-13-01")
        self.assertIn("is not a date", page.summary_label.text())
        self.assertEqual(page.table.rowCount(), 0)
        self.assertFalse(page.print_button.isEnabled())
        page = self.page(start_date_edit="2020-01-01")
        self.assertEqual(page.summary_label.text(), "No data in the period.")

    def test_selected_row_shows_its_burns(self):
        page = self.page()
        page.table.selectRow(1)
        self.assertIn("burns 11, 13", page.detail_label.text())
        self.assertIn("12 H", page.detail_label.text())

    def test_histogram_uses_the_limits_of_the_product_else_the_typed_ones(self):
        rows = dict(self.cells(self.page("Histogram", "P-1")))
        self.assertEqual((rows["Number of data"], rows["Above upper limit"]), ("2", "1"))
        self.assertNotEqual(rows["Cp"], "-")
        rows = dict(self.cells(self.page(
            "Histogram", lower_limit_edit="8", upper_limit_edit="20")))
        self.assertEqual((rows["Number of data"], rows["Below lower limit"]), ("3", "1"))
        self.assertEqual(dict(self.cells(self.page("Histogram")))["Cp"], "-")
        page = self.page("Histogram", lower_limit_edit="9", upper_limit_edit="8")
        self.assertIn("below the upper", page.summary_label.text())

    def test_trend_reports_draw_points_and_limits(self):
        for mode in ("Long-term X-R", "Stability"):
            page = self.page(mode, "P-1")
            title, values, limits = page.trend_chart.panels[0]
            self.assertEqual(values, [10.0, 12.0])
            self.assertEqual([line[1] for line in limits], [11.0, 5.0])
            self.assertEqual(page.trend_chart.panels[1][1], [2.0, 2.0])
        page = self.page("Stability", sample_edit="OTHER")
        self.assertIn("at least two", page.summary_label.text())
        self.assertTrue(page.trend_chart.isHidden())

    def test_frequency_counts_day_job_product_and_sample(self):
        rows = self.cells(self.page("Analytical frequency"))
        self.assertIn(["Job", "X", "3"], rows)
        self.assertIn(["Product", "P-1", "2"], rows)

    def test_printout_holds_every_row_and_the_chart(self):
        text = self.page()._print_document().toPlainText()
        for word in ("SAMPLE-1", "SAMPLE-2", "OTHER", "12 H"):
            self.assertIn(word, text)
        self.assertIn("img", self.page("Histogram")._print_document().toHtml())


if __name__ == "__main__":
    unittest.main()
