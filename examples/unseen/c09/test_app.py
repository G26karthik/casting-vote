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


def test_results_are_counted():
    db = fresh()
    app.vote(db, "Rana", "Pizzeria")
    app.vote(db, "Sven", "Pizzeria")
    app.vote(db, "Uma", "Curry House")
    assert app.observe(db)["results"] == ["Pizzeria: 2", "Curry House: 1", "Thai Garden: 0"]


def test_voting_again_replaces_the_vote():
    db = fresh()
    app.vote(db, "Rana", "Pizzeria")
    app.vote(db, "Rana", "Curry House")
    assert app.observe(db)["results"][0] == "Curry House: 1"


def test_close():
    db = fresh()
    assert refused(app.close, db)
    app.vote(db, "Tomas", "Curry House")
    assert app.close(db) == "Curry House"
    assert refused(app.vote, db, "Uma", "Pizzeria")
    assert refused(app.take_back, db, "Tomas")


def test_take_back():
    db = fresh()
    app.vote(db, "Tomas", "Curry House")
    app.take_back(db, "Tomas")
    assert refused(app.take_back, db, "Tomas")
