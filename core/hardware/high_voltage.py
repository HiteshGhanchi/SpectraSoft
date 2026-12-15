"""-HV (detector high voltage) on/off, shared by every screen.

The manual turns -HV on with F8 before ATT adjustment, analysis, lamp test and
manual scanning (Section 6 step 1, 8.x, 11.x). The command lines live in
``import_data/constants.py`` (HIGH_VOLTAGE_ON_COMMAND / _OFF_COMMAND): the
firmware ``H,1`` / ``H,0`` command, which sets or clears the NEG HV ON bit
(code C1 in docs/hardware/BINARY CODE_rev2.pdf).

If either constant is None, the -HV button stays disabled and runs are NOT
blocked. Otherwise a run needs -HV on first.

Note: ``UARTSpectrometerController.connect()`` sends a standby sequence
(C2 = lamp on, -HV off) and every run opens a fresh connection, so -HV is off
again at the start of each run. Check on the bench whether the run's own reset
(C3 = -HV + lamp) is enough, or whether screens should send H,1 after connect.
"""

from __future__ import annotations

from typing import Callable, Optional

from import_data import constants


def high_voltage_configured() -> bool:
    """True once both -HV command lines are set."""
    return bool(constants.HIGH_VOLTAGE_ON_COMMAND and constants.HIGH_VOLTAGE_OFF_COMMAND)


class HighVoltageState:
    """What the app last commanded. It starts OFF: the real state is unknown."""

    def __init__(self):
        self._on = False
        self._listeners: list[Callable[[], None]] = []

    @property
    def is_on(self) -> bool:
        return self._on

    def subscribe(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def set(self, on: bool) -> None:
        self._on = bool(on)
        for callback in list(self._listeners):
            try:
                callback()
            except RuntimeError:
                # The widget behind this callback has been deleted.
                self._listeners.remove(callback)


high_voltage_state = HighVoltageState()


def run_blocked_reason() -> Optional[str]:
    """Why a run must not start now, or None when it may start."""
    if not high_voltage_configured():
        return None
    if high_voltage_state.is_on:
        return None
    return "-HV is off. Turn -HV on (button at the top right) before starting."


def switch_high_voltage(on: bool, controller_factory=None) -> tuple[bool, str]:
    """Send the -HV command to the instrument. Returns (ok, message)."""
    if not high_voltage_configured():
        return False, "The -HV command is not set yet."

    if controller_factory is None:
        from core.hardware.factory import create_spectrometer_controller

        controller_factory = create_spectrometer_controller

    controller = controller_factory()
    try:
        if not controller.connect():
            return False, "Failed to connect to the instrument."
        if not controller.set_high_voltage(on):
            return False, "The instrument did not accept the -HV command."
    finally:
        controller.close()

    high_voltage_state.set(on)
    return True, ""
