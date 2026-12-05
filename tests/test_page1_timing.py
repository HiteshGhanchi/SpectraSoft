from unittest import mock

from core.hardware.page1_timing import page1_ms, page1_seconds
from core.hardware.sequence_engine import SequenceEngine
from tests.test_hardware_abstraction import FakeController


def test_page1_values_are_tenths_of_a_second():
    """Manual 5.4, Figure 5: 30 in the Ar flush cell means 3 seconds."""
    assert page1_seconds("30") == 3.0
    assert page1_ms("40") == 4000
    assert page1_ms("150") == 15000
    assert page1_ms("1") == 100


def test_blank_invalid_and_negative_page1_values_count_as_zero():
    for bad in ("", None, "abc", "-5", 0):
        assert page1_ms(bad) == 0
        assert page1_seconds(bad) == 0.0


def test_burn_sequence_converts_manual_example_to_real_time():
    """The manual's low-alloy example: flush 30, preburn 30, integ 40, clean 4."""
    controller = FakeController()
    engine = SequenceEngine(controller)
    page1 = {
        "purge_seq1": "30",
        "source_seq1": "9: Normal Spark",
        "preburn_seq1": "30",
        "integ_seq1": "40",
        "integ_seq2": "0",
        "integ_seq3": "0",
        "clean_value": "4",
    }

    with mock.patch("core.hardware.sequence_engine.time.sleep"):
        engine.execute_full_sequence(page1, [{"seq": "1", "itg": 1, "ele": "FE"}])

    assert ("argon_purge", 3.0) in controller.calls
    assert ("prespark", 9, 3000) in controller.calls
    assert ("integrate", 4000, [{"seq": "1", "itg": 1, "ele": "FE"}]) in controller.calls
    assert ("clean", 400) in controller.calls
