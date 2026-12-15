import os
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

# Keep a reference: an unreferenced QApplication is collected and Qt crashes.
_APP = QApplication.instance() or QApplication([])

from import_data import constants
from core.analysis.measurement_check import internal_standard_signal_problem
from core.hardware import high_voltage as hv
from core.hardware.protocols.uart_protocol import UARTSpectrometerController
from tests.test_hardware_abstraction import FakeTransport


@pytest.fixture(autouse=True)
def reset_state(monkeypatch):
    monkeypatch.setattr(constants, "HIGH_VOLTAGE_ON_COMMAND", None)
    monkeypatch.setattr(constants, "HIGH_VOLTAGE_OFF_COMMAND", None)
    hv.high_voltage_state.set(False)
    yield
    hv.high_voltage_state.set(False)


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(constants, "HIGH_VOLTAGE_ON_COMMAND", "O,B,41")
    monkeypatch.setattr(constants, "HIGH_VOLTAGE_OFF_COMMAND", "O,B,40")


def test_until_the_command_is_set_runs_are_not_blocked_and_switching_says_why():
    assert not hv.high_voltage_configured()
    assert hv.run_blocked_reason() is None
    ok, message = hv.switch_high_voltage(True, controller_factory=Mock())
    assert not ok and "not set yet" in message


def test_once_set_a_run_needs_hv_on(configured):
    assert "-HV is off" in hv.run_blocked_reason()
    hv.high_voltage_state.set(True)
    assert hv.run_blocked_reason() is None


def test_switching_sends_the_command_and_remembers_the_state(configured):
    controller = Mock()
    controller.connect.return_value = True
    controller.set_high_voltage.return_value = True

    assert hv.switch_high_voltage(True, controller_factory=lambda: controller) == (True, "")

    controller.set_high_voltage.assert_called_once_with(True)
    controller.close.assert_called_once()
    assert hv.high_voltage_state.is_on


def test_a_rejected_command_leaves_hv_off_and_still_closes(configured):
    controller = Mock()
    controller.connect.return_value = True
    controller.set_high_voltage.return_value = False

    ok, message = hv.switch_high_voltage(True, controller_factory=lambda: controller)

    assert not ok and "did not accept" in message
    assert not hv.high_voltage_state.is_on
    controller.close.assert_called_once()


def test_uart_controller_sends_the_configured_lines(configured):
    transport = FakeTransport()
    controller = UARTSpectrometerController(transport)

    assert controller.set_high_voltage(True)
    assert controller.set_high_voltage(False)

    assert transport.commands == ["O,B,41", "O,B,40"]


def test_uart_controller_refuses_while_the_command_is_not_set():
    transport = FakeTransport()
    assert not UARTSpectrometerController(transport).set_high_voltage(True)
    assert transport.commands == []


def test_button_is_disabled_with_a_reason_until_the_command_is_set():
    from ui.hv_control import HighVoltageButton, NOT_SET_TOOLTIP

    button = HighVoltageButton()
    assert not button.isEnabled()
    assert button.text() == "-HV OFF" and button.toolTip() == NOT_SET_TOOLTIP


def test_button_toggles_and_shows_the_state(configured):
    from ui.hv_control import HighVoltageButton

    calls = []

    def switcher(on):
        calls.append(on)
        hv.high_voltage_state.set(on)
        return True, ""

    button = HighVoltageButton(switcher=switcher)
    assert button.isEnabled() and button.text() == "-HV OFF"

    button.click()
    assert calls == [True] and button.text() == "-HV ON" and button.isChecked()

    button.click()
    assert calls == [True, False] and button.text() == "-HV OFF"


def test_main_window_has_the_hv_button_at_the_top_right():
    from ui.hv_control import HighVoltageButton
    from ui.main_window import MainWindow

    window = MainWindow()
    assert isinstance(window.menuBar().cornerWidget(), HighVoltageButton)


def test_analysis_does_not_start_while_hv_is_off(configured):
    from core.analysis.analysis_worker import AnalysisWorker

    factory = Mock()
    worker = AnalysisWorker(1, controller_factory=factory)
    worker._load_group_data = lambda: {"page_03_channel": []}
    errors = []
    worker.error.connect(errors.append)

    worker.run()

    assert errors and "-HV is off" in errors[0]
    factory.assert_not_called()


def test_att_adjustment_does_not_start_while_hv_is_off(configured):
    from ui.adjustment.attenuator_adjustment_page import AttenuatorAdjustmentPage

    page = AttenuatorAdjustmentPage.__new__(AttenuatorAdjustmentPage)
    page._thread = None
    page._selected_channel = lambda: {"itg": 3, "ele": "C", "seq": "1"}
    page._show_warning = Mock()

    page._on_start()

    page._show_warning.assert_called_once()
    assert "-HV is off" in page._show_warning.call_args.args[0]
    assert page._thread is None


ROWS = [
    {"ar_no": 1, "itg": "1", "ele": "FE", "name": "FE", "seq": "1", "ise_ref": 0},
    {"ar_no": 2, "itg": "3", "ele": "C", "name": "C", "seq": "1", "ise_ref": 1},
]


def test_internal_standard_signal_at_or_below_0_02_is_a_measurement_error():
    """Manual 8.4 note 2. ADC full scale is 4095, so 0.02 is about 82 counts."""
    problem = internal_standard_signal_problem(ROWS, {"AR:1": 80, "AR:2": 2000})
    assert "Measurement Error" in problem and "-HV" in problem


def test_healthy_internal_standard_signal_passes():
    assert internal_standard_signal_problem(ROWS, {"AR:1": 2000, "AR:2": 1500}) is None


def test_no_check_when_the_internal_standard_method_is_not_used():
    rows = [dict(ROWS[0]), dict(ROWS[1], ise_ref=0)]
    assert internal_standard_signal_problem(rows, {"AR:1": 0, "AR:2": 0}) is None


def test_connect_puts_hv_back_after_standby_when_it_is_on(configured):
    hv.high_voltage_state.set(True)
    transport = FakeTransport()
    controller = UARTSpectrometerController(transport)

    assert controller.connect()

    assert transport.commands[:4] == ["O,A,C2", "O,A,9E", "O,A,00", "O,B,16"]
    assert transport.commands[4:] == ["O,B,41"]


def test_connect_leaves_hv_alone_when_it_is_off(configured):
    transport = FakeTransport()

    assert UARTSpectrometerController(transport).connect()

    assert transport.commands == ["O,A,C2", "O,A,9E", "O,A,00", "O,B,16"]
