"""Domain services for instrument attenuator adjustment."""

from dataclasses import dataclass
import time

from import_data.constants import (
    ADC_MAX_VALUE,
    ADC_OVERFLOW_RATIO,
    ATT_ADJUSTMENT_TARGET_MAX,
    ATT_ADJUSTMENT_TARGET_MIN,
    ATTENUATOR_MAX_VALUE,
    ATTENUATOR_MIN_VALUE,
)
from core.hardware.page1_timing import page1_ms, page1_seconds
from core.hardware.sequence_engine import SequenceEngine
from core.persistence.models import AnalyticalGroup


# Manual section 6 reference table, shown to the operator as guidance only.
# The group's own Page 1 already fixes the spark and integration time, so the
# software never needs to know which emission unit is installed.
ADJUSTMENT_GUIDE = (
    ("HPSG-300", "x2", "6-7", "4 s"),
    ("HVS", "x5", "4-5", "15 s"),
)


@dataclass(frozen=True)
class AdjustmentReading:
    timestamp: float
    itg_no: int
    att_value: int
    intensity: float


class AdjustmentHistory:
    """In-memory readings and the points where the operator changed ATT."""

    def __init__(self):
        self.readings: list[AdjustmentReading] = []
        self.att_markers: list[tuple[float, int]] = []

    def add(self, timestamp: float, att_value: int, intensity: float) -> AdjustmentReading:
        value = validate_att_value(att_value)
        reading = AdjustmentReading(timestamp, 0, value, float(intensity))
        if not self.readings or self.readings[-1].att_value != value:
            self.att_markers.append((timestamp, value))
        self.readings.append(reading)
        return reading


def is_in_target(intensity: float) -> bool:
    """Manual section 6: adjust to an intensity of 0.5-0.6."""
    return ATT_ADJUSTMENT_TARGET_MIN <= intensity <= ATT_ADJUSTMENT_TARGET_MAX


def classify_intensity(intensity: float) -> tuple[str, str]:
    """(state, text) for one reading: overflow, high, target or low."""
    if intensity >= ADC_OVERFLOW_RATIO:
        return "overflow", f"Overflow ({ADC_OVERFLOW_RATIO} or more)"
    if intensity > ATT_ADJUSTMENT_TARGET_MAX:
        return "high", "Above target"
    if intensity >= ATT_ADJUSTMENT_TARGET_MIN:
        return "target", "In target"
    return "low", "Below target"


def group_integration_ms(group_condition: dict, seq) -> int:
    """Integration time Page 1 sets for one sequence, in milliseconds.

    Page 1 stores it in units of 0.1 s (manual 5.4); see page1_timing.
    """
    value = page1_ms((group_condition or {}).get(f"integ_seq{seq}", 0))
    if value <= 0:
        raise ValueError(
            f"Page 1 has no integration time for SEQ {seq}. "
            "Set it on Page 1 before adjusting this channel."
        )
    return value


# Phase names, in the order one reading goes through them.
PHASE_SET_ATT = "Setting ATT"
PHASE_RESET = "Reset"
PHASE_PURGE = "Argon purge"
PHASE_PREBURN = "Pre-burn"
PHASE_INTEGRATE = "Integrating"
PHASE_READ = "Reading"


def plan_phases(group_condition: dict, channel: dict) -> list[tuple[str, int]]:
    """(phase, estimated ms) for one reading, for the progress display only.

    Purge, pre-burn and integration come from Page 1. The short steps and the
    one-second port pulses are nominal estimates, so the total is approximate.
    """
    condition = group_condition or {}
    seq = str(channel["seq"])
    return [
        (PHASE_SET_ATT, 500),
        (PHASE_RESET, 1500),
        (PHASE_PURGE, page1_ms(condition.get("purge_seq1", 0))),
        (PHASE_PREBURN, page1_ms(condition.get(f"preburn_seq{seq}", 0)) + 1000),
        (PHASE_INTEGRATE, page1_ms(condition.get(f"integ_seq{seq}", 0)) + 1000),
        (PHASE_READ, 500),
    ]


def validate_att_value(att_value: int) -> int:
    """Return a validated ATT value in the inclusive 0-63 range."""
    try:
        value = int(att_value)
    except (TypeError, ValueError) as exc:
        raise ValueError("ATT must be an integer between 0 and 63") from exc
    if not ATTENUATOR_MIN_VALUE <= value <= ATTENUATOR_MAX_VALUE:
        raise ValueError("ATT must be an integer between 0 and 63")
    return value


def validate_adjustment_channel(channel: dict) -> tuple[bool, str]:
    """Validate the selected ITG/channel before hardware work begins."""
    try:
        itg_no = int(channel.get("itg"))
    except (AttributeError, TypeError, ValueError):
        return False, "A valid ITG channel is required."
    if itg_no <= 0:
        return False, "A valid ITG channel is required."
    if not str(channel.get("ele", "")).strip():
        return False, "An analytical element is required."
    if str(channel.get("seq", "")).strip() not in {"1", "2", "3"}:
        return False, "A valid SEQ (1, 2, or 3) is required."
    return True, ""


def update_group_att_rows(page_data: dict, element: dict, att_value: int) -> dict:
    """Replace or append one selected channel's ATT row without losing others."""
    value = validate_att_value(att_value)
    try:
        itg_no = int(element.get("itg_no", element.get("itg")))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("A valid ITG channel is required") from exc

    rows = list((page_data or {}).get("rows", []))
    replacement = {
        "itg_no": itg_no,
        "element": str(element.get("element", element.get("ele", ""))),
        "wavelength": str(element.get("wavelength", "")),
        "att_value": value,
    }
    replaced = False
    updated_rows = []
    for row in rows:
        try:
            row_itg = int(row.get("itg_no"))
        except (AttributeError, TypeError, ValueError):
            row_itg = None
        if row_itg == itg_no:
            updated_rows.append(replacement)
            replaced = True
        else:
            updated_rows.append(dict(row))
    if not replaced:
        updated_rows.append(replacement)
    return {"rows": updated_rows}


def save_group_att(session, group_id: int, element: dict, att_value: int) -> None:
    """Persist one accepted ATT value under an Analytical Group."""
    group = session.get(AnalyticalGroup, group_id)
    if group is None:
        raise ValueError(f"Analytical Group {group_id} does not exist")
    group.page_02_attenuator = update_group_att_rows(
        group.page_02_attenuator or {}, element, att_value
    )
    session.commit()


class AttenuatorAdjustmentRunner:
    """Execute one adjustment measurement through semantic controller methods."""

    def __init__(self, controller):
        self.controller = controller

    def measure_once(
        self,
        group_condition: dict,
        channel: dict,
        att_value: int,
        on_phase=None,
    ) -> AdjustmentReading:
        valid, message = validate_adjustment_channel(channel)
        if not valid:
            raise ValueError(message)
        value = validate_att_value(att_value)
        itg_no = int(channel["itg"])
        element_name = str(channel["ele"])
        seq = str(channel["seq"])
        integration_ms = group_integration_ms(group_condition, seq)

        def phase(name):
            if on_phase is not None:
                on_phase(name)

        try:
            phase(PHASE_SET_ATT)
            if not self.controller.set_attenuator(itg_no, value):
                raise RuntimeError("Unable to set the attenuator")
            phase(PHASE_RESET)
            if not self.controller.reset():
                raise RuntimeError("Instrument reset failed")

            purge_sec = page1_seconds(group_condition.get("purge_seq1", 0))
            source_selection = group_condition.get(f"source_seq{seq}", "9: Normal Spark")
            source_code = SequenceEngine._source_code_from_selection(source_selection)
            preburn_ms = page1_ms(group_condition.get(f"preburn_seq{seq}", 0))

            phase(PHASE_PURGE)
            if not self.controller.argon_purge(purge_sec):
                raise RuntimeError("Argon purge failed")
            phase(PHASE_PREBURN)
            if not self.controller.prespark(source_code, preburn_ms):
                raise RuntimeError("Prespark failed")

            phase(PHASE_INTEGRATE)
            results = self.controller.integrate(
                integration_ms,
                [{"itg": itg_no, "ele": element_name}],
            )
            phase(PHASE_READ)
            raw_value = results.get(element_name)
            if raw_value is None:
                raise RuntimeError("No intensity was returned for the selected channel")

            return AdjustmentReading(
                timestamp=time.time(),
                itg_no=itg_no,
                att_value=value,
                intensity=float(raw_value) / ADC_MAX_VALUE,
            )
        except Exception:
            self.shutdown()
            raise

    def shutdown(self) -> None:
        """Put the instrument in standby, ignoring cleanup return values."""
        try:
            self.controller.shutdown()
        except Exception:
            pass
