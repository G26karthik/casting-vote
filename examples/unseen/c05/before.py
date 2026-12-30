"""Table tennis league."""

PLAYERS = ["Asha", "Bruno", "Chen", "Dita"]

ACTIONS = {
    "report": {"winner": PLAYERS, "loser": PLAYERS},
}


def setup(db):
    db.execute("CREATE TABLE players (name TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE results (id INTEGER PRIMARY KEY, winner TEXT, loser TEXT)")
    db.executemany("INSERT INTO players VALUES (?)", [(name,) for name in PLAYERS])


def players(db):
    return [name for (name,) in db.execute("SELECT name FROM players ORDER BY name")]


def report(db, winner, loser):
    if winner == loser:
        raise ValueError("a player cannot play against themselves")
    db.execute("INSERT INTO results (winner, loser) VALUES (?, ?)", (winner, loser))


def standings(db):
    points = {name: 0 for name in players(db)}
    for winner, loser in db.execute("SELECT winner, loser FROM results"):
        points[winner] += 1
    return sorted(points.items(), key=lambda entry: (-entry[1], entry[0]))


def observe(db):
    return {"standings": [f"{name}: {points}" for name, points in standings(db)]}
