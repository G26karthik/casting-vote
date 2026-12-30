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


def chosen(db):
    return db.execute("SELECT chosen FROM poll").fetchone()[0]


def require_open(db):
    if chosen(db) is not None:
        raise ValueError("the poll is closed")


def tally(db):
    return db.execute(
        "SELECT places.name, COUNT(votes.member) AS total"
        " FROM places LEFT JOIN votes ON votes.place = places.name"
        " GROUP BY places.id ORDER BY total DESC, places.id"
    ).fetchall()


def vote(db, member, place):
    require_open(db)
    db.execute("INSERT OR REPLACE INTO votes VALUES (?, ?)", (member, place))


def take_back(db, member):
    require_open(db)
    if db.execute("DELETE FROM votes WHERE member = ?", (member,)).rowcount == 0:
        raise ValueError(f"{member} has not voted")


def close(db):
    require_open(db)
    place, total = tally(db)[0]
    if total == 0:
        raise ValueError("nobody has voted")
    db.execute("UPDATE poll SET chosen = ?", (place,))
    return place


def observe(db):
    return {
        "results": [f"{place}: {total}" for place, total in tally(db)],
        "chosen": chosen(db),
    }
