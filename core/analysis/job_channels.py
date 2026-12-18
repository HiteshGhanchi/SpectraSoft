"""Channel rows and table columns shared by every analysis job.

One convention for all jobs: a result row is one Page 3 row, identified by its
AR number. The ITG and the element name are filled in automatically (the ELE
comes from Master Elements, like Page 3), and NAME is the report name typed on
Page 3. A channel without a reading stays blank; it is never shown as 0.
"""

from __future__ import annotations

import math
from typing import Iterable, Optional

from core.analysis.channel_identity import (
    channel_display_name,
    channel_result_key,
    normalized_channel_rows,
)

# Leading columns of every job table, before AVE and N=1, N=2, ...
CHANNEL_COLUMNS = ["AR-No.", "ITG", "ELE", "NAME"]

# Decimals for intensity tables (Jobs 2, 3, 5, 6, 7 and 8).
INTENSITY_DECIMALS = 5


def load_master_names(session) -> dict[int, str]:
    """{ITG: element name} from Master Elements; empty if it cannot be read."""
    try:
        from core.persistence.models import MasterElement

        rows = session.query(MasterElement).all()
    except Exception:
        return {}

    names = {}
    for row in rows:
        try:
            itg = int(row.itg_no)
        except (TypeError, ValueError):
            continue
        name = str(row.ele_name or "").strip()
        if name:
            names[itg] = name
    return names


def job_channel_rows(
    page3_rows: Optional[Iterable[dict]],
    master_names: Optional[dict[int, str]] = None,
) -> list[dict]:
    """One dict per Page 3 row, in Page 3 order.

    Keys: ar_no (int), itg (int), ele, name, result_key ("AR:n") and label
    (NAME, else ELE). ELE is the current Master Elements name for the ITG and
    only falls back to the name saved on Page 3 when Master Elements has none.
    """
    names = master_names or {}
    channels = []
    for index, entry in enumerate(normalized_channel_rows(page3_rows)):
        try:
            itg = int(str(entry.get("itg", "")).strip())
        except ValueError:
            continue
        if itg <= 0:
            continue
        ele = names.get(itg) or str(entry.get("ele", "")).strip()
        channels.append({
            "ar_no": int(entry["ar_no"]),
            "itg": itg,
            "ele": ele,
            "name": str(entry.get("name", "")).strip(),
            "result_key": channel_result_key(entry, index),
            "label": channel_display_name(entry, index),
        })
    return channels


def channel_cells(channel: dict) -> list[str]:
    """The four leading cells of a row: AR-No., ITG, ELE, NAME."""
    return [
        str(channel["ar_no"]),
        str(channel.get("itg", "")),
        str(channel.get("ele", "")),
        str(channel.get("name", "")),
    ]


def display_channels(channels: list, display_names: Iterable[str]) -> list[dict]:
    """The channel rows to show, in the Page 8 display order.

    display_names is the ordered list of element names to show. A name that two
    rows share (a channel skip) brings both rows, one after the other.
    """
    shown = []
    seen = set()
    for name in display_names:
        folded = str(name).strip().upper()
        for channel in channels:
            if channel["ar_no"] in seen:
                continue
            if str(channel["label"]).strip().upper() == folded:
                shown.append(channel)
                seen.add(channel["ar_no"])
    return shown


def burn_table_data(channels: list, burns: list):
    """(headers, rows of text) for jobs whose burns are keyed by AR number.

    Used by Jobs 2, 3 and 8: AR-No., ITG, ELE, NAME, AVE, N=1... A channel
    without a reading stays blank and is left out of the average.
    """
    headers = (
        list(CHANNEL_COLUMNS) + ["AVE"]
        + [f"N={i + 1}" for i in range(len(burns))]
    )
    rows = []
    for channel in channels:
        ar_no = channel["ar_no"]
        values = [burn.get(ar_no) for burn in burns]
        rows.append(
            channel_cells(channel)
            + [format_intensity(average(values))]
            + [format_intensity(value) for value in values]
        )
    return headers, rows


def format_intensity(value) -> str:
    """Intensity text with the shared number of decimals; blank when missing."""
    if value is None:
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if not math.isfinite(number):
        return ""
    return f"{number:.{INTENSITY_DECIMALS}f}"


def average(values: Iterable) -> Optional[float]:
    """Mean of the values that exist; None when there is none."""
    present = []
    for value in values:
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            present.append(number)
    return sum(present) / len(present) if present else None
