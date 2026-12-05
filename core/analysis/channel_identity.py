"""Stable identity helpers for analytical rows and hardware channels."""

from __future__ import annotations

from typing import Iterable


def analytical_row_number(entry: dict, fallback_index: int = 0) -> int:
    """Return the persisted AR number, falling back to its row position."""
    try:
        value = int(entry.get("ar_no", 0))
    except (AttributeError, TypeError, ValueError):
        value = 0

    return value if value > 0 else fallback_index + 1


def channel_result_key(entry: dict, fallback_index: int = 0) -> str:
    """Return the unique software key for one analytical row.

    AR identifies the analytical result. ITG remains the physical channel
    selector and is deliberately not used as the result dictionary key.
    """
    try:
        explicit_ar = int(entry.get("ar_no", 0))
    except (AttributeError, TypeError, ValueError):
        explicit_ar = 0

    if explicit_ar > 0:
        return f"AR:{explicit_ar}"

    return channel_display_name(entry, fallback_index)


def channel_display_name(entry: dict, fallback_index: int = 0) -> str:
    """Return the user-facing label for one analytical row."""
    name = str(entry.get("name", "")).strip()
    element = str(entry.get("ele", "")).strip()
    if name:
        return name
    if element:
        return element

    try:
        itg = int(entry.get("itg", 0))
    except (AttributeError, TypeError, ValueError):
        itg = 0

    return f"ITG{itg}" if itg > 0 else f"Channel {fallback_index + 1}"


def channel_labels(rows: Iterable[dict] | None) -> list[dict]:
    """[{"ar_no": n, "label": name}] for each analytical row, in Page 3 order."""
    labels = []
    for index, entry in enumerate(normalized_channel_rows(rows)):
        label = channel_display_name(entry, index)
        if label:
            labels.append({"ar_no": int(entry["ar_no"]), "label": label})
    return labels


def channel_keys(rows: Iterable[dict] | None) -> list[dict]:
    """[{"ar_no", "label", "key"}] with a key that is unique within the group.

    The key is the label itself when that name belongs to one channel, otherwise
    "<label>#<AR>" (a channel skip uses one NAME on two rows). Chemical contents,
    measured intensities and working curves are filed under this key, so the two
    rows of a channel skip never share one record.
    """
    channels = channel_labels(rows)
    counts: dict[str, int] = {}
    for channel in channels:
        folded = channel["label"].strip().upper()
        counts[folded] = counts.get(folded, 0) + 1
    result = []
    for channel in channels:
        shared = counts[channel["label"].strip().upper()] > 1
        key = f"{channel['label']}#{channel['ar_no']}" if shared else channel["label"]
        result.append({**channel, "key": key})
    return result


def normalized_channel_rows(rows: Iterable[dict] | None) -> list[dict]:
    """Copy channel rows and add backward-compatible explicit AR numbers."""
    normalized = []
    for index, entry in enumerate(rows or []):
        if not isinstance(entry, dict):
            continue
        row = dict(entry)
        row["ar_no"] = analytical_row_number(row, index)
        normalized.append(row)
    return normalized
