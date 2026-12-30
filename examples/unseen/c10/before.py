"""Shared costs of a group trip. Amounts are stored in cents."""

FRIENDS = ["Vera", "Wim", "Xenia"]

ACTIONS = {
    "add_expense": {"payer": FRIENDS, "amount": [30, 45, 90]},
}


def setup(db):
    db.execute("CREATE TABLE friends (name TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE expenses (id INTEGER PRIMARY KEY, payer TEXT, cents INTEGER)")
    db.executemany("INSERT INTO friends VALUES (?)", [(name,) for name in FRIENDS])


def add_expense(db, payer, amount):
    db.execute("INSERT INTO expenses (payer, cents) VALUES (?, ?)", (payer, amount * 100))


def balances(db):
    names = [name for (name,) in db.execute("SELECT name FROM friends ORDER BY name")]
    balance = {name: 0 for name in names}
    for payer, cents in db.execute("SELECT payer, cents FROM expenses"):
        for name in names:
            share = cents // len(names)
            balance[name] -= share
            balance[payer] += share
    return balance


def observe(db):
    return {
        "expenses": [
            f"{payer} paid {cents / 100:.2f}"
            for payer, cents in db.execute("SELECT payer, cents FROM expenses ORDER BY id")
        ],
        "balances": {name: f"{cents / 100:+.2f}" for name, cents in balances(db).items()},
    }
