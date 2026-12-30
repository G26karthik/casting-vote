"""Tip jar for a small cafe. Money is kept in cents."""


class TipJar:
    def __init__(self):
        self.jar = 0
        self.hours = {}

    def clock_in(self, name, hours):
        self.hours[name] = self.hours.get(name, 0) + hours

    def add_tip(self, cents):
        if cents <= 0:
            raise ValueError("a tip must be positive")
        self.jar += cents

    def close(self):
        total = sum(self.hours.values())
        if not total:
            raise ValueError("nobody worked")
        pay = {name: self.jar * h // total for name, h in self.hours.items()}
        left = self.jar - sum(pay.values())
        for name in list(pay)[:left]:
            pay[name] += 1
        self.jar, self.hours = 0, {}
        return pay
