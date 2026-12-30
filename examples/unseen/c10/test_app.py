import sqlite3, app


def fresh():
    db = sqlite3.connect(":memory:", isolation_level=None)
    app.setup(db)
    return db


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    return False


def test_equal_split():
    db = fresh()
    app.add_expense(db, "Vera", 90)
    assert app.observe(db)["balances"] == {"Vera": "+60.00", "Wim": "-30.00", "Xenia": "-30.00"}


def test_expenses_add_up():
    db = fresh()
    app.add_expense(db, "Vera", 30)
    app.add_expense(db, "Wim", 30)
    assert app.observe(db)["balances"] == {"Vera": "+10.00", "Wim": "+10.00", "Xenia": "-20.00"}


def test_split_by_nights():
    db = fresh()
    app.set_nights(db, "Wim", 2)
    app.set_nights(db, "Xenia", 1)
    app.add_expense(db, "Vera", 90)
    assert app.observe(db)["balances"] == {"Vera": "+45.00", "Wim": "-30.00", "Xenia": "-15.00"}


def test_at_least_one_night():
    assert refused(app.set_nights, fresh(), "Wim", 0)
