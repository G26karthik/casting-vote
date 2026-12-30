from app import Carrier


def test_bill_includes_overage():
    c = Carrier()
    c.add_line("555", "lite")
    c.use_data("555", 5)
    assert c.current_bill("555") == 800 + 3 * 300


def test_close_month_resets_usage():
    c = Carrier()
    c.add_line("555", "plus")
    c.use_data("555", 12)
    assert c.close_month("555") == 1900
    assert c.current_bill("555") == 1500


def test_new_plan_is_used_the_following_month():
    c = Carrier()
    c.add_line("555", "lite")
    c.change_plan("555", "max")
    c.close_month("555")
    c.use_data("555", 20)
    assert c.close_month("555") == 3000


def test_change_to_unknown_plan_is_rejected():
    c = Carrier()
    c.add_line("555", "lite")
    try:
        c.change_plan("555", "ultra")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
