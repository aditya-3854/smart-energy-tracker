# Device API integration notes

## Register a device

Sign in to the web app and use **Smart meter devices → Register device**. Copy the generated token immediately. The token is displayed once; the database stores only its SHA-256 hash.

## Send a reading

Use HTTPS for deployed systems. Replace placeholders with your registered values:

```bash
curl -X POST "https://YOUR-HOST/api/iot/readings" \
  -H "Content-Type: application/json" \
  -H "X-Device-ID: set_DEVICE_ID" \
  -H "X-Device-Token: DEVICE_SECRET_TOKEN" \
  -d '{"voltage_v":230.1,"current_a":4.2,"active_power_w":850,"power_factor":0.96,"energy_import_kwh":123.456}'
```

The `energy_import_kwh` field is a **cumulative counter**, not the last interval's kWh. The first reading establishes a baseline. On later readings, positive counter differences are stored as usage records. A counter reset/rollover should be handled deliberately before production deployment.

Optional fields: `voltage_v` (0–1000), `current_a` (0–10000), `active_power_w` (0–10,000,000), `power_factor` (-1–1), `energy_import_kwh` (0–1,000,000,000). At least one measurement is required.

## Endpoint reference

- `POST /api/iot/readings`: device-authenticated telemetry ingestion.
- `GET /api/devices`: signed-in user's registered devices.
- `POST /api/devices`: register a device; returns secret token once.
- `GET /api/devices/<device_id>/latest`: latest telemetry for a device owned by the signed-in user.

The prototype currently supports one cumulative kWh counter per registered device. For per-appliance measurement, register a separate meter for each measured appliance/circuit and associate it with an appliance in a future schema migration. Do not send mains voltage to a development board directly; use a properly rated meter and isolated interface, installed by a qualified professional.
