import os
import sys
from datetime import date, datetime, time, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app  # noqa: E402
from scheduling import generate_slots  # noqa: E402


# ---------- scheduling ----------
def test_slots_fill_opening_hours():
    slots = generate_slots(date(2030, 1, 7), time(9), time(11), 60, [])
    assert slots == ["09:00", "09:30", "10:00"]


def test_slots_skip_existing_booking():
    day = date(2030, 1, 7)
    booked = [(datetime(2030, 1, 7, 10), datetime(2030, 1, 7, 11))]
    slots = generate_slots(day, time(9), time(12), 60, booked)
    assert "09:30" not in slots and "10:00" not in slots and "10:30" not in slots
    assert slots == ["09:00", "11:00"]


def test_slots_hide_past_times():
    day = date(2030, 1, 7)
    slots = generate_slots(day, time(9), time(12), 30, [], now=datetime(2030, 1, 7, 10, 15))
    assert slots == ["10:30", "11:00", "11:30"]


# ---------- web app ----------
@pytest.fixture
def client(tmp_path):
    app = create_app({"DATABASE": str(tmp_path / "test.db"), "TESTING": True, "SECRET_KEY": "test"})
    with app.app_context():
        app.init_db()
    c = app.test_client()
    with c.session_transaction() as s:
        s["csrf"] = "tok"
    return c


def next_open_day():
    d = date.today() + timedelta(days=1)
    while d.weekday() == 6:  # Sunday is closed by default
        d += timedelta(days=1)
    return d


def test_home_lists_services(client):
    page = client.get("/").get_data(as_text=True)
    assert "Classic Haircut" in page and "Book an appointment" in page


def test_book_flow_and_double_booking_blocked(client):
    day = next_open_day().isoformat()
    slots = client.get(f"/api/slots?service_id=1&date={day}").get_json()["slots"]
    assert "10:00" in slots
    form = {"csrf": "tok", "service_id": "1", "date": day, "slot": "10:00", "name": "Test User", "phone": "123"}
    res = client.post("/book", data=form)
    assert res.status_code == 302 and "/booking/BK-" in res.headers["Location"]
    # same slot is no longer offered and cannot be booked again
    assert "10:00" not in client.get(f"/api/slots?service_id=1&date={day}").get_json()["slots"]
    assert client.post("/book", data=form).status_code == 400


def test_post_without_csrf_rejected(client):
    assert client.post("/book", data={"service_id": "1"}).status_code == 400


def test_admin_requires_login(client):
    assert client.get("/admin").status_code == 302
    client.post("/admin/login", data={"csrf": "tok", "password": "admin123"})
    assert client.get("/admin").status_code == 200
