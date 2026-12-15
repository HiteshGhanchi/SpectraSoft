"""ATmega UART protocol implementation for the spectroscopy controller.

The command values in this module are derived from
``atmega2560pro_virtual_ports.ino``. Keeping them here means the rest of the
application depends on semantic instrument operations instead of raw UART
strings.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional

from import_data.constants import (
    ADC_INTER_DELAY_SECONDS,
    ADC_SETTLE_DELAY_SECONDS,
    ATTENUATOR_COMMAND_OFFSET,
    ATTENUATOR_ELEMENT_DELAY_SECONDS,
    ATTENUATOR_MAX_VALUE,
    ATTENUATOR_MIN_VALUE,
    ELEMENT_CHANNEL_COUNT,
    ELEMENT_SELECT_DELAY_SECONDS,
    RESET_HOLD_SECONDS,
    PORT_B_BIT_PULSE_MS,
    PORT_B_RESET_BITS,
    PORT_B_RESET_SETTLE_MS,
    PORT_B_START_BIT,
    PORT_B_STOP_BIT,
    SOURCE_CODE_MAX,
    SOURCE_CODE_MIN,
)
from import_data import constants
from core.analysis.channel_identity import channel_result_key
from core.hardware.high_voltage import high_voltage_configured, high_voltage_state
from core.hardware.interfaces.spectrometer import SpectrometerController
from core.hardware.interfaces.transport import CommandTransport
from core.hardware.transports.uart_transport import UARTTransport


class UARTSpectrometerController(SpectrometerController):
    """Spectrometer controller that speaks the ATmega line protocol."""

    def __init__(self, transport: Optional[CommandTransport] = None):
        self.transport = transport or UARTTransport()

    def connect(self) -> bool:
        """Open the transport and place the controller in standby."""
        if not self.transport.connect():
            return False

        # Standby sequence from the existing application flow. These are
        # protocol commands, not transport concerns, so they live here.
        if not all(
            self._send_command(command)
            for command in ("O,A,C2", "O,A,9E", "O,A,00", "O,B,16")
        ):
            return False

        # Standby drops -HV (C2 = lamp only). Every run opens a fresh
        # connection, so put -HV back when the app has it switched on.
        if high_voltage_configured() and high_voltage_state.is_on:
            return self.set_high_voltage(True)
        return True

    def reset(self) -> bool:
        if not self._send_command("O,A,9E"):
            return False
        if not self._delay_ms(RESET_HOLD_SECONDS * 1000):
            return False
        if not self._send_command("O,A,C3"):
            return False
        return self._delay_ms(RESET_HOLD_SECONDS * 1000)

    def set_high_voltage(self, on: bool) -> bool:
        """Send the -HV on/off command line; False while it is not set yet."""
        command = (
            constants.HIGH_VOLTAGE_ON_COMMAND if on else constants.HIGH_VOLTAGE_OFF_COMMAND
        )
        if not command:
            return False
        return self._send_command(command)

    def pulse_stop_bit(self) -> bool:
        """STOP bit (0x10) HIGH for 1 s, then Port B back to 0x00."""
        if not self._send_command(f"O,B,{PORT_B_STOP_BIT:02X}"):
            return False
        if not self._delay_ms(PORT_B_BIT_PULSE_MS):
            return False
        return self._send_command("O,B,00")

    def set_stop_bit_on(self) -> bool:
        """Set the STOP bit HIGH and leave it there."""
        return self._send_command(f"O,B,{PORT_B_STOP_BIT:02X}")

    def _pulse_start_bit(self, source_nibble: int) -> bool:
        """RESET -> 100 ms -> START (+source) -> 1 s -> RESET (+source)."""
        reset_byte = source_nibble | PORT_B_RESET_BITS
        start_byte = source_nibble | PORT_B_START_BIT
        if not self._send_command(f"O,B,{reset_byte:02X}"):
            return False
        if not self._delay_ms(PORT_B_RESET_SETTLE_MS):
            return False
        if not self._send_command(f"O,B,{start_byte:02X}"):
            return False
        if not self._delay_ms(PORT_B_BIT_PULSE_MS):
            return False
        return self._send_command(f"O,B,{reset_byte:02X}")

    def argon_purge(self, purge_sec: float) -> bool:
        if not self._pulse_start_bit(0):
            return False
        if not self._send_command("O,A,CB"):
            return False
        return self._delay_ms(purge_sec * 1000)

    def prespark(self, source_code: int, preburn_ms: int) -> bool:
        if not self._send_command("O,A,C9"):
            return False

        if not SOURCE_CODE_MIN <= int(source_code) <= SOURCE_CODE_MAX:
            return False

        # Source code sits in bits 0-3, unshifted.
        if not self._pulse_start_bit(int(source_code)):
            return False

        return self._delay_ms(preburn_ms)

    def integrate(self, integ_ms: int, elements: List[Dict]) -> Dict[str, int]:
        results: Dict[str, int] = {}

        if not self._send_command("O,A,8C"):
            return results
        if not self._delay_ms(integ_ms):
            return results

        # STOP bit pulse at measure begin
        if not self.pulse_stop_bit():
            return results

        for index, element in enumerate(elements):
            try:
                itg_no = int(element.get("itg", 0))
            except (TypeError, ValueError):
                continue

            element_hex = f"{itg_no - 1:02X}"

            if not self._send_command(f"O,A,{element_hex}"):
                continue
            if not self._delay_ms(ELEMENT_SELECT_DELAY_SECONDS * 1000):
                continue

            if not self._send_command("O,A,C9"):
                continue
            if not self._delay_ms(ADC_INTER_DELAY_SECONDS * 1000):
                continue

            if not self._send_command("O,A,CD"):
                continue
            if not self._delay_ms(ADC_INTER_DELAY_SECONDS * 1000):
                continue

            if not self._send_command("O,A,C9"):
                continue
            if not self._delay_ms(ADC_SETTLE_DELAY_SECONDS * 1000):
                continue

            if not self.transport.write_line("I"):
                continue

            value = self._read_adc_value()
            if value is not None:
                results[channel_result_key(element, index)] = value

        return results

    def clean(self, clean_ms: int) -> bool:
        if not self._send_command("O,A,9C"):
            return False
        return self._delay_ms(clean_ms)

    def shutdown(self) -> bool:
        return self._send_command("O,A,C2") and self._send_command("O,A,00")

    def set_attenuator(self, itg_no: int, att_value: int) -> bool:
        """Select one master ITG line and write its 0–63 ATT value."""
        if not 1 <= int(itg_no) <= ELEMENT_CHANNEL_COUNT:
            return False
        if not ATTENUATOR_MIN_VALUE <= int(att_value) <= ATTENUATOR_MAX_VALUE:
            return False

        element_command = f"O,A,{int(itg_no) - 1:02X}"
        attenuator_command = f"O,A,{int(att_value) + ATTENUATOR_COMMAND_OFFSET:02X}"

        if not self._send_command(element_command):
            return False
        if not self._delay_ms(ATTENUATOR_ELEMENT_DELAY_SECONDS * 1000):
            return False

        # The controller has historically sent the ATT command twice for
        # reliability; preserve that behavior in the UART implementation.
        return self._send_command(attenuator_command) and self._send_command(
            attenuator_command
        )

    def close(self) -> None:
        self.transport.close()

    def _delay_ms(self, milliseconds: float) -> bool:
        """Wait on the PC, exactly like the old standalone test app.

        The firmware ACKs ``T,<ms>`` immediately but then holds the *next*
        command until the delay expires, while the next ACK is only awaited
        for ``_send_command``'s timeout (1 s). Any delay of ~1 s or more
        (argon purge, the 1 s START/STOP pulses, long preburn/integration)
        therefore timed out. Sleeping here keeps the MCU free to ACK at once.
        """
        time.sleep(max(0.0, float(milliseconds)) / 1000.0)
        return True

    def _send_command(self, command: str, timeout: float = 1.0) -> bool:
        if not self.transport.write_line(command):
            return False

        deadline = time.time() + timeout
        while time.time() < deadline:
            remaining = max(0.001, deadline - time.time())
            line = self.transport.read_line(timeout=remaining)
            if line is None:
                return False
            if line.startswith("#"):
                continue
            return line == "K"
        return False

    def _read_adc_value(self, timeout: float = 5.0) -> Optional[int]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            remaining = max(0.001, deadline - time.time())
            line = self.transport.read_line(timeout=remaining)
            if line is None:
                return None
            if line.startswith("#") or line == "K":
                continue
            if not line.startswith("D,"):
                return None
            try:
                return int(line.split(",", 1)[1].strip())
            except (IndexError, ValueError):
                return None
        return None
