"""Car park with a ticket barrier. Time is counted in whole hours."""

ACTIONS = {
    "drive_in": {"plate": ["KA-11", "TN-22", "MH-33"], "kind": ["car", "motorbike"]},
    "drive_out": {"plate": ["KA-11", "TN-22", "MH-33"]},
    "pass_time": {"hours": [1, 2, 4, 25]},
}
SPACES = 2
PRICES = {
    "car": {"up to 1 hour": 30, "up to 3 hours": 70, "each day": 150},
    "motorbike": {"up to 1 hour": 10, "up to 3 hours": 25, "each day": 60},
}


def setup(db):
    db.execute("CREATE TABLE state (hour INTEGER, takings INTEGER)")
    db.execute("INSERT INTO state VALUES (0, 0)")
    db.execute("CREATE TABLE parked (plate TEXT PRIMARY KEY, kind TEXT, since INTEGER)")


def pass_time(db, hours):
    db.execute("UPDATE state SET hour = hour + ?", (hours,))


def current_hour(db):
    return db.execute("SELECT hour FROM state").fetchone()[0]


def fee_for(kind, stay):
    prices = PRICES[kind]
    if stay <= 1:
        return prices["up to 1 hour"]
    if stay <= 3:
        return prices["up to 3 hours"]
    return prices["each day"] * -(-stay // 24)


def drive_in(db, plate, kind):
    parked = [row[0] for row in db.execute("SELECT plate FROM parked")]
    if plate in parked:
        raise ValueError(f"{plate} is already inside")
    if len(parked) >= SPACES:
        raise ValueError("car park is full")
    db.execute("INSERT INTO parked VALUES (?, ?, ?)", (plate, kind, current_hour(db)))


def drive_out(db, plate):
    row = db.execute("SELECT kind, since FROM parked WHERE plate = ?", (plate,)).fetchone()
    if row is None:
        raise ValueError(f"{plate} is not inside")
    kind, since = row
    fee = fee_for(kind, current_hour(db) - since)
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
