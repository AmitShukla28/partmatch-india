from dataclasses import dataclass
import math
import re
from pathlib import Path
from typing import Optional

import pandas as pd

DEFAULT_DB_PATH = str(Path(__file__).resolve().parent / "sensors_db.csv")

VALID_THREADS = ("M8", "M12", "M18", "M30")
VALID_MOUNTINGS = ("Flush", "Non-Flush")
VALID_OUTPUTS = ("NPN", "PNP")
VALID_LOGICS = ("NO", "NC")
VALID_WIRINGS = ("3-wire", "2-wire")
VALID_CONNECTIONS = ("Cable", "M12 Connector")
VALID_TIERS = ("Drop_In", "Imported_OEM")

REQUIRED_BASE_COLUMNS = (
    "part_number",
    "brand",
    "thread_size",
    "mounting",
    "sensing_dist_mm",
    "output_type",
    "logic",
    "connection",
)


@dataclass
class Sensor:
    part_number: str
    brand: str
    thread_size: str
    mounting: str
    sensing_dist_mm: float
    output_type: str
    logic: str
    wire_type: str
    v_min: float
    v_max: float
    connection: str
    ip_rating: str
    switching_freq_hz: int
    body_length_mm: int
    housing_material: str
    part_tier: str
    approx_price_inr: int
    lead_time_days: int
    savings_inr: int = 0
    savings_pct: float = 0.0
    days_saved: int = 0
    baseline_price_inr: Optional[int] = None
    baseline_lead_days: Optional[int] = None
    baseline_source: str = "none"  # "exact_part" | "category_median" | "thread_median" | "none"
    baseline_label: str = ""


def _is_valid_number(value) -> bool:
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
        fval = float(value)
        return math.isfinite(fval)
    except (TypeError, ValueError):
        return False


def _safe_float(value, default: Optional[float] = 0.0) -> Optional[float]:
    if not _is_valid_number(value):
        return default
    return float(value)


def _safe_int(value, default: Optional[int] = 0) -> Optional[int]:
    fval = _safe_float(value, default=None)
    if fval is None:
        return default
    return int(round(fval))


def _resolve_schema_cols(df: pd.DataFrame) -> tuple[str, str, str]:
    """Normalize column name differences between older and newer CSV schemas."""
    wire_col = "wiring" if "wiring" in df.columns else "wire_type"
    vmin_col = "voltage_min" if "voltage_min" in df.columns else "v_min"
    vmax_col = "voltage_max" if "voltage_max" in df.columns else "v_max"
    return wire_col, vmin_col, vmax_col


def _parse_ip_rating(ip_str: str) -> Optional[tuple[int, int]]:
    match = re.search(r"IP\s*(\d)(\d)", str(ip_str or "").upper())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def load_database(csv_path: str = DEFAULT_DB_PATH) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df.columns = [c.strip() for c in df.columns]
    for col in df.select_dtypes(include=["object", "string"]).columns:
        df[col] = df[col].apply(lambda v: v.strip() if isinstance(v, str) else v)
    return df


def _get_col(row: pd.Series, *names, default=None):
    for name in names:
        if name in row and pd.notna(row[name]):
            return row[name]
    return default


def _row_to_sensor(row: pd.Series) -> Sensor:
    return Sensor(
        part_number=str(row["part_number"]).strip(),
        brand=str(row["brand"]).strip(),
        thread_size=str(row["thread_size"]).strip(),
        mounting=str(row["mounting"]).strip(),
        sensing_dist_mm=_safe_float(row["sensing_dist_mm"], default=0.0) or 0.0,
        output_type=str(row["output_type"]).strip(),
        logic=str(row["logic"]).strip(),
        wire_type=str(_get_col(row, "wiring", "wire_type", default="3-wire")).strip(),
        v_min=_safe_float(_get_col(row, "voltage_min", "v_min"), default=10.0) or 10.0,
        v_max=_safe_float(_get_col(row, "voltage_max", "v_max"), default=30.0) or 30.0,
        connection=str(row["connection"]).strip(),
        ip_rating=str(_get_col(row, "ip_rating", default="IP67")).strip(),
        switching_freq_hz=_safe_int(_get_col(row, "switching_freq_hz"), default=400) or 400,
        body_length_mm=_safe_int(_get_col(row, "body_length_mm"), default=50) or 50,
        housing_material=str(_get_col(row, "housing_material", default="Nickel-Plated Brass")).strip(),
        part_tier=str(_get_col(row, "part_tier", default="Drop_In")).strip(),
        approx_price_inr=_safe_int(_get_col(row, "approx_price_inr"), default=0) or 0,
        lead_time_days=_safe_int(_get_col(row, "lead_time_days"), default=2) or 2,
    )


def find_known_part(
    db: pd.DataFrame,
    query: str,
    thread_size: Optional[str] = None,
) -> Optional[Sensor]:
    """
    Look up a sensor by exact part number or safe word-boundary substring match
    (e.g. "Omron E2E-X5ME1-M1" -> E2E-X5ME1-M1, without false-matching IFS204 inside IFS2040).
    """
    if not query or db.empty or "part_number" not in db.columns:
        return None

    query_upper = query.strip().upper()
    if not query_upper:
        return None

    subset = db
    if thread_size and "thread_size" in db.columns:
        scoped = db[db["thread_size"].astype(str).str.upper() == thread_size.strip().upper()]
        if not scoped.empty:
            subset = scoped

    # 1. Exact part_number match
    exact_hit = subset[subset["part_number"].astype(str).str.upper() == query_upper]
    if not exact_hit.empty:
        return _row_to_sensor(exact_hit.iloc[0])

    # 2. Boundary-safe longest substring match (e.g. "Omron E2E-X5ME1-M1")
    matched_rows = []
    for _, row in subset.iterrows():
        pn = str(row["part_number"]).strip().upper()
        if not pn:
            continue
        pattern = rf"(?<![A-Z0-9]){re.escape(pn)}(?![A-Z0-9])"
        if re.search(pattern, query_upper):
            matched_rows.append((len(pn), row))

    if matched_rows:
        matched_rows.sort(key=lambda item: -item[0])
        return _row_to_sensor(matched_rows[0][1])

    # 3. Also check "Brand PartNumber" prefix/exact without strict thread_size if nothing hit
    if thread_size is not None:
        return find_known_part(db, query, thread_size=None)

    return None


def suggest_known_parts(db: pd.DataFrame, limit: int = 100) -> list[str]:
    """Return formatted 'Brand PartNumber' strings for quick UI selection."""
    if db.empty or "part_number" not in db.columns:
        return []
    ordered = db.copy()
    if "part_tier" in ordered.columns:
        ordered["_tier_rank"] = ordered["part_tier"].map({"Imported_OEM": 0, "Drop_In": 1}).fillna(2)
        ordered = ordered.sort_values(["_tier_rank", "thread_size", "brand", "part_number"])
    labels = [f"{r['brand']} {r['part_number']}" for _, r in ordered.head(limit).iterrows()]
    return labels


def _resolve_baseline(
    db: pd.DataFrame,
    thread_size: str,
    output_type: str,
    logic: str,
    failed_part: str,
) -> tuple[Optional[float], Optional[int], str, str, Optional[Sensor]]:
    """
    Determine reference OEM price/lead-time and reference sensor object:
    1. Exact / boundary-safe part_number hit in db
    2. Imported_OEM median for same (thread_size, output_type, logic)
    3. Imported_OEM median for same thread_size
    """
    ref_sensor = find_known_part(db, failed_part, thread_size=thread_size) if failed_part else None
    if ref_sensor is not None:
        b_price = float(ref_sensor.approx_price_inr) if ref_sensor.approx_price_inr > 0 else None
        b_lead = ref_sensor.lead_time_days if ref_sensor.lead_time_days > 0 else None
        if b_price is not None:
            return b_price, b_lead, "exact_part", f"vs. {ref_sensor.brand} {ref_sensor.part_number}", ref_sensor

    if "part_tier" not in db.columns:
        return None, None, "none", "", ref_sensor

    t_up = thread_size.strip().upper()
    o_up = output_type.strip().upper()
    l_up = logic.strip().upper()

    oem_same_thread = db[
        (db["part_tier"] == "Imported_OEM")
        & (db["thread_size"].astype(str).str.upper() == t_up)
    ]

    oem_same_cat = oem_same_thread[
        (oem_same_thread["output_type"].astype(str).str.upper() == o_up)
        & (oem_same_thread["logic"].astype(str).str.upper() == l_up)
    ]

    def _median_valid(series: pd.Series) -> Optional[float]:
        nums = pd.to_numeric(series, errors="coerce").dropna()
        if nums.empty:
            return None
        val = float(nums.median())
        return val if math.isfinite(val) and val > 0 else None

    if not oem_same_cat.empty:
        price_med = _median_valid(oem_same_cat["approx_price_inr"]) if "approx_price_inr" in oem_same_cat.columns else None
        lead_med = _safe_int(
            _median_valid(oem_same_cat["lead_time_days"]) if "lead_time_days" in oem_same_cat.columns else None,
            default=None,
        )
        if price_med is not None:
            return price_med, lead_med, "category_median", f"vs. {t_up} {o_up} {l_up} OEM median", ref_sensor

    if not oem_same_thread.empty:
        price_med = _median_valid(oem_same_thread["approx_price_inr"]) if "approx_price_inr" in oem_same_thread.columns else None
        lead_med = _safe_int(
            _median_valid(oem_same_thread["lead_time_days"]) if "lead_time_days" in oem_same_thread.columns else None,
            default=None,
        )
        if price_med is not None:
            return price_med, lead_med, "thread_median", f"vs. {t_up} OEM median (est.)", ref_sensor

    return None, None, "none", "", ref_sensor


def diagnose_no_matches(
    db: pd.DataFrame,
    thread_size: str,
    output_type: str,
    logic: str,
    wire_type: str,
    operating_voltage: float,
    drop_in_only: bool = True,
) -> list[str]:
    """Explain step-by-step which filter eliminated all candidate sensors."""
    if db.empty:
        return ["The sensor database is empty."]

    wire_col, vmin_col, vmax_col = _resolve_schema_cols(db)
    steps: list[tuple[str, pd.DataFrame]] = []
    cur = db.copy()

    if drop_in_only and "part_tier" in cur.columns:
        nxt = cur[cur["part_tier"] == "Drop_In"]
        steps.append(("Drop-In tier filter", nxt))
        cur = nxt

    checks = [
        (f"thread size '{thread_size}'", lambda d: d[d["thread_size"].astype(str).str.upper() == thread_size.strip().upper()]),
        (f"wiring '{wire_type}'", lambda d: d[d[wire_col].astype(str).str.lower() == wire_type.strip().lower()]),
        (f"output '{output_type}'", lambda d: d[d["output_type"].astype(str).str.upper() == output_type.strip().upper()]),
        (f"logic '{logic}'", lambda d: d[d["logic"].astype(str).str.upper() == logic.strip().upper()]),
        (
            f"voltage {operating_voltage:g}V DC",
            lambda d: d[
                (pd.to_numeric(d[vmin_col], errors="coerce") <= float(operating_voltage))
                & (pd.to_numeric(d[vmax_col], errors="coerce") >= float(operating_voltage))
            ],
        ),
    ]

    reasons: list[str] = []
    for label, fn in checks:
        nxt = fn(cur)
        if nxt.empty:
            if cur.empty:
                break
            reasons.append(
                f"No remaining candidates match {label} ({len(cur)} sensor(s) existed before this filter)."
            )
            return reasons
        cur = nxt

    if not reasons and drop_in_only and "part_tier" in db.columns:
        reasons.append("No Drop-In replacements match this combination.")
    return reasons or ["No matching sensors found in the current database."]


def describe_spec_diffs(
    sensor: Sensor,
    mounting: str,
    connection: str,
    sensing_dist_mm: float,
    min_freq_hz: int,
    reference_sensor: Optional[Sensor] = None,
) -> list[str]:
    """Return concise diff pills comparing candidate against requested specs."""
    diffs: list[str] = []
    if sensor.mounting.lower() != mounting.strip().lower():
        diffs.append(f"Mounting: {sensor.mounting} (req: {mounting})")
    if sensor.connection.lower() != connection.strip().lower():
        diffs.append(f"Conn: {sensor.connection} (req: {connection})")
    if float(sensor.sensing_dist_mm) != float(sensing_dist_mm):
        diffs.append(f"Range: {sensor.sensing_dist_mm:g}mm (req: {float(sensing_dist_mm):g}mm)")
    if sensor.switching_freq_hz < int(min_freq_hz):
        diffs.append(f"Freq: {sensor.switching_freq_hz}Hz (req: {int(min_freq_hz)}Hz)")
    if reference_sensor is not None:
        if sensor.body_length_mm - reference_sensor.body_length_mm >= 8:
            diffs.append(f"Length: {sensor.body_length_mm}mm vs {reference_sensor.body_length_mm}mm")
        cand_ip = _parse_ip_rating(sensor.ip_rating)
        ref_ip = _parse_ip_rating(reference_sensor.ip_rating)
        if cand_ip and ref_ip and cand_ip < ref_ip:
            diffs.append(f"IP: {sensor.ip_rating} vs {reference_sensor.ip_rating}")
        if (
            "stainless" in reference_sensor.housing_material.lower()
            and "stainless" not in sensor.housing_material.lower()
        ):
            diffs.append(f"Body: {sensor.housing_material} vs {reference_sensor.housing_material}")
    return diffs


def find_drop_in_matches(
    db: pd.DataFrame,
    thread_size: str,
    output_type: str,
    logic: str,
    wire_type: str,
    operating_voltage: float,
    sensing_dist_mm: float,
    mounting: str,
    connection: str,
    min_freq_hz: int = 400,
    failed_part: str = "",
    drop_in_only: bool = True,
) -> list[tuple[Sensor, int, list[str]]]:
    """
    Match requested sensor specs against sensors_db.csv.
    Filters to Drop_In tier (unless drop_in_only=False), enforces electrical hard rules,
    scores soft compatibility out of 100, and calculates savings and lead-time reduction
    against OEM pricing.
    """
    if db.empty:
        return []

    candidates = db.copy()
    wire_col, vmin_col, vmax_col = _resolve_schema_cols(candidates)

    baseline_price, baseline_lead, baseline_source, baseline_label, ref_sensor = _resolve_baseline(
        db=db,
        thread_size=thread_size,
        output_type=output_type,
        logic=logic,
        failed_part=failed_part,
    )

    # 1. Filter to Drop-In replacements only (when requested)
    if drop_in_only and "part_tier" in candidates.columns:
        candidates = candidates[candidates["part_tier"] == "Drop_In"]

    # Exclude exact failed part when searching OEM-to-OEM alternatives
    if not drop_in_only and ref_sensor is not None:
        candidates = candidates[
            candidates["part_number"].astype(str).str.upper() != ref_sensor.part_number.upper()
        ]

    # 2. HARD RULES (Safety & electrical compatibility - must match strictly)
    vmin_vals = pd.to_numeric(candidates[vmin_col], errors="coerce")
    vmax_vals = pd.to_numeric(candidates[vmax_col], errors="coerce")

    candidates = candidates[
        (candidates["thread_size"].astype(str).str.upper() == thread_size.strip().upper())
        & (candidates["output_type"].astype(str).str.upper() == output_type.strip().upper())
        & (candidates["logic"].astype(str).str.upper() == logic.strip().upper())
        & (candidates[wire_col].astype(str).str.lower() == wire_type.strip().lower())
        & (vmin_vals <= float(operating_voltage))
        & (vmax_vals >= float(operating_voltage))
    ]

    if candidates.empty:
        return []

    # 3. SOFT RULES (Score out of 100 + engineering warnings)
    results: list[tuple[Sensor, int, list[str]]] = []

    for _, row in candidates.iterrows():
        sensor = _row_to_sensor(row)
        score = 100
        warnings: list[str] = []

        # Mounting check (-25 pts)
        if sensor.mounting.lower() != mounting.strip().lower():
            score -= 25
            warnings.append(
                f"Mounting mismatch: candidate is {sensor.mounting} (requested {mounting}). Check metal clearance."
            )

        # Connection check (-20 pts)
        if sensor.connection.lower() != connection.strip().lower():
            score -= 20
            warnings.append(
                f"Connection differs: candidate uses {sensor.connection} (requested {connection})."
            )

        # Sensing distance check (up to -25 pts)
        cand_dist = sensor.sensing_dist_mm
        req_dist = float(sensing_dist_mm)
        if cand_dist == req_dist:
            pass
        elif req_dist < cand_dist <= req_dist * 1.6:
            score -= 5
            warnings.append(
                f"Longer sensing distance ({cand_dist:g} mm vs {req_dist:g} mm). Check adjacent metal for false triggers."
            )
        elif abs(cand_dist - req_dist) <= 1.0:
            score -= 10
            warnings.append(
                f"Slightly different sensing distance ({cand_dist:g} mm vs {req_dist:g} mm)."
            )
        else:
            score -= 25
            warnings.append(
                f"Sensing distance gap ({cand_dist:g} mm vs {req_dist:g} mm). Verify target detection."
            )

        # Switching frequency check (-10 pts)
        if sensor.switching_freq_hz < int(min_freq_hz):
            score -= 10
            warnings.append(
                f"Lower switching frequency ({sensor.switching_freq_hz} Hz vs {int(min_freq_hz)} Hz requested)."
            )

        # Mechanical & environmental checks against known reference part
        if ref_sensor is not None:
            length_diff = sensor.body_length_mm - ref_sensor.body_length_mm
            if length_diff >= 8:
                score -= 5
                warnings.append(
                    f"Longer housing ({sensor.body_length_mm} mm vs {ref_sensor.body_length_mm} mm on OEM). Verify rear clearance."
                )

            cand_ip = _parse_ip_rating(sensor.ip_rating)
            ref_ip = _parse_ip_rating(ref_sensor.ip_rating)
            if cand_ip and ref_ip and cand_ip < ref_ip:
                score -= 10
                warnings.append(
                    f"Lower ingress protection ({sensor.ip_rating} vs {ref_sensor.ip_rating} on OEM). Verify washdown/coolant exposure."
                )

            if (
                "stainless" in ref_sensor.housing_material.lower()
                and "stainless" not in sensor.housing_material.lower()
            ):
                score -= 5
                warnings.append(
                    f"Housing material differs ({sensor.housing_material} vs {ref_sensor.housing_material} on OEM). Verify corrosion resistance."
                )

        score = max(0, score)

        # Commercial savings & lead-time metrics
        if baseline_price is not None and sensor.approx_price_inr > 0:
            savings_inr = int(round(baseline_price - sensor.approx_price_inr))
            savings_pct = round((savings_inr / baseline_price) * 100, 1)
            sensor.baseline_price_inr = int(round(baseline_price))
            sensor.baseline_source = baseline_source
            sensor.baseline_label = baseline_label
        else:
            savings_inr = 0
            savings_pct = 0.0

        if baseline_lead is not None and sensor.lead_time_days > 0:
            days_saved = int(baseline_lead - sensor.lead_time_days)
            sensor.baseline_lead_days = int(baseline_lead)
        else:
            days_saved = 0

        sensor.savings_inr = savings_inr
        sensor.savings_pct = savings_pct
        sensor.days_saved = days_saved

        results.append((sensor, score, warnings))

    # Sort by highest match score, then lowest price, then fastest delivery
    results.sort(key=lambda item: (-item[1], item[0].approx_price_inr, item[0].lead_time_days))
    return results


def validate_database(db: pd.DataFrame) -> list[str]:
    """Check sensors_db.csv for schema, uniqueness, enum, and numeric sanity issues."""
    issues: list[str] = []
    if db.empty:
        return ["Database has 0 rows."]

    for col in REQUIRED_BASE_COLUMNS:
        if col not in db.columns:
            issues.append(f"Missing required column: {col}")
    if issues:
        return issues

    wire_col, vmin_col, vmax_col = _resolve_schema_cols(db)
    for col in (wire_col, vmin_col, vmax_col):
        if col not in db.columns:
            issues.append(f"Missing required column: {col}")

    dups = db["part_number"].astype(str).str.upper()
    dup_vals = sorted(set(dups[dups.duplicated()].tolist()))
    if dup_vals:
        issues.append(f"Duplicate part_number(s): {', '.join(dup_vals)}")

    enum_checks = [
        ("thread_size", VALID_THREADS),
        ("mounting", VALID_MOUNTINGS),
        ("output_type", VALID_OUTPUTS),
        ("logic", VALID_LOGICS),
        ("connection", VALID_CONNECTIONS),
    ]
    if wire_col in db.columns:
        enum_checks.append((wire_col, VALID_WIRINGS))
    if "part_tier" in db.columns:
        enum_checks.append(("part_tier", VALID_TIERS))

    for col, allowed in enum_checks:
        invalid = sorted(set(db[col].dropna().astype(str)) - set(allowed))
        if invalid:
            issues.append(f"Invalid value(s) in '{col}': {', '.join(invalid)}")

    for idx, row in db.iterrows():
        line = idx + 2  # 1-indexed header + row
        pn = row.get("part_number", f"row {line}")
        vmin = _safe_float(row.get(vmin_col), default=None)
        vmax = _safe_float(row.get(vmax_col), default=None)
        if vmin is None or vmax is None or vmin <= 0 or vmin > vmax:
            issues.append(f"{pn} (line {line}): invalid voltage range ({vmin}–{vmax})")
        dist = _safe_float(row.get("sensing_dist_mm"), default=None)
        if dist is None or dist <= 0:
            issues.append(f"{pn} (line {line}): invalid sensing_dist_mm ({dist})")
        if "approx_price_inr" in db.columns:
            price = _safe_float(row.get("approx_price_inr"), default=None)
            if price is None or price <= 0:
                issues.append(f"{pn} (line {line}): invalid approx_price_inr ({price})")
        if "lead_time_days" in db.columns:
            lead = _safe_int(row.get("lead_time_days"), default=None)
            if lead is None or lead <= 0:
                issues.append(f"{pn} (line {line}): invalid lead_time_days ({lead})")

    return issues
