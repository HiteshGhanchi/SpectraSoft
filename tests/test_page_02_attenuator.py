import os
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication, QMessageBox, QPushButton
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Keep a reference: an unreferenced QApplication is collected and Qt crashes.
_APP = QApplication.instance() or QApplication([])

from core.persistence.database import Base
from core.persistence.models import AnalyticalGroup, MasterElement
from ui.anainf import page_02_attenuator as p


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        engine, tables=[AnalyticalGroup.__table__, MasterElement.__table__]
    )
    factory = sessionmaker(bind=engine)
    with factory() as s:
        s.add(AnalyticalGroup(
            name="STEEL",
            page_03_channel=[
                {"ar_no": 1, "itg": "1", "ele": "FE", "name": "FE", "seq": "1", "ise_ref": 0},
                {"ar_no": 2, "itg": "3", "ele": "C", "name": "C", "seq": "1", "ise_ref": 1},
            ],
        ))
        s.add_all([
            MasterElement(itg_no=1, ele_name="FE", wavelength="271.4"),
            MasterElement(itg_no=3, ele_name="C", wavelength="193.0"),
            MasterElement(itg_no=4, ele_name="SI", wavelength="212.4"),
        ])
        s.commit()
    return factory


def _page(factory):
    with patch.object(p, "get_session", side_effect=factory):
        return p.AttenuatorPage(Mock(), 1, "STEEL")


def _att_cell(page, itg):
    for table in (page._left_table, page._right_table):
        for row in range(table.rowCount()):
            item = table.item(row, 1)
            if item and item.text() == str(itg):
                return table.item(row, 3)
    raise AssertionError(f"ITG {itg} not shown")


def test_buttons_have_no_function_key_numbers(db):
    page = _page(db)
    texts = {b.text() for b in page.findChildren(QPushButton)}
    assert {"OK", "Next", "Pre.", "Print", "Cancel"} <= texts
    assert not [t for t in texts if t[:2] in ("1:", "2:", "3:", "4:", "9:")]


def test_guide_says_what_to_enter():
    assert "0 to 63" in p.INPUT_GUIDE and "Attenuator Adjustment" in p.INPUT_GUIDE


def test_ok_saves_att_and_reopening_shows_it(db):
    page = _page(db)
    _att_cell(page, 1).setText("15")
    _att_cell(page, 3).setText("18")
    with patch.object(p, "get_session", side_effect=db), patch.object(page, "_show_msg"):
        page._on_ok()

    with db() as s:
        rows = s.get(AnalyticalGroup, 1).page_02_attenuator["rows"]
    assert {(r["itg_no"], r["att_value"]) for r in rows} == {(1, 15), (3, 18)}
    assert _att_cell(_page(db), 3).text() == "18"


def test_saving_keeps_att_of_channels_not_currently_listed(db):
    """ATT adjusted for ITG 4 must survive while ITG 4 is off the analytical list."""
    with db() as s:
        s.get(AnalyticalGroup, 1).page_02_attenuator = {
            "rows": [{"itg_no": 4, "element": "SI", "wavelength": "212.4", "att_value": 33}]
        }
        s.commit()
    page = _page(db)
    _att_cell(page, 1).setText("15")
    with patch.object(p, "get_session", side_effect=db), patch.object(page, "_show_msg"):
        page._on_ok()

    with db() as s:
        rows = s.get(AnalyticalGroup, 1).page_02_attenuator["rows"]
    assert {(r["itg_no"], r["att_value"]) for r in rows} == {(1, 15), (3, 0), (4, 33)}


def test_att_outside_0_to_63_is_refused_and_nothing_saved(db):
    page = _page(db)
    _att_cell(page, 1).setText("64")
    page._show_msg = Mock()
    with patch.object(p, "get_session", side_effect=db):
        page._on_ok()

    page._show_msg.assert_called_once()
    with db() as s:
        assert not s.get(AnalyticalGroup, 1).page_02_attenuator


def test_cancel_returns_home_without_saving(db):
    page = _page(db)
    _att_cell(page, 1).setText("15")
    page._show_question = Mock(return_value=QMessageBox.StandardButton.Yes)
    page._save = Mock()
    page.main_window = Mock()

    page._on_cancel()

    page._save.assert_not_called()
    page.main_window._show_home_content.assert_called_once()
