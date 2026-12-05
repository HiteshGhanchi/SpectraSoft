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
from core.persistence.models import AnalyticalGroup, MasterElement
from ui.anainf import page_03_channel as p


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
        s.add(AnalyticalGroup(name="STEEL"))
        s.add_all([
            MasterElement(itg_no=1, ele_name="FE", wavelength="271.4"),
            MasterElement(itg_no=3, ele_name="C", wavelength="193.0"),
            MasterElement(itg_no=4, ele_name="SI", wavelength="212.4"),
        ])
        s.commit()
    return factory


def _page(factory):
    with patch.object(p, "get_session", side_effect=factory):
        return p.ChannelPage(Mock(), 1, "STEEL")


def _set_row(page, index, itg, seq, name="", ise=0):
    row = page._rows[index]
    row["itg"].setCurrentIndex(row["itg"].findData(itg))
    row["seq"].setCurrentText(seq)
    row["name"].setText(name)
    row["ise"].setCurrentIndex(row["ise"].findData(ise))


def test_buttons_have_no_function_key_numbers(db):
    texts = {b.text() for b in _page(db).findChildren(QPushButton)}
    assert {"OK", "Next", "Pre.", "Print", "Cancel"} <= texts
    assert not [t for t in texts if t[:2] in ("1:", "2:", "3:", "4:", "9:")]


def test_page_tells_the_operator_what_to_enter(db):
    assert "up to 5 characters" in p.INPUT_GUIDE
    assert "Channel skip" in p.INPUT_GUIDE
    assert "ISE Ref" in p.INPUT_GUIDE


def test_ok_saves_rows_and_reopening_shows_them(db):
    page = _page(db)
    _set_row(page, 0, 1, "1", "FE", ise=0)
    _set_row(page, 1, 3, "1", "C", ise=1)
    with patch.object(p, "get_session", side_effect=db), patch.object(page, "_show_msg"):
        page._on_ok()

    with db() as s:
        saved = s.get(AnalyticalGroup, 1).page_03_channel
    assert [(r["ar_no"], r["itg"], r["name"], r["seq"], r["ise_ref"]) for r in saved] == [
        (1, "1", "FE", "1", 0),
        (2, "3", "C", "1", 1),
    ]

    again = _page(db)
    assert again._rows[1]["name"].text() == "C"
    assert again._rows[1]["ise"].currentData() == 1


def test_ele_shows_current_master_name_not_a_stale_saved_one(db):
    with db() as s:
        s.get(AnalyticalGroup, 1).page_03_channel = [
            {"ar_no": 1, "itg": "3", "ele": "OLD", "name": "C", "seq": "1", "ise_ref": 0}
        ]
        s.commit()
    assert _page(db)._rows[0]["ele"].text() == "C"


def test_internal_standard_must_be_one_of_the_selected_channels():
    ok, message = p.validate_channel_data([
        {"itg": "3", "seq": "1", "ise_ref": 1},
    ])
    assert not ok
    assert "ITG 1" in message and "AR-No. 1" in message


def test_internal_standard_cannot_be_the_element_itself():
    ok, message = p.validate_channel_data([
        {"itg": "3", "seq": "1", "ise_ref": 3},
    ])
    assert not ok and "own internal standard" in message


def test_internal_standard_in_the_list_is_accepted():
    assert p.validate_channel_data([
        {"itg": "1", "seq": "1", "ise_ref": 0},
        {"itg": "3", "seq": "1", "ise_ref": 1},
    ]) == (True, "")


def test_row_with_name_or_sequence_but_no_itg_is_refused():
    ok, message = p.validate_channel_data([
        {"itg": "1", "seq": "1"},
        {"itg": "", "seq": "2", "name": ""},
    ])
    assert not ok and "AR-No. 2" in message


def test_cancel_discards_and_returns_home_without_saving(db):
    page = _page(db)
    _set_row(page, 0, 1, "1", "FE")
    page._show_question = Mock(return_value=True)
    page._save_data = Mock()
    page.main_window = Mock()

    page._on_cancel()

    page._save_data.assert_not_called()
    page.main_window._show_home_content.assert_called_once()


def _rows(*specs):
    return [
        {"itg": str(itg), "seq": "1", "name": name, "ise_ref": ise}
        for itg, name, ise in specs
    ]


def test_internal_standard_must_be_the_first_rows():
    """Manual 5.6: internal standards must be the first elements of the list."""
    ok, message = p.validate_channel_data(_rows((3, "C", 1), (1, "FE", 0)))
    assert not ok and "first rows" in message and "AR-No. 2" in message

    assert p.validate_channel_data(_rows((1, "FE", 0), (3, "C", 1), (4, "SI", 1))) == (True, "")


def test_channel_skip_with_two_wavelengths_needs_same_name_on_consecutive_rows():
    """Manual 5.6 note 1 and 5.8: two ITG lines, entered one after the other."""
    assert p.validate_channel_data(_rows((1, "FE", 0), (3, "C", 1), (4, "C", 1))) == (True, "")

    ok, message = p.validate_channel_data(_rows((1, "FE", 0), (3, "C", 1), (4, "SI", 1), (5, "C", 1)))
    assert not ok and "consecutive" in message and "NAME C" in message


def test_channel_skip_with_one_wavelength_repeats_the_itg_with_the_same_name():
    """Manual 5.6 note 2: the same ITG entered twice in a row."""
    assert p.validate_channel_data(_rows((3, "C", 0), (3, "C", 0))) == (True, "")

    ok, message = p.validate_channel_data(_rows((3, "C", 0), (3, "Carb", 0)))
    assert not ok and "exactly the same NAME" in message


def test_names_are_case_sensitive_for_a_channel_skip():
    ok, message = p.validate_channel_data(_rows((3, "Fe1", 0), (3, "FE1", 0)))
    assert not ok and "exactly the same NAME" in message


def test_an_itg_cannot_be_repeated_apart_or_more_than_twice():
    ok, message = p.validate_channel_data(_rows((3, "C", 0), (4, "SI", 0), (3, "C", 0)))
    assert not ok and "consecutive" in message

    ok, message = p.validate_channel_data(_rows((3, "C", 0), (3, "C", 0), (3, "C", 0)))
    assert not ok and "exactly two rows" in message


def test_blank_names_do_not_count_as_a_shared_name():
    assert p.validate_channel_data(_rows((1, "", 0), (3, "", 0), (4, "", 0))) == (True, "")
