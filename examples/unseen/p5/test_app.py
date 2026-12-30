from app import CardDesk


def test_bonus_is_spent_first_and_cannot_be_cashed_out():
    desk = CardDesk()
    desk.top_up("ana", 3000)
    desk.buy("ana", 500)
    assert desk.balance("ana") == 2800
    assert desk.cash_out("ana") == 2800


def test_full_refund_restores_the_card():
    desk = CardDesk()
    desk.top_up("ana", 2000)
    sale = desk.buy("ana", 900)
    desk.refund(sale, 900)
    assert desk.balance("ana") == 2200
    assert desk.cash_out("ana") == 2000


def test_partial_refund():
    desk = CardDesk()
    desk.top_up("bo", 1500)
    sale = desk.buy("bo", 600)
    desk.refund(sale, 250)
    assert desk.balance("bo") == 1150


def test_cannot_refund_more_than_was_spent():
    desk = CardDesk()
    desk.top_up("bo", 1500)
    sale = desk.buy("bo", 600)
    desk.refund(sale, 400)
    try:
        desk.refund(sale, 300)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
