"""Several decisions held at once, and reviews that did not finish. Each test failed before its fix."""
import json, subprocess, unittest
from unittest import mock

from test_review import APP, DINNER, STRICT, TESTS, Fresh, judge, saved
from castingvote import agent, connectors, discover, engine, sandbox, web

QUESTIONS = json.loads((DINNER / "recorded.json").read_text(encoding="utf-8"))["questions"]
NO_REJOIN = QUESTIONS[1]["rival_src"]  # refuses a second entry while an offer is held, still lets small parties pass
BOTH = NO_REJOIN.replace("            free -= size\n", "            free -= size\n        else:\n            break\n")


class Commitments(Fresh):
    def live(self, sha, edit=None):
        folder = web.DATA / "cases" / sha
        folder.mkdir(parents=True, exist_ok=True)
        for f in ("recorded.json", "REQUEST.md", "RULES.md", "app.py", "before.py", "test_app.py"):
            (folder / f).write_bytes((DINNER / f).read_bytes())
        (folder / "meta.json").write_text('{"title": "t", "hook": "h", "sub": "s", "live": true}', encoding="utf-8")
        if edit:
            recorded = json.loads((folder / "recorded.json").read_text(encoding="utf-8"))
            edit(recorded["questions"])
            (folder / "recorded.json").write_text(json.dumps(recorded), encoding="utf-8")
        return sha

    def vote(self, sha, q, choice):
        with mock.patch.object(web.connectors, "box_save", return_value=False):
            return web.decide({"case": sha, "q": q, "choice": choice}, owner=True)

    def test_an_unrelated_vote_keeps_the_earlier_one(self):
        sha = self.live("aaa1111")
        self.vote(sha, 0, "rival")
        out = self.vote(sha, 1, "rival")
        self.assertTrue(out["saved"])
        self.assertEqual(out["replaced"], [])
        self.assertEqual(len(agent.remembered()), 2)
        self.assertNotEqual(BOTH, NO_REJOIN)
        for test in agent.remembered().values():
            self.assertEqual(judge(BOTH, test), "ok", "one implementation honours both calls")
        self.assertEqual(sorted(judge(APP, t) for t in agent.remembered().values()), ["reversed", "reversed"])

    def test_order_of_voting_does_not_matter(self):
        sha = self.live("aaa1111")
        self.vote(sha, 1, "rival")
        self.vote(sha, 0, "built")
        self.vote(sha, 2, "rival")
        self.assertEqual(len(agent.remembered()), 3)

    def test_a_reversal_names_what_it_replaced_and_keeps_the_old_file(self):
        self.vote(self.live("aaa1111"), 0, "built")
        out = self.vote(self.live("bbb2222"), 0, "rival")
        self.assertEqual(len(out["replaced"]), 1)
        self.assertIn("Skips the larger party", out["replaced"][0])
        self.assertEqual(len(agent.remembered()), 1)
        self.assertEqual(len(list((web.DATA / "decisions").glob("*.superseded*"))), 1)

    def test_changing_your_mind_on_the_same_question_is_recorded(self):
        sha = self.live("aaa1111")
        for choice in ("built", "rival", "built"):
            out = self.vote(sha, 0, choice)
        self.assertEqual(len(out["replaced"]), 1)
        self.assertEqual(len(agent.remembered()), 1)
        self.assertEqual(len(list((web.DATA / "decisions").glob("*.superseded*"))), 2, "history is never overwritten")
        self.assertEqual(self.vote(sha, 0, "built")["replaced"], [], "saying the same thing twice replaces nothing")

    def test_two_questions_that_start_alike_do_not_share_a_file(self):
        def alike(questions):
            questions[1]["question"] = questions[0]["question"][:60] + " and may they ask again?"
        sha = self.live("aaa1111", alike)
        self.vote(sha, 0, "rival")
        self.vote(sha, 1, "rival")
        self.assertEqual(len(agent.remembered()), 2)


def commit(n):
    return {"sha": f"{n}" * 10, "parents": [], "commit": {"message": f"change {n}"}}


ITEM = {"question": "q", "headline": "h", "rival_src": "", "sequence": [], "trace": [{"worlds": [1, 2]}]}


def found(errors=0, questions=()):
    return {"questions": [dict(x) for x in questions], "defects": [], "discarded": [], "harness": "", "errors": errors}


class Watched(Fresh):
    """An agent watching a faked GitHub."""
    def setUp(self):
        super().setUp()
        self.commits, self.files, self.posted = [commit(1)], {"app.py": APP, "test_app.py": TESTS}, []

        def github(method, path, payload=None):
            if method == "POST":
                self.posted.append(payload["body"])
                return {"html_url": "u"}
            if "/comments" in path:
                return [{"body": body} for body in self.posted]
            if path.startswith("/commits/"):
                return next(c for c in self.commits if c["sha"] == path.split("/")[2])
            return self.commits[::-1]

        for target, name, value in ((connectors, "github", github),
                                    (connectors, "file_at", lambda path, ref: self.files.get(path, "")),
                                    (connectors, "box_policy", lambda: ""),
                                    (agent, "confirmed", lambda *a: True)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = mock.patch.dict("os.environ", {"CV_COMMENT": "1"})
        env.start()
        self.addCleanup(env.stop)

    def poll(self, times, *results):
        with mock.patch.object(agent, "discover", side_effect=list(results)) as looked:
            done = [agent.check_once() for _ in range(times)]
        return looked.call_count, done

    def queue(self):
        return json.loads((web.DATA / "agent.json").read_text())["retry"]

    def entries(self):
        return web.timeline(owner=True)["entries"]

class Retries(Watched):
    def test_an_incomplete_review_is_tried_again_until_it_completes(self):
        calls, done = self.poll(3, found(errors=1), found(), AssertionError("a finished commit is not looked at again"))
        self.assertEqual(calls, 2)
        self.assertEqual([d[0]["kind"] for d in done[:2]], ["incomplete", "quiet"])
        self.assertEqual(self.queue(), {})
        self.assertEqual([e["kind"] for e in self.entries()], ["quiet"], "one line per commit")

    def test_an_incomplete_review_is_given_up_after_three_tries_and_never_called_quiet(self):
        calls, _ = self.poll(5, *[found(errors=1)] * 5)
        self.assertEqual(calls, 3)
        self.assertEqual(self.queue(), {})
        entry, = self.entries()
        self.assertEqual(entry["kind"], "incomplete")
        self.assertIn("proves nothing", " ".join(entry["said"]))

    def test_a_partial_result_is_posted_once_and_says_what_it_missed(self):
        calls, _ = self.poll(2, found(errors=1, questions=[ITEM]), found())
        self.assertEqual(calls, 1)
        self.assertEqual(len(self.posted), 1)
        self.assertIn("could not be run", " ".join(self.entries()[0]["said"]))

    def test_a_change_that_can_never_be_run_is_reported_once(self):
        self.files["app.py"] = "import os\n" + APP
        (web.DATA / "decisions").mkdir(parents=True)
        (web.DATA / "decisions" / "test_a.py").write_text(saved(0), encoding="utf-8")
        calls, done = self.poll(3)
        self.assertEqual(calls, 0, "no model call for code that cannot run")
        self.assertEqual([len(d) for d in done], [1, 0, 0])
        self.assertIn("import not allowed", self.posted[0])
        self.assertEqual(self.entries()[0]["kind"], "incomplete")

    def test_failing_tests_on_the_change_are_a_finished_review(self):
        calls, _ = self.poll(2, dict(found(), blocked="test_x: AssertionError: "), found())
        self.assertEqual(calls, 1)

    def test_no_exception_from_one_commit_holds_up_the_next(self):
        self.commits = [commit(1)]
        self.poll(1, found())
        self.commits = [commit(1), commit(2), commit(3)]
        _, done = self.poll(1, subprocess.TimeoutExpired("claude", 600), found())
        self.assertEqual([d.get("kind", "failed") for d in done[0]], ["failed", "quiet"])
        self.assertEqual(list(self.queue()), [commit(2)["sha"]])

    def test_an_outage_of_the_machines_is_waited_out_longer(self):
        calls, _ = self.poll(6, *[sandbox.Unavailable("down")] * 6)
        self.assertEqual(calls, 6)
        self.assertTrue(self.queue())

    def test_saved_calls_are_checked_even_when_box_is_down(self):
        (web.DATA / "decisions").mkdir(parents=True)
        (web.DATA / "decisions" / "test_a.py").write_text(saved(1), encoding="utf-8")
        with mock.patch.object(connectors, "box_policy", side_effect=RuntimeError("box down")):
            self.poll(1)
        self.assertIn("brings back", self.posted[0])
        self.assertTrue(self.queue())

    def test_a_reply_without_a_list_of_decisions_is_not_silence(self):
        with mock.patch.object(discover, "ask_json", return_value={"error": "overloaded"}):
            with self.assertRaises(RuntimeError):
                discover.discover(DINNER)


class Elsewhere(unittest.TestCase):
    def test_a_choice_is_checked_beyond_the_example_that_revealed_it(self):
        built, rival = engine.load(APP), engine.load(STRICT)
        sequence = QUESTIONS[0]["sequence"]
        others, busy = engine.elsewhere(built, rival, sequence)
        self.assertTrue(others and busy)
        traces = [[engine.replay((built, rival), s) for s in group] for group in (others, busy)]
        test = engine.test_file(engine.make_test("t", "x", engine.replay((built, rival), sequence), 1, [], *traces))
        self.assertEqual(judge(STRICT, test), "ok")
        self.assertEqual(judge(APP, test), "reversed")
        # holds the seat for the party in the witnessed case, and for nobody else
        narrow = STRICT.replace("if size > free:", "if size > free and name == 'Ana':")
        self.assertNotEqual(narrow, STRICT)
        self.assertNotEqual(judge(narrow, test), "ok", "a regression outside the example is noticed")


class SecondLook(unittest.TestCase):
    def look(self, reply, before=STRICT, after=APP):
        with mock.patch.object(discover, "ask_json", return_value=reply):
            return discover.recheck(before, after, {"a": "hold the seat"})["a"]

    def test_an_alarm_is_shown_only_when_the_sandbox_reproduces_it(self):
        real = {"1": {"verdict": "reversed", "moves": QUESTIONS[0]["sequence"], "now": "Ben is seated."}}
        self.assertEqual(self.look(real)["moves"], QUESTIONS[0]["sequence"])
        self.assertIsNone(self.look(real, after=STRICT)["moves"], "identical versions show nothing")

    def test_the_models_moves_cannot_reach_anything_but_the_declared_actions(self):
        for moves in ([["setup", {}]], [["cancel", {"seats": 1, "x": 2}]], [["cancel", {"seats": [1]}]],
                      [["cancel", {"seats": "9" * 200}]], [["cancel", {"seats": 1}]] * 13, "cancel", [[["a"], {}]]):
            self.assertIsNone(discover.runnable(engine.load(APP).ACTIONS, moves), repr(moves)[:40])

    def test_a_decision_the_reply_skips_is_not_read_as_kept(self):
        with self.assertRaises(RuntimeError):
            self.look({})


class SecondLookInTheAgent(Watched):
    def setUp(self):
        super().setUp()
        self.files["castingvote.json"] = ""
        self.commits = [dict(commit(1), parents=[{"sha": "p" * 10}])]
        self.files["app.py"] = APP
        patcher = mock.patch.object(connectors, "file_at", lambda path, ref: STRICT if ref == "p" * 10 and path == "app.py"
                                    else self.files.get(path, ""))
        patcher.start()
        self.addCleanup(patcher.stop)
        (web.DATA / "decisions").mkdir(parents=True)
        (web.DATA / "decisions" / "test_a.py").write_text(saved(1), encoding="utf-8")

    def run_with(self, looked, times=1):
        with mock.patch.object(agent, "recheck", side_effect=looked):
            return self.poll(times, *[found()] * times)

    def test_a_reproduced_reversal_is_posted_with_its_moves(self):
        self.run_with([{"test_a.py": {"verdict": "reversed", "moves": QUESTIONS[0]["sequence"], "now": "Ben is seated."}}])
        self.assertIn("brings back", self.posted[0])
        self.assertIn("join(name='Ana', size=2)", self.posted[0])
        self.assertNotIn("my reading", self.posted[0])  # this one breaks the very example that was voted on

    def test_a_break_only_outside_what_you_answered_is_not_called_one(self):
        code = web.decide({"case": "dinner", "q": 0, "choice": "rival"}, owner=False)["test"]
        (web.DATA / "decisions" / "test_a.py").write_text(code, encoding="utf-8")
        self.files["app.py"] = (DINNER / "history/2f005ae.py").read_text(encoding="utf-8")  # holds the seat you voted on
        self.run_with([{}])
        self.assertIn("Before I call this a regression", self.posted[0])
        self.assertNotIn("brings back", self.posted[0])

    def test_a_broken_call_is_the_only_interruption(self):
        self.run_with([{"test_a.py": {"verdict": "reversed", "moves": QUESTIONS[0]["sequence"], "now": "Ben is seated."}}])
        self.posted.clear()
        (web.DATA / "agent.json").unlink()
        with mock.patch.object(agent, "recheck", return_value={"test_a.py": {"verdict": "reversed", "moves": None, "now": "x"}}):
            self.poll(1, found(questions=[ITEM]))
        self.assertEqual(len(self.posted), 1)
        self.assertNotIn("casting vote", self.posted[0])

    def test_a_moved_example_that_the_second_look_clears_is_not_posted(self):
        (web.DATA / "decisions" / "test_a.py").write_text(saved(1).replace("assert outcome(MOVES) ==", "assert None ==", 1),
                                                          encoding="utf-8")
        self.files["app.py"] = STRICT + "\n# edited\n"
        self.run_with([{"test_a.py": {"verdict": "kept", "moves": None, "now": ""}}])
        self.assertEqual(self.posted, [])
        self.assertIn("still holds", " ".join(self.entries()[0]["said"]))

    def test_a_failed_second_look_is_retried_and_the_saved_test_still_speaks(self):
        kept = {"test_a.py": {"verdict": "kept", "moves": None, "now": ""}}
        calls, done = self.run_with([RuntimeError("model down"), kept], times=2)
        self.assertEqual(calls, 2)
        self.assertEqual(len(self.posted), 1, "flagged at once, not repeated on the retry")
        self.assertEqual(self.queue(), {})

    def test_a_second_broken_call_found_on_the_retry_is_posted(self):
        second = saved(0, "second").replace("# You decided: who goes first", "# You decided: the second call")
        (web.DATA / "decisions" / "test_b.py").write_text(second, encoding="utf-8")
        both = {"test_a.py": {"verdict": "kept", "moves": None, "now": ""},
                "test_b.py": {"verdict": "reversed", "now": "x",  # a case that was not the one voted on
                              "moves": [["join", {"name": "Ana", "size": 2}], ["join", {"name": "Cy", "size": 1}],
                                        ["cancel", {"seats": 1}]]}}
        self.run_with([RuntimeError("model down"), both], times=2)
        self.assertIn("the second call", "".join(self.posted))

    def test_an_outage_during_the_second_look_does_not_hide_a_failed_saved_test(self):
        self.run_with([sandbox.Unavailable("universe b is down")])
        self.assertIn("brings back", "".join(self.posted))

    def test_a_retry_asks_for_the_vote_only_once(self):
        (web.DATA / "decisions" / "test_a.py").write_text(saved(0), encoding="utf-8")
        looked = [RuntimeError("model down"), {"test_a.py": {"verdict": "kept", "moves": None, "now": ""}}]
        with mock.patch.object(agent, "recheck", side_effect=looked):
            self.poll(2, found(questions=[ITEM]), found(questions=[dict(ITEM, headline="Worded differently.")]))
        self.assertEqual(len(self.posted), 1)


class Kept(Fresh):
    def test_a_quiet_retry_never_erases_what_was_already_posted(self):
        web.note("asked", "t", ["a question"], "abc1234")
        web.note("quiet", "t", [], "abc1234")
        self.assertEqual(web.timeline(owner=True)["entries"][0]["kind"], "asked")

    def test_the_workers_are_not_sent_the_extra_situations_of_saved_calls(self):
        test = saved(0) + "\n\n# The same disagreement in other situations: ...\nELSEWHERE = []\n"
        with mock.patch.object(sandbox, "call", return_value={"reason": "x"}) as sent:
            discover.prove({"app.py": APP, "test_app.py": TESTS}, {"edits": []}, remembered=[test])
        self.assertNotIn("ELSEWHERE", sent.call_args.args[1]["remembered"][0])

    def test_a_question_ending_like_an_extra_test_still_has_a_memory(self):
        for question in ("Should it look elsewhere?", "Which comes first, order 2"):
            self.assertEqual(engine.weight([f"test_kept_{web.slug(question)}: AssertionError"]), 2, question)


if __name__ == "__main__":
    unittest.main()
