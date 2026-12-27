import base64
import html
import io
import json
import os
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import quote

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

# --- PAGE CONFIG ---
st.set_page_config(
    page_title="PartMatch India | Industrial Drop-In Finder",
    page_icon=str(FAVICON_PATH) if FAVICON_PATH.exists() else "⚡",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# Custom CSS for mobile touch targets and badges
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.2rem; padding-bottom: 2rem; max-width: 720px; }
    .badge-exact { display: inline-block; background-color: #1b5e20; color: white; padding: 3px 10px; border-radius: 6px; font-size: 0.78rem; font-weight: 600; }
    .badge-good { display: inline-block; background-color: #ef6c00; color: white; padding: 3px 10px; border-radius: 6px; font-size: 0.78rem; font-weight: 600; }
    .badge-verify { display: inline-block; background-color: #c62828; color: white; padding: 3px 10px; border-radius: 6px; font-size: 0.78rem; font-weight: 600; }
    .diff-pill { display: inline-block; background-color: rgba(239, 108, 0, 0.14); color: #e65100; border: 1px solid rgba(239, 108, 0, 0.35); padding: 2px 8px; border-radius: 999px; font-size: 0.75rem; font-weight: 600; margin: 2px 4px 2px 0; }
    .diff-ok { display: inline-block; background-color: rgba(27, 94, 32, 0.12); color: #2e7d32; border: 1px solid rgba(27, 94, 32, 0.35); padding: 2px 8px; border-radius: 999px; font-size: 0.75rem; font-weight: 600; margin: 2px 4px 2px 0; }
    .spec-meta { font-size: 0.85rem; opacity: 0.88; margin-top: 0.35rem; margin-bottom: 0.35rem; }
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
def get_db():
    return load_database(DEFAULT_DB_PATH)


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


def _load_sensor_callback(sensor) -> None:
    apply_sensor_to_state(sensor)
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
        f"Please confirm live stock, lead time & payment details."
    )
    return f"https://wa.me/{clean_phone}?text={quote(msg)}"


def render_whatsapp_button(url: str, label: str, primary: bool = True) -> None:
    btn_bg = "#25D366" if primary else "#262730"
    safe_url = html.escape(url, quote=True)
    safe_label = html.escape(label)
    st.markdown(
        f"""
        <a href="{safe_url}" target="_blank" rel="noopener noreferrer"
           style="display:block; text-align:center; background-color:{btn_bg};
                  color:white; padding:0.65rem 1rem; border-radius:0.5rem;
                  text-decoration:none; font-weight:600; margin-top:0.5rem;">
           {safe_label}
        </a>
        """,
        unsafe_allow_html=True,
    )


def render_diff_pills(diffs: list[str]) -> None:
    if not diffs:
        st.markdown('<span class="diff-ok">All key specs match</span>', unsafe_allow_html=True)
        return
    pills_html = "".join(f'<span class="diff-pill">Δ {html.escape(d)}</span>' for d in diffs)
    st.markdown(pills_html, unsafe_allow_html=True)


# --- LOAD DB ---
db = get_db()

# --- SIDEBAR SETTINGS ---
default_wa = get_config_value("WHATSAPP_NUMBER", "916388090374")
with st.sidebar:
    st.header("Settings")
    whatsapp_number = st.text_input(
        "WhatsApp Order Number (with country code)",
        value=default_wa,
        help="Digits only, e.g., 919876543210. Override via WHATSAPP_NUMBER env var or Streamlit secrets.",
    )
    gemini_api_key = st.text_input(
        "Gemini API Key (Optional for AI Photo Read)",
        value=get_config_value("GEMINI_API_KEY", ""),
        type="password",
    )
    st.caption("Leave API key blank to search manually or pick a known sensor model.")
    st.divider()
    st.caption(f"Catalog loaded: **{len(db)} sensors**")


# --- HEADER ---
if LOGO_PATH.exists():
    logo_b64 = base64.b64encode(LOGO_PATH.read_bytes()).decode("ascii")
    st.markdown(
        f"""
        <div style="background-color:#0F1628; border-radius:14px; padding:12px 20px;
                    margin-bottom:0.75rem; display:flex; align-items:center;
                    justify-content:center; box-shadow:0 4px 14px rgba(15,22,40,0.18);">
            <img src="data:image/png;base64,{logo_b64}"
                 alt="PartMatch India"
                 style="width:100%; max-width:340px; height:auto; display:block;" />
        </div>
        """,
        unsafe_allow_html=True,
    )
else:
    st.title("PartMatch India")
st.caption(
    "Snap a failed sensor nameplate, pick a known OEM model, or enter specs to find "
    "electrically compatible Indian drop-in replacements (typical dispatch: 2–3 days)."
)

# --- STEP 1: PHOTO UPLOAD / CAMERA ---
with st.expander("📷 Step 1: Upload or Capture Sensor Photo (Optional)", expanded=False):
    tab_upload, tab_cam = st.tabs(["Upload Image", "Use Phone Camera"])
    uploaded_file = None

    with tab_upload:
        f_up = st.file_uploader(
            "Upload nameplate photo",
            type=["jpg", "jpeg", "png", "webp"],
            label_visibility="collapsed",
        )
        if f_up:
            uploaded_file = f_up

    with tab_cam:
        f_cam = st.camera_input("Take a photo of the sensor label", label_visibility="collapsed")
        if f_cam:
            uploaded_file = f_cam

    if uploaded_file is not None:
        st.image(uploaded_file, caption="Uploaded Nameplate", use_container_width=True)
        if st.button("🤖 Auto-Extract Specs from Photo", use_container_width=True):
            if not gemini_api_key:
                st.info("Add a Gemini API key in the sidebar (top-left menu) to enable AI auto-fill, or enter specs manually below.")
            else:
                try:
                    with st.spinner("Reading nameplate specs..."):
                        extracted = extract_specs_with_gemini(uploaded_file.getvalue(), gemini_api_key)

                    # Prefer verified catalog specs if the recognized model is already in sensors_db.csv
                    known_hit = (
                        find_known_part(db, extracted["failed_part"], extracted.get("thread_size"))
                        if extracted.get("failed_part")
                        else None
                    )
                    if known_hit is not None:
                        apply_sensor_to_state(known_hit)
                        st.success(
                            f"Matched known catalog part `{known_hit.brand} {known_hit.part_number}` "
                            "and filled verified specs! Confirm below before searching."
                        )
                    elif extracted:
                        for k, v in extracted.items():
                            if k in st.session_state and v is not None:
                                st.session_state[k] = v
                        st.success("Specs extracted! Review and confirm below before matching.")
                    else:
                        st.warning("Could not read clear specs from the image. Please enter them manually below.")
                    st.rerun()
                except Exception:
                    st.error("Could not auto-extract specs from this photo. Check your API key/network or enter specs manually below.")


# --- STEP 2: SPEC CONFIRMATION FORM ---
st.subheader("🔧 Step 2: Confirm Sensor Specs")

with st.container(border=True):
    # Quick catalog auto-fill
    known_options = ["— Select a known sensor to auto-fill —"] + suggest_known_parts(db)
    q1, q2 = st.columns([3, 1])
    with q1:
        selected_preset = st.selectbox(
            "Quick Auto-Fill from Catalog (Optional)",
            known_options,
            label_visibility="collapsed",
        )
    with q2:
        if st.button("Auto-Fill", use_container_width=True) and selected_preset != known_options[0]:
            preset_hit = find_known_part(db, selected_preset)
            if preset_hit is not None:
                apply_sensor_to_state(preset_hit)
                st.session_state["last_search"] = None
                st.rerun()

    failed_part = st.text_input("Failed / OEM Part Number (Optional)", key="failed_part")

    # Show inline one-tap auto-fill if user typed a known catalog part
    typed_hit = find_known_part(db, failed_part) if failed_part.strip() else None
    if typed_hit is not None:
        st.caption(
            f"Catalog match found: **{typed_hit.brand} {typed_hit.part_number}** "
            f"({typed_hit.thread_size}, {typed_hit.mounting}, {typed_hit.sensing_dist_mm:g} mm, "
            f"{typed_hit.output_type} {typed_hit.logic}, {typed_hit.connection}, {typed_hit.switching_freq_hz} Hz)"
        )
        st.button(
            f"Load verified specs for {typed_hit.part_number}",
            key="load_typed_specs",
            on_click=_load_sensor_callback,
            args=(typed_hit,),
        )

    c1, c2 = st.columns(2)
    with c1:
        thread_size = st.selectbox("Thread Size", list(VALID_THREADS), key="thread_size")
        output_type = st.selectbox("Output Type", list(VALID_OUTPUTS), key="output_type")
        wire_type = st.selectbox("Wiring", list(VALID_WIRINGS), key="wire_type")
        mounting = st.selectbox("Mounting", list(VALID_MOUNTINGS), key="mounting")

    with c2:
        logic = st.selectbox("Switching Logic", list(VALID_LOGICS), key="logic")
        operating_voltage = st.number_input("Voltage (V DC)", min_value=5.0, max_value=48.0, step=1.0, key="operating_voltage")
        sensing_dist_mm = st.number_input("Sensing Distance (mm)", min_value=1.0, max_value=30.0, step=0.5, key="sensing_dist_mm")
        connection = st.selectbox("Connection", list(VALID_CONNECTIONS), key="connection")

    if thread_size == "M30" and st.session_state["min_freq_hz"] > 200:
        st.caption("ℹ️ Note: Most M30 drop-in sensors are rated 100–200 Hz. Lower Min Freq if your line is slow.")

    c3, c4, c5 = st.columns(3)
    with c3:
        min_freq_hz = st.number_input("Min Freq (Hz)", min_value=50, max_value=5000, step=50, key="min_freq_hz")
    with c4:
        order_qty = st.number_input("Order Qty", min_value=1, max_value=100, step=1, key="order_qty")
    with c5:
        plant_city = st.text_input("City / Area", placeholder="e.g. Pune, Bhopal", key="plant_city")

    include_oem_fallback = st.checkbox(
        "Show Imported OEM alternatives if no local Drop-In is found",
        key="include_oem_fallback",
    )

search_clicked = st.button("🔍 Find Compatible Replacements", type="primary", use_container_width=True)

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


# --- STEP 3: MATCH RESULTS & WHATSAPP ORDER (persisted across Qty/City edits) ---
active_query = st.session_state.get("last_search")
if active_query is not None:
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
        st.subheader("No Matching Drop-In Found")
        st.error("No electrically compatible drop-in replacement was found in the current catalog.")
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
        render_whatsapp_button(fallback_url, "📲 Ask an Engineer on WhatsApp", primary=True)
    else:
        exact_count = sum(1 for _, sc, _ in matches if sc == 100)
        tier_label = "Alternative OEM" if showing_oem_fallback else "Drop-In"
        if exact_count > 0:
            st.subheader(f"✅ Found {len(matches)} {tier_label} Match(es) ({exact_count} Exact)")
        else:
            st.subheader(f"⚠️ Found {len(matches)} Compatible {tier_label} Match(es) — Check Differences")

        for rank, (sensor, score, warnings) in enumerate(matches, start=1):
            if score == 100:
                badge_html = '<span class="badge-exact">100/100 EXACT DROP-IN</span>'
            elif score >= 80:
                badge_html = f'<span class="badge-good">{score}/100 GOOD MATCH</span>'
            else:
                badge_html = f'<span class="badge-verify">{score}/100 VERIFY CAREFULLY</span>'

            with st.container(border=True):
                tier_tag = " *(Imported OEM)*" if sensor.part_tier != "Drop_In" else ""
                st.markdown(f"### #{rank} {sensor.brand} `{sensor.part_number}`{tier_tag}")
                st.markdown(badge_html, unsafe_allow_html=True)

                diffs = describe_spec_diffs(
                    sensor=sensor,
                    mounting=active_query["mounting"],
                    connection=active_query["connection"],
                    sensing_dist_mm=active_query["sensing_dist_mm"],
                    min_freq_hz=active_query["min_freq_hz"],
                    reference_sensor=ref_sensor,
                )
                st.markdown("")
                render_diff_pills(diffs)

                m1, m2, m3 = st.columns(3)
                m1.metric("Unit Price", f"₹{sensor.approx_price_inr:,}")
                m2.metric(
                    "Est. Savings / pc",
                    f"₹{sensor.savings_inr:,}" if sensor.savings_inr > 0 else "—",
                    f"{sensor.savings_pct}% off" if sensor.savings_inr > 0 else None,
                )
                m3.metric(
                    "Est. Dispatch",
                    f"{sensor.lead_time_days} days",
                    f"{sensor.days_saved} days faster" if sensor.days_saved > 0 else None,
                )

                total_price = sensor.approx_price_inr * order_qty
                total_savings = sensor.savings_inr * order_qty
                summary_parts = [f"**Est. total ({order_qty} pcs):** ₹{total_price:,}"]
                if total_savings > 0:
                    summary_parts.append(f"**Est. savings:** ₹{total_savings:,}")
                if sensor.baseline_label:
                    summary_parts.append(f"_{sensor.baseline_label}_")
                st.caption(" • ".join(summary_parts))

                spec_text = (
                    f"{sensor.thread_size} • {sensor.mounting} • "
                    f"{sensor.sensing_dist_mm:g} mm • {sensor.output_type} {sensor.logic} • "
                    f"{sensor.wire_type} • {int(sensor.v_min)}–{int(sensor.v_max)}V DC • "
                    f"{sensor.connection} • {sensor.switching_freq_hz} Hz • "
                    f"{sensor.ip_rating} • {sensor.body_length_mm} mm • {sensor.housing_material}"
                )
                st.markdown(
                    f'<div class="spec-meta"><strong>Specs:</strong> {html.escape(spec_text)}</div>',
                    unsafe_allow_html=True,
                )

                if warnings:
                    for w in warnings:
                        st.warning(w, icon="⚠️")
                else:
                    st.success("All checked electrical and mechanical parameters match.", icon="✅")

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
                    f"📲 Inquire / Order {sensor.part_number} on WhatsApp",
                    primary=(rank == 1),
                )

    st.caption(
        "**Disclaimer:** Recommended technical equivalent based on catalog data. "
        "Verify mounting clearance, wiring pinout, IP rating, and switching frequency "
        "against the manufacturer datasheet before final installation."
    )
