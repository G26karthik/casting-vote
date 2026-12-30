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


def test_rota_goes_round():
    db = fresh()
    assert app.observe(db)["on duty"] == "Yara"
    app.finish(db)
    app.finish(db)
    app.finish(db)
    assert app.observe(db)["on duty"] == "Yara"
    assert app.observe(db)["times cleaned"] == {"Abel": 1, "Yara": 1, "Zeno": 1}


def test_skip_hands_over_to_the_next_flatmate():
    db = fresh()
    app.skip(db)
    assert app.observe(db)["on duty"] == "Zeno"


def test_skip_does_not_count_as_cleaning():
    db = fresh()
    app.skip(db)
    app.finish(db)
    assert app.observe(db)["times cleaned"] == {"Abel": 0, "Yara": 0, "Zeno": 1}
