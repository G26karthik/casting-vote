"""Shared file drive."""

FOLDERS = ["Inbox", "Photos", "Backup"]
NAMES = ["beach.jpg", "scan.pdf"]
PATHS = [f"{folder}/{name}" for folder in FOLDERS for name in NAMES]

ACTIONS = {
    "upload": {"folder": FOLDERS, "name": NAMES, "content": ["sunset picture", "dentist bill"]},
    "remove": {"path": PATHS},
    "remove_duplicates": {},
}


def setup(db):
    db.execute("CREATE TABLE files (id INTEGER PRIMARY KEY, path TEXT UNIQUE, content TEXT)")


def upload(db, folder, name, content):
    path = f"{folder}/{name}"
    if db.execute("SELECT 1 FROM files WHERE path = ?", (path,)).fetchone():
        raise ValueError(f"{path} already exists")
    db.execute("INSERT INTO files (path, content) VALUES (?, ?)", (path, content))
    return path


def remove(db, path):
    if db.execute("DELETE FROM files WHERE path = ?", (path,)).rowcount == 0:
        raise ValueError(f"{path} does not exist")


def remove_duplicates(db):
    cursor = db.execute(
        "DELETE FROM files WHERE id NOT IN (SELECT MIN(id) FROM files GROUP BY content)"
    )
    return cursor.rowcount


def observe(db):
    rows = db.execute("SELECT path, content FROM files ORDER BY path")
    return {"files": {path: content for path, content in rows}}
