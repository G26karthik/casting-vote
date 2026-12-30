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


def test_wins_count():
    db = fresh()
    app.report(db, "Chen", "Asha")
    app.report(db, "Chen", "Bruno")
    app.report(db, "Bruno", "Asha")
    assert app.observe(db)["standings"] == ["Chen: 2", "Bruno: 1", "Asha: 0", "Dita: 0"]


def test_no_match_against_yourself():
    assert refused(app.report, fresh(), "Asha", "Asha")


def test_withdrawn_player_leaves_the_standings():
    db = fresh()
    app.report(db, "Chen", "Asha")
    app.withdraw(db, "Dita")
    assert app.observe(db)["standings"] == ["Chen: 1", "Asha: 0", "Bruno: 0"]


def test_withdrawn_player_cannot_play_or_withdraw_again():
    db = fresh()
    app.withdraw(db, "Dita")
    assert refused(app.report, db, "Asha", "Dita")
    assert refused(app.withdraw, db, "Dita")
