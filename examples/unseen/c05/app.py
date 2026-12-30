"""Table tennis league."""

PLAYERS = ["Asha", "Bruno", "Chen", "Dita"]

ACTIONS = {
    "report": {"winner": PLAYERS, "loser": PLAYERS},
    "withdraw": {"name": PLAYERS},
}


def setup(db):
    db.execute("CREATE TABLE players (name TEXT PRIMARY KEY, active INTEGER DEFAULT 1)")
    db.execute("CREATE TABLE results (id INTEGER PRIMARY KEY, winner TEXT, loser TEXT)")
    db.executemany("INSERT INTO players (name) VALUES (?)", [(name,) for name in PLAYERS])


def players(db):
    return [name for (name,) in db.execute("SELECT name FROM players WHERE active ORDER BY name")]


def report(db, winner, loser):
    if winner == loser:
        raise ValueError("a player cannot play against themselves")
    for name in (winner, loser):
        if name not in players(db):
            raise ValueError(f"{name} is not in the league")
    db.execute("INSERT INTO results (winner, loser) VALUES (?, ?)", (winner, loser))


def withdraw(db, name):
    if name not in players(db):
        raise ValueError(f"{name} is not in the league")
    db.execute("UPDATE players SET active = 0 WHERE name = ?", (name,))


def standings(db):
    points = {name: 0 for name in players(db)}
    for winner, loser in db.execute("SELECT winner, loser FROM results"):
        if winner in points and loser in points:
            points[winner] += 1
    return sorted(points.items(), key=lambda entry: (-entry[1], entry[0]))


def observe(db):
    return {"standings": [f"{name}: {points}" for name, points in standings(db)]}
