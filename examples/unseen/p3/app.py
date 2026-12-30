from collections import defaultdict


def _batches(people, serves):
    full, left_over = divmod(people, serves)
    return full + 1 if left_over else full


class MealPlanner:
    def __init__(self):
        self.recipes = {}

    def add_recipe(self, name, serves, ingredients):
        if serves < 1:
            raise ValueError("serves must be at least 1")
        self.recipes[name] = (serves, list(ingredients))

    def shopping_list(self, meals):
        totals = defaultdict(int)
        for name, people in meals:
            serves, ingredients = self.recipes[name]
            batches = _batches(people, serves)
            for item, qty, unit in ingredients:
                key = item.lower(), unit
                totals[key] = totals[key] + qty * batches
        return [(item, total, unit) for (item, unit), total in totals.items()]
