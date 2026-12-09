# BookEase - appointment booking website

A booking site for small businesses like salons, clinics and tutors. Customers choose a service and a date, see only the time slots that are actually free, and book in a few clicks. The owner gets a simple dashboard to manage appointments, services and opening hours.

Stack: Python, Flask, SQLite, HTML/CSS and plain JavaScript.

![Home page](screenshots/1-home.png)

## What it does

Customer side:
- list of services with duration and price
- booking form in 4 steps (service, date, time, contact details)
- free slots are worked out from opening hours and existing bookings, past times are hidden
- the slot is checked again on the server before saving, so two people can't book the same time
- confirmation page with a booking reference and an "Add to calendar" (.ics) file

Admin side (`/admin`):
- numbers for today and this week (appointments, revenue, cancellations / no-shows)
- filter appointments by date and status, mark them completed, cancelled or no-show
- export to CSV
- add services or hide old ones
- set opening hours for each day, or mark a day closed

Other things:
- the slot logic is in its own file (`scheduling.py`) so it can be tested separately
- forms have CSRF protection and the admin password is stored as a hash
- business name, currency, slot length and password can be changed with environment variables

| Booking | Confirmation | Admin |
|---|---|---|
| ![Booking](screenshots/2-booking.png) | ![Confirmation](screenshots/3-confirmation.png) | ![Admin](screenshots/4-admin-dashboard.png) |

## Running it

```bash
pip install -r requirements.txt
flask --app app init-db --demo
flask --app app run
```

Then open http://127.0.0.1:5000. The admin login is at `/admin/login`. The default password is `admin123`, change it with the `ADMIN_PASSWORD` variable before using this for real.

`--demo` adds some sample services and appointments so the dashboard isn't empty.

Tests:

```bash
python -m pytest -q
```

## Settings

| Variable | Default |
|---|---|
| `BUSINESS_NAME` | Lotus Wellness Studio |
| `CURRENCY` | `$` |
| `SLOT_STEP_MIN` | `30` (minutes between start times) |
| `ADMIN_PASSWORD` | `admin123` |
| `SECRET_KEY` | random on every start, set a fixed one in production |
| `DATABASE` | `bookease.db` |

## Files

```
app.py          routes, database code, admin pages
scheduling.py   free-slot calculation
schema.sql      tables
templates/      HTML pages
static/         CSS and the booking page script
tests/          pytest tests
```

## Ideas for later

- email or SMS reminders before the appointment
- let customers cancel from their confirmation page
- more than one staff member, each with their own calendar
- online payment for deposits

Lotus Wellness Studio is a made-up business for the demo, and the names in the sample data are made up too.
