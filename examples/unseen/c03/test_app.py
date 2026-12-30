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


def test_short_stay():
    db = fresh()
    app.drive_in(db, "KA-11", "car")
    app.pass_time(db, 1)
    assert app.drive_out(db, "KA-11") == 30
    assert app.observe(db)["takings"] == 30


def test_motorbike_half_day():
    db = fresh()
    app.drive_in(db, "TN-22", "motorbike")
    app.pass_time(db, 4)
    assert app.drive_out(db, "TN-22") == 60


def test_full_car_park():
    db = fresh()
    app.drive_in(db, "KA-11", "car")
    app.drive_in(db, "TN-22", "motorbike")
    assert refused(app.drive_in, db, "MH-33", "car")
    assert app.observe(db)["free spaces"] == 0


def test_unknown_plate():
    assert refused(app.drive_out, fresh(), "KA-11")
