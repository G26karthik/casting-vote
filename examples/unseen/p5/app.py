from dataclasses import dataclass
import itertools


@dataclass
class Purchase:
    customer: str
    from_bonus: int
    from_paid: int


def _check(cents):
    if not isinstance(cents, int) or cents <= 0:
        raise ValueError("amount must be a positive number of cents")


class CardDesk:
    def __init__(self):
        self.paid = {}
        self.bonus = {}
        self.purchases = {}
        self._ids = itertools.count(1)

    def top_up(self, customer, cents):
        _check(cents)
        self.paid[customer] = self.paid.get(customer, 0) + cents
        if cents >= 2000:
            self.bonus[customer] = self.bonus.get(customer, 0) + cents // 10

    def balance(self, customer):
        return self.paid.get(customer, 0) + self.bonus.get(customer, 0)

    def buy(self, customer, cents):
        _check(cents)
        if cents > self.balance(customer):
            raise ValueError("not enough credit")
        from_bonus = min(cents, self.bonus.get(customer, 0))
        from_paid = cents - from_bonus
        self.bonus[customer] = self.bonus.get(customer, 0) - from_bonus
        self.paid[customer] = self.paid.get(customer, 0) - from_paid
        purchase_id = next(self._ids)
        self.purchases[purchase_id] = Purchase(customer, from_bonus, from_paid)
        return purchase_id

    def cash_out(self, customer):
        amount = self.paid.get(customer, 0)
        self.paid[customer] = 0
        return amount

    def refund(self, purchase_id, cents):
        _check(cents)
        purchase = self.purchases[purchase_id]
        if cents > purchase.from_paid + purchase.from_bonus:
            raise ValueError("more than is left to refund")
        to_paid = min(cents, purchase.from_paid)
        to_bonus = cents - to_paid
        purchase.from_paid -= to_paid
        purchase.from_bonus -= to_bonus
        self.paid[purchase.customer] += to_paid
        self.bonus[purchase.customer] += to_bonus
