"""Create and delete an analytical group together with everything it owns."""

from __future__ import annotations

from sqlalchemy import delete, select

from core.persistence.database import Base
from core.persistence.models import AnalysisResult, AnalyticalGroup


def _delete_owned_rows(session, group_id: int) -> None:
    """Delete the rows of every table that belongs to one group.

    The tables are found through their foreign keys, so a table added later is
    covered too: first the rows that hang on a group table (the contents of a
    standard, the coefficients of a curve), then the group tables themselves.
    """
    groups = AnalyticalGroup.__table__
    # sorted_tables lists a table after the ones it refers to.
    for table in reversed(Base.metadata.sorted_tables):
        owner = [k.parent for k in table.foreign_keys if k.column.table is groups]
        if owner:
            session.execute(delete(table).where(owner[0] == group_id))
            continue
        for key in table.foreign_keys:
            parent = key.column.table
            for link in parent.foreign_keys:
                if link.column.table is groups:
                    owned = select(key.column).where(link.parent == group_id)
                    session.execute(delete(table).where(key.parent.in_(owned)))


def create_group(session, name: str) -> AnalyticalGroup:
    """Add an empty group.

    SQLite gives a new group the id of a deleted one, and older versions left the
    rows of a deleted group behind, so anything under the new id is cleared first.
    """
    try:
        group = AnalyticalGroup(name=name, display_order=0)
        session.add(group)
        session.flush()
        _delete_owned_rows(session, group.id)
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(group)
    return group


def delete_group(session, group_id: int) -> None:
    """Delete a group and all its data, together or not at all."""
    try:
        _delete_owned_rows(session, group_id)
        session.execute(
            delete(AnalyticalGroup).where(AnalyticalGroup.id == group_id)
        )
        session.commit()
    except Exception:
        session.rollback()
        raise


def count_results(session, group_id: int) -> int:
    """Number of filed Job X / Job Y results of a group."""
    return session.query(AnalysisResult).filter_by(analytical_group_id=group_id).count()
