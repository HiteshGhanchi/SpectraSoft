"""Result formatting for Page 8 (manual 5.11): FIG., DECI. and MAGN."""

from __future__ import annotations


def _int(value, default: int = 0) -> int:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def format_result(value, fig=0, deci=0, magn=0) -> str:
    """Format one content the way the manual's table does.

    displayed = value x 10^MAGN. FIG is the number of digits without the
    decimal point (1 to 6). With FIG > 0, DECI = 0 gives an integer and a
    value with more digits than FIG shows as "*" x FIG. With FIG = 0 the value
    is shown floating.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0.0
    fig, deci, magn = _int(fig), _int(deci), _int(magn)
    displayed = number * (10 ** magn)

    if fig <= 0:
        if deci > 0:
            return f"{displayed:.{deci}f}"
        return f"{displayed:.6g}"

    text = f"{displayed:.{max(deci, 0)}f}"
    integer_part = text.lstrip("-").split(".")[0].lstrip("0")
    if len(integer_part) + max(deci, 0) > fig:
        return "*" * fig
    return text


def display_problems(rows) -> list[str]:
    """Rule violations of Page 8 rows (dicts with ar_no, name, order, fig, deci)."""
    problems = []
    for index, row in enumerate(rows):
        label = f"AR {row.get('ar_no') or index + 1}"
        order, fig, deci = (_int(row.get(k)) for k in ("order", "fig", "deci"))
        if order < 0:
            problems.append(f"{label}: ORDER cannot be negative.")
        if not 0 <= fig <= 6:
            problems.append(f"{label}: FIG. must be 0 to 6.")
        elif fig == 0 and deci != 0:
            problems.append(f"{label}: DECI. must be 0 when FIG. is 0.")
        elif deci < 0 or (fig and deci > fig):
            problems.append(f"{label}: DECI. cannot be negative or larger than FIG.")
    for first, second in zip(rows, rows[1:]):
        name = str(first.get("name", "")).strip().upper()
        if name and name == str(second.get("name", "")).strip().upper():
            if _int(first.get("order")) != _int(second.get("order")):
                problems.append(
                    f"{first.get('name')}: both rows of a channel skip need the same ORDER."
                )
    return problems
