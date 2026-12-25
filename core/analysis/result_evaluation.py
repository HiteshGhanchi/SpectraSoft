"""Product-limit (manual 5.14) and repeated-burn R-control (5.15) evaluation."""

from __future__ import annotations

import math


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _numbers(values) -> list[float]:
    return [n for n in map(_number, values or []) if n is not None]


def _row(table: dict, element) -> dict:
    return table.get(element) or table.get(str(element).strip().upper()) or {}


def evaluate_element_flags(concentrations: dict, specifications: dict) -> dict:
    """H, L, Tr or OK for each average; specifications belong to one product."""
    flags = {}
    for element, value in concentrations.items():
        number = _number(value)
        if number is None:
            flags[element] = "WARN"
            continue
        spec = _row(specifications, element)
        lower, upper, trace = (_number(spec.get(k)) for k in ("lower", "upper", "trace"))
        if trace is not None and number <= trace:
            flags[element] = "Tr"
        elif upper is not None and number > upper:
            flags[element] = "H"
        elif lower is not None and number < lower:
            flags[element] = "L"
        else:
            flags[element] = "OK"
    return flags


def evaluate_r_control(burns_by_element: dict, settings: dict) -> dict:
    """R when max - min of the burns is above A*C0^2 + B*C0 + C, else OK.

    An element without a registered control value (none, or A, B and C all 0) is
    not checked.
    """
    flags = {}
    for element, burns in burns_by_element.items():
        values = _numbers(burns)
        setting = _row(settings, element)
        a, b, c = (_number(setting.get(k)) or 0.0 for k in ("a", "b", "c"))
        if len(values) < 2 or not (a or b or c):
            flags[element] = "OK"
            continue
        mean = sum(values) / len(values)
        allowed = max(0.0, a * mean * mean + b * mean + c)
        # The tolerance keeps a width that equals the limit from failing on rounding.
        width = max(values) - min(values)
        flags[element] = "R" if width > allowed + 1e-12 * max(1.0, abs(mean)) else "OK"
    return flags


def closest_pair(values) -> list[float]:
    """The two values with the least variance (manual 8.7); fewer stay as they are."""
    ordered = sorted(_numbers(values))
    if len(ordered) <= 2:
        return ordered
    index = min(range(len(ordered) - 1), key=lambda i: ordered[i + 1] - ordered[i])
    return ordered[index:index + 2]


def result_flags(averages: dict, burns: list, specifications: dict,
                 r_control: dict, best_two: bool = False) -> dict:
    """The marks of a multi-burn result: "OK", or for example "H", "R" or "H R".

    Limits are checked on the average, R control on the burns that make it (the
    closest two in the three-time analysis).
    """
    limits = evaluate_element_flags(averages, specifications or {})
    used = {}
    for element in averages:
        values = [burn.get(element) for burn in burns if isinstance(burn, dict)]
        used[element] = closest_pair(values) if best_two else values
    spread = evaluate_r_control(used, r_control or {})
    return {
        element: " ".join(m for m in (limits[element], spread[element]) if m != "OK") or "OK"
        for element in averages
    }


def mark_average(text: str, flag: str) -> str:
    """The AVE text with its marks: "0.50 H"; a trace is written as Tr."""
    marks = [m for m in str(flag or "").split() if m in ("H", "L", "Tr", "R")]
    if "Tr" in marks:
        marks.remove("Tr")
        text = "Tr"
    return " ".join([text, *marks])
