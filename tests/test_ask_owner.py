"""The watching agent tells your answers from its own guesses: it asks about a guess before calling anything a
regression. Each test failed before the change."""
import json, unittest
from unittest import mock

from test_commitments import QUESTIONS, Watched, commit, found
from test_review import APP, DINNER, ROOT, STRICT, TESTS, judge
from castingvote import agent, connectors, discover, engine, web

HOLDS = (DINNER / "history/2f005ae.py").read_text(encoding="utf-8")  # holds the seat you voted on, not every seat
KEPT = {"verdict": "kept", "moves": None, "now": ""}
ASKS, REGRESSION = "Before I call this a regression", "brings back something you turned down"


class AsksBeforeItAccuses(Watched):
    """The owner voted "hold the seat" once. STRICT is what stood before the commit under review."""
    def setUp(self):
        super().setUp()
        shown = mock.patch.dict("os.environ", {"CV_SHOW_REPO": "1"})  # visitors see the watched repository, read-only
        shown.start()
        self.addCleanup(shown.stop)
        self.before, self.rules = STRICT, ""
        self.files.update({"castingvote.json": "", "app.py": HOLDS})
        self.commits = [dict(commit(1), parents=[{"sha": "p" * 10}])]

        def file_at(path, ref):
            if path == "RULES.md":
                return self.rules
            return self.before if ref == "p" * 10 and path == "app.py" else self.files.get(path, "")

        for target, name, value in ((connectors, "file_at", file_at), (connectors, "box_save", lambda *a: True),
                                    (agent, "recheck", lambda *a, **k: {"test_a.py": KEPT})):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.voted = web.decide({"case": "dinner", "q": 0, "choice": "rival"}, owner=False)["test"]
        self.test = web.DATA / "decisions" / "test_a.py"
        self.test.parent.mkdir(parents=True)
        self.test.write_text(self.voted, encoding="utf-8")

    def review(self, sha=1, src=HOLDS, before=STRICT):
        self.files["app.py"], self.before = src, before
        self.commits = [dict(commit(sha), parents=[{"sha": "p" * 10}])]
        (web.DATA / "agent.json").unlink(missing_ok=True)
        self.posted.clear()
        return self.poll(1, found())[1][0][0]

    def question(self):
        cases = [p for p in (web.DATA / "cases").glob("q-*")]
        self.assertEqual(len(cases), 1)
        return cases[0].name

    def answer(self, choice, owner=True):
        return web.decide({"case": self.question(), "q": 0, "choice": choice}, owner=owner)

    def test_a_break_of_a_guess_is_asked_about_not_reported(self):
        self.assertEqual(self.review()["kind"], "followup")
        comment, = self.posted
        self.assertIn(ASKS, comment)
        self.assertNotIn(REGRESSION, comment)
        self.assertIn("?case=" + self.question(), comment)
        self.assertIn("join(name=", comment)
        shown, = [c for c in web.public_cases(owner=True) if c["id"] == self.question()]
        one, two = shown["questions"][0]["recorded"]
        self.assertNotEqual(one, two)

    def test_the_same_open_question_is_not_asked_twice(self):
        self.review(1)
        self.assertEqual(self.review(2, HOLDS + "\n# reworded\n", HOLDS)["kind"], "quiet")
        self.assertEqual(self.posted, [])
        self.question()

    def test_a_question_whose_comment_failed_is_asked_again(self):
        post = connectors.github
        def down(method, path, payload=None):
            if method == "POST":
                raise RuntimeError("GitHub down")
            return post(method, path, payload)
        with mock.patch.object(connectors, "github", down):
            self.review()
        self.assertEqual(self.posted, [])
        with mock.patch.object(agent, "discover", return_value=found()):
            agent.check_once()
        self.assertIn(ASKS, self.posted[0])

    def test_the_new_behaviour_is_right_and_both_kinds_of_future_commit_follow_that(self):
        self.review()
        out = self.answer("rival")
        self.assertTrue(out["saved"])
        self.assertIn("new behaviour is right", " ".join(self.posted))
        self.assertGreater(out["dropped"], 0, "guesses this change contradicted are withdrawn, not turned into answers")
        test = self.test.read_text(encoding="utf-8")
        self.assertEqual(judge(HOLDS, test), "ok")
        self.assertEqual(judge(STRICT, test), "reversed", "the old behaviour now goes against your answer")
        self.assertIn("Asked later", engine.decided(test))
        self.assertEqual(self.review(2, HOLDS + "\n# again\n", HOLDS)["kind"], "quiet")
        self.assertEqual(self.review(3, STRICT, HOLDS)["kind"], "regression")
        self.assertIn(REGRESSION, self.posted[0])

    def test_keeping_the_old_behaviour_makes_the_commit_a_regression(self):
        self.review()
        self.answer("built")
        self.assertIn("this is a regression", " ".join(self.posted))
        test = self.test.read_text(encoding="utf-8")
        self.assertEqual(engine.weight(engine.run_tests(engine.load(HOLDS), test)), 2)
        self.assertEqual(judge(STRICT, test), "ok")
        self.assertEqual(self.review(2)["kind"], "regression", "the same change is now a proven break")
        self.assertEqual([e["kind"] for e in self.entries() if e["kind"] != "vote"][-1], "regression")

    def test_either_is_fine_drops_the_guess_and_records_no_answer(self):
        self.review()
        self.answer("neither")
        test = self.test.read_text(encoding="utf-8")
        self.assertEqual(engine.listed(test, "SAID"), [])
        self.assertLess(len(engine.guesses(test)), len(engine.guesses(self.voted)))

    def test_an_answer_can_be_changed(self):
        self.review()
        self.answer("built")
        self.answer("rival")
        test = self.test.read_text(encoding="utf-8")
        self.assertEqual(len(engine.listed(test, "SAID")), 1)
        self.assertEqual(judge(HOLDS, test), "ok")
        self.assertEqual(engine.decided(test).count("Asked later"), 1)

    def test_voting_again_the_same_way_keeps_what_you_answered_since(self):
        self.review()
        self.answer("rival")
        web.remember("test_a.py", self.voted, STRICT, APP)
        self.assertEqual(judge(HOLDS, self.test.read_text(encoding="utf-8")), "ok")
        self.assertEqual(len(engine.listed(self.test.read_text(encoding="utf-8"), "SAID")), 1)

    def test_a_change_to_the_voted_example_is_never_called_unchanged(self):
        # the code before already broke a guess, and the voted example no longer gives what was chosen
        self.test.write_text(self.voted.replace("assert outcome(MOVES) ==", "assert None ==", 1), encoding="utf-8")
        done = self.review(src=HOLDS + "\n# edited\n", before=HOLDS)
        self.assertEqual(done["kind"], "changed")
        self.assertIn("Worth a look", self.posted[0])

    def test_a_question_still_open_does_not_swallow_the_next_call(self):
        self.review(1)
        second = self.voted.replace("# You decided: ", "# You decided: the second call, ")
        (web.DATA / "decisions" / "test_b.py").write_text(second, encoding="utf-8")
        with mock.patch.object(agent, "recheck", lambda *a, **k: {"test_a.py": KEPT, "test_b.py": KEPT}):
            self.assertEqual(self.review(2)["kind"], "followup")
        self.assertIn("the second call", self.posted[0])

    def test_either_is_fine_is_not_asked_again(self):
        self.review()
        self.answer("neither")
        moves = json.loads((web.DATA / "cases" / self.question() / "recorded.json").read_text(
            encoding="utf-8"))["questions"][0]["sequence"]
        reply = {"test_a.py": {"verdict": "reversed", "moves": moves, "now": "Cy is seated."}}
        with mock.patch.object(agent, "recheck", lambda *a, **k: reply):
            for sha in (2, 1):
                self.assertEqual(self.review(sha)["kind"], "quiet")
                self.assertEqual(self.posted, [])

    def test_an_answer_never_hides_a_regression_already_flagged_on_the_commit(self):
        self.review()
        web.note("regression", "change 1", ["another call is broken"], "1111111")
        self.answer("rival")
        self.assertEqual([e["kind"] for e in self.entries() if e["sha"] == "1111111"], ["regression"])

    def test_an_answer_changed_back_is_said_again_on_the_commit(self):
        self.review()
        self.posted.clear()
        for choice in ("built", "built", "rival", "built"):
            self.answer(choice)
        self.assertEqual(["this is a regression" in body for body in self.posted], [True, False, True])
        self.assertEqual([e["kind"] for e in self.entries() if e["sha"] == "1111111"], ["regression"])

    def claim(self, moves):
        reply = {"test_a.py": {"verdict": "reversed", "moves": moves, "now": "Ben is no longer seated."}}
        return mock.patch.object(agent, "recheck", lambda *a, **k: reply)

    def test_the_case_you_voted_on_is_never_asked_again_when_the_model_is_wrong_about_it(self):
        older = (ROOT / "examples/caught/saved_test.py").read_text(encoding="utf-8")  # no guess lists, no SAID
        for sha, saved_test in ((1, self.voted), (2, older)):
            self.test.write_text(saved_test, encoding="utf-8")
            with self.claim(QUESTIONS[0]["sequence"]):
                self.assertEqual(self.review(sha, src=STRICT, before=APP)["kind"], "quiet")
            self.assertEqual(self.posted, [], "your answer is satisfied: the model's claim raises nothing")
            self.assertEqual(list((web.DATA / "cases").glob("q-*")), [])

    def test_a_later_answer_is_not_asked_again_either(self):
        self.review()
        moves = json.loads((web.DATA / "cases" / self.question() / "recorded.json").read_text(
            encoding="utf-8"))["questions"][0]["sequence"]
        self.answer("rival")
        with self.claim(moves):
            self.assertEqual(self.review(2, HOLDS + "\n# again\n", STRICT)["kind"], "quiet")
        self.assertEqual(self.posted, [])

    def test_no_later_answer_can_contradict_the_vote_itself(self):
        older = (ROOT / "examples/caught/saved_test.py").read_text(encoding="utf-8")
        for saved_test in (self.voted, older):
            with self.assertRaises(ValueError):
                engine.settle(saved_test, QUESTIONS[0]["sequence"], ({"free seats": 1}, {"free seats": 0}), "x")

    def test_a_question_left_over_about_the_voted_case_cannot_be_answered(self):
        trace = web.run_both(APP, STRICT, QUESTIONS[0]["sequence"])  # what the earlier code could leave behind
        case = {"REQUEST.md": "x", "RULES.md": "", "app.py": APP, "test_app.py": TESTS}
        agent.open_question("q-stale", "test_a.py", self.voted, trace, case, STRICT, "1" * 10, "t", "")
        with self.assertRaises(ValueError):
            self.answer("built")
        self.assertEqual(self.test.read_text(encoding="utf-8"), self.voted)

    def test_a_visitor_can_look_but_nothing_is_kept(self):
        self.review()
        self.posted.clear()
        out = self.answer("rival", owner=False)
        self.assertFalse(out["saved"])
        self.assertEqual(self.test.read_text(encoding="utf-8"), self.voted)
        self.assertEqual(self.posted, [])

    def test_breaking_the_example_you_voted_on_is_still_reported_at_once(self):
        self.assertEqual(self.review(src=APP)["kind"], "regression")
        self.assertIn(REGRESSION, self.posted[0])
        self.assertNotIn(ASKS, " ".join(self.posted))

    def test_the_second_looks_own_reading_is_a_question_too(self):
        self.test.write_text(self.voted.split("\n\n\n# The same disagreement")[0] + "\n", encoding="utf-8")
        self.review()
        moves = [["join", {"name": "Cy", "size": 1}], ["cancel", {"seats": 1}], ["join", {"name": "Ana", "size": 2}],
                 ["join", {"name": "Ben", "size": 1}], ["cancel", {"seats": 1}]]
        reply = {"test_a.py": {"verdict": "reversed", "moves": moves, "now": "Ben is seated."}}
        with mock.patch.object(agent, "recheck", lambda *a, **k: reply):
            self.assertEqual(self.review(2)["kind"], "followup")
        self.assertIn(ASKS, self.posted[0])
        self.assertNotIn(REGRESSION, self.posted[0])

    def test_what_you_have_already_written_down_is_not_asked(self):
        self.rules = "A freed seat goes to the first party that fits, even past a larger one."
        verdict = {"verdicts": [{"n": 1, "quote": self.rules, "names_the_point": True, "built_obeys": False,
                                 "rival_obeys": True}]}
        with mock.patch.object(discover, "ask_json", return_value=verdict):
            self.assertEqual(self.review()["kind"], "quiet")
        self.assertEqual(self.posted, [])
        verdict["verdicts"][0].update(built_obeys=True, rival_obeys=False)
        with mock.patch.object(discover, "ask_json", return_value=verdict):
            self.assertEqual(self.review(2)["kind"], "rule")
        self.assertIn("breaks a written rule", self.posted[0])

    def test_a_commit_message_cannot_answer_for_itself(self):
        said = "Give a freed seat to any party that fits."
        self.rules = ""
        verdict = {"verdicts": [{"n": 1, "quote": said, "names_the_point": True, "built_obeys": False, "rival_obeys": True}]}
        self.files["app.py"] = HOLDS
        self.commits = [{"sha": "1" * 10, "parents": [{"sha": "p" * 10}], "commit": {"message": said}}]
        with mock.patch.object(discover, "ask_json", return_value=verdict):
            self.assertEqual(self.poll(1, found())[1][0][0]["kind"], "followup")


if __name__ == "__main__":
    unittest.main()
