import sqlite3

from app import add_part, allocate, complete_job, free_stock, reorder_list, setup


def make_db():
    db = sqlite3.connect(":memory:")
    setup(db)
    add_part(db, "BRK-01", "brake pad", 10, 4)
    add_part(db, "CHN-02", "chain", 2, 5)
    add_part(db, "TUB-03", "inner tube", 6, 6)
    return db


def test_allocation_reduces_free_stock():
    db = make_db()
    allocate(db, "job1", "BRK-01", 3)
    assert free_stock(db, "BRK-01") == 7


def test_cannot_allocate_more_than_free():
    db = make_db()
    allocate(db, "job1", "BRK-01", 8)
    try:
        allocate(db, "job2", "BRK-01", 3)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_reorder_list_shows_parts_below_level():
    db = make_db()
    assert reorder_list(db) == [("CHN-02", "chain")]


def test_used_parts_show_up_after_a_job():
    db = make_db()
    allocate(db, "job1", "BRK-01", 7)
    complete_job(db, "job1")
    assert reorder_list(db) == [("BRK-01", "brake pad"), ("CHN-02", "chain")]
