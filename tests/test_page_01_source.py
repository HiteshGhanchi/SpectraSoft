import os
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication, QPushButton
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Keep a reference: an unreferenced QApplication is collected and Qt crashes.
_APP = QApplication.instance() or QApplication([])

from core.persistence.database import Base
from core.persistence.models import AnalyticalGroup
from ui.anainf import page_01_source as p

OPTIONS = ["0: Fatigue Lamp", "8: Combined Spark", "9: Normal Spark", "C: Cleaning Spark"]


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine, tables=[AnalyticalGroup.__table__])
    factory = sessionmaker(bind=engine)
    with factory() as s:
        s.add(AnalyticalGroup(name="STEEL"))
        s.commit()
    return factory


def _page(factory):
    with patch.object(p, "get_session", side_effect=factory), patch.object(
        p, "_load_source_options", return_value=OPTIONS
    ):
        return p.SourceConditionPage(Mock(), 1, "STEEL")


def _fill(page):
    page._purge.setText("30")
    page._pb1.setText("30"); page._pb2.setText("10"); page._pb3.setText("0")
    page._ig1.setText("40"); page._ig2.setText("30"); page._ig3.setText("0")
    page._clean.setText("4")
    page._src1.setCurrentText("9: Normal Spark")
    page._src2.setCurrentText("8: Combined Spark")
    page._srcc.setCurrentText("C: Cleaning Spark")


def test_buttons_have_no_function_key_numbers(db):
    page = _page(db)
    texts = {b.text() for b in page.findChildren(QPushButton)}
    assert {"OK", "Next", "Pre.", "Print", "Cancel"} <= texts
    assert not [t for t in texts if t[:2] in ("1:", "2:", "3:", "4:", "9:")]


def test_ok_saves_every_field_and_reopening_shows_them(db):
    page = _page(db)
    _fill(page)
    with patch.object(p, "get_session", side_effect=db), patch.object(p, "QMessageBox"):
        page._on_ok()

    with db() as s:
        saved = s.get(AnalyticalGroup, 1).page_01_source
    assert saved == {
        "purge_seq1": "30",
        "source_seq1": "9: Normal Spark",
        "source_seq2": "8: Combined Spark",
        "source_seq3": "0: Fatigue Lamp",
        "source_clean": "C: Cleaning Spark",
        "preburn_seq1": "30", "preburn_seq2": "10", "preburn_seq3": "0",
        "integ_seq1": "40", "integ_seq2": "30", "integ_seq3": "0",
        "clean_value": "4",
    }

    again = _page(db)
    assert again._purge.text() == "30"
    assert again._ig1.text() == "40"
    assert again._src2.currentText() == "8: Combined Spark"
    assert again._srcc.currentText() == "C: Cleaning Spark"


def test_source_is_restored_by_hex_code_even_if_the_name_changed(db):
    with db() as s:
        s.get(AnalyticalGroup, 1).page_01_source = {"source_seq1": "9: Old Name"}
        s.commit()
    page = _page(db)
    assert page._src1.currentText() == "9: Normal Spark"


def test_non_numeric_time_is_refused_and_nothing_is_saved(db):
    page = _page(db)
    _fill(page)
    page._ig1.setText("4s")
    with patch.object(p, "get_session", side_effect=db), patch.object(p, "QMessageBox") as box:
        page._on_ok()

    box.warning.assert_called_once()
    assert "SEQ1 Integ." in box.warning.call_args.args[2]
    with db() as s:
        assert not s.get(AnalyticalGroup, 1).page_01_source
