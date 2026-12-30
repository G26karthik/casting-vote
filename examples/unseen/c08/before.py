"""Story club memberships."""

MEMBERS = {"Pia": "Basic", "Quinn": "Plus"}

ACTIONS = {
    "renew": {"member": list(MEMBERS)},
}


def setup(db):
    db.execute("CREATE TABLE members (name TEXT PRIMARY KEY, plan TEXT, months INTEGER DEFAULT 0)")
    db.executemany("INSERT INTO members (name, plan) VALUES (?, ?)", MEMBERS.items())


def renew(db, member):
    db.execute("UPDATE members SET months = months + 1 WHERE name = ?", (member,))


def observe(db):
    rows = db.execute("SELECT name, plan, months FROM members ORDER BY name")
    return {name: {"plan": plan, "months paid": months} for name, plan, months in rows}
