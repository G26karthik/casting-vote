"""Kitchen cleaning rota of a shared flat."""

FLATMATES = ["Yara", "Zeno", "Abel"]

ACTIONS = {
    "finish": {},
    "skip": {},
}


def setup(db):
    db.execute("CREATE TABLE rota (name TEXT PRIMARY KEY, place INTEGER, cleaned INTEGER DEFAULT 0)")
    db.executemany(
        "INSERT INTO rota (name, place) VALUES (?, ?)",
        [(name, place) for place, name in enumerate(FLATMATES)],
    )


def on_duty(db):
    return db.execute("SELECT name FROM rota ORDER BY place LIMIT 1").fetchone()[0]


def pass_on(db, name):
    db.execute("UPDATE rota SET place = (SELECT MAX(place) + 1 FROM rota) WHERE name = ?", (name,))


def finish(db):
    name = on_duty(db)
    db.execute("UPDATE rota SET cleaned = cleaned + 1 WHERE name = ?", (name,))
    pass_on(db, name)
    return f"{on_duty(db)} is next"


def skip(db):
    pass_on(db, on_duty(db))
    return f"{on_duty(db)} is next"


def observe(db):
    return {
        "on duty": on_duty(db),
        "times cleaned": dict(db.execute("SELECT name, cleaned FROM rota ORDER BY name")),
    }
