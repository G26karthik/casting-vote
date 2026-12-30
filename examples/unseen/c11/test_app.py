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


def test_deliveries_with_the_same_day_are_one_batch():
    db = fresh()
    app.receive(db, "Milk", 5, 2)
    app.receive(db, "Milk", 5, 4)
    assert app.observe(db)["shelf"] == {"Milk": {"use by day 5": 6}, "Yoghurt": {}}


def test_throw_out():
    db = fresh()
    app.receive(db, "Milk", 5, 2)
    app.throw_out(db, "Milk", 5)
    assert app.observe(db)["shelf"]["Milk"] == {}
    assert refused(app.throw_out, db, "Milk", 5)


def test_selling_lowers_the_stock():
    db = fresh()
    app.receive(db, "Milk", 5, 4)
    app.sell(db, "Milk", 3)
    assert app.observe(db)["shelf"]["Milk"] == {"use by day 5": 1}


def test_selling_more_than_the_stock_is_refused():
    db = fresh()
    app.receive(db, "Milk", 5, 2)
    assert refused(app.sell, db, "Milk", 3)
    assert app.observe(db)["shelf"]["Milk"] == {"use by day 5": 2}
