from app import Gradebook


def make_book():
    book = Gradebook()
    book.add_student("lee")
    for title in ("essay", "lab", "exam"):
        book.add_assignment(title)
    return book


def test_lowest_score_is_dropped():
    book = make_book()
    book.record("lee", "essay", 60)
    book.record("lee", "lab", 90)
    book.record("lee", "exam", 80)
    assert book.average("lee") == 85.0


def test_missed_work_can_be_the_dropped_score():
    book = make_book()
    book.record("lee", "essay", 70)
    book.record("lee", "exam", 90)
    assert book.average("lee") == 80.0


def test_single_assignment_is_kept():
    book = Gradebook()
    book.add_student("lee")
    book.add_assignment("essay")
    book.record("lee", "essay", 40)
    assert book.average("lee") == 40.0


def test_class_average():
    book = make_book()
    book.add_student("kim")
    for title in ("essay", "lab", "exam"):
        book.record("lee", title, 90)
        book.record("kim", title, 70)
    assert book.class_average() == 80.0
