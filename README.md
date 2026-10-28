# Smart Energy Tracker — Real App Prototype

A responsive Flask + SQLite web application for household energy monitoring. It includes login, appliance estimates, tariff and monthly budget settings, historical daily reports, CSV export, and an IoT-ready device registration/telemetry API.

## Run locally

1. Install Python 3.10+.
2. Open a terminal in this folder and create a virtual environment:
   - Windows: `py -m venv .venv` then `.\.venv\Scripts\activate`
   - macOS/Linux: `python3 -m venv .venv` then `source .venv/bin/activate`
3. Install dependencies: `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and set a strong `SECRET_KEY`.
5. Start: `python app.py`
6. Open `http://127.0.0.1:5000`, create an account, and explore the dashboard.

## Features

- Account registration/login with password hashing and CSRF protection.
- Appliance-based estimates clearly distinguished from saved readings.
- Tariff and monthly budget with threshold alerts.
- Daily date-range report and CSV export.
- Register single-phase/three-phase main meter, appliance meter, or gateway placeholders.
- Secure device-token issuance (shown once; only a hash is stored).
- IoT ingestion endpoint: `POST /api/iot/readings` with `X-Device-ID` and `X-Device-Token` headers.
- Latest telemetry endpoint for authenticated household users.

## Device API example

Use HTTPS in any real deployment. Example request body:

```json
{
  "voltage_v": 230.1,
  "current_a": 4.2,
  "active_power_w": 850,
  "power_factor": 0.96,
  "energy_import_kwh": 123.456
}
```

Headers:

- `Content-Type: application/json`
- `X-Device-ID: <registered-device-id>`
- `X-Device-Token: <secret-token-shown-once>`

The `energy_import_kwh` field must be a cumulative kWh counter. The app stores telemetry and adds positive counter differences to the energy history. For reliable production use, add device token rotation/revocation, rate limiting, TLS deployment, backups, monitoring and automated tests. Never expose device tokens in frontend JavaScript or public repositories.

## Important limitations

- Registering a device does not connect physical hardware by itself; a compatible meter/gateway and firmware are still required.
- The UI is a responsive web app that can be opened on a mobile browser. It is not yet a native Android/iOS app or published PWA.
- For many households, migrate from SQLite to a managed database and deploy behind HTTPS with secure cookie settings.
- All mains-connected equipment must be selected and installed by qualified professionals; do not connect an ESP32 directly to mains.
