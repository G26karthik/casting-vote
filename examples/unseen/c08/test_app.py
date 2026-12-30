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


def test_renewal_adds_a_month():
    db = fresh()
    app.renew(db, "Pia")
    app.renew(db, "Pia")
    assert app.observe(db)["Pia"]["months paid"] == 2


def test_credits_by_plan():
    db = fresh()
    app.renew(db, "Pia")
    app.renew(db, "Quinn")
    assert app.observe(db)["Pia"]["credits"] == 1
    assert app.observe(db)["Quinn"]["credits"] == 3


def test_audiobook_costs_a_credit():
    db = fresh()
    app.renew(db, "Quinn")
    app.get_audiobook(db, "Quinn")
    assert app.observe(db)["Quinn"]["credits"] == 2
    assert app.observe(db)["Quinn"]["audiobooks"] == 1


def test_no_audiobook_without_credits():
    db = fresh()
    assert refused(app.get_audiobook, db, "Pia")
    app.renew(db, "Pia")
    app.get_audiobook(db, "Pia")
    assert refused(app.get_audiobook, db, "Pia")
