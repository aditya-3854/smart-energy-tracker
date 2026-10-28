import os
import sqlite3
import csv
import io
import secrets
import hashlib
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask, flash, g, jsonify, redirect, render_template,
    request, session, url_for, Response, send_from_directory
)
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()
BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
INSTANCE_DIR.mkdir(exist_ok=True)
DATABASE = INSTANCE_DIR / "energy.db"

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-this-secret"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=False,  # Enable when deployed behind HTTPS.
)
csrf = CSRFProtect(app)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS appliances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            watts REAL NOT NULL CHECK(watts > 0 AND watts <= 100000),
            hours_per_day REAL NOT NULL CHECK(hours_per_day >= 0 AND hours_per_day <= 24),
            days_per_month INTEGER NOT NULL CHECK(days_per_month >= 1 AND days_per_month <= 31),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            appliance_id INTEGER,
            source TEXT NOT NULL DEFAULT 'manual',
            energy_kwh REAL NOT NULL CHECK(energy_kwh >= 0),
            recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(appliance_id) REFERENCES appliances(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_appliances_user ON appliances(user_id);
        CREATE INDEX IF NOT EXISTS idx_readings_user_date ON readings(user_id, recorded_at);
        CREATE TABLE IF NOT EXISTS devices (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            device_type TEXT NOT NULL DEFAULT 'gateway',
            phase_type TEXT NOT NULL DEFAULT 'single-phase',
            token_hash TEXT NOT NULL,
            last_seen TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS device_telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id TEXT NOT NULL,
            voltage_v REAL,
            current_a REAL,
            active_power_w REAL,
            power_factor REAL,
            energy_import_kwh REAL,
            received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(device_id) REFERENCES devices(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_telemetry_device_time ON device_telemetry(device_id, received_at);
    """)
    # Safe migration for databases created by the earlier starter version.
    columns = [row[1] for row in db.execute("PRAGMA table_info(users)").fetchall()]
    if "tariff_per_kwh" not in columns:
        db.execute("ALTER TABLE users ADD COLUMN tariff_per_kwh REAL NOT NULL DEFAULT 7.0")
    if "monthly_budget" not in columns:
        db.execute("ALTER TABLE users ADD COLUMN monthly_budget REAL NOT NULL DEFAULT 2000.0")
    db.commit()
    db.close()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.route("/service-worker.js")
def service_worker():
    """Serve the PWA worker at the site root so it can control the app."""
    response = send_from_directory(BASE_DIR / "static", "service-worker.js", mimetype="application/javascript")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["Service-Worker-Allowed"] = "/"
    return response


@app.route("/")
def home():
    return redirect(url_for("dashboard" if session.get("user_id") else "login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or len(name) > 80 or not email or len(email) > 254:
            flash("Please enter a valid name and email address.", "error")
            return render_template("register.html")
        if len(password) < 8:
            flash("Use a password with at least 8 characters.", "error")
            return render_template("register.html")
        db = get_db()
        try:
            cursor = db.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, generate_password_hash(password))
            )
            user_id = cursor.lastrowid
            demo = [
                ("Ceiling fan", 75, 8, 30),
                ("LED lights", 12, 6, 30),
                ("Refrigerator", 180, 10, 30),
                ("Laptop", 65, 5, 26),
                ("Air conditioner", 1200, 4, 20),
            ]
            db.executemany(
                """INSERT INTO appliances
                   (user_id, name, watts, hours_per_day, days_per_month)
                   VALUES (?, ?, ?, ?, ?)""",
                [(user_id, *item) for item in demo]
            )
            db.commit()
        except sqlite3.IntegrityError:
            flash("That email is already registered. Please log in.", "error")
            return render_template("register.html")
        session.clear()
        session["user_id"] = user_id
        session["user_name"] = name
        return redirect(url_for("dashboard"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT id, name, password_hash FROM users WHERE email = ?", (email,)
        ).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            return redirect(url_for("dashboard"))
        flash("Email or password is incorrect.", "error")
    return render_template("login.html")


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html", user_name=session.get("user_name", "User"))


@app.get("/api/dashboard")
@login_required
def dashboard_api():
    db = get_db()
    user_id = session["user_id"]
    user = db.execute(
        "SELECT tariff_per_kwh, monthly_budget FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    tariff = float(user["tariff_per_kwh"]) if user else 7.0
    monthly_budget = float(user["monthly_budget"]) if user else 2000.0

    appliances = db.execute(
        """SELECT id, name, watts, hours_per_day, days_per_month
           FROM appliances WHERE user_id = ? ORDER BY name""", (user_id,)
    ).fetchall()
    estimated_appliances = []
    for item in appliances:
        monthly_kwh = item["watts"] * item["hours_per_day"] * item["days_per_month"] / 1000
        estimated_appliances.append({
            "id": item["id"], "name": item["name"], "watts": item["watts"],
            "hours_per_day": item["hours_per_day"], "days_per_month": item["days_per_month"],
            "monthly_kwh": round(monthly_kwh, 2),
        })
    estimated_total = round(sum(x["monthly_kwh"] for x in estimated_appliances), 2)

    today = date.today()
    month_start = today.replace(day=1).isoformat()
    month_end = (today + timedelta(days=1)).isoformat()
    reading_rows = db.execute(
        """SELECT COALESCE(SUM(energy_kwh), 0) AS total, COUNT(*) AS count
           FROM readings WHERE user_id = ? AND date(recorded_at) >= ? AND date(recorded_at) < ?""",
        (user_id, month_start, month_end)
    ).fetchone()
    has_readings_this_month = reading_rows["count"] > 0
    actual_total = round(float(reading_rows["total"]), 2)
    month_total = actual_total if has_readings_this_month else estimated_total

    # Build a seven-day history. Real readings are shown for dates with records;
    # days without readings remain zero rather than being invented.
    labels = []
    values = []
    has_any_recent_readings = False
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        labels.append(day.strftime("%d %b"))
        row = db.execute(
            """SELECT COALESCE(SUM(energy_kwh), 0) AS total, COUNT(*) AS count
               FROM readings WHERE user_id = ? AND date(recorded_at) = ?""",
            (user_id, day.isoformat())
        ).fetchone()
        values.append(round(float(row["total"]), 2))
        if row["count"] > 0:
            has_any_recent_readings = True

    if not has_any_recent_readings:
        # Clearly marked estimate until the user records real usage.
        daily_avg = estimated_total / 30
        values = [round(daily_avg * (0.78 + ((i * 13) % 7) / 20), 2) for i in range(7)]
        trend_mode = "Illustrative estimate"
    else:
        trend_mode = "Recorded readings (days without readings show 0)"

    recent = db.execute(
        """SELECT r.id, r.energy_kwh, r.source, r.recorded_at,
                  COALESCE(a.name, 'General meter reading') AS appliance_name
           FROM readings r LEFT JOIN appliances a ON a.id = r.appliance_id
           WHERE r.user_id = ?
           ORDER BY r.recorded_at DESC, r.id DESC LIMIT 10""",
        (user_id,)
    ).fetchall()

    return jsonify({
        "summary": {
            "monthly_kwh": month_total,
            "estimated_bill": round(month_total * tariff, 2),
            "tariff": tariff,
            "appliance_count": len(estimated_appliances),
            "daily_average": round(month_total / max(today.day, 1), 2)
                if has_readings_this_month else round(estimated_total / 30, 2),
            "has_readings_this_month": has_readings_this_month,
            "monthly_budget": monthly_budget,
            "budget_used_percent": round((month_total * tariff / monthly_budget) * 100, 1) if monthly_budget > 0 else 0,
            "budget_status": "over" if month_total * tariff > monthly_budget else ("near" if month_total * tariff >= monthly_budget * 0.8 else "ok"),
        },
        "appliances": estimated_appliances,
        "trend": {"labels": labels, "values": values, "mode": trend_mode},
        "readings": [{
            "id": r["id"], "energy_kwh": r["energy_kwh"], "source": r["source"],
            "recorded_at": r["recorded_at"], "appliance_name": r["appliance_name"]
        } for r in recent],
        "data_note": (
            "This month's total uses saved readings because readings exist for this month."
            if has_readings_this_month else
            "No readings saved this month yet. Summary uses appliance estimates; trend is illustrative."
        )
    })


@app.post("/api/appliances")
@login_required
def add_appliance():
    payload = request.get_json(silent=True) or {}
    name = str(payload.get("name", "")).strip()
    try:
        watts = float(payload.get("watts"))
        hours = float(payload.get("hours_per_day"))
        days = int(payload.get("days_per_month"))
    except (TypeError, ValueError):
        return jsonify(error="Enter valid appliance values."), 400
    if not name or len(name) > 80 or not (0 < watts <= 100000) or not (0 <= hours <= 24) or not (1 <= days <= 31):
        return jsonify(error="Check appliance name, watts, daily hours and days per month."), 400
    db = get_db()
    db.execute("INSERT INTO appliances (user_id,name,watts,hours_per_day,days_per_month) VALUES (?,?,?,?,?)",
               (session["user_id"], name, watts, hours, days))
    db.commit()
    return jsonify(message="Appliance added."), 201


@app.get("/api/devices")
@login_required
def list_devices():
    rows = get_db().execute(
        "SELECT id,name,device_type,phase_type,last_seen,created_at FROM devices WHERE user_id=? ORDER BY created_at DESC",
        (session["user_id"],)
    ).fetchall()
    return jsonify(devices=[dict(r) for r in rows])


@app.post("/api/devices")
@login_required
def create_device():
    payload = request.get_json(silent=True) or {}
    name = str(payload.get("name", "")).strip()
    phase = str(payload.get("phase_type", "single-phase"))
    device_type = str(payload.get("device_type", "gateway"))
    if not name or len(name) > 80:
        return jsonify(error="Device name is required (maximum 80 characters)."), 400
    if phase not in ("single-phase", "three-phase"):
        return jsonify(error="Phase type must be single-phase or three-phase."), 400
    if device_type not in ("main-meter", "appliance-meter", "gateway"):
        return jsonify(error="Unsupported device type."), 400
    device_id = "set_" + secrets.token_hex(6)
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    db = get_db()
    db.execute("INSERT INTO devices (id,user_id,name,device_type,phase_type,token_hash) VALUES (?,?,?,?,?,?)",
               (device_id, session["user_id"], name, device_type, phase, token_hash))
    db.commit()
    # The token is shown only once; only its SHA-256 hash is stored.
    return jsonify(message="Device registered. Copy the token now; it will not be shown again.",
                   device={"id": device_id, "name": name, "device_type": device_type, "phase_type": phase},
                   device_token=token), 201


@csrf.exempt
@app.post("/api/iot/readings")
def ingest_iot_reading():
    """Device ingestion endpoint. Authenticate with X-Device-Token over HTTPS."""
    device_id = str(request.headers.get("X-Device-ID", "")).strip()
    token = request.headers.get("X-Device-Token", "")
    if not device_id or not token:
        return jsonify(error="Missing X-Device-ID or X-Device-Token."), 401
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    db = get_db()
    device = db.execute("SELECT id,user_id,name,token_hash FROM devices WHERE id=?", (device_id,)).fetchone()
    if not device or not secrets.compare_digest(device["token_hash"], token_hash):
        return jsonify(error="Invalid device credentials."), 401
    payload = request.get_json(silent=True) or {}
    def optional_number(key, low, high):
        value = payload.get(key)
        if value is None or value == "":
            return None
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(key)
        if not (low <= value <= high):
            raise ValueError(key)
        return value
    try:
        voltage = optional_number("voltage_v", 0, 1000)
        current = optional_number("current_a", 0, 10000)
        power = optional_number("active_power_w", 0, 10000000)
        pf = optional_number("power_factor", -1, 1)
        energy = optional_number("energy_import_kwh", 0, 1000000000)
    except ValueError as exc:
        return jsonify(error=f"Invalid measurement: {exc.args[0]}"), 400
    if all(v is None for v in (voltage, current, power, pf, energy)):
        return jsonify(error="Provide at least one measurement."), 400
    now = datetime.utcnow().isoformat(sep=" ", timespec="seconds")
    db.execute("INSERT INTO device_telemetry (device_id,voltage_v,current_a,active_power_w,power_factor,energy_import_kwh,received_at) VALUES (?,?,?,?,?,?,?)",
               (device_id, voltage, current, power, pf, energy, now))
    db.execute("UPDATE devices SET last_seen=? WHERE id=?", (now, device_id))
    # energy_import_kwh is a cumulative meter counter, so only positive counter deltas become usage records.
    if energy is not None:
        previous = db.execute("SELECT energy_import_kwh FROM device_telemetry WHERE device_id=? AND id < (SELECT MAX(id) FROM device_telemetry WHERE device_id=?) AND energy_import_kwh IS NOT NULL ORDER BY id DESC LIMIT 1", (device_id, device_id)).fetchone()
        if previous:
            delta = energy - float(previous["energy_import_kwh"])
            if 0 < delta <= 100000:
                db.execute("INSERT INTO readings (user_id, appliance_id, source, energy_kwh, recorded_at) VALUES (?, NULL, ?, ?, ?)",
                           (device["user_id"], "iot:" + device["name"], delta, now))
    db.commit()
    return jsonify(message="Telemetry accepted.", device_id=device_id, received_at=now), 202


@app.get("/api/devices/<device_id>/latest")
@login_required
def latest_device_reading(device_id):
    row = get_db().execute(
        """SELECT d.id,d.name,d.device_type,d.phase_type,d.last_seen,t.voltage_v,t.current_a,
                  t.active_power_w,t.power_factor,t.energy_import_kwh,t.received_at
           FROM devices d LEFT JOIN device_telemetry t ON t.id=(SELECT MAX(id) FROM device_telemetry WHERE device_id=d.id)
           WHERE d.id=? AND d.user_id=?""",
        (device_id, session["user_id"])
    ).fetchone()
    if not row:
        return jsonify(error="Device not found."), 404
    result = dict(row)
    result["online"] = bool(result["last_seen"] and (datetime.utcnow() - datetime.fromisoformat(result["last_seen"])).total_seconds() < 180)
    return jsonify(device=result)


@app.post("/api/settings/tariff")
@login_required
def update_tariff():
    payload = request.get_json(silent=True) or {}
    try:
        tariff = float(payload.get("tariff_per_kwh"))
    except (TypeError, ValueError):
        return jsonify(error="Enter a valid tariff amount."), 400
    if not (0 < tariff <= 10000):
        return jsonify(error="Tariff must be greater than 0 and no more than 10000 per kWh."), 400
    db = get_db()
    db.execute(
        "UPDATE users SET tariff_per_kwh = ? WHERE id = ?",
        (tariff, session["user_id"])
    )
    db.commit()
    return jsonify(message="Tariff saved.", tariff_per_kwh=tariff)


@app.post("/api/settings/budget")
@login_required
def update_budget():
    payload = request.get_json(silent=True) or {}
    try:
        budget = float(payload.get("monthly_budget"))
    except (TypeError, ValueError):
        return jsonify(error="Enter a valid monthly budget."), 400
    if not (1 <= budget <= 100000000):
        return jsonify(error="Monthly budget must be between ₹1 and ₹10,00,00,000."), 400
    db = get_db()
    db.execute(
        "UPDATE users SET monthly_budget = ? WHERE id = ?",
        (budget, session["user_id"])
    )
    db.commit()
    return jsonify(message="Monthly budget saved.", monthly_budget=budget)


@app.post("/api/readings")
@login_required
def add_reading():
    payload = request.get_json(silent=True) or {}
    try:
        energy = float(payload.get("energy_kwh"))
        recorded_date = date.fromisoformat(str(payload.get("recorded_date", "")))
        appliance_id_raw = payload.get("appliance_id") or None
        appliance_id = int(appliance_id_raw) if appliance_id_raw else None
    except (TypeError, ValueError):
        return jsonify(error="Enter a valid date, energy value, and appliance."), 400
    if not (0 < energy <= 1000000):
        return jsonify(error="Energy must be greater than 0 and at most 1,000,000 kWh."), 400
    if recorded_date > date.today():
        return jsonify(error="Reading date cannot be in the future."), 400

    db = get_db()
    if appliance_id is not None:
        found = db.execute(
            "SELECT id FROM appliances WHERE id = ? AND user_id = ?",
            (appliance_id, session["user_id"])
        ).fetchone()
        if not found:
            return jsonify(error="Selected appliance was not found."), 400

    # Store date at noon so local-date grouping is stable for this starter.
    recorded_at = datetime.combine(recorded_date, datetime.min.time()).replace(hour=12).isoformat(sep=" ")
    db.execute(
        """INSERT INTO readings (user_id, appliance_id, source, energy_kwh, recorded_at)
           VALUES (?, ?, 'manual', ?, ?)""",
        (session["user_id"], appliance_id, energy, recorded_at)
    )
    db.commit()
    return jsonify(message="Usage reading saved.", energy_kwh=energy), 201



def _parse_report_dates():
    """Validate report dates and return (start_date, end_date, error)."""
    try:
        start = date.fromisoformat(request.args.get("start", ""))
        end = date.fromisoformat(request.args.get("end", ""))
    except (TypeError, ValueError):
        return None, None, "Please select valid start and end dates."
    if end < start:
        return None, None, "End date must be on or after the start date."
    if (end - start).days > 3660:
        return None, None, "Choose a date range of 10 years or less."
    return start, end, None


def _daily_report(user_id, start, end):
    """Return every date in range; dates without readings are explicitly zero."""
    rows = get_db().execute(
        """SELECT date(recorded_at) AS day,
                  SUM(energy_kwh) AS total_kwh, COUNT(*) AS reading_count
           FROM readings
           WHERE user_id = ? AND date(recorded_at) >= ? AND date(recorded_at) <= ?
           GROUP BY date(recorded_at) ORDER BY day""",
        (user_id, start.isoformat(), end.isoformat())
    ).fetchall()
    by_day = {r["day"]: r for r in rows}
    result, current = [], start
    while current <= end:
        row = by_day.get(current.isoformat())
        result.append({
            "date": current.isoformat(),
            "energy_kwh": round(float(row["total_kwh"]), 3) if row else 0.0,
            "reading_count": int(row["reading_count"]) if row else 0,
        })
        current += timedelta(days=1)
    return result


@app.get("/api/reports/daily")
@login_required
def daily_report_api():
    start, end, error = _parse_report_dates()
    if error:
        return jsonify(error=error), 400
    days = _daily_report(session["user_id"], start, end)
    row = get_db().execute(
        "SELECT tariff_per_kwh FROM users WHERE id = ?", (session["user_id"],)
    ).fetchone()
    tariff = float(row["tariff_per_kwh"]) if row else 7.0
    total = round(sum(day["energy_kwh"] for day in days), 3)
    return jsonify({
        "start": start.isoformat(), "end": end.isoformat(),
        "days": days, "total_kwh": total, "tariff": tariff,
        "estimated_cost": round(total * tariff, 2),
        "note": "Days without saved readings are shown as 0 kWh. Cost uses your current tariff."
    })


@app.get("/reports/daily.csv")
@login_required
def daily_report_csv():
    start, end, error = _parse_report_dates()
    if error:
        return Response(error, status=400, mimetype="text/plain")
    days = _daily_report(session["user_id"], start, end)
    row = get_db().execute(
        "SELECT tariff_per_kwh FROM users WHERE id = ?", (session["user_id"],)
    ).fetchone()
    tariff = float(row["tariff_per_kwh"]) if row else 7.0
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Energy (kWh)", "Reading count", "Estimated cost (INR)", "Tariff (INR/kWh)"])
    for day in days:
        writer.writerow([
            day["date"], f'{day["energy_kwh"]:.3f}', day["reading_count"],
            f'{day["energy_kwh"] * tariff:.2f}', f"{tariff:.2f}"
        ])
    total = sum(day["energy_kwh"] for day in days)
    writer.writerow([])
    writer.writerow(["TOTAL", f"{total:.3f}", "", f"{total * tariff:.2f}", f"{tariff:.2f}"])
    filename = f"energy-report-{start.isoformat()}-to-{end.isoformat()}.csv"
    return Response(
        "\\ufeff" + output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@app.errorhandler(400)
def bad_request(_error):
    return jsonify(error="Invalid request. Refresh the page and try again."), 400


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=False)