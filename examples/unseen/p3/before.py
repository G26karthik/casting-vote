class MealPlanner:
    def __init__(self):
        self.recipes = {}

    def add_recipe(self, name, serves, ingredients):
        if serves < 1:
            raise ValueError("serves must be at least 1")
        self.recipes[name] = (serves, list(ingredients))

    def shopping_list(self, meals):
        totals = {}
        order = []
        for name, people in meals:
            serves = self.recipes[name][0]
            batches = people // serves
            if people % serves != 0:
                batches = batches + 1
            for item, qty, unit in self.recipes[name][1]:
                key = (item.lower(), unit)
                if key not in totals:
                    totals[key] = 0
                    order.append(key)
                totals[key] = totals[key] + qty * batches
        result = []
        for key in order:
            result.append((key[0], totals[key], key[1]))
        return result
