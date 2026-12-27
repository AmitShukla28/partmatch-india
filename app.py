import io
import json
import os
from urllib.parse import quote
import streamlit as st

from part_matcher import load_database, find_drop_in_matches

# --- PAGE CONFIG ---
st.set_page_config(
    page_title="PartMatch India | 24-Hr Drop-In Finder",
    page_icon="⚡",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# Custom CSS for mobile touch targets and badges
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.2rem; padding-bottom: 2rem; max-width: 680px; }
    .badge-exact { background-color: #1b5e20; color: white; padding: 3px 9px; border-radius: 6px; font-size: 0.8rem; font-weight: 600; }
    .badge-good { background-color: #ef6c00; color: white; padding: 3px 9px; border-radius: 6px; font-size: 0.8rem; font-weight: 600; }
    .badge-verify { background-color: #c62828; color: white; padding: 3px 9px; border-radius: 6px; font-size: 0.8rem; font-weight: 600; }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- DEFAULT SESSION STATE ---
DEFAULTS = {
    "failed_part": "Omron E2E-X5ME1-M1",
    "thread_size": "M18",
    "mounting": "Flush",
    "sensing_dist_mm": 5.0,
    "output_type": "NPN",
    "logic": "NO",
    "wire_type": "3-wire",
    "operating_voltage": 24.0,
    "connection": "Cable",
    "min_freq_hz": 400,
}

for key, val in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = val


@st.cache_data
def get_db():
    return load_database("sensors_db.csv")


def get_default_api_key() -> str:
    env_key = os.getenv("GEMINI_API_KEY", "")
    if env_key:
        return env_key
    try:
        return st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        return ""


def extract_specs_with_gemini(image_bytes: bytes, api_key: str) -> dict:
    """Vision AI extraction using Gemini 3.5 Flash-Lite."""
    from google import genai
    from PIL import Image

    client = genai.Client(api_key=api_key)
    img = Image.open(io.BytesIO(image_bytes))

    prompt = """
    Read this industrial proximity sensor nameplate or datasheet image and return ONLY valid JSON with these keys:
    {
      "failed_part": "brand and model string",
      "thread_size": "M8" | "M12" | "M18" | "M30",
      "mounting": "Flush" | "Non-Flush",
      "sensing_dist_mm": float,
      "output_type": "NPN" | "PNP",
      "logic": "NO" | "NC",
      "wire_type": "3-wire" | "2-wire",
      "operating_voltage": float (e.g. 24.0),
      "connection": "Cable" | "M12 Connector",
      "min_freq_hz": int (default 400 if not visible)
    }
    If a field is unreadable, make the safest standard industrial estimate or omit it. Return raw JSON only.
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[prompt, img],
    )
    text = response.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(text)


def build_whatsapp_url(phone: str, failed_part: str, match_sensor, score: int, qty: int, city: str) -> str:
    clean_phone = "".join(ch for ch in phone if ch.isdigit())
    msg = (
        f"Hello PartMatch India,\n"
        f"Urgent Breakdown Replacement Order:\n"
        f"- Failed Part: {failed_part or 'Not specified'}\n"
        f"- Selected Replacement: {match_sensor.brand} {match_sensor.part_number}\n"
        f"- Match Score: {score}/100 (~INR {match_sensor.approx_price_inr})\n"
        f"- Quantity: {qty} pcs\n"
        f"- Delivery Location: {city or 'Not specified'}\n"
        f"Please confirm same-day stock & UPI payment details."
    )
    return f"https://wa.me/{clean_phone}?text={quote(msg)}"


def render_whatsapp_button(url: str, label: str, primary: bool = True):
    btn_bg = "#25D366" if primary else "#262730"
    st.markdown(
        f"""
        <a href="{url}" target="_blank" rel="noopener noreferrer"
           style="display:block; text-align:center; background-color:{btn_bg};
                  color:white; padding:0.65rem 1rem; border-radius:0.5rem;
                  text-decoration:none; font-weight:600; margin-top:0.5rem;">
           {label}
        </a>
        """,
        unsafe_allow_html=True,
    )


# --- SIDEBAR SETTINGS ---
with st.sidebar:
    st.header("Settings")
    whatsapp_number = st.text_input(
        "WhatsApp Order Number (with country code)",
        value="916388090374",
        help="Digits only, e.g., 919876543210",
    )
    gemini_api_key = st.text_input(
        "Gemini API Key (Optional for AI Photo Read)",
        value=get_default_api_key(),
        type="password",
    )
    st.caption("Leave API key blank to test manually or preview uploaded photos.")


# --- HEADER ---
st.title("⚡ PartMatch India")
st.caption("Snap a failed sensor nameplate or enter specs to find verified Indian drop-in replacements.")

# --- STEP 1: PHOTO UPLOAD / CAMERA ---
with st.expander("📷 Step 1: Upload or Capture Sensor Photo (Optional)", expanded=True):
    tab_upload, tab_cam = st.tabs(["Upload Image", "Use Phone Camera"])
    uploaded_file = None

    with tab_upload:
        f_up = st.file_uploader("Upload nameplate photo", type=["jpg", "jpeg", "png"], label_visibility="collapsed")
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
                st.info("Add a Gemini API key in the sidebar (top-left menu) to enable AI auto-fill, or verify specs manually below.")
            else:
                try:
                    with st.spinner("Reading nameplate specs..."):
                        extracted = extract_specs_with_gemini(uploaded_file.getvalue(), gemini_api_key)
                    for k, v in extracted.items():
                        if k in st.session_state and v is not None:
                            st.session_state[k] = v
                    st.success("Specs extracted! Review and confirm below before matching.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Could not auto-extract specs ({e}). Please enter them manually below.")


# --- STEP 2: SPEC CONFIRMATION FORM ---
st.subheader("🔧 Step 2: Confirm Sensor Specs")

with st.container(border=True):
    failed_part = st.text_input("Failed / OEM Part Number (Optional)", key="failed_part")

    c1, c2 = st.columns(2)
    with c1:
        thread_size = st.selectbox("Thread Size", ["M8", "M12", "M18", "M30"], key="thread_size")
        output_type = st.selectbox("Output Type", ["NPN", "PNP"], key="output_type")
        wire_type = st.selectbox("Wiring", ["3-wire", "2-wire"], key="wire_type")
        mounting = st.selectbox("Mounting", ["Flush", "Non-Flush"], key="mounting")

    with c2:
        logic = st.selectbox("Switching Logic", ["NO", "NC"], key="logic")
        operating_voltage = st.number_input("Voltage (V DC)", min_value=5.0, max_value=48.0, step=1.0, key="operating_voltage")
        sensing_dist_mm = st.number_input("Sensing Distance (mm)", min_value=1.0, max_value=30.0, step=0.5, key="sensing_dist_mm")
        connection = st.selectbox("Connection", ["Cable", "M12 Connector"], key="connection")

    c3, c4, c5 = st.columns(3)
    with c3:
        min_freq_hz = st.number_input("Min Freq (Hz)", min_value=50, max_value=5000, step=50, key="min_freq_hz")
    with c4:
        order_qty = st.number_input("Order Qty", min_value=1, max_value=100, value=2, step=1)
    with c5:
        plant_city = st.text_input("City / Area", value="Bhopal")

search_clicked = st.button("🔍 Find Verified Drop-In Replacements", type="primary", use_container_width=True)


# --- STEP 3: MATCH RESULTS & WHATSAPP ORDER ---
if search_clicked:
    db = get_db()
    matches = find_drop_in_matches(
        db=db,
        thread_size=thread_size,
        output_type=output_type,
        logic=logic,
        wire_type=wire_type,
        operating_voltage=operating_voltage,
        sensing_dist_mm=sensing_dist_mm,
        mounting=mounting,
        connection=connection,
        min_freq_hz=int(min_freq_hz),
        failed_part=failed_part,
    )

    st.subheader(f"✅ Found {len(matches)} Electrically Safe Match(es)")

    if not matches:
        st.error("No 100% electrically safe drop-in found in the current database.")
        fallback_msg = (
            f"Hello PartMatch India, I need an urgent manual match for: {failed_part} "
            f"({thread_size}, {mounting}, {sensing_dist_mm}mm, {output_type} {logic}, {operating_voltage}V, {connection})."
        )
        clean_phone = "".join(ch for ch in whatsapp_number if ch.isdigit())
        fallback_url = f"https://wa.me/{clean_phone}?text={quote(fallback_msg)}"
        render_whatsapp_button(fallback_url, "📲 Ask an Engineer on WhatsApp", primary=True)
    else:
        for rank, (sensor, score, warnings) in enumerate(matches, start=1):
            if score == 100:
                badge_html = '<span class="badge-exact">100/100 EXACT DROP-IN</span>'
            elif score >= 80:
                badge_html = f'<span class="badge-good">{score}/100 GOOD MATCH</span>'
            else:
                badge_html = f'<span class="badge-verify">{score}/100 VERIFY CAREFULLY</span>'

            with st.container(border=True):
                st.markdown(f"### #{rank} {sensor.brand} `{sensor.part_number}`")
                st.markdown(badge_html, unsafe_allow_html=True)

                m1, m2, m3 = st.columns(3)
                m1.metric("Drop-In Price", f"₹{sensor.approx_price_inr:,}")
                m2.metric(
                    "Est. Savings",
                    f"₹{sensor.savings_inr:,}" if sensor.savings_inr > 0 else "—",
                    f"{sensor.savings_pct}% off" if sensor.savings_inr > 0 else None,
                )
                m3.metric(
                    "Delivery",
                    f"{sensor.lead_time_days} days",
                    f"{sensor.days_saved} days faster" if sensor.days_saved > 0 else None,
                )

                st.write(
                    f"**Specs:** {sensor.thread_size} • {sensor.mounting} • {sensor.sensing_dist_mm} mm • "
                    f"{sensor.output_type} {sensor.logic} • {sensor.wire_type} • "
                    f"{int(sensor.v_min)}–{int(sensor.v_max)}V DC • {sensor.connection} • "
                    f"{sensor.switching_freq_hz} Hz • {sensor.ip_rating}"
                )

                if warnings:
                    for w in warnings:
                        st.warning(w, icon="⚠️")
                else:
                    st.success("All hard and soft parameters match.", icon="✅")

                wa_url = build_whatsapp_url(
                    phone=whatsapp_number,
                    failed_part=failed_part,
                    match_sensor=sensor,
                    score=score,
                    qty=order_qty,
                    city=plant_city,
                )
                render_whatsapp_button(
                    wa_url,
                    f"📲 Order {sensor.part_number} on WhatsApp",
                    primary=(rank == 1),
                )

    st.caption(
        "**Disclaimer:** Recommended technical equivalent. Verify mechanical clearance "
        "and switching frequency before final installation."
    )
