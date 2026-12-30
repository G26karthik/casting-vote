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


def test_borrow_and_give_back():
    db = fresh()
    app.borrow(db, "Leo", "Dune")
    assert app.observe(db)["books"] == {"Dune": "lent to Leo", "Emma": "on the shelf"}
    app.give_back(db, "Dune")
    assert app.observe(db)["books"]["Dune"] == "on the shelf"


def test_a_lent_book_cannot_be_borrowed():
    db = fresh()
    app.borrow(db, "Leo", "Dune")
    assert refused(app.borrow, db, "Mia", "Dune")


def test_hold_gets_the_returned_book():
    db = fresh()
    app.borrow(db, "Leo", "Dune")
    app.place_hold(db, "Mia", "Dune")
    app.give_back(db, "Dune")
    assert app.observe(db)["books"]["Dune"] == "lent to Mia"
    assert app.observe(db)["waiting"]["Dune"] == []


def test_hold_refused_on_shelf_or_twice():
    db = fresh()
    assert refused(app.place_hold, db, "Mia", "Emma")
    app.borrow(db, "Leo", "Emma")
    assert refused(app.place_hold, db, "Leo", "Emma")
    app.place_hold(db, "Mia", "Emma")
    assert refused(app.place_hold, db, "Mia", "Emma")
