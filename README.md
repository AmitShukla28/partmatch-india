<p align="center">
  <img src="assets/partmatch_logo.png" alt="PartMatch India" width="420" />
</p>

# PartMatch India

Streamlit app for matching failed industrial proximity sensors (Omron, Sick, IFM, Pepperl+Fuchs, Schneider) to compatible Indian drop-in replacements (Autonics, Selec, Multispan) with cost and lead-time comparisons and WhatsApp inquiry links.

## Features

- **Photo / Camera Extraction (Optional):** Reads sensor nameplate images using Gemini 3.5 Flash-Lite with structured JSON output (`SensorSpecExtraction`), image resizing, and strict input sanitization.
- **Catalog Auto-Fill:** Pick or type any known OEM / drop-in model in `sensors_db.csv` to load verified specs in one tap.
- **Electrical & Mechanical Matching:** Enforces strict hard rules (thread size, output type, NO/NC logic, wiring, supply voltage range) and scores soft differences (mounting, connection, sensing distance, switching frequency, housing length, IP rating, and housing material).
- **Clear Diffs & Order Totals:** Shows only what differs from the requested spec, keeps results persisted while editing order quantity or city, labels whether savings use an exact OEM part or a category median, and generates pre-filled WhatsApp inquiry links.
- **Zero-Match Diagnostics:** Explains which filter eliminated all candidates and optionally falls back to Imported OEM alternatives.

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Configuration

Set values via environment variables or `.streamlit/secrets.toml` (never commit secrets):

| Variable | Purpose | Default |
|---|---|---|
| `GEMINI_API_KEY` | Enables AI photo spec extraction | Optional (leave blank for manual/catalog search) |
| `WHATSAPP_NUMBER` | Destination WhatsApp number (digits with country code) | Configured in sidebar or env/secrets |

Example `.streamlit/secrets.toml`:

```toml
GEMINI_API_KEY = "your-api-key"
WHATSAPP_NUMBER = "919876543210"
```

## Database (`sensors_db.csv`)

Columns: `part_number`, `brand`, `thread_size`, `mounting`, `sensing_dist_mm`, `output_type`, `logic`, `wiring`, `voltage_min`, `voltage_max`, `connection`, `ip_rating`, `switching_freq_hz`, `body_length_mm`, `housing_material`, `part_tier` (`Drop_In` or `Imported_OEM`), `approx_price_inr`, `lead_time_days`.

Known catalog gaps to expand over time:
- Add `2-wire` and `NPN NC` sensors (currently 0 rows).
- Add `Imported_OEM` rows for M8 NPN and M30 NPN baselines.
- Verify `Selec PIS-M18-8-NO-PNP-C` mounting spec (`Flush` vs `Non-Flush` on `PIS-M18-8-NO-PNP`).

## Tests

```bash
pytest
```