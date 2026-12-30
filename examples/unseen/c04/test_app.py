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


def test_dose_is_logged():
    db = fresh()
    app.pass_time(db, 8)
    app.take(db, "Antibiotic")
    assert app.observe(db)["taken"] == ["Antibiotic at hour 8"]


def test_same_hour_is_refused():
    db = fresh()
    app.take(db, "Painkiller")
    assert refused(app.take, db, "Painkiller")


def test_first_doses_are_due_at_the_first_hour():
    assert app.observe(fresh())["next dose due at hour"] == {"Antibiotic": 8, "Painkiller": 10}


def test_next_dose_moves_on():
    db = fresh()
    app.pass_time(db, 8)
    app.take(db, "Antibiotic")
    assert app.observe(db)["next dose due at hour"] == {"Antibiotic": 16, "Painkiller": 10}
