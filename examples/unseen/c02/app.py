"""School library desk. The library owns one copy of each title."""

READERS = {"Leo": "student", "Mia": "student", "Ms Okafor": "teacher"}
TITLES = ["Dune", "Emma"]

ACTIONS = {
    "borrow": {"reader": list(READERS), "title": TITLES},
    "give_back": {"title": TITLES},
    "place_hold": {"reader": list(READERS), "title": TITLES},
}


def setup(db):
    db.execute("CREATE TABLE readers (name TEXT PRIMARY KEY, kind TEXT)")
    db.execute("CREATE TABLE books (title TEXT PRIMARY KEY, reader TEXT)")
    db.execute("CREATE TABLE holds (id INTEGER PRIMARY KEY, title TEXT, reader TEXT, UNIQUE (title, reader))")
    db.executemany("INSERT INTO readers VALUES (?, ?)", READERS.items())
    db.executemany("INSERT INTO books VALUES (?, NULL)", [(title,) for title in TITLES])


def borrower(db, title):
    return db.execute("SELECT reader FROM books WHERE title = ?", (title,)).fetchone()[0]


def borrow(db, reader, title):
    if borrower(db, title):
        raise ValueError(f"{title} is out")
    db.execute("UPDATE books SET reader = ? WHERE title = ?", (reader, title))


def give_back(db, title):
    if not borrower(db, title):
        raise ValueError(f"{title} is not out")
    waiting = holds(db, title)
    following = waiting[0] if waiting else None
    db.execute("UPDATE books SET reader = ? WHERE title = ?", (following, title))
    db.execute("DELETE FROM holds WHERE title = ? AND reader = ?", (title, following))
    return following


def holds(db, title):
    rows = db.execute("SELECT reader FROM holds WHERE title = ? ORDER BY id", (title,))
    return [reader for (reader,) in rows]


def place_hold(db, reader, title):
    current = borrower(db, title)
    if not current:
        raise ValueError(f"{title} is on the shelf")
    if current == reader or reader in holds(db, title):
        raise ValueError(f"{reader} already has or awaits {title}")
    db.execute("INSERT INTO holds (title, reader) VALUES (?, ?)", (title, reader))


def observe(db):
    books = db.execute("SELECT title, reader FROM books ORDER BY title").fetchall()
    return {
        "readers": dict(db.execute("SELECT name, kind FROM readers ORDER BY name")),
        "books": {title: f"lent to {reader}" if reader else "on the shelf" for title, reader in books},
        "waiting": {title: holds(db, title) for title, _ in books},
    }
