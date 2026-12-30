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


def test_sign_up():
    db = fresh()
    assert app.sign_up(db, "Jo", "Sunday van") == "confirmed"
    assert app.observe(db)["Sunday van"] == {"confirmed": ["Jo"], "waiting": []}


def test_full_shift_puts_people_on_the_waiting_list():
    db = fresh()
    app.sign_up(db, "Jo", "Sunday van")
    assert app.sign_up(db, "Kofi", "Sunday van") == "waiting"


def test_drop_out():
    db = fresh()
    app.sign_up(db, "Imran", "Saturday kitchen")
    app.drop_out(db, "Imran", "Saturday kitchen")
    assert app.observe(db)["Saturday kitchen"]["confirmed"] == []
    assert refused(app.drop_out, db, "Imran", "Saturday kitchen")


def test_no_double_sign_up():
    db = fresh()
    app.sign_up(db, "Imran", "Saturday kitchen")
    assert refused(app.sign_up, db, "Imran", "Saturday kitchen")
