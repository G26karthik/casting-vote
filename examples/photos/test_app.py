import sqlite3

import app


def fresh():
    db = sqlite3.connect(":memory:", isolation_level=None)
    app.setup(db)
    return db


def test_one_copy_survives():
    db = fresh()
    app.save(db, "Downloads", "the cake")
    app.save(db, "Wedding album", "the cake")
    assert app.remove_duplicates(db) == 1
    view = app.observe(db)
    assert view["Downloads"] + view["Wedding album"] == ["the cake"]


def test_single_photos_are_left_alone():
    db = fresh()
    app.save(db, "Wedding album", "first dance")
    assert app.remove_duplicates(db) == 0
