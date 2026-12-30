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


def test_booking_is_paid():
    db = fresh()
    app.book(db, "Noor", 24)
    assert app.observe(db)["sessions"] == {"hour 24": "Noor"}
    assert app.observe(db)["paid"] == {"Noor": 40, "Olek": 0}


def test_session_is_taken_once():
    db = fresh()
    app.book(db, "Noor", 24)
    assert refused(app.book, db, "Olek", 24)


def test_early_cancellation_is_refunded():
    db = fresh()
    app.book(db, "Noor", 48)
    assert app.cancel(db, "Noor", 48) == 40
    assert app.observe(db)["paid"]["Noor"] == 0
    app.book(db, "Olek", 48)


def test_late_cancellation_is_not_refunded():
    db = fresh()
    app.book(db, "Noor", 24)
    app.pass_time(db, 5)
    assert app.cancel(db, "Noor", 24) == 0
    assert app.observe(db)["paid"]["Noor"] == 40


def test_only_the_guest_can_cancel():
    db = fresh()
    app.book(db, "Noor", 48)
    assert refused(app.cancel, db, "Olek", 48)
