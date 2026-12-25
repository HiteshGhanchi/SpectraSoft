"""
SpectraSoft — Analysis Worker (Job 5 Only)
============================================

Runs ONLY Job 5: INT.1 (Raw Intensity) in a background thread.

This is the "sanity check" job used to verify:
- Hardware connection is working
- Spark sequence is executed
- ATT values are programmed
- ADC/intensity values are displayed

All displayed ADC/intensity data comes from the MCU's real ADC readings;
there is no simulated or file-based data path.
"""

from PyQt6.QtCore import QThread, pyqtSignal

from typing import Callable, Optional

from core.hardware.factory import create_spectrometer_controller
from core.hardware.high_voltage import run_blocked_reason
from core.analysis.measurement_check import internal_standard_signal_problem
from core.hardware.interfaces.spectrometer import SpectrometerController
from core.hardware.sequence_engine import SequenceEngine
from core.hardware.attenuator_programmer import AttenuatorProgrammer
from core.analysis.channel_identity import (
    channel_display_name,
    channel_keys,
    channel_result_key,
    normalized_channel_rows,
)
from core.maintenance.emission_counter import count_burn
from core.persistence.database import get_session
from core.persistence.models import AnalyticalGroup
from core.persistence.working_curve_repository import get_active_coefficients
from core.persistence.matrix_correction_repository import (
    get_active_matrix_correction_dicts,
    get_authoritative_matrix_correction_keys,
)


from import_data.constants import (
    ADC_MAX_VALUE,
    ADC_OVERFLOW_RATIO,
    PERCENT_SCALE,
)


class AnalysisWorker(QThread):
    """
    Background worker for Job 5: INT.1 Raw Intensity.

    Signals:
        progress(str, int): Status message and progress percentage.
        result(dict): Raw/intensity result payload.
        error(str): Error message.
        finished(): Emitted when worker finishes.
    """

    progress = pyqtSignal(str, int)
    result = pyqtSignal(dict)
    error = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(
        self,
        group_id: int,
        params: dict = None,
        controller_factory: Optional[Callable[[], SpectrometerController]] = None,
    ):
        super().__init__()

        self.group_id = group_id
        self.params = params or {}

        self._abort = False
        self._group_data = None
        self._controller_factory = controller_factory or create_spectrometer_controller

    def stop(self):
        """Request to abort the running analysis."""
        self._abort = True

    # =========================================================================
    # Main Worker Flow
    # =========================================================================

    def run(self):
        """
        Executes Job 5: INT.1 Raw Intensity.

        Flow:
        1. Load group data
        2. Connect to MCU
        3. Program ATT values
        4. Run real MCU sequence
        5. Convert the real ADC readings to intensities
        6. Emit result to Job5RunPage
        """
        controller: Optional[SpectrometerController] = None

        try:
            # ── Step 1: Load group data ─────────────────────────────────
            self.progress.emit("Loading group data...", 5)

            self._group_data = self._load_group_data()

            if self._group_data is None:
                self.error.emit(f"Group {self.group_id} not found.")
                return

            if self._abort:
                self.error.emit("Aborted by user.")
                return

            blocked = run_blocked_reason()
            if blocked:
                self.error.emit(blocked)
                return

            # ── Step 2: Connect to hardware lazily ──────────────────────
            self.progress.emit("Connecting to hardware...", 10)

            controller = self._controller_factory()

            # Important:
            # This connects only when Start is pressed.
            # The selected controller owns the transport-specific connection.
            if not controller.connect():
                self.error.emit(
                    "Failed to connect to hardware.\n"
                    "Check that the selected hardware adapter is connected and powered."
                )
                return

            if self._abort:
                self.error.emit("Aborted by user.")
                return

            # ── Step 3: Program attenuators every burn ──────────────────
            self.progress.emit("Programming attenuators...", 15)

            att_rows = self._group_data.get("page_02_attenuator", {}).get("rows", [])

            programmer = AttenuatorProgrammer(controller)
            prog_count = programmer.program_all(att_rows)

            print(f"[JOB5] Programmed {prog_count} attenuators", flush=True)

            if self._abort:
                self.error.emit("Aborted by user.")
                return

            # ── Step 4: Execute real MCU burn sequence ──────────────────
            self.progress.emit("Running burn sequence...", 20)

            sequence = SequenceEngine(controller)

            channel_rows = normalized_channel_rows(
                self._group_data.get("page_03_channel", [])
            )

            raw_adc_from_mcu = sequence.execute_full_sequence(
                page1_data=self._group_data.get("page_01_source", {}),
                page3_data=channel_rows,
                progress_cb=lambda s, p: self.progress.emit(s, p)
            )
            count_burn()

            if self._abort:
                self.error.emit("Aborted by user.")
                return

            # ── Step 5: Process the real MCU ADC readings ───────────────
            self.progress.emit("Processing intensities...", 85)

            raw_adc_by_channel = raw_adc_from_mcu

            signal_problem = internal_standard_signal_problem(
                channel_rows, raw_adc_by_channel
            )
            if signal_problem:
                self.error.emit(signal_problem)
                return
            intensities_by_channel = self._apply_ise_ratio(raw_adc_by_channel)

            overflows = self._check_raw_adc_overflows(
                self._legacy_channel_values(raw_adc_by_channel, channel_rows)
            )

            raw_adc = self._legacy_channel_values(raw_adc_by_channel, channel_rows)
            results = self._legacy_channel_values(intensities_by_channel, channel_rows)

            # ── Step 6: Emit result ─────────────────────────────────────
            self.progress.emit("Done!", 100)

            self.result.emit({
                "type": "INT.1",
                "sample": self.params.get("sample_name", "Unknown"),
                "raw_adc": raw_adc,
                "intensities": results,
                "channel_raw_adc": raw_adc_by_channel,
                "channel_intensities": intensities_by_channel,
                "channel_results": self._channel_results(
                    channel_rows,
                    raw_adc_by_channel,
                    intensities_by_channel,
                ),
                "overflows": overflows,
            })

        except Exception as e:
            self.error.emit(str(e))

        finally:
            if controller is not None:
                controller.close()
            self.finished.emit()

    # =========================================================================
    # Database
    # =========================================================================

    def _load_group_data(self) -> dict:
        """Load all page data for the group from the database."""
        session = get_session()

        try:
            group = session.get(AnalyticalGroup, self.group_id)

            if not group:
                return None

            active_coefficients = {}
            for channel in channel_keys(group.page_03_channel or []):
                element = channel["key"]
                active = get_active_coefficients(session, self.group_id, element)
                if active:
                    active_coefficients[element.upper()] = active["coefficients"]

            channel_rows = normalized_channel_rows(group.page_03_channel)

            return {
                "group_name": group.name,  
                "page_01_source": group.page_01_source,
                "page_02_attenuator": group.page_02_attenuator,
                "page_03_channel": channel_rows,
                "page_05_active_coefficients": active_coefficients,
                "page_06_matrix": group.page_06_matrix or {},
                "page_06_active_corrections": get_active_matrix_correction_dicts(
                    session, self.group_id
                ),
                "page_06_authoritative_keys": get_authoritative_matrix_correction_keys(
                    session, self.group_id
                ),
            }

        finally:
            session.close()

    # =========================================================================
    # Processing
    # =========================================================================

    def _display_key_for_page3_entry(self, entry: dict) -> str:
        """
        Build the same display key used by Job5RunPage.

        Preference:
        1. Page 3 NAME
        2. Page 3 ELE
        3. ITG fallback
        """
        name = str(entry.get("name", "")).strip()
        ele = str(entry.get("ele", "")).strip()
        itg = str(entry.get("itg", "")).strip()

        return name or ele or (f"ITG{itg}" if itg else "")

    def _apply_ise_ratio(self, raw_adc: dict) -> dict:
        """
        Apply Internal Standard ratio if configured on Page 3.

        Modes:
        1. ISE = 0:
            return the exact MCU ADC value (0-4095)

        2. ISE > 0:
            relative intensity = element ADC / reference ADC * 100
        """
        page3_data = self._group_data.get("page_03_channel", []) or []

        ise_map = {}
        itg_to_key = {}

        for index, entry in enumerate(normalized_channel_rows(page3_data)):
            key = channel_result_key(entry, index)

            if not key:
                continue

            try:
                itg = int(entry.get("itg", 0))
            except (TypeError, ValueError):
                itg = 0

            try:
                ise_ref = int(entry.get("ise_ref", 0))
            except (TypeError, ValueError):
                ise_ref = 0

            ise_map[key] = ise_ref
            itg_to_key[itg] = key

        results = {}

        for key, adc_value in raw_adc.items():
            try:
                adc_value = float(adc_value)
            except (TypeError, ValueError):
                adc_value = 0.0

            ise_ref = ise_map.get(key, 0)

            if ise_ref > 0:
                ref_key = itg_to_key.get(ise_ref)

                if ref_key and ref_key in raw_adc:
                    try:
                        ref_adc = float(raw_adc[ref_key])
                    except (TypeError, ValueError):
                        ref_adc = 0.0

                    if ref_adc > 0:
                        results[key] = (adc_value / ref_adc) * PERCENT_SCALE
                    else:
                        results[key] = 0.0
                else:
                    results[key] = adc_value / ADC_MAX_VALUE

            else:
                # With no internal-standard reference, Job 5 must expose the
                # exact ADC value returned by the MCU rather than a 0-1
                # normalized value.
                results[key] = adc_value

        return results

    def _legacy_channel_values(self, values: dict, channel_rows: list[dict]) -> dict:
        """Expose the old display-name map without losing AR-keyed values."""
        legacy = {}
        for index, entry in enumerate(channel_rows):
            key = channel_result_key(entry, index)
            if key not in values:
                continue
            legacy[channel_display_name(entry, index)] = values[key]
        return legacy

    def _channel_results(
        self,
        channel_rows: list[dict],
        raw_adc: dict,
        intensities: dict,
    ) -> list[dict]:
        """Return one result record per AR row for channel-specific consumers."""
        records = []
        for index, entry in enumerate(channel_rows):
            key = channel_result_key(entry, index)
            if key not in raw_adc and key not in intensities:
                continue
            records.append({
                "ar_no": entry.get("ar_no", index + 1),
                "itg": entry.get("itg", ""),
                "ele": entry.get("ele", ""),
                "name": entry.get("name", ""),
                "result_key": key,
                "raw_adc": raw_adc.get(key),
                "intensity": intensities.get(key),
            })
        return records

    # =========================================================================
    # Overflow Checks
    # =========================================================================

    def _check_raw_adc_overflows(self, raw_adc: dict) -> list:
        """
        Check overflow using raw ADC.

        The configured overflow ratio is applied to the ADC maximum.
        """
        overflows = []
        overflow_limit = int(ADC_OVERFLOW_RATIO * ADC_MAX_VALUE)

        for name, value in raw_adc.items():
            try:
                adc = int(value)
            except (TypeError, ValueError):
                adc = 0

            if adc >= overflow_limit:
                overflows.append(name)

        return overflows
