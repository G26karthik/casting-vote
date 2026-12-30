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


class Retries(Fresh):
    def setUp(self):
        super().setUp()
        self.commits, self.files, self.posted = [commit(1)], {"app.py": APP, "test_app.py": TESTS}, []

        def github(method, path, payload=None):
            if method == "POST":
                self.posted.append(payload["body"])
                return {"html_url": "u"}
            if "/comments" in path:
                return []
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


if __name__ == "__main__":
    unittest.main()
