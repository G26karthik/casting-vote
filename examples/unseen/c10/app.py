"""Shared costs of a group trip. Amounts are stored in cents."""

FRIENDS = ["Vera", "Wim", "Xenia"]

ACTIONS = {
    "add_expense": {"payer": FRIENDS, "amount": [30, 45, 90]},
    "set_nights": {"name": FRIENDS, "nights": [1, 2, 3]},
}


def setup(db):
    db.execute("CREATE TABLE friends (name TEXT PRIMARY KEY, nights INTEGER DEFAULT 3)")
    db.execute("CREATE TABLE expenses (id INTEGER PRIMARY KEY, payer TEXT, cents INTEGER)")
    db.executemany("INSERT INTO friends (name) VALUES (?)", [(name,) for name in FRIENDS])


def add_expense(db, payer, amount):
    db.execute("INSERT INTO expenses (payer, cents) VALUES (?, ?)", (payer, amount * 100))


def set_nights(db, name, nights):
    if nights < 1:
        raise ValueError("everyone stays at least one night")
    db.execute("UPDATE friends SET nights = ? WHERE name = ?", (nights, name))


def nights_by_friend(db):
    return dict(db.execute("SELECT name, nights FROM friends ORDER BY name"))


def balances(db):
    nights = nights_by_friend(db)
    total = sum(nights.values())
    balance = {name: 0 for name in nights}
    for payer, cents in db.execute("SELECT payer, cents FROM expenses"):
        for name in nights:
            share = cents * nights[name] // total
            balance[name] -= share
            balance[payer] += share
    return balance


def observe(db):
    return {
        "nights": nights_by_friend(db),
        "expenses": [
            f"{payer} paid {cents / 100:.2f}"
            for payer, cents in db.execute("SELECT payer, cents FROM expenses ORDER BY id")
        ],
        "balances": {name: f"{cents / 100:+.2f}" for name, cents in balances(db).items()},
    }
