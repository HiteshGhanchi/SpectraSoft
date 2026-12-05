"""Pure drift-storage and recalibration calculations."""

from __future__ import annotations


DEFAULT_DRIFT_ROW = {
    "h_sample": "",
    "l_sample": "",
    "k_sample": "",
    "h_target": "0.00000",
    "l_target": "0.00000",
    "k_target": "0.00000",
    "alpha": "1.0000",
    "beta": "0.00000",
    "k_coeff": "1.0000",
}


def normalize_drift_row(row: dict | None) -> dict:
    """Return a row with the manual-defined drift defaults filled in."""
    source = dict(row or {})
    normalized = dict(source)
    for key, default in DEFAULT_DRIFT_ROW.items():
        value = str(source.get(key, "")).strip()
        normalized[key] = value or default
    return normalized


def file_target_values(rows: list[dict], sample: str, averages: dict) -> int:
    """File averaged Job 8 values into matching H/L/K target fields."""
    sample_key = str(sample or "").strip().upper()
    if not sample_key or sample_key == "*":
        return 0

    updated = 0
    for row in rows:
        element = str(row.get("name", "")).strip()
        if not element or element not in averages:
            continue

        value = f"{float(averages[element]):.5f}"
        for sample_key_name, target_key in (
            ("h_sample", "h_target"),
            ("l_sample", "l_target"),
            ("k_sample", "k_target"),
        ):
            configured_sample = str(row.get(sample_key_name, "")).strip().upper()
            if configured_sample and configured_sample != "*" and configured_sample == sample_key:
                row[target_key] = value
                updated += 1
    return updated


_ROLE_KEYS = (
    ("h_sample", "h_target"),
    ("l_sample", "l_target"),
    ("k_sample", "k_target"),
)


def _ar_number(row: dict):
    try:
        return int(str(row.get("ar_no", "")).strip())
    except ValueError:
        return None


def rows_matching_sample(rows: list[dict], sample: str, roles=None) -> list[dict]:
    """Page 4 rows whose H, L or K sample name is this sample (never '*').

    roles limits the check to some sample fields, e.g. ("h_sample", "l_sample").
    """
    sample_key = str(sample or "").strip().upper()
    if not sample_key or sample_key == "*":
        return []
    fields = tuple(roles) if roles else tuple(f for f, _ in _ROLE_KEYS)
    matched = []
    for row in rows or []:
        for sample_field in fields:
            if str(row.get(sample_field, "")).strip().upper() == sample_key:
                matched.append(row)
                break
    return matched


def file_target_values_by_ar(rows: list[dict], sample: str, averages_by_ar: dict) -> int:
    """File Job 8 averages into the H/L/K targets of the matching Page 4 rows.

    averages_by_ar is keyed by AR number, so two channels that share a NAME
    (channel skip) each get their own value. Returns the cells updated.
    """
    updated = 0
    for row in rows_matching_sample(rows, sample):
        ar_no = _ar_number(row)
        if ar_no is None or ar_no not in averages_by_ar:
            continue
        value = f"{float(averages_by_ar[ar_no]):.5f}"
        sample_key = str(sample).strip().upper()
        for sample_field, target_field in _ROLE_KEYS:
            if str(row.get(sample_field, "")).strip().upper() == sample_key:
                row[target_field] = value
                updated += 1
    return updated


def target_fill_state(row: dict) -> str:
    """Manual 9.6 note 3: 'red' when H, L and K targets are filed, 'blue' when H
    and L are, otherwise ''. A target counts as filed once it is not 0.

    Internal-standard rows (marked '*') are never filed and have no colour.
    """
    if any(str(row.get(field, "")).strip() == "*" for field, _ in _ROLE_KEYS):
        return ""

    def filed(target_field: str) -> bool:
        try:
            return float(str(row.get(target_field, "")).strip() or 0) != 0.0
        except ValueError:
            return False

    h, l, k = filed("h_target"), filed("l_target"), filed("k_target")
    if h and l and k:
        return "red"
    if h and l:
        return "blue"
    return ""


TWO_POINT_SKIP_REASONS = {
    "not_registered": "no H/L sample registered (or internal standard)",
    "not_measured": "H or L sample not measured yet",
    "no_value": "channel has no measured value",
    "targets_not_filed": "H/L target not filed (run Job 8 first)",
    "equal_intensities": "H and L intensities are equal",
}


def recalibrate_two_point(rows: list[dict], samples: dict) -> dict:
    """Manual 9.4: file alpha and beta for every row whose H and L were measured.

    samples maps an uppercase sample name to {AR number: average intensity}.
    Updated rows get the new alpha and beta, and k is set to 1.0 (manual 9.4
    step 9). Rows that cannot be calculated keep their previous values (note 1).

    Returns {"updated": n, "skipped": {reason: count}, "details": [...]}, where
    each detail has ar_no, name, h_sample, l_sample, i_h, i_l, alpha, beta, status.
    """
    updated = 0
    skipped: dict[str, int] = {}
    details = []

    for row in rows or []:
        ar_no = _ar_number(row)
        name = str(row.get("name", "")).strip()
        h_sample = str(row.get("h_sample", "")).strip().upper()
        l_sample = str(row.get("l_sample", "")).strip().upper()
        detail = {
            "ar_no": ar_no, "name": name, "h_sample": h_sample, "l_sample": l_sample,
            "i_h": None, "i_l": None, "alpha": None, "beta": None, "status": "",
        }

        def skip(reason: str):
            skipped[reason] = skipped.get(reason, 0) + 1
            detail["status"] = reason
            details.append(detail)

        if not h_sample or not l_sample or "*" in (h_sample, l_sample):
            skip("not_registered")
            continue
        if h_sample not in samples or l_sample not in samples:
            skip("not_measured")
            continue
        if ar_no is None or ar_no not in samples[h_sample] or ar_no not in samples[l_sample]:
            skip("no_value")
            continue

        try:
            i_h = float(samples[h_sample][ar_no])
            i_l = float(samples[l_sample][ar_no])
            h_target = float(str(row.get("h_target", "")).strip() or 0)
            l_target = float(str(row.get("l_target", "")).strip() or 0)
        except (TypeError, ValueError):
            skip("targets_not_filed")
            continue
        detail["i_h"], detail["i_l"] = i_h, i_l

        if h_target == 0.0 or l_target == 0.0:
            skip("targets_not_filed")
            continue
        try:
            alpha, beta = calculate_alpha_beta(h_target, l_target, i_h, i_l)
        except ValueError:
            skip("equal_intensities")
            continue

        row["alpha"] = f"{alpha:.4f}"
        row["beta"] = f"{beta:.5f}"
        row["k_coeff"] = "1.0000"
        detail["alpha"], detail["beta"], detail["status"] = alpha, beta, "ok"
        details.append(detail)
        updated += 1

    return {"updated": updated, "skipped": skipped, "details": details}


ONE_POINT_SKIP_REASONS = {
    "not_registered": "no K sample registered (or internal standard)",
    "not_measured": "K sample not measured yet",
    "no_value": "channel has no measured value",
    "targets_not_filed": "K target not filed (run Job 8 first)",
    "corrected_zero": "corrected intensity (alpha x I + beta) is zero",
}


def recalibrate_one_point(rows: list[dict], samples: dict) -> dict:
    """Manual 9.5: file k for every row whose K sample was measured.

    samples maps an uppercase sample name to {AR number: average intensity}.
    k = K Target / (alpha x I + beta), using the alpha and beta already on
    Page 4, which are not changed. Rows that cannot be calculated keep their
    previous k (note 1).

    Returns {"updated": n, "skipped": {reason: count}, "details": [...]}, where
    each detail has ar_no, name, k_sample, i_k, alpha, beta, k, status.
    """
    updated = 0
    skipped: dict[str, int] = {}
    details = []

    for row in rows or []:
        ar_no = _ar_number(row)
        name = str(row.get("name", "")).strip()
        k_sample = str(row.get("k_sample", "")).strip().upper()
        detail = {
            "ar_no": ar_no, "name": name, "k_sample": k_sample,
            "i_k": None, "alpha": None, "beta": None, "k": None, "status": "",
        }

        def skip(reason: str):
            skipped[reason] = skipped.get(reason, 0) + 1
            detail["status"] = reason
            details.append(detail)

        if not k_sample or k_sample == "*":
            skip("not_registered")
            continue
        if k_sample not in samples:
            skip("not_measured")
            continue
        if ar_no is None or ar_no not in samples[k_sample]:
            skip("no_value")
            continue

        try:
            i_k = float(samples[k_sample][ar_no])
            k_target = float(str(row.get("k_target", "")).strip() or 0)
            alpha = float(str(row.get("alpha", "")).strip() or 1)
            beta = float(str(row.get("beta", "")).strip() or 0)
        except (TypeError, ValueError):
            skip("targets_not_filed")
            continue
        detail.update(i_k=i_k, alpha=alpha, beta=beta)

        if k_target == 0.0:
            skip("targets_not_filed")
            continue
        try:
            k_coeff = calculate_k(k_target, i_k, alpha, beta)
        except ValueError:
            skip("corrected_zero")
            continue

        row["k_coeff"] = f"{k_coeff:.4f}"
        detail["k"], detail["status"] = k_coeff, "ok"
        details.append(detail)
        updated += 1

    return {"updated": updated, "skipped": skipped, "details": details}


def calculate_alpha_beta(
    h_target: float,
    l_target: float,
    h_intensity: float,
    l_intensity: float,
) -> tuple[float, float]:
    """Calculate two-point drift correction coefficients."""
    denominator = float(h_intensity) - float(l_intensity)
    if denominator == 0.0:
        raise ValueError("H and L intensities must be different")
    alpha = (float(h_target) - float(l_target)) / denominator
    beta = float(h_target) - (alpha * float(h_intensity))
    return alpha, beta


def calculate_k(
    k_target: float,
    k_intensity: float,
    alpha: float,
    beta: float,
) -> float:
    """Calculate one-point drift scale k."""
    denominator = (float(alpha) * float(k_intensity)) + float(beta)
    if denominator == 0.0:
        raise ValueError("Corrected K intensity must not be zero")
    return float(k_target) / denominator
