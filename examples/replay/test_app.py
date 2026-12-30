import app


def test_stopping_the_only_bill_removes_its_payments():
    streams = (app.FlexibleStreamCandidate(app.ExpenseCategory.GYM, "gym pass", "g1"),)
    flows = (app.CashFlow(1, -40, 1, "recurring gym: gym pass"),)
    assert app.apply_spending_changes_to_flows(flows, (app.StopChange("g1"),), streams) == ()
