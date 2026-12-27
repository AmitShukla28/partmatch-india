from dataclasses import dataclass
import pandas as pd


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


def load_database(csv_path: str = "sensors_db.csv") -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df.columns = [c.strip() for c in df.columns]
    return df


def _get_col(row: pd.Series, *names, default=None):
    for name in names:
        if name in row and pd.notna(row[name]):
            return row[name]
    return default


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
    Filters to Drop_In tier, enforces electrical hard rules, scores soft compatibility out of 100,
    and calculates savings and lead-time reduction against OEM pricing.
    """
    candidates = db.copy()

    # Normalize column name differences between older/newer CSV schemas
    wire_col = "wiring" if "wiring" in candidates.columns else "wire_type"
    vmin_col = "voltage_min" if "voltage_min" in candidates.columns else "v_min"
    vmax_col = "voltage_max" if "voltage_max" in candidates.columns else "v_max"

    # Determine OEM baseline (exact part match if found, else median OEM for same thread size)
    baseline_price = None
    baseline_lead = None
    query_part = failed_part.strip().upper() if failed_part else ""

    if query_part:
        # Match either exact part_number or part_number contained in failed_part (e.g. "Omron E2E-X5ME1-M1")
        exact_hit = db[db["part_number"].str.upper() == query_part]
        if exact_hit.empty:
            exact_hit = db[db["part_number"].apply(lambda p: str(p).upper() in query_part)]
        if not exact_hit.empty:
            baseline_price = float(exact_hit.iloc[0].get("approx_price_inr", 0)) or None
            baseline_lead = int(exact_hit.iloc[0].get("lead_time_days", 0)) or None

    if baseline_price is None and "part_tier" in db.columns:
        oem_same_size = db[
            (db["part_tier"] == "Imported_OEM")
            & (db["thread_size"].str.upper() == thread_size.strip().upper())
        ]
        if not oem_same_size.empty:
            baseline_price = float(oem_same_size["approx_price_inr"].median())
            baseline_lead = int(oem_same_size["lead_time_days"].median())

    # 1. Filter to Drop-In replacements only
    if drop_in_only and "part_tier" in candidates.columns:
        candidates = candidates[candidates["part_tier"] == "Drop_In"]

    # 2. HARD RULES (Safety & electrical compatibility - must match strictly)
    candidates = candidates[
        (candidates["thread_size"].str.upper() == thread_size.strip().upper())
        & (candidates["output_type"].str.upper() == output_type.strip().upper())
        & (candidates["logic"].str.upper() == logic.strip().upper())
        & (candidates[wire_col].str.lower() == wire_type.strip().lower())
        & (candidates[vmin_col] <= float(operating_voltage))
        & (candidates[vmax_col] >= float(operating_voltage))
    ]

    if candidates.empty:
        return []

    # 3. SOFT RULES (Score out of 100 + engineering warnings)
    results: list[tuple[Sensor, int, list[str]]] = []

    for _, row in candidates.iterrows():
        score = 100
        warnings: list[str] = []

        # Mounting check (-25 pts)
        row_mount = str(row["mounting"]).strip()
        if row_mount.lower() != mounting.strip().lower():
            score -= 25
            warnings.append(
                f"Mounting mismatch: candidate is {row_mount} (requested {mounting}). Check metal clearance."
            )

        # Connection check (-20 pts)
        row_conn = str(row["connection"]).strip()
        if row_conn.lower() != connection.strip().lower():
            score -= 20
            warnings.append(
                f"Connection differs: candidate uses {row_conn} (requested {connection})."
            )

        # Sensing distance check (up to -25 pts)
        cand_dist = float(row["sensing_dist_mm"])
        req_dist = float(sensing_dist_mm)
        if cand_dist == req_dist:
            pass
        elif req_dist < cand_dist <= req_dist * 1.6:
            score -= 5
            warnings.append(
                f"Longer sensing distance ({cand_dist} mm vs {req_dist} mm). Adjust mounting gap if needed."
            )
        elif abs(cand_dist - req_dist) <= 1.0:
            score -= 10
            warnings.append(
                f"Slightly different sensing distance ({cand_dist} mm vs {req_dist} mm)."
            )
        else:
            score -= 25
            warnings.append(
                f"Sensing distance gap ({cand_dist} mm vs {req_dist} mm). Verify target detection."
            )

        # Switching frequency check (-10 pts)
        cand_freq = int(_get_col(row, "switching_freq_hz", default=400))
        if cand_freq < int(min_freq_hz):
            score -= 10
            warnings.append(
                f"Lower switching frequency ({cand_freq} Hz vs {min_freq_hz} Hz requested)."
            )

        score = max(0, score)

        # Commercial savings & lead-time metrics
        price_inr = int(_get_col(row, "approx_price_inr", default=0))
        lead_days = int(_get_col(row, "lead_time_days", default=2))
        savings_inr = int(round(baseline_price - price_inr)) if baseline_price else 0
        savings_pct = round((savings_inr / baseline_price) * 100, 1) if baseline_price else 0.0
        days_saved = int(baseline_lead - lead_days) if baseline_lead else 0

        sensor = Sensor(
            part_number=str(row["part_number"]),
            brand=str(row["brand"]),
            thread_size=str(row["thread_size"]),
            mounting=row_mount,
            sensing_dist_mm=cand_dist,
            output_type=str(row["output_type"]),
            logic=str(row["logic"]),
            wire_type=str(_get_col(row, "wiring", "wire_type", default="3-wire")),
            v_min=float(_get_col(row, "voltage_min", "v_min", default=10.0)),
            v_max=float(_get_col(row, "voltage_max", "v_max", default=30.0)),
            connection=row_conn,
            ip_rating=str(_get_col(row, "ip_rating", default="IP67")),
            switching_freq_hz=cand_freq,
            body_length_mm=int(_get_col(row, "body_length_mm", default=50)),
            housing_material=str(_get_col(row, "housing_material", default="Nickel-Plated Brass")),
            part_tier=str(_get_col(row, "part_tier", default="Drop_In")),
            approx_price_inr=price_inr,
            lead_time_days=lead_days,
            savings_inr=savings_inr,
            savings_pct=savings_pct,
            days_saved=days_saved,
        )
        results.append((sensor, score, warnings))

    # Sort by highest match score, then lowest price
    results.sort(key=lambda item: (-item[1], item[0].approx_price_inr))
    return results
