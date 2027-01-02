"""One answer is one situation, not a rule: the follow-up question, and the test made from answers alone."""
import json, threading, time, unittest, urllib.request
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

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


def own(moves, pick=None, case="dinner"):
    body = {"case": case, "q": 0, "moves": moves}
    return web.own(body if pick is None else dict(body, pick=pick), False)


class OwnEvening(unittest.TestCase):
    """Moves nobody prepared: what the seven commits do with them, then the visitor's own call, run on all seven."""
    def test_it_shows_each_distinct_outcome_and_who_does_it(self):
        seen = own(A)
        self.assertEqual(len(seen["outcomes"]), 2)
        self.assertEqual(len(seen["of"]), 7)
        self.assertNotIn("test", seen, "nothing is judged until they say which is right")

    def test_the_call_becomes_a_test_that_keeps_exactly_the_commits_doing_it(self):
        seen = own(A)
        for pick in (0, 1):
            judged = own(A, pick)
            self.assertEqual([v == "ok" for v in judged["verdicts"]], [o == pick for o in seen["of"]])
            self.assertIn("def test_kept_you_said_1", judged["test"])

    def test_when_every_commit_agrees_there_is_nothing_to_decide(self):
        self.assertEqual(len(own([["join", {"name": "Ana", "size": 1}]])["outcomes"]), 1)
        with self.assertRaises(ValueError):
            own([["join", {"name": "Ana", "size": 1}]], 0)

    def test_only_listed_moves_a_few_of_them_and_a_listed_outcome(self):
        for moves, pick in (([], None), (A * 4, None), ([["join", {"name": "Zed", "size": 1}]], None),
                            (A, 2), (A, -1), (A, True)):
            with self.assertRaises(ValueError, msg=(len(moves), pick)):
                own(moves, pick)
        with self.assertRaises((ValueError, KeyError)):
            own(A, case="replay")  # another example's actions, and no commits to judge


class WidestSplit(unittest.TestCase):
    """The search for the evening on which the seven commits do the most different things."""
    def test_it_finds_three_outcomes_and_covers_every_short_evening(self):
        web.SPLITS.clear()
        found = web.split({"case": "dinner"}, False)
        self.assertEqual((found["outcomes"], len(found["moves"]), found["covers"]), (3, 5, 37448))
        self.assertTrue(found["complete"] and found["fresh"])
        self.assertFalse(web.split({"case": "dinner"}, False)["fresh"], "not searched twice")
        seen = own(found["moves"])
        self.assertEqual(sorted(seen["of"].count(n) for n in range(3)), [1, 3, 3])
        self.assertEqual(seen["of"].count(seen["of"][SHAS.index("2f005ae")]), 1)
        traces = web.sandbox.call_many([["world", {"src": src, "moves": found["moves"]}]
                                        for _, src in web.history(DINNER)])
        for n, trace in zip(seen["of"], traces):
            self.assertEqual(trace, seen["paths"][n], "the steps shown for an outcome are each such commit's steps")

    def test_versions_that_never_differ_and_a_search_cut_short_say_so(self):
        mods = [engine.load(web.driven(DINNER)) for _ in range(2)]
        found = engine.widest_split(mods, max_len=3)
        self.assertEqual((found["moves"], found["outcomes"], found["complete"]), (None, 1, True))
        self.assertFalse(engine.widest_split(mods, max_moves=10)["complete"])

    def test_there_must_be_commits_to_tell_apart(self):
        with self.assertRaises(ValueError):
            web.split({"case": "replay"}, False)
        with self.assertRaises(KeyError):
            web.split({"case": "q-123"}, False)  # only the shipped examples, whose commits never change

    def test_visitors_who_ask_together_share_one_search(self):
        web.SPLITS.clear()
        runs = []

        def slow(op, payload, side="a"):
            runs.append(op)
            time.sleep(0.3)
            return {"moves": A, "outcomes": 3}

        with mock.patch.object(web.sandbox, "call", slow), ThreadPoolExecutor(8) as pool:
            replies = list(pool.map(lambda _: web.split({"case": "dinner"}, False), range(8)))
        web.SPLITS.clear()
        self.assertEqual(runs, ["split"])
        self.assertEqual(sorted(r["fresh"] for r in replies), [False] * 7 + [True])

    def test_waiting_for_a_search_costs_no_voter_their_turn(self):
        server = web.sandbox.Server(("127.0.0.1", 0), web.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        web.SPLITS.clear()
        release, url = threading.Event(), f"http://127.0.0.1:{server.server_address[1]}/api/"
        real = web.sandbox.call

        def stuck(op, payload, side="a"):
            if op != "split":
                return real(op, payload, side)
            release.wait(60)
            return {"moves": None, "outcomes": 1}

        def post(path, body):
            request = urllib.request.Request(url + path, json.dumps(body).encode(), {"content-type": "application/json"})
            with urllib.request.urlopen(request, timeout=90) as reply:
                return reply.status

        with mock.patch.object(web.sandbox, "call", stuck), ThreadPoolExecutor(10) as pool:
            searching = [pool.submit(post, "split", {"case": "dinner"}) for _ in range(9)]  # more than the 6 turns
            time.sleep(1)
            try:
                self.assertEqual(pool.submit(post, "run", {"case": "dinner", "q": 0}).result(timeout=12), 200)
            finally:
                release.set()
            self.assertEqual([s.result() for s in searching], [200] * 9)
        web.SPLITS.clear()


class NextQuestion(unittest.TestCase):
    def test_versions_that_never_part_leave_nothing_to_ask(self):
        src = web.driven(DINNER)
        mods = [engine.load(src), engine.load(src)]
        self.assertIsNone(engine.next_question(mods, A, [A])[0])


if __name__ == "__main__":
    unittest.main()
