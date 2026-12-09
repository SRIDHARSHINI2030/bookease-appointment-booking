"""BookEase - appointment booking website with an admin dashboard.

Run:  pip install -r requirements.txt
      flask --app app init-db --demo     # create the database (with sample data)
      flask --app app run
"""
import csv
import io
import os
import secrets
import sqlite3
import string
from datetime import date, datetime, timedelta
from functools import wraps

import click
from flask import (Flask, Response, abort, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from scheduling import generate_slots, overlaps, parse_hhmm

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
STATUSES = ["booked", "completed", "cancelled", "no-show"]
BOOKING_WINDOW_DAYS = 60


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", secrets.token_hex(16)),
        DATABASE=os.environ.get("DATABASE", os.path.join(BASE_DIR, "bookease.db")),
        BUSINESS_NAME=os.environ.get("BUSINESS_NAME", "Lotus Wellness Studio"),
        CURRENCY=os.environ.get("CURRENCY", "$"),
        SLOT_STEP_MIN=int(os.environ.get("SLOT_STEP_MIN", 30)),
        ADMIN_PASSWORD_HASH=generate_password_hash(os.environ.get("ADMIN_PASSWORD", "admin123")),
    )
    if test_config:
        app.config.update(test_config)

    # ---------- database ----------
    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def init_db(demo=False):
        db = get_db()
        with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as f:
            db.executescript(f.read())
        if db.execute("SELECT COUNT(*) FROM hours").fetchone()[0] == 0:
            for day in range(7):
                db.execute("INSERT INTO hours (weekday, open_time, close_time, closed) VALUES (?, '09:00', '18:00', ?)",
                           (day, 1 if day == 6 else 0))
        if db.execute("SELECT COUNT(*) FROM services").fetchone()[0] == 0:
            db.executemany(
                "INSERT INTO services (name, description, duration_min, price) VALUES (?, ?, ?, ?)",
                [
                    ("Classic Haircut", "Consultation, wash, precision cut and blow-dry.", 30, 25),
                    ("Hair Spa Treatment", "Deep-conditioning treatment with scalp massage.", 60, 45),
                    ("Glow Facial", "Cleanse, exfoliation, mask and hydration for all skin types.", 60, 55),
                    ("Full Body Massage", "Relaxing aromatherapy massage to release tension.", 90, 80),
                    ("Manicure & Pedicure", "Nail shaping, cuticle care, polish and hand massage.", 60, 40),
                ],
            )
        if demo and db.execute("SELECT COUNT(*) FROM appointments").fetchone()[0] == 0:
            seed_demo_appointments(db)
        db.commit()

    def seed_demo_appointments(db):
        names = ["Priya Sharma", "Daniel Moore", "Aisha Khan", "Liam Carter", "Meera Iyer",
                 "Sofia Rossi", "Arjun Nair", "Emma Wilson", "Kavya Reddy", "Noah Brown"]
        services = db.execute("SELECT id, duration_min FROM services").fetchall()
        today = date.today()
        plan = [(-2, "10:00", "completed"), (-1, "11:00", "completed"), (-1, "15:00", "no-show"),
                (0, "09:30", "completed"), (0, "11:00", "booked"), (0, "14:00", "booked"),
                (0, "16:00", "booked"), (1, "10:00", "booked"), (1, "13:30", "cancelled"),
                (2, "12:00", "booked"), (3, "15:30", "booked"), (4, "10:30", "booked")]
        for i, (offset, hhmm, status) in enumerate(plan):
            day = today + timedelta(days=offset)
            if day.weekday() == 6:
                day += timedelta(days=1)
            svc = services[i % len(services)]
            start = datetime.combine(day, parse_hhmm(hhmm))
            end = start + timedelta(minutes=svc["duration_min"])
            db.execute(
                "INSERT INTO appointments (ref, service_id, customer_name, phone, email, notes, start_at, end_at, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, '', ?, ?, ?, ?)",
                (new_ref(), svc["id"], names[i % len(names)], f"+1 555 01{i:02d}",
                 names[i % len(names)].split()[0].lower() + "@example.com",
                 start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes"), status,
                 datetime.now().isoformat(timespec="seconds")),
            )

    @app.cli.command("init-db")
    @click.option("--demo", is_flag=True, help="Also add sample appointments.")
    def init_db_command(demo):
        """Create tables and default data."""
        init_db(demo=demo)
        click.echo("Database ready.")

    app.init_db = init_db

    # ---------- helpers ----------
    def new_ref():
        return "BK-" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))

    def hours_for(day):
        return get_db().execute("SELECT * FROM hours WHERE weekday = ?", (day.weekday(),)).fetchone()

    def booked_intervals(day, exclude_id=None):
        rows = get_db().execute(
            "SELECT id, start_at, end_at FROM appointments WHERE status IN ('booked', 'completed')"
            " AND substr(start_at, 1, 10) = ?", (day.isoformat(),)).fetchall()
        return [(datetime.fromisoformat(r["start_at"]), datetime.fromisoformat(r["end_at"]))
                for r in rows if r["id"] != exclude_id]

    def available_slots(service, day):
        hrs = hours_for(day)
        if hrs is None or hrs["closed"]:
            return None
        return generate_slots(day, parse_hhmm(hrs["open_time"]), parse_hhmm(hrs["close_time"]),
                              service["duration_min"], booked_intervals(day),
                              step_min=app.config["SLOT_STEP_MIN"], now=datetime.now())

    def parse_day(value):
        try:
            day = date.fromisoformat(value)
        except (TypeError, ValueError):
            return None
        if day < date.today() or day > date.today() + timedelta(days=BOOKING_WINDOW_DAYS):
            return None
        return day

    def active_service(service_id):
        return get_db().execute("SELECT * FROM services WHERE id = ? AND active = 1", (service_id,)).fetchone()

    @app.template_filter("money")
    def money(value):
        return f"{app.config['CURRENCY']}{value:,.0f}"

    @app.template_filter("nice_dt")
    def nice_dt(value):
        return datetime.fromisoformat(value).strftime("%a %d %b %Y, %I:%M %p")

    @app.context_processor
    def inject_globals():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return {"business": app.config["BUSINESS_NAME"], "csrf_token": session["csrf"]}

    @app.before_request
    def csrf_protect():
        if request.method == "POST" and request.form.get("csrf") != session.get("csrf"):
            abort(400, "Invalid form token, please reload the page and try again.")

    def admin_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("admin"):
                return redirect(url_for("admin_login", next=request.path))
            return view(*args, **kwargs)
        return wrapped

    # ---------- public pages ----------
    @app.route("/")
    def index():
        db = get_db()
        services = db.execute("SELECT * FROM services WHERE active = 1 ORDER BY price").fetchall()
        hours = db.execute("SELECT * FROM hours ORDER BY weekday").fetchall()
        return render_template("index.html", services=services, hours=hours, weekdays=WEEKDAYS)

    @app.route("/book", methods=["GET", "POST"])
    def book():
        db = get_db()
        services = db.execute("SELECT * FROM services WHERE active = 1 ORDER BY name").fetchall()
        form = request.form if request.method == "POST" else {}
        if request.method == "POST":
            service = active_service(form.get("service_id", type=int))
            day = parse_day(form.get("date"))
            slot = form.get("slot", "")
            name, phone = form.get("name", "").strip(), form.get("phone", "").strip()
            errors = []
            if not service:
                errors.append("Please choose a service.")
            if not day:
                errors.append(f"Please choose a date within the next {BOOKING_WINDOW_DAYS} days.")
            if not name or not phone:
                errors.append("Name and phone number are required.")
            if not errors:
                slots = available_slots(service, day) or []
                if slot not in slots:
                    errors.append("Sorry, that time was just taken. Please pick another slot.")
            if errors:
                for e in errors:
                    flash(e, "error")
                return render_template("book.html", services=services, form=form,
                                       max_date=(date.today() + timedelta(days=BOOKING_WINDOW_DAYS)).isoformat()), 400
            start = datetime.combine(day, parse_hhmm(slot))
            end = start + timedelta(minutes=service["duration_min"])
            ref = new_ref()
            db.execute(
                "INSERT INTO appointments (ref, service_id, customer_name, phone, email, notes, start_at, end_at, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ref, service["id"], name, phone, form.get("email", "").strip(), form.get("notes", "").strip(),
                 start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes"),
                 datetime.now().isoformat(timespec="seconds")))
            db.commit()
            return redirect(url_for("booking_detail", ref=ref))
        return render_template("book.html", services=services,
                               form={"service_id": request.args.get("service", "")},
                               max_date=(date.today() + timedelta(days=BOOKING_WINDOW_DAYS)).isoformat())

    @app.route("/api/slots")
    def api_slots():
        service = active_service(request.args.get("service_id", type=int))
        day = parse_day(request.args.get("date"))
        if not service or not day:
            return jsonify(error="Choose a valid service and date."), 400
        slots = available_slots(service, day)
        if slots is None:
            return jsonify(closed=True, slots=[])
        return jsonify(closed=False, slots=slots)

    def get_booking(ref):
        row = get_db().execute(
            "SELECT a.*, s.name AS service_name, s.price, s.duration_min FROM appointments a"
            " JOIN services s ON s.id = a.service_id WHERE a.ref = ?", (ref,)).fetchone()
        if row is None:
            abort(404)
        return row

    @app.route("/booking/<ref>")
    def booking_detail(ref):
        return render_template("confirm.html", b=get_booking(ref))

    @app.route("/booking/<ref>.ics")
    def booking_ics(ref):
        b = get_booking(ref)
        fmt = lambda v: datetime.fromisoformat(v).strftime("%Y%m%dT%H%M%S")
        body = "\r\n".join([
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//BookEase//EN", "BEGIN:VEVENT",
            f"UID:{b['ref']}@bookease", f"DTSTAMP:{datetime.now().strftime('%Y%m%dT%H%M%S')}",
            f"DTSTART:{fmt(b['start_at'])}", f"DTEND:{fmt(b['end_at'])}",
            f"SUMMARY:{b['service_name']} at {app.config['BUSINESS_NAME']}",
            f"DESCRIPTION:Booking reference {b['ref']}", "END:VEVENT", "END:VCALENDAR", ""])
        return Response(body, mimetype="text/calendar",
                        headers={"Content-Disposition": f"attachment; filename={b['ref']}.ics"})

    # ---------- admin ----------
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if request.method == "POST":
            if check_password_hash(app.config["ADMIN_PASSWORD_HASH"], request.form.get("password", "")):
                session["admin"] = True
                nxt = request.args.get("next", "")
                return redirect(nxt if nxt.startswith("/admin") else url_for("admin_dashboard"))
            flash("Wrong password.", "error")
        return render_template("admin_login.html")

    @app.route("/admin/logout", methods=["POST"])
    def admin_logout():
        session.pop("admin", None)
        return redirect(url_for("index"))

    def appointment_query(start_day, end_day, status=None):
        sql = ("SELECT a.*, s.name AS service_name, s.price FROM appointments a JOIN services s ON s.id = a.service_id"
               " WHERE substr(a.start_at, 1, 10) BETWEEN ? AND ?")
        params = [start_day.isoformat(), end_day.isoformat()]
        if status in STATUSES:
            sql += " AND a.status = ?"
            params.append(status)
        return get_db().execute(sql + " ORDER BY a.start_at", params).fetchall()

    @app.route("/admin")
    @admin_required
    def admin_dashboard():
        today = date.today()
        start = parse_day_any(request.args.get("from")) or today
        end = parse_day_any(request.args.get("to")) or today + timedelta(days=7)
        status = request.args.get("status", "")
        rows = appointment_query(start, end, status)
        week_rows = appointment_query(today - timedelta(days=today.weekday()), today + timedelta(days=6 - today.weekday()))
        stats = {
            "today": sum(1 for r in week_rows if r["start_at"][:10] == today.isoformat() and r["status"] != "cancelled"),
            "week": sum(1 for r in week_rows if r["status"] != "cancelled"),
            "revenue": sum(r["price"] for r in week_rows if r["status"] in ("booked", "completed")),
            "cancel_rate": round(100 * sum(1 for r in week_rows if r["status"] in ("cancelled", "no-show"))
                                 / len(week_rows)) if week_rows else 0,
        }
        return render_template("admin_dashboard.html", rows=rows, stats=stats, statuses=STATUSES,
                               start=start, end=end, status=status)

    def parse_day_any(value):
        try:
            return date.fromisoformat(value)
        except (TypeError, ValueError):
            return None

    @app.route("/admin/appointments/<int:appt_id>/status", methods=["POST"])
    @admin_required
    def admin_set_status(appt_id):
        status = request.form.get("status")
        if status not in STATUSES:
            abort(400)
        db = get_db()
        appt = db.execute("SELECT * FROM appointments WHERE id = ?", (appt_id,)).fetchone()
        if appt is None:
            abort(404)
        if status in ("booked", "completed") and appt["status"] in ("cancelled", "no-show"):
            start, end = datetime.fromisoformat(appt["start_at"]), datetime.fromisoformat(appt["end_at"])
            if overlaps(start, end, booked_intervals(start.date(), exclude_id=appt_id)):
                flash("That time slot is now taken by another booking.", "error")
                return redirect(request.referrer or url_for("admin_dashboard"))
        db.execute("UPDATE appointments SET status = ? WHERE id = ?", (status, appt_id))
        db.commit()
        flash(f"Appointment {appt['ref']} marked as {status}.", "ok")
        return redirect(request.referrer or url_for("admin_dashboard"))

    @app.route("/admin/export.csv")
    @admin_required
    def admin_export():
        start = parse_day_any(request.args.get("from")) or date.today()
        end = parse_day_any(request.args.get("to")) or start + timedelta(days=30)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Reference", "Service", "Customer", "Phone", "Email", "Start", "End", "Status", "Price"])
        for r in appointment_query(start, end, request.args.get("status")):
            writer.writerow([r["ref"], r["service_name"], r["customer_name"], r["phone"], r["email"],
                             r["start_at"], r["end_at"], r["status"], r["price"]])
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=appointments.csv"})

    @app.route("/admin/services", methods=["GET", "POST"])
    @admin_required
    def admin_services():
        db = get_db()
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            duration = request.form.get("duration_min", type=int)
            price = request.form.get("price", type=float)
            if not name or not duration or duration < 15 or price is None or price < 0:
                flash("Enter a name, a duration of at least 15 minutes and a valid price.", "error")
            else:
                db.execute("INSERT INTO services (name, description, duration_min, price) VALUES (?, ?, ?, ?)",
                           (name, request.form.get("description", "").strip(), duration, price))
                db.commit()
                flash(f"Service '{name}' added.", "ok")
            return redirect(url_for("admin_services"))
        services = db.execute("SELECT * FROM services ORDER BY active DESC, name").fetchall()
        return render_template("admin_services.html", services=services)

    @app.route("/admin/services/<int:service_id>/toggle", methods=["POST"])
    @admin_required
    def admin_toggle_service(service_id):
        db = get_db()
        db.execute("UPDATE services SET active = 1 - active WHERE id = ?", (service_id,))
        db.commit()
        return redirect(url_for("admin_services"))

    @app.route("/admin/hours", methods=["GET", "POST"])
    @admin_required
    def admin_hours():
        db = get_db()
        if request.method == "POST":
            for day in range(7):
                closed = 1 if request.form.get(f"closed_{day}") else 0
                open_t, close_t = request.form.get(f"open_{day}", "09:00"), request.form.get(f"close_{day}", "18:00")
                try:
                    if not closed and parse_hhmm(open_t) >= parse_hhmm(close_t):
                        raise ValueError
                except ValueError:
                    flash(f"{WEEKDAYS[day]}: closing time must be after opening time.", "error")
                    return redirect(url_for("admin_hours"))
                db.execute("UPDATE hours SET open_time = ?, close_time = ?, closed = ? WHERE weekday = ?",
                           (open_t, close_t, closed, day))
            db.commit()
            flash("Opening hours saved.", "ok")
            return redirect(url_for("admin_hours"))
        hours = db.execute("SELECT * FROM hours ORDER BY weekday").fetchall()
        return render_template("admin_hours.html", hours=hours, weekdays=WEEKDAYS)

    return app


app = create_app()

if __name__ == "__main__":
    with app.app_context():
        app.init_db(demo=True)
    app.run(debug=True)
