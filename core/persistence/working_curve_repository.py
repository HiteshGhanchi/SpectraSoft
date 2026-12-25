"""Repository and migration helpers for normalized working-curve data."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func

from core.persistence.models import (
    AnalyticalGroup,
    WorkingCurve,
    WorkingCurveCoefficient,
    WorkingCurveMeasurement,
    WorkingStandard,
    WorkingStandardValue,
)


def _key(value) -> str:
    return str(value or "").strip().upper()


def list_standards(session, group_id: int) -> list[WorkingStandard]:
    return (
        session.query(WorkingStandard)
        .filter(WorkingStandard.analytical_group_id == group_id)
        .order_by(WorkingStandard.sample_name)
        .all()
    )


def upsert_standard(
    session, group_id: int, sample_name: str, values: dict
) -> WorkingStandard:
    sample = _key(sample_name)
    if not sample:
        raise ValueError("Working-curve standard name is required")

    standard = (
        session.query(WorkingStandard)
        .filter_by(analytical_group_id=group_id, sample_name=sample)
        .one_or_none()
    )
    if standard is None:
        standard = WorkingStandard(analytical_group_id=group_id, sample_name=sample)
        session.add(standard)
        session.flush()

    normalized_values = {
        _key(element): float(value)
        for element, value in (values or {}).items()
        if _key(element)
    }
    existing = {value.element_key: value for value in standard.values}
    for element, value in normalized_values.items():
        row = existing.get(element)
        if row is None:
            standard.values.append(
                WorkingStandardValue(element_key=element, known_value=value)
            )
        else:
            row.known_value = value

    session.commit()
    session.refresh(standard)
    return standard


def sync_standards(session, group_id: int, entries: list[dict]) -> list[WorkingStandard]:
    """Make the registered standards exactly match the editor contents.

    An entry may carry "previous", the name it was registered under. The manual
    (7.1 Note 3) keeps name, contents and measured intensity of a sample as one
    record, so a renamed standard keeps its intensities and FLAG marks, and a
    deleted one takes them with it. Everything is saved together or not at all.
    """
    desired = {}
    for entry in entries or []:
        sample = _key(entry.get("sample"))
        if sample:
            desired[sample] = (_key(entry.get("previous")), entry.get("values") or {})

    existing = {
        standard.sample_name: standard
        for standard in list_standards(session, group_id)
    }
    # Which registered record each entry continues; renames choose first.
    records = {}
    for sample, (previous, _values) in desired.items():
        if previous in existing:
            records[sample] = existing[previous]
    claimed = {standard.id for standard in records.values()}
    for sample in desired:
        if sample not in records and sample in existing:
            if existing[sample].id not in claimed:
                records[sample] = existing[sample]
                claimed.add(existing[sample].id)

    deleted = {name for name, std in existing.items() if std.id not in claimed}
    renamed = {
        std.sample_name: sample
        for sample, std in records.items()
        if std.sample_name != sample
    }

    try:
        for name in deleted:
            session.delete(existing[name])
        # Temporary names first, so two standards can swap names.
        for old in renamed:
            existing[old].sample_name = f"~RENAMING~{existing[old].id}"
        session.flush()

        # SQLite reuses the id of a deleted standard: intensities left behind
        # would be taken over by the next standard that is registered.
        kept_ids = [standard.id for standard in records.values()]
        session.query(WorkingCurveMeasurement).filter(
            WorkingCurveMeasurement.analytical_group_id == group_id,
            WorkingCurveMeasurement.standard_id.notin_(kept_ids),
        ).delete(synchronize_session=False)

        for sample, (_previous, values) in desired.items():
            standard = records.get(sample)
            if standard is None:
                standard = WorkingStandard(
                    analytical_group_id=group_id, sample_name=sample
                )
                session.add(standard)
            standard.sample_name = sample
            _set_standard_values(standard, values)

        _move_group_samples(session.get(AnalyticalGroup, group_id), renamed, deleted)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return list_standards(session, group_id)


def _set_standard_values(standard: WorkingStandard, values: dict) -> None:
    wanted = {_key(element): float(v) for element, v in values.items() if _key(element)}
    for row in list(standard.values):
        if row.element_key in wanted:
            row.known_value = wanted.pop(row.element_key)
        else:
            standard.values.remove(row)
    for element, value in wanted.items():
        standard.values.append(
            WorkingStandardValue(element_key=element, known_value=value)
        )


def _move_group_samples(group, renamed: dict, deleted: set) -> None:
    """Rename or drop samples in the group's Job 7 records and FLAG marks."""
    from sqlalchemy.orm.attributes import flag_modified

    data = group.page_05_wc_measurements if group else None
    if not isinstance(data, dict) or not (renamed or deleted):
        return
    data = dict(data)

    measurements = data.get("measurements")
    if isinstance(measurements, list):
        data["measurements"] = [
            {**entry, "sample": renamed.get(_key(entry.get("sample")), entry.get("sample"))}
            for entry in measurements
            if _key(entry.get("sample")) not in deleted
        ]

    flags = data.get("flags")
    if isinstance(flags, dict):
        moved = {}
        for element, samples in flags.items():
            kept = {
                renamed.get(_key(sample), sample): mark
                for sample, mark in (samples if isinstance(samples, dict) else {}).items()
                if _key(sample) not in deleted
            }
            if kept:
                moved[element] = kept
        data["flags"] = moved

    group.page_05_wc_measurements = data
    flag_modified(group, "page_05_wc_measurements")


def _get_standard(session, group_id: int, sample_name: str) -> WorkingStandard:
    sample = _key(sample_name)
    standard = (
        session.query(WorkingStandard)
        .filter_by(analytical_group_id=group_id, sample_name=sample)
        .one_or_none()
    )
    if standard is None:
        standard = upsert_standard(session, group_id, sample, {})
    return standard


def upsert_measurement(
    session,
    group_id: int,
    sample_name: str,
    intensities: dict,
    burn_count: int,
) -> list[WorkingCurveMeasurement]:
    """Store the latest Job 7 corrected intensity for each standard element."""
    standard = _get_standard(session, group_id, sample_name)
    existing = {
        row.element_key: row
        for row in session.query(WorkingCurveMeasurement)
        .filter_by(standard_id=standard.id)
        .all()
    }
    updated_rows = []
    for element, value in (intensities or {}).items():
        element_key = _key(element)
        if not element_key:
            continue
        row = existing.get(element_key)
        if row is None:
            row = WorkingCurveMeasurement(
                analytical_group_id=group_id,
                standard_id=standard.id,
                element_key=element_key,
            )
            session.add(row)
        row.corrected_intensity = float(value)
        row.burn_count = int(burn_count)
        row.measured_at = datetime.now(timezone.utc)
        updated_rows.append(row)

    session.commit()
    return updated_rows


def create_curve_version(
    session,
    group_id: int,
    element: str,
    curve_type: str,
    coefficients: dict,
    fit_stats: dict,
    source_point_count: int,
    name: str | None = None,
) -> WorkingCurve:
    element_key = _key(element)
    if not element_key:
        raise ValueError("Working-curve element is required")
    curve = WorkingCurve(
        analytical_group_id=group_id,
        element_key=element_key,
        name=name or f"{element_key} {curve_type} curve",
        curve_type=str(curve_type).strip().lower(),
        status="inactive",
        point_count=int(source_point_count),
        r2=fit_stats.get("r2"),
        rmse=fit_stats.get("rmse"),
    )
    curve.coefficients.append(
        WorkingCurveCoefficient(
            a=float(coefficients.get("a", 0.0)),
            b=float(coefficients.get("b", 0.0)),
            c=float(coefficients.get("c", 1.0)),
            d=float(coefficients.get("d", 0.0)),
        )
    )
    session.add(curve)
    session.commit()
    session.refresh(curve)
    return curve


def activate_curve(session, curve_id: int) -> WorkingCurve:
    curve = session.get(WorkingCurve, curve_id)
    if curve is None:
        raise ValueError(f"Working curve {curve_id} does not exist")
    (
        session.query(WorkingCurve)
        .filter(
            WorkingCurve.analytical_group_id == curve.analytical_group_id,
            func.upper(WorkingCurve.element_key) == curve.element_key.upper(),
            WorkingCurve.id != curve.id,
            WorkingCurve.status == "active",
        )
        .update({"status": "inactive"}, synchronize_session=False)
    )
    curve.status = "active"
    curve.retired_at = None
    session.commit()
    session.refresh(curve)
    return curve


def retire_curve(session, curve_id: int) -> WorkingCurve:
    curve = session.get(WorkingCurve, curve_id)
    if curve is None:
        raise ValueError(f"Working curve {curve_id} does not exist")
    curve.status = "retired"
    curve.retired_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(curve)
    return curve


def update_active_curve_coefficients(
    session, group_id: int, element: str, coefficients: dict
) -> WorkingCurve | None:
    curve = (
        session.query(WorkingCurve)
        .filter_by(
            analytical_group_id=group_id,
            element_key=_key(element),
            status="active",
        )
        .first()
    )
    if curve is None or not curve.coefficients:
        return None
    coefficient = curve.coefficients[0]
    coefficient.a = float(coefficients.get("a", coefficient.a))
    coefficient.b = float(coefficients.get("b", coefficient.b))
    coefficient.c = float(coefficients.get("c", coefficient.c))
    coefficient.d = float(coefficients.get("d", coefficient.d))
    session.commit()
    session.refresh(curve)
    return curve


def get_active_coefficients(session, group_id: int, element: str) -> dict | None:
    curve = (
        session.query(WorkingCurve)
        .filter(
            WorkingCurve.analytical_group_id == group_id,
            func.upper(WorkingCurve.element_key) == _key(element),
            WorkingCurve.status == "active",
        )
        .order_by(WorkingCurve.created_at.desc(), WorkingCurve.id.desc())
        .first()
    )
    if curve is None or not curve.coefficients:
        return None
    coefficient = curve.coefficients[0]
    return {
        "curve_id": curve.id,
        "curve_type": curve.curve_type,
        "name": curve.name,
        "r2": curve.r2,
        "rmse": curve.rmse,
        "point_count": curve.point_count,
        "coefficients": {
            "a": coefficient.a,
            "b": coefficient.b,
            "c": coefficient.c,
            "d": coefficient.d,
        },
    }


def list_curves(session, group_id: int, element: str | None = None) -> list[WorkingCurve]:
    query = session.query(WorkingCurve).filter(WorkingCurve.analytical_group_id == group_id)
    if element:
        query = query.filter(func.upper(WorkingCurve.element_key) == _key(element))
    return query.order_by(WorkingCurve.element_key, WorkingCurve.created_at.desc()).all()


def _legacy_curve_type(row: dict) -> str:
    try:
        if float(row.get("a", 0)) != 0:
            return "cubic"
        if float(row.get("b", 0)) != 0:
            return "quadratic"
    except (TypeError, ValueError):
        pass
    return "linear"


def migrate_working_curve_json(session) -> dict:
    """Import legacy group JSON into normalized records once."""
    counts = {"standards": 0, "measurements": 0, "curves": 0}
    for group in session.query(AnalyticalGroup).all():
        standards_data = group.page_05_chemical_standards or {}
        for entry in standards_data.get("standards", []) if isinstance(standards_data, dict) else []:
            sample = _key(entry.get("sample"))
            if not sample:
                continue
            exists = (
                session.query(WorkingStandard)
                .filter_by(analytical_group_id=group.id, sample_name=sample)
                .one_or_none()
            )
            if exists is None:
                upsert_standard(session, group.id, sample, entry.get("values", {}))
                counts["standards"] += 1

        measurements_data = group.page_05_wc_measurements or {}
        for entry in measurements_data.get("measurements", []) if isinstance(measurements_data, dict) else []:
            sample = _key(entry.get("sample"))
            if not sample:
                continue
            standard = _get_standard(session, group.id, sample)
            existing = (
                session.query(WorkingCurveMeasurement)
                .filter_by(standard_id=standard.id)
                .count()
            )
            if existing == 0:
                upsert_measurement(
                    session,
                    group.id,
                    sample,
                    entry.get("intensities", {}),
                    entry.get("burns", 0),
                )
                counts["measurements"] += 1

        page5 = group.page_05_wc or {}
        legacy_rows = page5.get("coefficients", []) if isinstance(page5, dict) else []
        for row in legacy_rows if isinstance(legacy_rows, list) else []:
            element = _key(row.get("element") or row.get("name") or row.get("ele"))
            if not element:
                continue
            existing = (
                session.query(WorkingCurve)
                .filter_by(analytical_group_id=group.id, element_key=element)
                .count()
            )
            if existing:
                continue
            curve = create_curve_version(
                session,
                group.id,
                element,
                _legacy_curve_type(row),
                row,
                {},
                0,
                name="Imported Page 5",
            )
            activate_curve(session, curve.id)
            counts["curves"] += 1

    return counts


def load_point_flags(session, group_id: int) -> dict:
    """{element key: {SAMPLE: FLAG mark}} for the standards of this group."""
    from core.analysis.working_curve_service import normalize_flag

    group = session.get(AnalyticalGroup, group_id)
    data = group.page_05_wc_measurements if group else None
    stored = data.get("flags", {}) if isinstance(data, dict) else {}
    flags = {}
    for element, samples in (stored if isinstance(stored, dict) else {}).items():
        if not isinstance(samples, dict):
            continue
        for sample, mark in samples.items():
            mark = normalize_flag(mark)
            if mark:
                flags.setdefault(_key(element), {})[_key(sample)] = mark
    return flags


def save_point_flag(session, group_id: int, element: str, sample: str, mark: str) -> None:
    """Keep one standard's FLAG mark for one element; a blank mark removes it."""
    from sqlalchemy.orm.attributes import flag_modified

    from core.analysis.working_curve_service import normalize_flag

    group = session.get(AnalyticalGroup, group_id)
    if group is None:
        raise ValueError(f"Analytical group {group_id} does not exist")
    data = group.page_05_wc_measurements
    data = dict(data) if isinstance(data, dict) else {}
    flags = data.get("flags")
    flags = {k: dict(v) for k, v in flags.items()} if isinstance(flags, dict) else {}

    element_key, sample_key = _key(element), _key(sample)
    mark = normalize_flag(mark)
    samples = flags.setdefault(element_key, {})
    if mark:
        samples[sample_key] = mark
    else:
        samples.pop(sample_key, None)
    if not samples:
        flags.pop(element_key, None)

    data["flags"] = flags
    group.page_05_wc_measurements = data
    flag_modified(group, "page_05_wc_measurements")
    session.commit()
