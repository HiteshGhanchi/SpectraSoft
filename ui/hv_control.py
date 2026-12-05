"""The -HV on/off button shown at the top right of every screen."""

from PyQt6.QtWidgets import QMessageBox, QPushButton

from core.hardware.high_voltage import (
    high_voltage_configured,
    high_voltage_state,
    switch_high_voltage,
)

NOT_SET_TOOLTIP = "The -HV command is not set yet. It will come with the MCU code."
SET_TOOLTIP = "Turn the detector high voltage (-HV) on or off."


class HighVoltageButton(QPushButton):
    def __init__(self, parent=None, switcher=switch_high_voltage):
        super().__init__(parent)
        self._switcher = switcher
        self.setObjectName("hvButton")
        self.setCheckable(True)
        self.clicked.connect(self._on_clicked)
        high_voltage_state.subscribe(self.refresh)
        self.refresh()

    def refresh(self):
        configured = high_voltage_configured()
        on = configured and high_voltage_state.is_on
        self.setEnabled(configured)
        self.setChecked(on)
        self.setText("-HV ON" if on else "-HV OFF")
        self.setToolTip(SET_TOOLTIP if configured else NOT_SET_TOOLTIP)

    def _on_clicked(self):
        ok, message = self._switcher(not high_voltage_state.is_on)
        if not ok:
            QMessageBox.warning(self, "-HV", message)
        self.refresh()
