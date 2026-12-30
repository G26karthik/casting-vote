from app import Helpdesk, Status


def test_priority_then_submission_order():
    desk = Helpdesk()
    a = desk.submit("printer jam")
    b = desk.submit("server down", "high")
    c = desk.submit("new mouse")
    assert desk.queue() == [b, a, c]


def test_take_and_close():
    desk = Helpdesk()
    a = desk.submit("vpn broken")
    assert desk.take_next("mira") == a
    assert desk.queue() == []
    desk.close(a)
    assert desk.tickets[a].status is Status.CLOSED
    assert desk.take_next("mira") is None


def test_reopen_returns_ticket_to_queue():
    desk = Helpdesk()
    a = desk.submit("vpn broken")
    desk.take_next("mira")
    desk.close(a)
    desk.reopen(a)
    assert desk.queue() == [a]
    assert desk.tickets[a].agent is None
    assert desk.take_next("jon") == a


def test_reopen_needs_a_closed_ticket():
    desk = Helpdesk()
    a = desk.submit("vpn broken")
    try:
        desk.reopen(a)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
