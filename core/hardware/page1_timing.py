"""Page 1 (Analytical condition) times, as the manual defines them.

Manual 5.4, Figure 5: every time on the Analytical Condition screen (Ar flush,
preburn, integration, cleaning) is entered in units of 0.1 second. These
helpers are the single place that turns a stored Page 1 value into real time,
so the burn sequence and ATT adjustment cannot disagree.
"""

PAGE1_TIME_UNIT_SECONDS = 0.1
PAGE1_TIME_UNIT_LABEL = "x0.1 sec"


def page1_seconds(value) -> float:
    """Seconds for a stored Page 1 value; blank or invalid counts as 0."""
    try:
        units = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return max(units, 0.0) * PAGE1_TIME_UNIT_SECONDS


def page1_ms(value) -> int:
    """Milliseconds for a stored Page 1 value; blank or invalid counts as 0."""
    return int(round(page1_seconds(value) * 1000))
