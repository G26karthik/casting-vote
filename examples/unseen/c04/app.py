"""Medicine log for one patient. Time is counted in whole hours."""

MEDICINES = [("Antibiotic", 8, 8), ("Painkiller", 6, 10)]

ACTIONS = {
    "take": {"medicine": ["Antibiotic", "Painkiller"]},
    "pass_time": {"hours": [1, 2, 6, 8]},
}


def setup(db):
    db.execute("CREATE TABLE clock (hour INTEGER)")
    db.execute("INSERT INTO clock VALUES (0)")
    db.execute("CREATE TABLE medicines (name TEXT PRIMARY KEY, every INTEGER, next_due INTEGER)")
    db.execute("CREATE TABLE doses (medicine TEXT, hour INTEGER, UNIQUE (medicine, hour))")
    db.executemany("INSERT INTO medicines VALUES (?, ?, ?)", MEDICINES)


def now(db):
    return db.execute("SELECT hour FROM clock").fetchone()[0]


def pass_time(db, hours):
    db.execute("UPDATE clock SET hour = hour + ?", (hours,))


def take(db, medicine):
    hour = now(db)
    if db.execute("SELECT 1 FROM doses WHERE medicine = ? AND hour = ?", (medicine, hour)).fetchone():
        raise ValueError(f"{medicine} is already logged for hour {hour}")
    db.execute("INSERT INTO doses VALUES (?, ?)", (medicine, hour))
    db.execute("UPDATE medicines SET next_due = ? + every WHERE name = ?", (hour, medicine))


def observe(db):
    doses = db.execute("SELECT medicine, hour FROM doses ORDER BY hour, medicine")
    return {
        "hour": now(db),
        "taken": [f"{medicine} at hour {hour}" for medicine, hour in doses],
        "next dose due at hour": dict(db.execute("SELECT name, next_due FROM medicines ORDER BY name")),
    }
