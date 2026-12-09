"""Pure scheduling helpers: no Flask, no database, easy to unit-test."""
from datetime import datetime, time, timedelta


def parse_hhmm(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def overlaps(start, end, booked):
    """True if [start, end) overlaps any (booked_start, booked_end) interval."""
    return any(start < b_end and end > b_start for b_start, b_end in booked)


def generate_slots(day, open_time, close_time, duration_min, booked, step_min=30, now=None):
    """Return the 'HH:MM' start times on `day` where a service of `duration_min`
    fits inside opening hours without clashing with an existing booking.

    booked: list of (start_datetime, end_datetime) for active appointments that day.
    now:    if given, start times at or before this moment are hidden (no booking in the past).
    """
    duration = timedelta(minutes=duration_min)
    step = timedelta(minutes=step_min)
    cursor = datetime.combine(day, open_time)
    closing = datetime.combine(day, close_time)
    slots = []
    while cursor + duration <= closing:
        in_future = now is None or cursor > now
        if in_future and not overlaps(cursor, cursor + duration, booked):
            slots.append(cursor.strftime("%H:%M"))
        cursor += step
    return slots
