import sqlite3


def setup(db: sqlite3.Connection):
    db.execute("CREATE TABLE parts (sku TEXT PRIMARY KEY, name TEXT, on_hand INTEGER, reorder_level INTEGER)")
    db.execute("CREATE TABLE allocations (job TEXT, sku TEXT REFERENCES parts(sku), qty INTEGER)")


def add_part(db, sku, name, on_hand, reorder_level):
    db.execute("INSERT INTO parts VALUES (?, ?, ?, ?)", (sku, name, on_hand, reorder_level))


def free_stock(db, sku):
    row = db.execute("SELECT on_hand FROM parts WHERE sku = ?", (sku,)).fetchone()
    if row is None:
        raise KeyError(sku)
    held = db.execute("SELECT COALESCE(SUM(qty), 0) FROM allocations WHERE sku = ?", (sku,)).fetchone()[0]
    return row[0] - held


def allocate(db, job, sku, qty):
    if qty <= 0:
        raise ValueError("quantity must be positive")
    if qty > free_stock(db, sku):
        raise ValueError("not enough free stock")
    db.execute("INSERT INTO allocations VALUES (?, ?, ?)", (job, sku, qty))


def complete_job(db, job):
    with db:
        used = db.execute("SELECT sku, qty FROM allocations WHERE job = ?", (job,)).fetchall()
        for sku, qty in used:
            db.execute("UPDATE parts SET on_hand = on_hand - ? WHERE sku = ?", (qty, sku))
        db.execute("DELETE FROM allocations WHERE job = ?", (job,))


def reorder_list(db):
    rows = db.execute("SELECT sku, name FROM parts WHERE on_hand < reorder_level ORDER BY sku")
    return [(sku, name) for sku, name in rows]
