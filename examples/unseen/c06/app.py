"""Volunteer shifts at the food bank."""

SHIFTS = {"Saturday kitchen": 2, "Sunday van": 1}
PEOPLE = ["Imran", "Jo", "Kofi"]

ACTIONS = {
    "sign_up": {"name": PEOPLE, "shift": list(SHIFTS)},
    "drop_out": {"name": PEOPLE, "shift": list(SHIFTS)},
}


def setup(db):
    db.execute("CREATE TABLE shifts (name TEXT PRIMARY KEY, places INTEGER)")
    db.execute("CREATE TABLE sign_ups (id INTEGER PRIMARY KEY, shift TEXT, person TEXT, UNIQUE (shift, person))")
    db.executemany("INSERT INTO shifts VALUES (?, ?)", SHIFTS.items())


def roster(db, shift):
    places = db.execute("SELECT places FROM shifts WHERE name = ?", (shift,)).fetchone()[0]
    rows = db.execute("SELECT person FROM sign_ups WHERE shift = ? ORDER BY id", (shift,))
    people = [person for (person,) in rows]
    return {"confirmed": people[:places], "waiting": people[places:]}


def sign_up(db, name, shift):
    if db.execute("SELECT 1 FROM sign_ups WHERE shift = ? AND person = ?", (shift, name)).fetchone():
        raise ValueError(f"{name} is already signed up")
    db.execute("INSERT INTO sign_ups (shift, person) VALUES (?, ?)", (shift, name))
    return "confirmed" if name in roster(db, shift)["confirmed"] else "waiting"


def drop_out(db, name, shift):
    removed = db.execute("DELETE FROM sign_ups WHERE shift = ? AND person = ?", (shift, name)).rowcount
    if not removed:
        raise ValueError(f"{name} is not signed up")


def observe(db):
    names = [name for (name,) in db.execute("SELECT name FROM shifts ORDER BY name")]
    return {name: roster(db, name) for name in names}
