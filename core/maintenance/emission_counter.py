"""The instrument's burn counters (manual 9.1): AN and TAN.

AN counts the burns since the last waste discharge, TAN all burns since the last
TAN clear. Both are kept in the database, so they survive closing the app.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.exc import SQLAlchemyError

from core.maintenance.models import BurnCounter
from core.persistence.database import SessionLocal

ELECTRODE_LIFE_BURNS = 300  # clean or replace the counter electrode (manual ch. 2)

session_factory = SessionLocal


@dataclass(frozen=True)
class BurnCounts:
    an: int = 0
    tan: int = 0


def _change(update) -> BurnCounts:
    with session_factory() as session:
        row = session.get(BurnCounter, 1)
        if row is None:
            row = BurnCounter(id=1, an=0, tan=0)
            session.add(row)
        update(row)
        session.commit()
        return BurnCounts(row.an, row.tan)


def read_counts() -> BurnCounts:
    with session_factory() as session:
        row = session.get(BurnCounter, 1)
        return BurnCounts(row.an, row.tan) if row else BurnCounts()


def count_burn() -> None:
    """Add one burn. A database problem must never cost the measurement itself."""
    def add(row):
        # The database adds, so two pages can never overwrite each other's burn.
        row.an = BurnCounter.an + 1 if row.an else 1
        row.tan = BurnCounter.tan + 1 if row.tan else 1

    try:
        _change(add)
    except SQLAlchemyError as error:
        print(f"[COUNTER] Burn not counted: {error}", flush=True)


def reset_an() -> BurnCounts:
    """After a waste discharge (manual 11.1)."""
    return _change(lambda row: setattr(row, "an", 0))


def clear_tan() -> BurnCounts:
    """TAN clear (manual 11.7), after the counter electrode was renewed."""
    return _change(lambda row: setattr(row, "tan", 0))
