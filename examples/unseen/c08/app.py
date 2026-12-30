"""Story club memberships."""

MEMBERS = {"Pia": "Basic", "Quinn": "Plus"}
CREDITS = {"Basic": 1, "Plus": 3}

ACTIONS = {
    "renew": {"member": list(MEMBERS)},
    "get_audiobook": {"member": list(MEMBERS)},
}


def setup(db):
    db.execute(
        "CREATE TABLE members (name TEXT PRIMARY KEY, plan TEXT, months INTEGER DEFAULT 0,"
        " credits INTEGER DEFAULT 0, audiobooks INTEGER DEFAULT 0)"
    )
    db.executemany("INSERT INTO members (name, plan) VALUES (?, ?)", MEMBERS.items())


def renew(db, member):
    plan = db.execute("SELECT plan FROM members WHERE name = ?", (member,)).fetchone()[0]
    db.execute(
        "UPDATE members SET months = months + 1, credits = ? WHERE name = ?",
        (CREDITS[plan], member),
    )


def get_audiobook(db, member):
    credits = db.execute("SELECT credits FROM members WHERE name = ?", (member,)).fetchone()[0]
    if credits < 1:
        raise ValueError(f"{member} has no credits")
    db.execute(
        "UPDATE members SET credits = credits - 1, audiobooks = audiobooks + 1 WHERE name = ?",
        (member,),
    )


def observe(db):
    rows = db.execute("SELECT name, plan, months, credits, audiobooks FROM members ORDER BY name")
    return {
        name: {"plan": plan, "months paid": months, "credits": credits, "audiobooks": audiobooks}
        for name, plan, months, credits, audiobooks in rows
    }
