"""Volunteer shifts at the food bank."""

SHIFTS = {"Saturday kitchen": 2, "Sunday van": 1}
PEOPLE = ["Imran", "Jo", "Kofi"]

ACTIONS = {
    "sign_up": {"name": PEOPLE, "shift": list(SHIFTS)},
    "drop_out": {"name": PEOPLE, "shift": list(SHIFTS)},
}


def setup(db):
    db.execute("CREATE TABLE shifts (name TEXT PRIMARY KEY, places INTEGER, people TEXT)")
    db.executemany("INSERT INTO shifts VALUES (?, ?, '')", SHIFTS.items())


def sign_up(db, name, shift):
    text = db.execute("SELECT people FROM shifts WHERE name = ?", (shift,)).fetchone()[0]
    people = text.split(",") if text else []
    if name in people:
        raise ValueError(f"{name} is already signed up")
    people.append(name)
    db.execute("UPDATE shifts SET people = ? WHERE name = ?", (",".join(people), shift))
    places = db.execute("SELECT places FROM shifts WHERE name = ?", (shift,)).fetchone()[0]
    if len(people) <= places:
        return "confirmed"
    return "waiting"


def drop_out(db, name, shift):
    text = db.execute("SELECT people FROM shifts WHERE name = ?", (shift,)).fetchone()[0]
    people = text.split(",") if text else []
    if name not in people:
        raise ValueError(f"{name} is not signed up")
    people.remove(name)
    db.execute("UPDATE shifts SET people = ? WHERE name = ?", (",".join(people), shift))


def observe(db):
    result = {}
    for shift, places, text in db.execute("SELECT name, places, people FROM shifts ORDER BY name"):
        people = text.split(",") if text else []
        result[shift] = {"confirmed": people[:places], "waiting": people[places:]}
    return result
