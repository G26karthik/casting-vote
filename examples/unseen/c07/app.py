"""Rehearsal studio bookings. Time is counted in whole hours."""

PRICE = 40
GUESTS = ["Noor", "Olek"]
STARTS = [24, 30, 48]

ACTIONS = {
    "book": {"guest": GUESTS, "start": STARTS},
    "cancel": {"guest": GUESTS, "start": STARTS},
    "pass_time": {"hours": [1, 5, 24]},
}


def setup(db):
    db.execute("CREATE TABLE clock (hour INTEGER)")
    db.execute("INSERT INTO clock VALUES (0)")
    db.execute("CREATE TABLE bookings (start INTEGER PRIMARY KEY, guest TEXT)")
    db.execute("CREATE TABLE guests (name TEXT PRIMARY KEY, paid INTEGER)")
    db.executemany("INSERT INTO guests VALUES (?, 0)", [(name,) for name in GUESTS])


def now(db):
    return db.execute("SELECT hour FROM clock").fetchone()[0]


def pass_time(db, hours):
    db.execute("UPDATE clock SET hour = hour + ?", (hours,))


def book(db, guest, start):
    if start <= now(db):
        raise ValueError("that session has already started")
    if db.execute("SELECT 1 FROM bookings WHERE start = ?", (start,)).fetchone():
        raise ValueError("that session is taken")
    db.execute("INSERT INTO bookings VALUES (?, ?)", (start, guest))
    db.execute("UPDATE guests SET paid = paid + ? WHERE name = ?", (PRICE, guest))


def cancel(db, guest, start):
    if not db.execute("SELECT 1 FROM bookings WHERE start = ? AND guest = ?", (start, guest)).fetchone():
        raise ValueError(f"{guest} has no booking for that session")
    notice = start - now(db)
    if notice <= 0:
        raise ValueError("that session has already started")
    refund = PRICE if notice >= 24 else 0
    db.execute("DELETE FROM bookings WHERE start = ?", (start,))
    db.execute("UPDATE guests SET paid = paid - ? WHERE name = ?", (refund, guest))
    return refund


def observe(db):
    bookings = db.execute("SELECT start, guest FROM bookings ORDER BY start")
    return {
        "hour": now(db),
        "sessions": {f"hour {start}": guest for start, guest in bookings},
        "paid": dict(db.execute("SELECT name, paid FROM guests ORDER BY name")),
    }
