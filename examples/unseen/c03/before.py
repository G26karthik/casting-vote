"""Car park with a ticket barrier. Time is counted in whole hours."""

ACTIONS = {
    "drive_in": {"plate": ["KA-11", "TN-22", "MH-33"], "kind": ["car", "motorbike"]},
    "drive_out": {"plate": ["KA-11", "TN-22", "MH-33"]},
    "pass_time": {"hours": [1, 2, 4, 25]},
}
SPACES = 2


def setup(db):
    db.execute("CREATE TABLE state (hour INTEGER, takings INTEGER)")
    db.execute("INSERT INTO state VALUES (0, 0)")
    db.execute("CREATE TABLE parked (plate TEXT PRIMARY KEY, kind TEXT, since INTEGER)")


def pass_time(db, hours):
    db.execute("UPDATE state SET hour = hour + ?", (hours,))


def drive_in(db, plate, kind):
    if db.execute("SELECT 1 FROM parked WHERE plate = ?", (plate,)).fetchone():
        raise ValueError(f"{plate} is already inside")
    if db.execute("SELECT COUNT(*) FROM parked").fetchone()[0] >= SPACES:
        raise ValueError("car park is full")
    hour = db.execute("SELECT hour FROM state").fetchone()[0]
    db.execute("INSERT INTO parked VALUES (?, ?, ?)", (plate, kind, hour))


def drive_out(db, plate):
    row = db.execute("SELECT kind, since FROM parked WHERE plate = ?", (plate,)).fetchone()
    if row is None:
        raise ValueError(f"{plate} is not inside")
    kind, since = row
    hour = db.execute("SELECT hour FROM state").fetchone()[0]
    stay = hour - since
    if kind == "motorbike":
        if stay <= 1:
            fee = 10
        elif stay <= 3:
            fee = 25
        elif stay <= 24:
            fee = 60
        else:
            days = stay // 24
            if stay % 24 > 0:
                days = days + 1
            fee = 60 * days
    else:
        if stay <= 1:
            fee = 30
        elif stay <= 3:
            fee = 70
        elif stay <= 24:
            fee = 150
        else:
            days = stay // 24
            if stay % 24 > 0:
                days = days + 1
            fee = 150 * days
    db.execute("DELETE FROM parked WHERE plate = ?", (plate,))
    db.execute("UPDATE state SET takings = takings + ?", (fee,))
    return fee


def observe(db):
    hour, takings = db.execute("SELECT hour, takings FROM state").fetchone()
    parked = db.execute("SELECT plate, kind, since FROM parked ORDER BY since, plate").fetchall()
    return {
        "hour": hour,
        "takings": takings,
        "parked": [f"{plate} ({kind}) since hour {since}" for plate, kind, since in parked],
        "free spaces": SPACES - len(parked),
    }
