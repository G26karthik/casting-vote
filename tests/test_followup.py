"""One answer is one situation, not a rule: the follow-up question, and the test made from answers alone."""
import unittest

from castingvote import engine, web

DINNER = web.examples()["dinner"]
A = [["join", {"name": "Ana", "size": 2}], ["join", {"name": "Ben", "size": 1}], ["cancel", {"seats": 1}]]
FIRST = [["join", {"name": "Cy", "size": 1}], ["cancel", {"seats": 1}]]
GIVE, HOLD = "built", "rival"
SHAS = [x["sha"] for x, _ in web.history(DINNER)]


def ask(choice, *more):
    return web.follow({"case": "dinner", "q": 0, "choice": choice, "moves": A, "more": list(more)}, False)


def option(found, ben):
    """Index of the follow-up answer in which Ben is (or is not) offered a table."""
    return next(i for i, w in enumerate(found["next"]["worlds"])
                if ("Ben (party of 1)" in w["state"]["offered a table"]) == ben)


def keepers(choice, ben):
    first = ask(choice)
    then = ask(choice, {"moves": first["next"]["moves"], "pick": option(first, ben)})
    return [sha for sha, verdict in zip(SHAS, then["verdicts"]) if verdict == "ok"], then


class FollowUp(unittest.TestCase):
    def test_it_asks_the_closest_evening_that_splits_what_one_answer_could_not(self):
        found = ask(HOLD)
        self.assertEqual(found["next"]["moves"], FIRST + A)
        self.assertEqual(len(found["next"]["worlds"]), 2)

    def test_one_answer_alone_keeps_every_commit_that_matches_it(self):
        self.assertEqual([s for s, v in zip(SHAS, ask(HOLD)["verdicts"]) if v == "ok"],
                         ["81ed765", "06b3934", "2f005ae", "56e1b19"])

    def test_each_pair_of_answers_leaves_its_own_set(self):
        self.assertEqual(keepers(HOLD, False)[0], ["81ed765", "06b3934", "56e1b19"])
        self.assertEqual(keepers(HOLD, True)[0], ["2f005ae"])  # the one a single "hold" vote was used to condemn
        self.assertEqual(keepers(GIVE, True)[0], ["5ad3ac2", "8d1c4ff", "e41e073"])
        self.assertEqual(keepers(GIVE, False)[0], [])  # no commit does this, and all seven pass their tests

    def test_the_new_test_holds_only_what_was_answered_and_nothing_is_left_to_ask(self):
        _, then = keepers(HOLD, True)
        self.assertEqual(then["test"].count("def test_kept_you_said"), 2)
        self.assertNotIn("ELSEWHERE", then["test"])
        self.assertIsNone(then["next"])

    def test_only_real_answers_are_accepted(self):
        moves = ask(HOLD)["next"]["moves"]
        for bad in ({"moves": moves, "pick": 7}, {"moves": moves, "pick": -1}, {"moves": [["cancel", {"seats": 99}]], "pick": 0}):
            with self.assertRaises(ValueError):
                ask(HOLD, bad)
        with self.assertRaises(ValueError):
            ask(HOLD, *[{"moves": moves, "pick": 0}] * 9)
        with self.assertRaises(ValueError):
            ask(HOLD, {"moves": moves + [["cancel", {"seats": 1}]] * 30, "pick": 0})


class NextQuestion(unittest.TestCase):
    def test_versions_that_never_part_leave_nothing_to_ask(self):
        src = web.driven(DINNER)
        mods = [engine.load(src), engine.load(src)]
        self.assertIsNone(engine.next_question(mods, A, [A])[0])


if __name__ == "__main__":
    unittest.main()
