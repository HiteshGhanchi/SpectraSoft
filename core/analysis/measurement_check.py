"""Checks on a finished measurement before its intensities are used."""

from __future__ import annotations

from typing import Optional

from import_data.constants import ADC_MAX_VALUE, INTERNAL_STANDARD_MIN_SIGNAL
from core.analysis.channel_identity import channel_result_key, normalized_channel_rows


def internal_standard_signal_problem(channel_rows, raw_adc_by_key) -> Optional[str]:
    """Manual 8.4 note 2: AR-No. 1 at 0.02 or less means a measurement error.

    The internal standard is AR-No. 1 (manual 5.6), and a very low signal there
    usually means -HV is off. Only checked when the internal standard method is
    used, i.e. when some row has an ISE reference.
    """
    rows = normalized_channel_rows(channel_rows)
    if not any(_ise_ref(row) > 0 for row in rows):
        return None

    first = next((row for row in rows if row["ar_no"] == 1), None)
    if first is None:
        return None
    value = raw_adc_by_key.get(channel_result_key(first, 0))
    if value is None:
        return None

    signal = float(value) / ADC_MAX_VALUE
    if signal <= INTERNAL_STANDARD_MIN_SIGNAL:
        return (
            f"Measurement Error: the internal standard (AR-No. 1) signal is "
            f"{signal:.3f}, which is {INTERNAL_STANDARD_MIN_SIGNAL} or less. "
            "Check that -HV is on."
        )
    return None


def _ise_ref(row: dict) -> int:
    try:
        return int(row.get("ise_ref", 0) or 0)
    except (TypeError, ValueError):
        return 0
