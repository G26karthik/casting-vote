from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    fee: int
    included_gb: int
    extra_per_gb: int


PLANS = {
    "lite": Plan(800, 2, 300),
    "plus": Plan(1500, 10, 200),
    "max": Plan(3000, 50, 100),
}


@dataclass
class Line:
    plan: str
    used_gb: int = 0


class Carrier:
    def __init__(self):
        self.lines = {}

    def add_line(self, number, plan):
        if plan not in PLANS:
            raise ValueError("unknown plan")
        if number in self.lines:
            raise ValueError("number already in use")
        self.lines[number] = Line(plan)

    def use_data(self, number, gb):
        if gb <= 0:
            raise ValueError("gb must be positive")
        self.lines[number].used_gb += gb

    def current_bill(self, number):
        line = self.lines[number]
        plan = PLANS[line.plan]
        extra = max(0, line.used_gb - plan.included_gb)
        return plan.fee + extra * plan.extra_per_gb

    def close_month(self, number):
        amount = self.current_bill(number)
        self.lines[number].used_gb = 0
        return amount

    def change_plan(self, number, plan):
        if plan not in PLANS:
            raise ValueError("unknown plan")
        self.lines[number].plan = plan
