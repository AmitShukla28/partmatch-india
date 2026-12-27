import base64
import html
import io
import json
import os
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import quote

import pandas as pd
from pydantic import BaseModel, Field
import streamlit as st

from part_matcher import (
    DEFAULT_DB_PATH,
    VALID_CONNECTIONS,
    VALID_LOGICS,
    VALID_MOUNTINGS,
    VALID_OUTPUTS,
    VALID_THREADS,
    VALID_WIRINGS,
    describe_spec_diffs,
    diagnose_no_matches,
    find_drop_in_matches,
    find_known_part,
    load_database,
    suggest_known_parts,
)

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
FAVICON_PATH = ASSETS_DIR / "favicon.png"
LOGO_PATH = ASSETS_DIR / "partmatch_logo.png"

POPULAR_OEM_QUERIES = (
    "Omron E2E-X5ME1-M1",
    "Sick IME12-04BPSZC0S",
    "IFM IGS204",
    "Schneider XS130B3PAL2",
)

# --- PAGE CONFIG ---
st.set_page_config(
    page_title="PartMatch India | Industrial Sensor Cross-Reference",
    page_icon=str(FAVICON_PATH) if FAVICON_PATH.exists() else "PM",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# --- DESIGN SYSTEM CSS ---
st.markdown(
    """
    <style>
    /* Layout container tuned for both desktop procurement & mobile plant floor */
    .block-container {
        padding-top: 4.25rem;
        padding-bottom: 3rem;
        max-width: 920px;
    }

    /* Brand Hero Banner (solid #0F1628 matches logo PNG with zero seam) */
    .pm-hero {
        background-color: #0F1628;
        border: 1px solid #1E293B;
        border-bottom: 3px solid #F97316;
        border-radius: 16px;
        padding: 18px 24px;
        margin-bottom: 1rem;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
        box-shadow: 0 8px 24px rgba(15, 22, 40, 0.14);
    }
    .pm-hero-left {
        display: flex;
        align-items: center;
        gap: 16px;
        min-width: 220px;
    }
    .pm-hero-logo {
        width: 220px;
        max-width: 100%;
        height: auto;
        display: block;
    }
    .pm-hero-title {
        color: #FFFFFF;
        font-size: 1.5rem;
        font-weight: 800;
        letter-spacing: -0.02em;
        margin: 0;
    }
    .pm-hero-right {
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        gap: 8px;
        flex: 1 1 260px;
    }
    .pm-hero-sub {
        color: #CBD5E1;
        font-size: 0.88rem;
        line-height: 1.4;
        text-align: right;
        margin: 0;
    }
    .pm-hero-stats {
        display: flex;
        flex-wrap: wrap;
        justify-content: flex-end;
        gap: 8px;
    }
    .pm-stat-chip {
        background: rgba(255, 255, 255, 0.08);
        border: 1px solid rgba(255, 255, 255, 0.14);
        color: #F1F5F9;
        border-radius: 999px;
        padding: 4px 10px;
        font-size: 0.75rem;
        font-weight: 600;
        white-space: nowrap;
    }
    .pm-stat-chip strong {
        color: #FDBA74;
    }

    /* 3-Step Workflow Stepper */
    .pm-stepper {
        display: grid;
        grid-template-columns: repeat(3, 1fr);
        gap: 8px;
        margin-bottom: 1.15rem;
    }
    .pm-step {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 9px 12px;
        display: flex;
        align-items: center;
        gap: 8px;
        font-size: 0.82rem;
        color: #64748B;
        font-weight: 600;
    }
    .pm-step.active {
        border-color: #F97316;
        background: #FFF7ED;
        color: #0F172A;
    }
    .pm-step.done {
        border-color: #10B981;
        background: #ECFDF5;
        color: #065F46;
    }
    .pm-step-num {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 22px;
        height: 22px;
        border-radius: 999px;
        background: #E2E8F0;
        color: #334155;
        font-size: 0.74rem;
        font-weight: 700;
        flex-shrink: 0;
    }
    .pm-step.active .pm-step-num {
        background: #F97316;
        color: #FFFFFF;
    }
    .pm-step.done .pm-step-num {
        background: #10B981;
        color: #FFFFFF;
    }

    /* Section Header */
    .pm-section-title {
        font-size: 0.78rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        color: #475569;
        margin: 0.6rem 0 0.4rem 0;
        display: flex;
        align-items: center;
        gap: 8px;
    }
    .pm-section-title::after {
        content: "";
        flex: 1;
        height: 1px;
        background: #E2E8F0;
    }

    /* Query Summary Bar */
    .pm-query-bar {
        background: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-left: 4px solid #0F1628;
        border-radius: 10px;
        padding: 10px 14px;
        margin: 0.75rem 0 0.9rem 0;
        font-size: 0.84rem;
        color: #334155;
        line-height: 1.5;
    }
    .pm-query-bar strong {
        color: #0F172A;
    }

    /* Result Card Header */
    .pm-card-header {
        display: flex;
        flex-wrap: wrap;
        align-items: flex-start;
        justify-content: space-between;
        gap: 10px;
        margin-bottom: 0.55rem;
    }
    .pm-card-title-group {
        display: flex;
        flex-direction: column;
        gap: 2px;
    }
    .pm-card-eyebrow {
        font-size: 0.74rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #64748B;
    }
    .pm-card-part {
        font-size: 1.25rem;
        font-weight: 800;
        color: #0F172A;
        font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
        letter-spacing: -0.01em;
    }
    .pm-card-brand {
        font-size: 0.92rem;
        font-weight: 600;
        color: #334155;
    }

    /* Compatibility Badges */
    .pm-badge {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 5px 11px;
        border-radius: 999px;
        font-size: 0.76rem;
        font-weight: 700;
        letter-spacing: 0.02em;
        white-space: nowrap;
    }
    .pm-badge-exact {
        background: #ECFDF5;
        color: #065F46;
        border: 1px solid #10B981;
    }
    .pm-badge-good {
        background: #FFF7ED;
        color: #9A3412;
        border: 1px solid #F97316;
    }
    .pm-badge-verify {
        background: #FEF2F2;
        color: #991B1B;
        border: 1px solid #EF4444;
    }
    .pm-tier-oem {
        background: #EFF6FF;
        color: #1E40AF;
        border: 1px solid #93C5FD;
        border-radius: 999px;
        padding: 2px 8px;
        font-size: 0.72rem;
        font-weight: 700;
        margin-left: 6px;
        vertical-align: middle;
    }

    /* Diff Pills */
    .pm-pills {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin: 0.35rem 0 0.75rem 0;
    }
    .pm-pill-ok {
        display: inline-block;
        background: #ECFDF5;
        color: #065F46;
        border: 1px solid #A7F3D0;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
    }
    .pm-pill-diff {
        display: inline-block;
        background: #FFF7ED;
        color: #C2410C;
        border: 1px solid #FDBA74;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
    }

    /* Metric Tiles */
    .pm-metrics {
        display: grid;
        grid-template-columns: repeat(3, 1fr);
        gap: 10px;
        margin-bottom: 0.55rem;
    }
    .pm-metric {
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 10px 12px;
    }
    .pm-metric-label {
        font-size: 0.72rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: #64748B;
        margin-bottom: 2px;
    }
    .pm-metric-val {
        font-size: 1.15rem;
        font-weight: 800;
        color: #0F172A;
    }
    .pm-metric-sub {
        font-size: 0.74rem;
        font-weight: 600;
        color: #059669;
        margin-top: 2px;
    }
    .pm-metric-sub.muted {
        color: #64748B;
        font-weight: 500;
    }

    /* Order Totals Strip */
    .pm-order-strip {
        background: #F1F5F9;
        border-radius: 8px;
        padding: 8px 12px;
        font-size: 0.82rem;
        color: #334155;
        display: flex;
        flex-wrap: wrap;
        gap: 8px 18px;
        margin-bottom: 0.65rem;
    }
    .pm-order-strip strong {
        color: #0F172A;
    }
    .pm-order-strip .save {
        color: #047857;
        font-weight: 700;
    }

    /* WhatsApp Action Button */
    .pm-wa-btn {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 8px;
        width: 100%;
        min-height: 44px;
        padding: 0.65rem 1rem;
        border-radius: 10px;
        text-decoration: none !important;
        font-weight: 700;
        font-size: 0.92rem;
        margin-top: 0.55rem;
        transition: transform 0.12s ease, opacity 0.12s ease;
    }
    .pm-wa-btn:hover {
        opacity: 0.93;
        transform: translateY(-1px);
    }
    .pm-wa-primary {
        background-color: #16A34A;
        color: #FFFFFF !important;
        box-shadow: 0 3px 10px rgba(22, 163, 74, 0.25);
    }
    .pm-wa-secondary {
        background-color: #0F1628;
        color: #FFFFFF !important;
    }

    /* Clean comparison footer */
    .pm-footer {
        margin-top: 1.5rem;
        padding: 12px 16px;
        border-radius: 10px;
        background: #F1F5F9;
        border: 1px solid #E2E8F0;
        font-size: 0.8rem;
        color: #475569;
        line-height: 1.5;
    }

    /* Fast, responsive HTML engineering tables */
    .pm-table-wrap {
        width: 100%;
        overflow-x: auto;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        background: #FFFFFF;
        margin-bottom: 0.75rem;
    }
    .pm-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 0.82rem;
        color: #0F172A;
    }
    .pm-table th {
        background: #F1F5F9;
        color: #334155;
        font-size: 0.72rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        text-align: left;
        padding: 9px 11px;
        border-bottom: 1px solid #CBD5E1;
        white-space: nowrap;
    }
    .pm-table td {
        padding: 8px 11px;
        border-bottom: 1px solid #E2E8F0;
        vertical-align: middle;
        white-space: nowrap;
    }
    .pm-table tbody tr:last-child td { border-bottom: none; }
    .pm-table tbody tr:nth-child(even) { background: #F8FAFC; }
    .pm-st-ok { color: #065F46; background: #ECFDF5; border: 1px solid #A7F3D0; border-radius: 999px; padding: 2px 8px; font-size: 0.72rem; font-weight: 700; }
    .pm-st-warn { color: #9A3412; background: #FFF7ED; border: 1px solid #FDBA74; border-radius: 999px; padding: 2px 8px; font-size: 0.72rem; font-weight: 700; }
    .pm-st-info { color: #475569; background: #F1F5F9; border: 1px solid #CBD5E1; border-radius: 999px; padding: 2px 8px; font-size: 0.72rem; font-weight: 600; }

    /* Mobile responsiveness */
    @media (max-width: 640px) {
        .block-container { padding-top: 3.9rem; }
        .pm-hero { padding: 14px 16px; }
        .pm-hero-right { align-items: flex-start; }
        .pm-hero-sub { text-align: left; }
        .pm-hero-stats { justify-content: flex-start; }
        .pm-stepper { grid-template-columns: 1fr; gap: 6px; }
        .pm-metrics { grid-template-columns: 1fr; gap: 8px; }
        .pm-card-part { font-size: 1.1rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- DEFAULT SESSION STATE (aligned with sensors_db.csv Omron E2E-X5ME1-M1) ---
DEFAULTS = {
    "failed_part": "Omron E2E-X5ME1-M1",
    "thread_size": "M18",
    "mounting": "Flush",
    "sensing_dist_mm": 5.0,
    "output_type": "NPN",
    "logic": "NO",
    "wire_type": "3-wire",
    "operating_voltage": 24.0,
    "connection": "M12 Connector",
    "min_freq_hz": 600,
    "order_qty": 2,
    "plant_city": "",
    "include_oem_fallback": False,
    "sort_by": "Best Match",
    "good_only": False,
    "last_search": None,
}

for key, val in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = val


class SensorSpecExtraction(BaseModel):
    failed_part: Optional[str] = Field(default=None, description="Brand and model string")
    thread_size: Optional[Literal["M8", "M12", "M18", "M30"]] = None
    mounting: Optional[Literal["Flush", "Non-Flush"]] = None
    sensing_dist_mm: Optional[float] = Field(default=None, ge=1.0, le=30.0)
    output_type: Optional[Literal["NPN", "PNP"]] = None
    logic: Optional[Literal["NO", "NC"]] = None
    wire_type: Optional[Literal["3-wire", "2-wire"]] = None
    operating_voltage: Optional[float] = Field(default=None, ge=5.0, le=48.0)
    connection: Optional[Literal["Cable", "M12 Connector"]] = None
    min_freq_hz: Optional[int] = Field(default=None, ge=50, le=5000)


@st.cache_data
def get_db() -> pd.DataFrame:
    return load_database(DEFAULT_DB_PATH)


@st.cache_data
def get_logo_b64() -> str:
    if not LOGO_PATH.exists():
        return ""
    return base64.b64encode(LOGO_PATH.read_bytes()).decode("ascii")


def get_config_value(name: str, fallback: str = "") -> str:
    env_val = os.getenv(name, "").strip()
    if env_val:
        return env_val
    try:
        secret_val = st.secrets.get(name, "")
        return str(secret_val).strip() if secret_val else fallback
    except Exception:
        return fallback


def prepare_image_for_gemini(image_bytes: bytes, max_dim: int = 1280) -> bytes:
    """Resize and compress large mobile photos before sending to Gemini Vision."""
    from PIL import Image, ImageOps

    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img.thumbnail((max_dim, max_dim))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85, optimize=True)
    return out.getvalue()


def _pick_case_insensitive(value, allowed: tuple[str, ...]) -> Optional[str]:
    if not isinstance(value, str):
        return None
    target = value.strip().lower()
    for opt in allowed:
        if opt.lower() == target:
            return opt
    return None


def sanitize_extracted_specs(raw: dict) -> dict:
    """Validate and clamp extracted values so Streamlit widgets never crash."""
    clean: dict = {}

    if isinstance(raw.get("failed_part"), str) and raw["failed_part"].strip():
        clean["failed_part"] = raw["failed_part"].strip()[:120]

    enum_map = {
        "thread_size": VALID_THREADS,
        "mounting": VALID_MOUNTINGS,
        "output_type": VALID_OUTPUTS,
        "logic": VALID_LOGICS,
        "wire_type": VALID_WIRINGS,
        "connection": VALID_CONNECTIONS,
    }
    for key, allowed in enum_map.items():
        picked = _pick_case_insensitive(raw.get(key), allowed)
        if picked is not None:
            clean[key] = picked

    def _safe_bound(val, lo: float, hi: float, as_int: bool = False):
        if val is None or isinstance(val, bool):
            return None
        try:
            num = float(val)
        except (TypeError, ValueError):
            return None
        if not (lo <= num <= hi):
            return None
        return int(round(num)) if as_int else num

    dist = _safe_bound(raw.get("sensing_dist_mm"), 1.0, 30.0)
    if dist is not None:
        clean["sensing_dist_mm"] = round(dist * 2) / 2  # align with 0.5 mm step

    volt = _safe_bound(raw.get("operating_voltage"), 5.0, 48.0)
    if volt is not None:
        clean["operating_voltage"] = round(volt, 1)

    freq = _safe_bound(raw.get("min_freq_hz"), 50, 5000, as_int=True)
    if freq is not None:
        clean["min_freq_hz"] = freq

    return clean


def apply_sensor_to_state(sensor) -> None:
    st.session_state["failed_part"] = f"{sensor.brand} {sensor.part_number}"
    st.session_state["thread_size"] = sensor.thread_size
    st.session_state["mounting"] = sensor.mounting
    st.session_state["sensing_dist_mm"] = float(min(max(sensor.sensing_dist_mm, 1.0), 30.0))
    st.session_state["output_type"] = sensor.output_type
    st.session_state["logic"] = sensor.logic
    st.session_state["wire_type"] = sensor.wire_type
    voltage = 24.0 if sensor.v_min <= 24.0 <= sensor.v_max else float(sensor.v_min)
    st.session_state["operating_voltage"] = min(max(voltage, 5.0), 48.0)
    st.session_state["connection"] = sensor.connection
    st.session_state["min_freq_hz"] = int(min(max(sensor.switching_freq_hz, 50), 5000))


def _load_sensor_callback(sensor, run_search: bool = False) -> None:
    apply_sensor_to_state(sensor)
    if run_search:
        st.session_state["last_search"] = {
            "failed_part": st.session_state["failed_part"],
            "thread_size": st.session_state["thread_size"],
            "output_type": st.session_state["output_type"],
            "logic": st.session_state["logic"],
            "wire_type": st.session_state["wire_type"],
            "operating_voltage": float(st.session_state["operating_voltage"]),
            "sensing_dist_mm": float(st.session_state["sensing_dist_mm"]),
            "mounting": st.session_state["mounting"],
            "connection": st.session_state["connection"],
            "min_freq_hz": int(st.session_state["min_freq_hz"]),
            "include_oem_fallback": bool(st.session_state["include_oem_fallback"]),
        }
    else:
        st.session_state["last_search"] = None


def _reset_form_callback() -> None:
    for key, val in DEFAULTS.items():
        st.session_state[key] = val


def _apply_extracted_callback(extracted: dict, known_hit=None) -> None:
    if known_hit is not None:
        apply_sensor_to_state(known_hit)
    else:
        for k, v in extracted.items():
            if k in st.session_state and v is not None:
                st.session_state[k] = v
    st.session_state["last_search"] = None


def extract_specs_with_gemini(image_bytes: bytes, api_key: str) -> dict:
    """Vision AI extraction using Gemini 3.5 Flash-Lite with structured JSON output."""
    from google import genai
    from google.genai import types

    optimized_bytes = prepare_image_for_gemini(image_bytes)
    client = genai.Client(api_key=api_key)

    prompt = (
        "Read this industrial proximity sensor nameplate or datasheet image and extract "
        "its technical specifications. Leave any unreadable field as null."
    )
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[
            prompt,
            types.Part.from_bytes(data=optimized_bytes, mime_type="image/jpeg"),
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=SensorSpecExtraction,
            thinking_config=types.ThinkingConfig(
                thinking_level=types.ThinkingLevel.MINIMAL
            ),
        ),
    )
    raw = json.loads(response.text)
    return sanitize_extracted_specs(raw)


def build_whatsapp_url(
    phone: str,
    failed_part: str,
    match_sensor,
    score: int,
    qty: int,
    city: str,
) -> str:
    clean_phone = "".join(ch for ch in phone if ch.isdigit())
    total_inr = match_sensor.approx_price_inr * qty
    msg = (
        f"Hello PartMatch India,\n"
        f"Urgent Breakdown Replacement Inquiry:\n"
        f"- Failed Part: {failed_part or 'Not specified'}\n"
        f"- Selected Replacement: {match_sensor.brand} {match_sensor.part_number}\n"
        f"- Match Score: {score}/100 (~INR {match_sensor.approx_price_inr:,}/pc)\n"
        f"- Quantity: {qty} pcs (Est. Total: INR {total_inr:,})\n"
        f"- Est. Dispatch: {match_sensor.lead_time_days} days\n"
        f"- Delivery Location: {city.strip() or 'Not specified'}\n"
        f"Please confirm live stock, lead time & GST invoice details."
    )
    return f"https://wa.me/{clean_phone}?text={quote(msg)}"


def render_whatsapp_button(url: str, label: str, primary: bool = True) -> None:
    variant_class = "pm-wa-primary" if primary else "pm-wa-secondary"
    safe_url = html.escape(url, quote=True)
    safe_label = html.escape(label)
    st.markdown(
        f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer" '
        f'class="pm-wa-btn {variant_class}">{safe_label}</a>',
        unsafe_allow_html=True,
    )


def render_diff_pills(diffs: list[str]) -> None:
    if not diffs:
        st.markdown(
            '<div class="pm-pills"><span class="pm-pill-ok">✓ All key electrical &amp; mechanical specs match</span></div>',
            unsafe_allow_html=True,
        )
        return
    pills_html = "".join(
        f'<span class="pm-pill-diff">Δ {html.escape(d)}</span>' for d in diffs
    )
    st.markdown(f'<div class="pm-pills">{pills_html}</div>', unsafe_allow_html=True)


def render_stepper(active_step: int) -> None:
    steps = [
        (1, "Identify Part"),
        (2, "Confirm Specs"),
        (3, "Compare & Order"),
    ]
    items_html = []
    for num, label in steps:
        if num < active_step:
            cls = "done"
            badge = "✓"
        elif num == active_step:
            cls = "active"
            badge = str(num)
        else:
            cls = ""
            badge = str(num)
        items_html.append(
            f'<div class="pm-step {cls}">'
            f'<span class="pm-step-num">{badge}</span>'
            f'<span>{html.escape(label)}</span>'
            f"</div>"
        )
    st.markdown(f'<div class="pm-stepper">{"".join(items_html)}</div>', unsafe_allow_html=True)


def build_spec_comparison_df(sensor, query: dict, ref_sensor=None) -> pd.DataFrame:
    rows = [
        ("Thread Size", query["thread_size"], sensor.thread_size),
        ("Output Type", query["output_type"], sensor.output_type),
        ("Switching Logic", query["logic"], sensor.logic),
        ("Wiring", query["wire_type"], sensor.wire_type),
        ("Voltage", f"{query['operating_voltage']:g} V DC", f"{int(sensor.v_min)}–{int(sensor.v_max)} V DC"),
        ("Mounting", query["mounting"], sensor.mounting),
        ("Sensing Distance", f"{query['sensing_dist_mm']:g} mm", f"{sensor.sensing_dist_mm:g} mm"),
        ("Connection", query["connection"], sensor.connection),
        ("Switching Frequency", f"≥ {query['min_freq_hz']} Hz", f"{sensor.switching_freq_hz} Hz"),
        ("IP Rating", ref_sensor.ip_rating if ref_sensor else "—", sensor.ip_rating),
        ("Body Length", f"{ref_sensor.body_length_mm} mm" if ref_sensor else "—", f"{sensor.body_length_mm} mm"),
        ("Housing Material", ref_sensor.housing_material if ref_sensor else "—", sensor.housing_material),
    ]
    status_list = []
    for param, req, rep in rows:
        if req == "—":
            status_list.append("Check")
        elif param == "Voltage":
            ok = sensor.v_min <= query["operating_voltage"] <= sensor.v_max
            status_list.append("Match" if ok else "Mismatch")
        elif param == "Switching Frequency":
            status_list.append("Match" if sensor.switching_freq_hz >= query["min_freq_hz"] else "Lower")
        elif req.lower() == rep.lower():
            status_list.append("Match")
        else:
            status_list.append("Differs")
    return pd.DataFrame(
        {
            "Parameter": [r[0] for r in rows],
            "Requested / OEM": [r[1] for r in rows],
            "Replacement": [r[2] for r in rows],
            "Status": status_list,
        }
    )


def render_html_table(df: pd.DataFrame, status_col: Optional[str] = None) -> None:
    headers = "".join(f"<th>{html.escape(str(col))}</th>" for col in df.columns)
    body_rows = []
    for _, row in df.iterrows():
        cells = []
        for col in df.columns:
            raw_val = str(row[col])
            esc_val = html.escape(raw_val)
            if status_col and col == status_col:
                if raw_val == "Match":
                    cells.append(f'<td><span class="pm-st-ok">✓ {esc_val}</span></td>')
                elif raw_val in ("Differs", "Lower", "Mismatch"):
                    cells.append(f'<td><span class="pm-st-warn">Δ {esc_val}</span></td>')
                else:
                    cells.append(f'<td><span class="pm-st-info">{esc_val}</span></td>')
            else:
                cells.append(f"<td>{esc_val}</td>")
        body_rows.append(f"<tr>{''.join(cells)}</tr>")
    st.markdown(
        f'<div class="pm-table-wrap"><table class="pm-table">'
        f"<thead><tr>{headers}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        f"</table></div>",
        unsafe_allow_html=True,
    )


def build_matches_export_df(matches: list, qty: int) -> pd.DataFrame:
    records = []
    for rank, (sensor, score, warnings) in enumerate(matches, start=1):
        records.append(
            {
                "Rank": rank,
                "Brand": sensor.brand,
                "Part Number": sensor.part_number,
                "Tier": sensor.part_tier,
                "Match Score": score,
                "Unit Price (INR)": sensor.approx_price_inr,
                f"Total {qty} pcs (INR)": sensor.approx_price_inr * qty,
                "Est. Savings / pc (INR)": sensor.savings_inr,
                "Dispatch (Days)": sensor.lead_time_days,
                "Thread": sensor.thread_size,
                "Mounting": sensor.mounting,
                "Sensing Dist (mm)": sensor.sensing_dist_mm,
                "Output": f"{sensor.output_type} {sensor.logic}",
                "Wiring": sensor.wire_type,
                "Voltage (V DC)": f"{int(sensor.v_min)}-{int(sensor.v_max)}",
                "Connection": sensor.connection,
                "Freq (Hz)": sensor.switching_freq_hz,
                "IP Rating": sensor.ip_rating,
                "Body Length (mm)": sensor.body_length_mm,
                "Housing": sensor.housing_material,
                "Notes": "; ".join(warnings) if warnings else "All checked specs match",
            }
        )
    return pd.DataFrame(records)


def sort_matches(matches: list, sort_by: str) -> list:
    if sort_by == "Lowest Price":
        return sorted(matches, key=lambda x: (x[0].approx_price_inr, -x[1], x[0].lead_time_days))
    if sort_by == "Fastest Dispatch":
        return sorted(matches, key=lambda x: (x[0].lead_time_days, -x[1], x[0].approx_price_inr))
    if sort_by == "Highest Savings":
        return sorted(matches, key=lambda x: (-x[0].savings_inr, -x[1], x[0].approx_price_inr))
    return sorted(matches, key=lambda x: (-x[1], x[0].approx_price_inr, x[0].lead_time_days))


# --- LOAD DB ---
db = get_db()
drop_in_count = int((db["part_tier"] == "Drop_In").sum()) if "part_tier" in db.columns else len(db)
oem_count = int((db["part_tier"] == "Imported_OEM").sum()) if "part_tier" in db.columns else 0
thread_count = int(db["thread_size"].nunique()) if "thread_size" in db.columns else 0

# --- SIDEBAR SETTINGS ---
default_wa = get_config_value("WHATSAPP_NUMBER", "916388090374")
with st.sidebar:
    st.markdown("### Configuration")
    whatsapp_number = st.text_input(
        "WhatsApp Inquiry Number",
        value=default_wa,
        help="Include country code, digits only (e.g. 919876543210). Override via WHATSAPP_NUMBER env var or secrets.",
    )
    gemini_api_key = st.text_input(
        "Gemini API Key (Optional)",
        value=get_config_value("GEMINI_API_KEY", ""),
        type="password",
        help="Needed only for AI photo nameplate reading. Leave blank for model search or manual specs.",
    )
    st.divider()
    st.markdown("### Catalog Summary")
    st.caption(
        f"**{len(db)}** verified entries  \n"
        f"• **{drop_in_count}** local Drop-In alternatives  \n"
        f"• **{oem_count}** imported OEM references  \n"
        f"• **{thread_count}** thread sizes (M8, M12, M18, M30)"
    )
    st.divider()
    st.button("Reset Form to Defaults", width="stretch", on_click=_reset_form_callback)


# --- HERO HEADER ---
logo_b64 = get_logo_b64()
if logo_b64:
    brand_html = f'<img class="pm-hero-logo" src="data:image/png;base64,{logo_b64}" alt="PartMatch India" />'
else:
    brand_html = '<h1 class="pm-hero-title">PartMatch India</h1>'

st.markdown(
    f"""
    <div class="pm-hero">
        <div class="pm-hero-left">{brand_html}</div>
        <div class="pm-hero-right">
            <p class="pm-hero-sub">
                Industrial proximity sensor cross-reference &amp; replacement finder for Indian plants.
                Compare specs, savings &amp; dispatch in seconds.
            </p>
            <div class="pm-hero-stats">
                <span class="pm-stat-chip"><strong>{drop_in_count}</strong> Drop-Ins</span>
                <span class="pm-stat-chip"><strong>{oem_count}</strong> OEM Refs</span>
                <span class="pm-stat-chip"><strong>2–3 Day</strong> Typical Dispatch</span>
            </div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

active_query = st.session_state.get("last_search")
render_stepper(active_step=3 if active_query is not None else 2)


# --- STEP 1: IDENTIFY PART (Model Lookup / AI Photo Scan / Popular Chips) ---
with st.container(border=True):
    st.markdown('<div class="pm-section-title">Step 1 · Identify Failed Sensor</div>', unsafe_allow_html=True)

    tab_model, tab_photo = st.tabs(["🔎 By Model", "📷 Photo (AI)"])

    with tab_model:
        known_options = ["— Choose an OEM or catalog sensor —"] + suggest_known_parts(db)
        m1, m2 = st.columns([3, 1])
        with m1:
            selected_preset = st.selectbox(
                "Select a sensor model",
                known_options,
                label_visibility="collapsed",
                help="Search or pick any catalog sensor to instantly load its verified electrical & mechanical specs.",
            )
        with m2:
            preset_sensor = find_known_part(db, selected_preset) if selected_preset != known_options[0] else None
            st.button(
                "Load Specs",
                width="stretch",
                disabled=(preset_sensor is None),
                on_click=_load_sensor_callback if preset_sensor else None,
                args=(preset_sensor, False) if preset_sensor else (),
                key="btn_load_preset",
            )

        # Quick one-tap popular breakdown chips
        popular_hits = [
            hit for q in POPULAR_OEM_QUERIES if (hit := find_known_part(db, q)) is not None
        ]
        if popular_hits:
            st.caption("Quick try — common OEM breakdowns:")
            chip_cols = st.columns(len(popular_hits))
            for col, hit in zip(chip_cols, popular_hits):
                with col:
                    st.button(
                        hit.part_number,
                        key=f"chip_{hit.part_number}",
                        width="stretch",
                        help=f"Load & search {hit.brand} {hit.part_number} ({hit.thread_size} {hit.output_type} {hit.logic})",
                        on_click=_load_sensor_callback,
                        args=(hit, True),
                    )

    with tab_photo:
        st.caption("Take a clear, well-lit photo of the sensor label showing model number, voltage, and PNP/NPN markings.")
        p1, p2 = st.columns(2)
        with p1:
            f_up = st.file_uploader(
                "Upload nameplate photo",
                type=["jpg", "jpeg", "png", "webp"],
                help="JPG, PNG or WebP up to 15 MB. Images are resized automatically for fast uploads.",
            )
        with p2:
            f_cam = st.camera_input("Or capture with camera")

        uploaded_file = f_cam or f_up
        if uploaded_file is not None:
            img_col, act_col = st.columns([1, 2])
            with img_col:
                st.image(uploaded_file, caption="Preview", width="stretch")
            with act_col:
                if not gemini_api_key:
                    st.info(
                        "AI extraction is optional. Add a Gemini API key in the sidebar (top-left `>`) "
                        "to auto-read labels, or use the **By Model** tab."
                    )
                elif st.button("Extract Specs from Photo", type="primary", width="stretch"):
                    try:
                        with st.spinner("Reading sensor nameplate..."):
                            extracted = extract_specs_with_gemini(uploaded_file.getvalue(), gemini_api_key)

                        known_hit = (
                            find_known_part(db, extracted["failed_part"], extracted.get("thread_size"))
                            if extracted.get("failed_part")
                            else None
                        )
                        if known_hit is not None:
                            _apply_extracted_callback(extracted, known_hit=known_hit)
                            st.success(
                                f"Recognized `{known_hit.brand} {known_hit.part_number}` — verified catalog specs loaded below."
                            )
                            st.rerun()
                        elif extracted:
                            _apply_extracted_callback(extracted)
                            st.success("Specs extracted! Review Step 2 below before searching.")
                            st.rerun()
                        else:
                            st.warning("Could not read clear specs. Please retake the photo or enter specs below.")
                    except Exception:
                        st.error("Unable to read this photo right now. Check your API key/connection or enter specs manually.")


# --- STEP 2: CONFIRM SPECIFICATIONS & ORDER CONTEXT ---
with st.container(border=True):
    hdr_left, hdr_right = st.columns([4, 1])
    with hdr_left:
        st.markdown('<div class="pm-section-title">Step 2 · Confirm Technical Specs</div>', unsafe_allow_html=True)
    with hdr_right:
        st.button("Reset", width="stretch", on_click=_reset_form_callback, key="btn_reset_inline")

    failed_part = st.text_input(
        "Failed / OEM Part Number (Optional)",
        key="failed_part",
        placeholder="e.g. Omron E2E-X5ME1-M1, Sick IME12-04BPSZC0S",
        help="Used to match exact OEM pricing and mechanical specs (length, IP rating, housing material) for savings & clearance checks.",
    )

    typed_hit = find_known_part(db, failed_part) if failed_part.strip() else None
    if typed_hit is not None:
        info_col, btn_col = st.columns([3, 1.3])
        with info_col:
            st.caption(
                f"✓ Catalog match: **{typed_hit.brand} {typed_hit.part_number}** — "
                f"{typed_hit.thread_size}, {typed_hit.mounting}, {typed_hit.sensing_dist_mm:g} mm, "
                f"{typed_hit.output_type} {typed_hit.logic}, {typed_hit.connection}, {typed_hit.switching_freq_hz} Hz"
            )
        with btn_col:
            st.button(
                "Load Verified Specs",
                key="load_typed_specs",
                width="stretch",
                on_click=_load_sensor_callback,
                args=(typed_hit, False),
            )

    mech_col, elec_col = st.columns(2, gap="medium")
    with mech_col:
        st.caption("**Mechanical & Mounting**")
        thread_size = st.selectbox(
            "Thread Size",
            list(VALID_THREADS),
            key="thread_size",
            help="Outer metric barrel diameter (M8, M12, M18, or M30). Must match your mounting bracket.",
        )
        mounting = st.selectbox(
            "Mounting Style",
            list(VALID_MOUNTINGS),
            key="mounting",
            help="Flush (shielded) mounts level with metal. Non-Flush (unshielded) requires metal-free clearance around the sensing tip.",
        )
        sensing_dist_mm = st.number_input(
            "Sensing Distance (mm)",
            min_value=1.0,
            max_value=30.0,
            step=0.5,
            key="sensing_dist_mm",
            help="Nominal detection range Sn for standard mild-steel target.",
        )
        connection = st.selectbox(
            "Connection Type",
            list(VALID_CONNECTIONS),
            key="connection",
            help="Pre-wired cable vs. M12 quick-disconnect connector.",
        )

    with elec_col:
        st.caption("**Electrical Output**")
        output_type = st.selectbox(
            "Output Type",
            list(VALID_OUTPUTS),
            key="output_type",
            help="PNP (sourcing, +V) vs. NPN (sinking, 0V). Must match your PLC input card.",
        )
        logic = st.selectbox(
            "Switching Logic",
            list(VALID_LOGICS),
            key="logic",
            help="NO (Normally Open — closes on target) vs. NC (Normally Closed — opens on target).",
        )
        wire_type = st.selectbox(
            "Wiring",
            list(VALID_WIRINGS),
            key="wire_type",
            help="3-wire DC (separate power & output) vs. 2-wire.",
        )
        operating_voltage = st.number_input(
            "Supply Voltage (V DC)",
            min_value=5.0,
            max_value=48.0,
            step=1.0,
            key="operating_voltage",
            help="Typical Indian industrial panels run on 24 V DC.",
        )

    if thread_size == "M30" and st.session_state["min_freq_hz"] > 200:
        st.info("Tip: Most M30 drop-in sensors are rated **100–200 Hz**. Lower Min Frequency below if your line runs slower.", icon="ℹ️")

    st.markdown('<div class="pm-section-title">Order &amp; Search Options</div>', unsafe_allow_html=True)
    o1, o2, o3 = st.columns(3)
    with o1:
        min_freq_hz = st.number_input(
            "Min Switching Freq (Hz)",
            min_value=50,
            max_value=5000,
            step=50,
            key="min_freq_hz",
            help="Maximum pulses per second required for your application (e.g. fast indexing vs. slow part presence).",
        )
    with o2:
        order_qty = st.number_input(
            "Order Quantity (pcs)",
            min_value=1,
            max_value=500,
            step=1,
            key="order_qty",
            help="Updates live order totals and WhatsApp RFQ quantities without re-running search.",
        )
    with o3:
        plant_city = st.text_input(
            "Delivery City / Industrial Area",
            placeholder="e.g. Pune, Chakan, Bhopal",
            key="plant_city",
        )

    include_oem_fallback = st.checkbox(
        "Show Imported OEM cross-references if no local Drop-In matches",
        key="include_oem_fallback",
    )

    search_clicked = st.button(
        "Find Compatible Replacements",
        type="primary",
        width="stretch",
        icon="🔍",
    )

if search_clicked:
    st.session_state["last_search"] = {
        "failed_part": failed_part.strip(),
        "thread_size": thread_size,
        "output_type": output_type,
        "logic": logic,
        "wire_type": wire_type,
        "operating_voltage": float(operating_voltage),
        "sensing_dist_mm": float(sensing_dist_mm),
        "mounting": mounting,
        "connection": connection,
        "min_freq_hz": int(min_freq_hz),
        "include_oem_fallback": bool(include_oem_fallback),
    }


# --- STEP 3: MATCH RESULTS, COMPARISON & RFQ ---
active_query = st.session_state.get("last_search")
if active_query is not None:
    st.markdown('<div class="pm-section-title">Step 3 · Compatible Replacements</div>', unsafe_allow_html=True)

    query_label = html.escape(active_query["failed_part"] or "Custom specification")
    spec_summary = html.escape(
        f"{active_query['thread_size']} · {active_query['mounting']} · "
        f"{active_query['sensing_dist_mm']:g} mm · {active_query['output_type']} {active_query['logic']} · "
        f"{active_query['wire_type']} · {active_query['operating_voltage']:g}V DC · "
        f"{active_query['connection']} · ≥ {active_query['min_freq_hz']} Hz"
    )
    st.markdown(
        f'<div class="pm-query-bar"><strong>Target:</strong> {query_label}<br/>'
        f'<strong>Specs:</strong> {spec_summary}</div>',
        unsafe_allow_html=True,
    )

    matches = find_drop_in_matches(
        db=db,
        thread_size=active_query["thread_size"],
        output_type=active_query["output_type"],
        logic=active_query["logic"],
        wire_type=active_query["wire_type"],
        operating_voltage=active_query["operating_voltage"],
        sensing_dist_mm=active_query["sensing_dist_mm"],
        mounting=active_query["mounting"],
        connection=active_query["connection"],
        min_freq_hz=active_query["min_freq_hz"],
        failed_part=active_query["failed_part"],
        drop_in_only=True,
    )
    showing_oem_fallback = False

    if not matches and active_query.get("include_oem_fallback"):
        matches = find_drop_in_matches(
            db=db,
            thread_size=active_query["thread_size"],
            output_type=active_query["output_type"],
            logic=active_query["logic"],
            wire_type=active_query["wire_type"],
            operating_voltage=active_query["operating_voltage"],
            sensing_dist_mm=active_query["sensing_dist_mm"],
            mounting=active_query["mounting"],
            connection=active_query["connection"],
            min_freq_hz=active_query["min_freq_hz"],
            failed_part=active_query["failed_part"],
            drop_in_only=False,
        )
        showing_oem_fallback = bool(matches)

    ref_sensor = (
        find_known_part(db, active_query["failed_part"], active_query["thread_size"])
        if active_query["failed_part"]
        else None
    )

    if not matches:
        with st.container(border=True):
            st.error("No electrically compatible replacement was found in the current catalog.")
            for reason in diagnose_no_matches(
                db=db,
                thread_size=active_query["thread_size"],
                output_type=active_query["output_type"],
                logic=active_query["logic"],
                wire_type=active_query["wire_type"],
                operating_voltage=active_query["operating_voltage"],
                drop_in_only=True,
            ):
                st.info(reason, icon="ℹ️")

            fallback_msg = (
                f"Hello PartMatch India, I need a manual cross-reference for: "
                f"{active_query['failed_part'] or 'Unlabeled sensor'} "
                f"({active_query['thread_size']}, {active_query['mounting']}, "
                f"{active_query['sensing_dist_mm']:g}mm, {active_query['output_type']} "
                f"{active_query['logic']}, {active_query['wire_type']}, "
                f"{active_query['operating_voltage']:g}V DC, {active_query['connection']}). "
                f"Qty: {order_qty} pcs, City: {plant_city.strip() or 'Not specified'}."
            )
            clean_phone = "".join(ch for ch in whatsapp_number if ch.isdigit())
            fallback_url = f"https://wa.me/{clean_phone}?text={quote(fallback_msg)}"
            render_whatsapp_button(fallback_url, "Ask an Engineer on WhatsApp", primary=True)
    else:
        exact_count = sum(1 for _, sc, _ in matches if sc == 100)
        tier_label = "Imported OEM Alternative" if showing_oem_fallback else "Local Drop-In"

        # Results toolbar: summary + sort + quality filter + CSV export
        tb1, tb2, tb3 = st.columns([2, 1.3, 1.1])
        with tb1:
            if exact_count > 0:
                st.markdown(f"**{len(matches)} {tier_label}(s)** — {exact_count} exact drop-in match")
            else:
                st.markdown(f"**{len(matches)} {tier_label}(s)** — review highlighted differences")
        with tb2:
            sort_by = st.selectbox(
                "Sort by",
                ["Best Match", "Lowest Price", "Fastest Dispatch", "Highest Savings"],
                key="sort_by",
                label_visibility="collapsed",
            )
        with tb3:
            good_only = st.toggle("Score ≥ 80", key="good_only", help="Hide lower-scoring partial matches.")

        display_matches = sort_matches(matches, sort_by)
        if good_only:
            display_matches = [m for m in display_matches if m[1] >= 80]

        if not display_matches:
            st.warning("No matches score 80 or above. Turn off the **Score ≥ 80** filter to see all electrically safe options.")
        else:
            view_cards, view_table = st.tabs(["Match Cards", "Compare Table"])

            with view_cards:
                for rank, (sensor, score, warnings) in enumerate(display_matches, start=1):
                    if score == 100:
                        badge_html = '<span class="pm-badge pm-badge-exact">✓ 100/100 EXACT DROP-IN</span>'
                    elif score >= 80:
                        badge_html = f'<span class="pm-badge pm-badge-good">● {score}/100 GOOD MATCH</span>'
                    else:
                        badge_html = f'<span class="pm-badge pm-badge-verify">! {score}/100 VERIFY CAREFULLY</span>'

                    tier_pill = (
                        '<span class="pm-tier-oem">Imported OEM</span>'
                        if sensor.part_tier != "Drop_In"
                        else ""
                    )

                    with st.container(border=True):
                        st.markdown(
                            f"""
                            <div class="pm-card-header">
                                <div class="pm-card-title-group">
                                    <span class="pm-card-eyebrow">Option #{rank} · {html.escape(sensor.brand)}{tier_pill}</span>
                                    <span class="pm-card-part">{html.escape(sensor.part_number)}</span>
                                </div>
                                <div>{badge_html}</div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

                        diffs = describe_spec_diffs(
                            sensor=sensor,
                            mounting=active_query["mounting"],
                            connection=active_query["connection"],
                            sensing_dist_mm=active_query["sensing_dist_mm"],
                            min_freq_hz=active_query["min_freq_hz"],
                            reference_sensor=ref_sensor,
                        )
                        render_diff_pills(diffs)

                        savings_val = f"₹{sensor.savings_inr:,}" if sensor.savings_inr > 0 else "—"
                        savings_sub = (
                            f"{sensor.savings_pct}% below baseline"
                            if sensor.savings_inr > 0
                            else "No OEM saving delta"
                        )
                        savings_sub_cls = "" if sensor.savings_inr > 0 else "muted"

                        dispatch_sub = (
                            f"{sensor.days_saved} days faster"
                            if sensor.days_saved > 0
                            else "Standard lead time"
                        )
                        dispatch_sub_cls = "" if sensor.days_saved > 0 else "muted"

                        st.markdown(
                            f"""
                            <div class="pm-metrics">
                                <div class="pm-metric">
                                    <div class="pm-metric-label">Unit Price (Est.)</div>
                                    <div class="pm-metric-val">₹{sensor.approx_price_inr:,}</div>
                                    <div class="pm-metric-sub muted">Ex-GST indicative</div>
                                </div>
                                <div class="pm-metric">
                                    <div class="pm-metric-label">Est. Savings / pc</div>
                                    <div class="pm-metric-val">{html.escape(savings_val)}</div>
                                    <div class="pm-metric-sub {savings_sub_cls}">{html.escape(savings_sub)}</div>
                                </div>
                                <div class="pm-metric">
                                    <div class="pm-metric-label">Est. Dispatch</div>
                                    <div class="pm-metric-val">{sensor.lead_time_days} days</div>
                                    <div class="pm-metric-sub {dispatch_sub_cls}">{html.escape(dispatch_sub)}</div>
                                </div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

                        total_price = sensor.approx_price_inr * order_qty
                        total_savings = sensor.savings_inr * order_qty
                        baseline_html = (
                            f'<span>Baseline: <strong>{html.escape(sensor.baseline_label)}</strong></span>'
                            if sensor.baseline_label
                            else ""
                        )
                        savings_strip = (
                            f'<span>Est. Total Savings: <span class="save">₹{total_savings:,}</span></span>'
                            if total_savings > 0
                            else ""
                        )
                        st.markdown(
                            f"""
                            <div class="pm-order-strip">
                                <span>Order Total ({order_qty} pcs): <strong>₹{total_price:,}</strong></span>
                                {savings_strip}
                                {baseline_html}
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

                        if warnings:
                            for w in warnings:
                                st.warning(w, icon="⚠️")

                        with st.expander("Technical Specs & Side-by-Side Check", expanded=False):
                            comp_df = build_spec_comparison_df(sensor, active_query, ref_sensor)
                            render_html_table(comp_df, status_col="Status")

                        wa_url = build_whatsapp_url(
                            phone=whatsapp_number,
                            failed_part=active_query["failed_part"],
                            match_sensor=sensor,
                            score=score,
                            qty=order_qty,
                            city=plant_city,
                        )
                        render_whatsapp_button(
                            wa_url,
                            f"Request Quote / Order {sensor.part_number} on WhatsApp",
                            primary=(rank == 1),
                        )

            with view_table:
                export_df = build_matches_export_df(display_matches, order_qty)
                render_html_table(export_df)
                csv_bytes = export_df.to_csv(index=False).encode("utf-8")
                st.download_button(
                    label="Download Comparison CSV (for RFQ / Procurement)",
                    data=csv_bytes,
                    file_name="partmatch_india_comparison.csv",
                    mime="text/csv",
                    width="stretch",
                )

# --- FOOTER ---
st.markdown(
    """
    <div class="pm-footer">
        <strong>Engineering Notice:</strong> PartMatch India provides recommended technical equivalents based on catalog data.
        Prices shown are indicative ex-GST estimates. Always verify mounting clearance, wiring pinout, IP rating, and
        switching frequency against the official manufacturer datasheet before commissioning on production equipment.
    </div>
    """,
    unsafe_allow_html=True,
)
