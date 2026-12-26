import csv
from dataclasses import dataclass
from typing import List, Tuple


@dataclass
class SensorSpec:
    part_number: str
    brand: str
    thread_size: str          # e.g., M8, M12, M18, M30
    mounting: str             # Flush / Non-Flush
    sensing_dist_mm: float
    output_type: str          # PNP / NPN
    logic: str                # NO / NC
    wire_type: str            # 3-wire / 2-wire
    v_min: float
    v_max: float
    connection: str           # Cable / M12 Connector
    ip_rating: str
    switching_freq_hz: int
    approx_price_inr: int


def load_database(csv_path: str) -> List[SensorSpec]:
    sensors = []
    with open(csv_path, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            sensors.append(
                SensorSpec(
                    part_number=row["part_number"].strip(),
                    brand=row["brand"].strip(),
                    thread_size=row["thread_size"].strip().upper(),
                    mounting=row["mounting"].strip(),
                    sensing_dist_mm=float(row["sensing_dist_mm"]),
                    output_type=row["output_type"].strip().upper(),
                    logic=row["logic"].strip().upper(),
                    wire_type=row["wire_type"].strip().lower(),
                    v_min=float(row["v_min"]),
                    v_max=float(row["v_max"]),
                    connection=row["connection"].strip(),
                    ip_rating=row["ip_rating"].strip().upper(),
                    switching_freq_hz=int(row["switching_freq_hz"]),
                    approx_price_inr=int(row["approx_price_inr"]),
                )
            )
    return sensors


def find_drop_in_matches(
    db: List[SensorSpec],
    thread_size: str,
    output_type: str,
    logic: str,
    wire_type: str,
    operating_voltage: float,
    sensing_dist_mm: float,
    mounting: str,
    connection: str = "Cable",
    min_freq_hz: int = 300,
) -> List[Tuple[SensorSpec, int, List[str]]]:
    """
    Runs deterministic HARD filters (100% electrical/mechanical compatibility)
    followed by SOFT filters (penalties + engineering warnings).
    """
    matches = []

    for s in db:
        # --- HARD FILTERS (Must match 100% to prevent PLC/machine damage) ---
        if s.thread_size != thread_size.upper():
            continue
        if s.output_type != output_type.upper():
            continue
        if s.logic != logic.upper():
            continue
        if s.wire_type != wire_type.lower():
            continue
        if not (s.v_min <= operating_voltage <= s.v_max):
            continue

        # --- SOFT FILTERS (Score starts at 100; deduct & flag warnings) ---
        score = 100
        warnings = []

        # 1. Mounting check
        if s.mounting.lower() != mounting.lower():
            if mounting.lower() == "flush" and s.mounting.lower() == "non-flush":
                score -= 25
                warnings.append("Mounting: Target is Flush, match is Non-Flush (needs metal-free clearance around tip).")
            else:
                score -= 10
                warnings.append("Mounting: Target is Non-Flush, match is Flush (safe, verify mechanical fit).")

        # 2. Sensing distance check
        if s.sensing_dist_mm < sensing_dist_mm:
            score -= 25
            warnings.append(f"Shorter range: {s.sensing_dist_mm}mm vs {sensing_dist_mm}mm required (may miss target).")
        elif s.sensing_dist_mm > sensing_dist_mm:
            diff_ratio = s.sensing_dist_mm / sensing_dist_mm
            if diff_ratio > 1.5:
                score -= 15
                warnings.append(f"Much longer range: {s.sensing_dist_mm}mm vs {sensing_dist_mm}mm (check for nearby metal false-triggers).")
            else:
                score -= 5
                warnings.append(f"Slightly longer range: {s.sensing_dist_mm}mm vs {sensing_dist_mm}mm (usually fine).")

        # 3. Connection type check
        if s.connection.lower() != connection.lower():
            score -= 10
            warnings.append(f"Connection: {s.connection} vs {connection} (requires cable/connector adaptation).")

        # 4. Switching frequency check
        if s.switching_freq_hz < min_freq_hz:
            score -= 15
            warnings.append(f"Lower frequency: {s.switching_freq_hz}Hz vs {min_freq_hz}Hz (verify line speed).")

        matches.append((s, max(score, 0), warnings))

    # Sort by highest match score first, then lowest price
    matches.sort(key=lambda x: (-x[1], x[0].approx_price_inr))
    return matches


def print_results(query_label: str, matches: List[Tuple[SensorSpec, int, List[str]]]):
    print("\n" + "=" * 72)
    print(f"PARTMATCH INDIA | DROP-IN RESULTS FOR: {query_label}")
    print("=" * 72)

    if not matches:
        print("No 100% electrically safe drop-in matches found in current database.")
        return

    for rank, (s, score, warnings) in enumerate(matches, start=1):
        badge = "EXACT DROP-IN" if score == 100 else ("GOOD MATCH" if score >= 80 else "VERIFY CAREFULLY")
        print(f"\n#{rank}  {s.brand} {s.part_number}  |  Score: {score}/100 [{badge}]  |  ~INR {s.approx_price_inr}")
        print(f"    Specs: {s.thread_size}, {s.mounting}, {s.sensing_dist_mm}mm, {s.output_type} {s.logic}, "
              f"{s.wire_type}, {s.v_min}-{s.v_max}V DC, {s.connection}, {s.switching_freq_hz}Hz")
        if warnings:
            for w in warnings:
                print(f"    [!] {w}")
        else:
            print("    [OK] All hard and soft parameters match.")

    print("\n" + "-" * 72)
    print("Disclaimer: Recommended technical equivalent. Verify mechanical clearance")
    print("and switching frequency before final installation.")
    print("=" * 72 + "\n")


if __name__ == "__main__":
    db = load_database("sensors_db.csv")

    # Demo Query: Imported Omron E2E-X5ME1 (M18, Flush, 5mm, NPN, NO, 3-wire, 24V DC, Cable)
    results = find_drop_in_matches(
        db=db,
        thread_size="M18",
        output_type="NPN",
        logic="NO",
        wire_type="3-wire",
        operating_voltage=24.0,
        sensing_dist_mm=5.0,
        mounting="Flush",
        connection="Cable",
        min_freq_hz=400,
    )

    print_results("Imported Omron E2E-X5ME1 (M18, Flush, 5mm, NPN-NO, 24V, Cable)", results)
