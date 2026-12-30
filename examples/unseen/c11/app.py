"""Stock of a corner shop. Every delivery carries a use-by day."""

PRODUCTS = ["Milk", "Yoghurt"]
DAYS = [5, 9, 12]

ACTIONS = {
    "receive": {"product": PRODUCTS, "use_by": DAYS, "quantity": [2, 4]},
    "throw_out": {"product": PRODUCTS, "use_by": DAYS},
    "sell": {"product": PRODUCTS, "quantity": [1, 3, 5]},
}


def setup(db):
    db.execute(
        "CREATE TABLE batches (id INTEGER PRIMARY KEY, product TEXT, use_by INTEGER, quantity INTEGER,"
        " UNIQUE (product, use_by))"
    )


def receive(db, product, use_by, quantity):
    db.execute(
        "INSERT INTO batches (product, use_by, quantity) VALUES (?, ?, ?)"
        " ON CONFLICT (product, use_by) DO UPDATE SET quantity = quantity + excluded.quantity",
        (product, use_by, quantity),
    )


def throw_out(db, product, use_by):
    if not db.execute("DELETE FROM batches WHERE product = ? AND use_by = ?", (product, use_by)).rowcount:
        raise ValueError(f"no {product} with that use-by day")


def sell(db, product, quantity):
    batches = db.execute(
        "SELECT id, quantity FROM batches WHERE product = ? ORDER BY use_by", (product,)
    ).fetchall()
    if sum(available for _, available in batches) < quantity:
        raise ValueError(f"not enough {product}")
    for batch, available in batches:
        taken = min(available, quantity)
        db.execute("UPDATE batches SET quantity = quantity - ? WHERE id = ?", (taken, batch))
        quantity -= taken
    db.execute("DELETE FROM batches WHERE quantity = 0")


def observe(db):
    shelf = {product: {} for product in PRODUCTS}
    for product, use_by, quantity in db.execute(
        "SELECT product, use_by, quantity FROM batches ORDER BY product, use_by"
    ):
        shelf[product][f"use by day {use_by}"] = quantity
    return {"shelf": shelf}
