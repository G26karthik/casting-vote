"""Vote on where the club goes for dinner."""

PLACES = ["Thai Garden", "Pizzeria", "Curry House"]
MEMBERS = ["Rana", "Sven", "Tomas", "Uma"]

ACTIONS = {
    "vote": {"member": MEMBERS, "place": PLACES},
    "take_back": {"member": MEMBERS},
    "close": {},
}


def setup(db):
    db.execute("CREATE TABLE poll (chosen TEXT)")
    db.execute("INSERT INTO poll VALUES (NULL)")
    db.execute("CREATE TABLE places (id INTEGER PRIMARY KEY, name TEXT)")
    db.execute("CREATE TABLE votes (member TEXT PRIMARY KEY, place TEXT)")
    db.executemany("INSERT INTO places (name) VALUES (?)", [(place,) for place in PLACES])


def vote(db, member, place):
    if db.execute("SELECT chosen FROM poll").fetchone()[0] is not None:
        raise ValueError("the poll is closed")
    db.execute("DELETE FROM votes WHERE member = ?", (member,))
    db.execute("INSERT INTO votes VALUES (?, ?)", (member, place))


def take_back(db, member):
    if db.execute("SELECT chosen FROM poll").fetchone()[0] is not None:
        raise ValueError("the poll is closed")
    if db.execute("SELECT 1 FROM votes WHERE member = ?", (member,)).fetchone() is None:
        raise ValueError(f"{member} has not voted")
    db.execute("DELETE FROM votes WHERE member = ?", (member,))


def close(db):
    if db.execute("SELECT chosen FROM poll").fetchone()[0] is not None:
        raise ValueError("the poll is closed")
    best = None
    best_count = 0
    for (place,) in db.execute("SELECT name FROM places ORDER BY id").fetchall():
        count = 0
        for (choice,) in db.execute("SELECT place FROM votes"):
            if choice == place:
                count += 1
        if count > best_count:
            best = place
            best_count = count
    if best is None:
        raise ValueError("nobody has voted")
    db.execute("UPDATE poll SET chosen = ?", (best,))
    return best


def observe(db):
    counts = []
    for (place,) in db.execute("SELECT name FROM places ORDER BY id").fetchall():
        count = 0
        for (choice,) in db.execute("SELECT place FROM votes"):
            if choice == place:
                count += 1
        counts.append((place, count))
    counts.sort(key=lambda entry: entry[1], reverse=True)
    return {
        "results": [f"{place}: {count}" for place, count in counts],
        "chosen": db.execute("SELECT chosen FROM poll").fetchone()[0],
    }
