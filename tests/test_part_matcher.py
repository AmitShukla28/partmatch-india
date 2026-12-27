import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from part_matcher import (
    DEFAULT_DB_PATH,
    describe_spec_diffs,
    diagnose_no_matches,
    find_drop_in_matches,
    find_known_part,
    load_database,
    suggest_known_parts,
    validate_database,
)


@pytest.fixture
def db():
    return load_database(DEFAULT_DB_PATH)


def test_sensors_db_is_valid(db):
    issues = validate_database(db)
    assert issues == [], f"Database validation issues: {issues}"


def test_find_known_part_exact_and_boundary_safe(db):
    # Matches exact part inside a longer brand+model string
    hit = find_known_part(db, "Omron E2E-X5ME1-M1")
    assert hit is not None
    assert hit.part_number == "E2E-X5ME1-M1"
    assert hit.connection == "M12 Connector"
    assert hit.switching_freq_hz == 600

    # Must NOT false-match IFS204 inside IFS2040
    assert find_known_part(db, "IFM IFS2040") is None


def test_suggest_known_parts_prioritizes_oem(db):
    suggestions = suggest_known_parts(db)
    assert len(suggestions) == len(db)
    assert any("E2E-X5ME1-M1" in s for s in suggestions[:15])


def test_exact_baseline_and_sorting(db):
    matches = find_drop_in_matches(
        db=db,
        thread_size="M18",
        output_type="NPN",
        logic="NO",
        wire_type="3-wire",
        operating_voltage=24.0,
        sensing_dist_mm=5.0,
        mounting="Flush",
        connection="M12 Connector",
        min_freq_hz=600,
        failed_part="Omron E2E-X5ME1-M1",
    )
    assert len(matches) >= 1
    # Top result should be sorted by (-score, approx_price_inr, lead_time_days)
    keys = [(-sc, s.approx_price_inr, s.lead_time_days) for s, sc, _ in matches]
    assert keys == sorted(keys)
    # Exact OEM baseline should be used
    top_sensor, _, _ = matches[0]
    assert top_sensor.baseline_source == "exact_part"
    assert top_sensor.baseline_price_inr == 3500
    assert top_sensor.savings_inr == 3500 - top_sensor.approx_price_inr


def test_voltage_hard_rule_blocks_out_of_range(db):
    matches = find_drop_in_matches(
        db=db,
        thread_size="M18",
        output_type="PNP",
        logic="NO",
        wire_type="3-wire",
        operating_voltage=5.0,
        sensing_dist_mm=8.0,
        mounting="Flush",
        connection="M12 Connector",
        min_freq_hz=400,
    )
    assert matches == []


def test_zero_match_diagnosis_for_2wire(db):
    reasons = diagnose_no_matches(
        db=db,
        thread_size="M18",
        output_type="PNP",
        logic="NO",
        wire_type="2-wire",
        operating_voltage=24.0,
    )
    assert len(reasons) == 1
    assert "2-wire" in reasons[0]


def test_oem_fallback_excludes_failed_part(db):
    # Search with a known M12 OEM PNP NO sensor and drop_in_only=False
    matches = find_drop_in_matches(
        db=db,
        thread_size="M12",
        output_type="PNP",
        logic="NO",
        wire_type="3-wire",
        operating_voltage=24.0,
        sensing_dist_mm=4.0,
        mounting="Flush",
        connection="M12 Connector",
        min_freq_hz=400,
        failed_part="IFM IFS204",
        drop_in_only=False,
    )
    part_numbers = [s.part_number for s, _, _ in matches]
    assert "IFS204" not in part_numbers
    assert len(matches) > 0


def test_ip_housing_and_body_length_warnings():
    custom_db = pd.DataFrame(
        [
            {
                "part_number": "OEM-SS-IP68",
                "brand": "IFM",
                "thread_size": "M18",
                "mounting": "Flush",
                "sensing_dist_mm": 8.0,
                "output_type": "PNP",
                "logic": "NO",
                "wiring": "3-wire",
                "voltage_min": 10,
                "voltage_max": 30,
                "connection": "M12 Connector",
                "ip_rating": "IP68",
                "switching_freq_hz": 500,
                "body_length_mm": 50,
                "housing_material": "Stainless Steel",
                "part_tier": "Imported_OEM",
                "approx_price_inr": 5000,
                "lead_time_days": 21,
            },
            {
                "part_number": "DROP-BRASS-LONG",
                "brand": "Autonics",
                "thread_size": "M18",
                "mounting": "Flush",
                "sensing_dist_mm": 8.0,
                "output_type": "PNP",
                "logic": "NO",
                "wiring": "3-wire",
                "voltage_min": 10,
                "voltage_max": 30,
                "connection": "M12 Connector",
                "ip_rating": "IP67",
                "switching_freq_hz": 500,
                "body_length_mm": 62,
                "housing_material": "Nickel-Plated Brass",
                "part_tier": "Drop_In",
                "approx_price_inr": 1000,
                "lead_time_days": 2,
            },
        ]
    )
    matches = find_drop_in_matches(
        db=custom_db,
        thread_size="M18",
        output_type="PNP",
        logic="NO",
        wire_type="3-wire",
        operating_voltage=24.0,
        sensing_dist_mm=8.0,
        mounting="Flush",
        connection="M12 Connector",
        min_freq_hz=500,
        failed_part="OEM-SS-IP68",
    )
    assert len(matches) == 1
    sensor, score, warnings = matches[0]
    assert score == 80  # -5 length, -10 IP, -5 housing material
    joined = " ".join(warnings)
    assert "housing" in joined.lower()
    assert "ingress protection" in joined.lower()
    assert "material" in joined.lower()

    ref = find_known_part(custom_db, "OEM-SS-IP68")
    diffs = describe_spec_diffs(sensor, "Flush", "M12 Connector", 8.0, 500, ref)
    assert len(diffs) == 3


def test_nan_prices_do_not_crash():
    custom_db = pd.DataFrame(
        [
            {
                "part_number": "OEM-NAN",
                "brand": "Omron",
                "thread_size": "M12",
                "mounting": "Flush",
                "sensing_dist_mm": 4.0,
                "output_type": "PNP",
                "logic": "NO",
                "wiring": "3-wire",
                "voltage_min": 10,
                "voltage_max": 30,
                "connection": "Cable",
                "ip_rating": "IP67",
                "switching_freq_hz": 500,
                "body_length_mm": 50,
                "housing_material": "Nickel-Plated Brass",
                "part_tier": "Imported_OEM",
                "approx_price_inr": float("nan"),
                "lead_time_days": float("nan"),
            },
            {
                "part_number": "DROP-OK",
                "brand": "Selec",
                "thread_size": "M12",
                "mounting": "Flush",
                "sensing_dist_mm": 4.0,
                "output_type": "PNP",
                "logic": "NO",
                "wiring": "3-wire",
                "voltage_min": 10,
                "voltage_max": 30,
                "connection": "Cable",
                "ip_rating": "IP67",
                "switching_freq_hz": 500,
                "body_length_mm": 50,
                "housing_material": "Nickel-Plated Brass",
                "part_tier": "Drop_In",
                "approx_price_inr": 700,
                "lead_time_days": 2,
            },
        ]
    )
    matches = find_drop_in_matches(
        db=custom_db,
        thread_size="M12",
        output_type="PNP",
        logic="NO",
        wire_type="3-wire",
        operating_voltage=24.0,
        sensing_dist_mm=4.0,
        mounting="Flush",
        connection="Cable",
        min_freq_hz=500,
        failed_part="OEM-NAN",
    )
    assert len(matches) == 1
    sensor, score, _ = matches[0]
    assert score == 100
    assert sensor.savings_inr == 0
    assert sensor.baseline_source == "none"


def test_validate_database_catches_errors():
    bad_db = pd.DataFrame(
        [
            {
                "part_number": "DUP-1",
                "brand": "X",
                "thread_size": "M16",
                "mounting": "Flush",
                "sensing_dist_mm": 4.0,
                "output_type": "PNP",
                "logic": "NO",
                "wiring": "3-wire",
                "voltage_min": 30,
                "voltage_max": 10,
                "connection": "Cable",
                "approx_price_inr": -100,
                "lead_time_days": 0,
            },
            {
                "part_number": "dup-1",
                "brand": "X",
                "thread_size": "M12",
                "mounting": "Flush",
                "sensing_dist_mm": 4.0,
                "output_type": "PNP",
                "logic": "NO",
                "wiring": "3-wire",
                "voltage_min": 10,
                "voltage_max": 30,
                "connection": "Cable",
                "approx_price_inr": 500,
                "lead_time_days": 2,
            },
        ]
    )
    issues = validate_database(bad_db)
    assert any("Duplicate" in i for i in issues)
    assert any("M16" in i for i in issues)
    assert any("voltage range" in i for i in issues)
    assert any("approx_price_inr" in i for i in issues)
    assert any("lead_time_days" in i for i in issues)
