"""Orchestrate the spectroscopy burn sequence through a controller interface."""

import time
from typing import Callable, Dict, List, Optional

from import_data.constants import DEFAULT_SOURCE_CODE, SOURCE_CODE_MAX, SOURCE_CODE_MIN
from core.analysis.channel_identity import channel_display_name
from core.hardware.interfaces.spectrometer import SpectrometerController
from core.hardware.page1_timing import page1_ms, page1_seconds


class SequenceEngine:
    """Execute the workflow without depending on UART command details."""

    def __init__(self, controller: SpectrometerController):
        self.controller = controller
        self._progress_cb = None

    def set_progress_callback(self, callback: Callable[[str, int], None]):
        """Set callback for progress updates."""
        self._progress_cb = callback

    def _progress(self, step: str, percent: int):
        if self._progress_cb:
            self._progress_cb(step, percent)

    def execute_reset(self) -> bool:
        self._progress("Resetting hardware...", 5)
        return self.controller.reset()

    def execute_stop_pulse(self) -> bool:
        return self.controller.pulse_stop_bit()

    def execute_argon_purge(self, purge_sec: float) -> bool:
        self._progress(f"Argon purge ({purge_sec}s)...", 10)
        return self.controller.argon_purge(purge_sec)

    def execute_prespark(self, source_code: int, preburn_ms: int) -> bool:
        self._progress(f"Prespark (0x{source_code:X}, {preburn_ms}ms)...", 15)
        return self.controller.prespark(source_code, preburn_ms)

    @staticmethod
    def _source_code_from_selection(selection) -> int:
        """Read the hexadecimal entry number saved by the source dropdown."""
        token = str(selection).split(":", 1)[0].strip()
        try:
            source_code = int(token, 16)
        except ValueError:
            source_code = DEFAULT_SOURCE_CODE
        return max(SOURCE_CODE_MIN, min(SOURCE_CODE_MAX, source_code))

    def execute_integration(self, integ_ms: int, elements: List[Dict]) -> Dict[str, int]:
        """Measure elements and emit progress using the returned element names."""
        self._progress(f"Integration ({integ_ms}ms)...", 20)
        results = self.controller.integrate(integ_ms, elements)

        for idx, element in enumerate(elements):
            ar_no = element.get("ar_no", idx + 1)
            itg_no = element.get("itg", "")
            name = channel_display_name(element, idx)
            percent = 20 + int((idx + 1) / len(elements) * 60)
            self._progress(
                f"Reading AR {ar_no} / ITG {itg_no}: {name}...",
                percent,
            )

        return results

    def execute_clean(self, clean_ms: int) -> bool:
        self._progress(f"Cleaning ({clean_ms}ms)...", 85)
        return self.controller.clean(clean_ms)

    def execute_shutdown(self) -> bool:
        self._progress("Shutting down...", 95)
        return self.controller.shutdown()

    def execute_full_sequence(
        self,
        page1_data: Dict,
        page3_data: List[Dict],
        progress_cb: Optional[Callable[[str, int], None]] = None,
    ) -> Dict[str, int]:
        """Execute the complete burn sequence."""
        if progress_cb:
            self.set_progress_callback(progress_cb)

        self._progress("Starting sequence...", 0)
        all_results: Dict[str, int] = {}

        # Step 0: STOP-bit pulse before anything else runs.
        self._progress("Stop-bit pulse (pre-run)...", 1)
        if not self.execute_stop_pulse():
            self._progress("Stop-bit pulse failed!", 0)
            return all_results

        if not self.execute_reset():
            self._progress("Reset failed!", 0)
            return all_results
        time.sleep(0.3)

        seq_keys = {"1": "seq1", "2": "seq2", "3": "seq3"}
        purge_sec = page1_seconds(page1_data.get("purge_seq1", 30))
        purged = False

        for seq_num, seq_key in seq_keys.items():
            self._progress(f"Sequence {seq_num}...", 10 + int(seq_num) * 20)

            source_selection = page1_data.get(
                f"source_{seq_key}", f"{DEFAULT_SOURCE_CODE:X}: Normal Spark"
            )
            source_code = self._source_code_from_selection(source_selection)
            preburn_ms = page1_ms(page1_data.get(f"preburn_{seq_key}", 2))
            integ_ms = page1_ms(page1_data.get(f"integ_{seq_key}", 3))

            if integ_ms == 0:
                self._progress(f"SEQ{seq_num} skipped (integ=0)", 10 + int(seq_num) * 20)
                continue

            # Manual 5.4: one Ar flush time for the whole analysis. Flush once,
            # before the first active sequence, not before every sequence.
            if not purged:
                if not self.execute_argon_purge(purge_sec):
                    self._progress(f"Argon purge failed in SEQ{seq_num}", 0)
                    return all_results
                purged = True
                time.sleep(0.2)

            if not self.execute_prespark(source_code, preburn_ms):
                self._progress(f"Prespark failed in SEQ{seq_num}", 0)
                return all_results
            time.sleep(0.2)

            seq_elements = [element for element in page3_data if str(element.get("seq", "")) == seq_num]
            if seq_elements:
                all_results.update(self.execute_integration(integ_ms, seq_elements))
            time.sleep(0.2)

            # Post-integration STOP-bit pulse, every sequence.
            if not self.execute_stop_pulse():
                self._progress(f"Post-integration stop-bit pulse failed in SEQ{seq_num}", 0)
                return all_results
            time.sleep(0.2)

        clean_ms = page1_ms(page1_data.get("clean_value", 0))
        self.execute_clean(clean_ms)
        time.sleep(0.2)

        # STOP bit ON (left high) after Clean, before Shutdown.
        if not self.controller.set_stop_bit_on():
            self._progress("Stop-bit ON failed!", 0)
            return all_results
        time.sleep(0.2)

        self.execute_shutdown()

        self._progress("Sequence complete!", 100)
        return all_results
