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


def test_upload_and_remove():
    db = fresh()
    app.upload(db, "Inbox", "beach.jpg", "sunset picture")
    assert app.observe(db)["files"] == {"Inbox/beach.jpg": "sunset picture"}
    app.remove(db, "Inbox/beach.jpg")
    assert app.observe(db)["files"] == {}


def test_path_holds_one_file():
    db = fresh()
    app.upload(db, "Inbox", "scan.pdf", "dentist bill")
    assert refused(app.upload, db, "Inbox", "scan.pdf", "sunset picture")


def test_remove_duplicates_leaves_one_copy():
    db = fresh()
    app.upload(db, "Inbox", "beach.jpg", "sunset picture")
    app.upload(db, "Photos", "beach.jpg", "sunset picture")
    app.upload(db, "Inbox", "scan.pdf", "dentist bill")
    assert app.remove_duplicates(db) == 1
    assert sorted(app.observe(db)["files"].values()) == ["dentist bill", "sunset picture"]


def test_remove_duplicates_with_nothing_to_do():
    db = fresh()
    app.upload(db, "Inbox", "beach.jpg", "sunset picture")
    app.upload(db, "Backup", "scan.pdf", "dentist bill")
    assert app.remove_duplicates(db) == 0
    assert len(app.observe(db)["files"]) == 2
