from types import SimpleNamespace

from core.analysis.job_channels import (
    CHANNEL_COLUMNS,
    average,
    channel_cells,
    format_intensity,
    job_channel_rows,
    load_master_names,
)

PAGE3 = [
    {"ar_no": 1, "itg": "17", "ele": "TI", "name": "TI", "seq": "1", "ise_ref": 0},
    {"ar_no": 2, "itg": "3", "ele": "SI", "name": "SI", "seq": "1", "ise_ref": 17},
    {"ar_no": 3, "itg": "3", "ele": "SI", "name": "SI", "seq": "2", "ise_ref": 17},
    {"ar_no": 4, "itg": "4", "ele": "MN1", "name": "MN", "seq": "1", "ise_ref": 17},
    {"ar_no": 5, "itg": "13", "ele": "AL", "name": "", "seq": "3", "ise_ref": 0},
]


def test_one_row_per_page_3_row_in_order_with_ar_as_identity():
    rows = job_channel_rows(PAGE3)

    assert [row["ar_no"] for row in rows] == [1, 2, 3, 4, 5]
    assert [row["result_key"] for row in rows] == ["AR:1", "AR:2", "AR:3", "AR:4", "AR:5"]
    # A channel skip on one ITG keeps two separate rows.
    assert [row["itg"] for row in rows[1:3]] == [3, 3]


def test_ele_comes_from_master_elements_not_the_saved_copy():
    rows = job_channel_rows(PAGE3, {4: "MN2", 17: "TI"})

    assert rows[3]["ele"] == "MN2"      # renamed in Master Elements since Page 3 was saved
    assert rows[3]["name"] == "MN"      # NAME is the operator's own report name
    assert rows[1]["ele"] == "SI"       # not in the master map: saved name is kept


def test_blank_name_falls_back_to_ele_for_the_label():
    rows = job_channel_rows(PAGE3)

    assert rows[4]["name"] == ""
    assert rows[4]["label"] == "AL"


def test_rows_without_a_valid_itg_are_left_out():
    rows = job_channel_rows([{"ar_no": 1, "itg": ""}, {"ar_no": 2, "itg": "0"},
                             {"ar_no": 3, "itg": "5", "name": "MN", "ele": "MN2"}])

    assert [row["ar_no"] for row in rows] == [3]


def test_leading_cells_are_ar_itg_ele_name():
    assert CHANNEL_COLUMNS == ["AR-No.", "ITG", "ELE", "NAME"]
    assert channel_cells(job_channel_rows(PAGE3)[3]) == ["4", "4", "MN1", "MN"]


def test_a_missing_value_is_blank_never_zero():
    assert format_intensity(None) == ""
    assert format_intensity("") == ""
    assert format_intensity(float("nan")) == ""
    assert format_intensity(0.0) == "0.00000"
    assert format_intensity(1360) == "1360.00000"


def test_average_uses_only_the_burns_that_have_a_value():
    assert average([None, 10.0, 20.0]) == 15.0
    assert average([None, None]) is None


def test_master_names_skip_blank_elements_and_survive_a_broken_session():
    master = [SimpleNamespace(itg_no=1, ele_name="FE"),
              SimpleNamespace(itg_no=19, ele_name=""),
              SimpleNamespace(itg_no=3, ele_name=" SI ")]
    session = SimpleNamespace(query=lambda *_: SimpleNamespace(all=lambda: master))

    assert load_master_names(session) == {1: "FE", 3: "SI"}
    assert load_master_names(object()) == {}
