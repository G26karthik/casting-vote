from app import MealPlanner


def make_planner():
    p = MealPlanner()
    p.add_recipe("pancakes", 4, [("Flour", 200, "g"), ("Milk", 300, "ml"), ("Egg", 2, "pc")])
    p.add_recipe("omelette", 2, [("egg", 4, "pc"), ("Butter", 10, "g")])
    return p


def test_whole_batches():
    assert make_planner().shopping_list([("pancakes", 5)]) == [
        ("flour", 400, "g"), ("milk", 600, "ml"), ("egg", 4, "pc")]


def test_ingredients_are_combined_in_first_seen_order():
    assert make_planner().shopping_list([("omelette", 2), ("pancakes", 4)]) == [
        ("egg", 6, "pc"), ("butter", 10, "g"), ("flour", 200, "g"), ("milk", 300, "ml")]


def test_no_meals():
    assert make_planner().shopping_list([]) == []


def test_bad_serving_size():
    try:
        MealPlanner().add_recipe("air", 0, [])
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
