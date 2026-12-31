"""Regressions from the second-round review: each failed before its fix."""
import io, json, os, sys, tempfile, unittest, urllib.error, urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CV_DATA", tempfile.mkdtemp())

from castingvote import agent, connectors, discover, engine, sandbox, web

DINNER = ROOT / "examples/dinner"
APP = (DINNER / "app.py").read_text(encoding="utf-8")
TESTS = (DINNER / "test_app.py").read_text(encoding="utf-8")
STRICT = (DINNER / "later/fairer.py").read_text(encoding="utf-8")
TIDY = (DINNER / "later/tidy.py").read_text(encoding="utf-8")
# Ben still gets the seat, but everyone who joined before him is silently dropped.
DROPS = APP.replace("delete from waitlist where id=?", "delete from waitlist where id<=?")
SEQ = [("join", {"name": "Ana", "size": 2}), ("join", {"name": "Ben", "size": 1}), ("cancel", {"seats": 1})]


class Fresh(unittest.TestCase):
    """Every test that writes state gets its own data folder."""
    def setUp(self):
        data = Path(tempfile.mkdtemp())
        for module in (web, agent):
            patcher = mock.patch.object(module, "DATA", data)
            patcher.start()
            self.addCleanup(patcher.stop)


def saved(chosen, name="who_goes_first"):
    trace = engine.replay((engine.load(APP), engine.load(STRICT)), SEQ)
    return engine.test_file(engine.make_test(name, "who goes first", trace, chosen))


def judge(src, test):
    return engine.verdict(engine.run_tests(engine.load(src), test))


class Proof(unittest.TestCase):
    def test_no_tie_without_a_suite_that_runs_and_passes(self):
        for suite in ("", "def test_red():\n    assert False\n"):
            out = sandbox.op_prove({"app": APP, "rival": STRICT, "test": suite})
            self.assertNotIn("trace", out, repr(suite))

    def test_reversed_changed_and_broken_are_three_different_things(self):
        for chosen, mine, theirs in ((0, APP, STRICT), (1, STRICT, APP)):
            self.assertEqual(judge(mine, saved(chosen)), "ok")
            self.assertEqual(judge(theirs, saved(chosen)), "reversed")
        self.assertEqual(judge(TIDY, saved(0)), "ok")
        self.assertEqual(judge(DROPS, saved(0)), "changed")
        self.assertEqual(judge(APP.replace("def observe", "def looked"), saved(0)), "error")

    def test_a_question_containing_the_word_order_is_still_enforced(self):
        self.assertEqual(judge(STRICT, saved(0, "keep_the_order_of_arrival")), "reversed")

    def test_the_search_does_not_prune_away_a_shorter_difference(self):
        toy = ('ACTIONS = {"shift":{}, "inc":{}, "read":{}}\n'
               'def setup(db):\n    db.execute("create table t(x)")\n    db.execute("insert into t values(1)")\n'
               'def shift(db):\n    db.execute("update t set rowid=2")\n'
               'def inc(db):\n    db.execute("update t set x=min(3,x+1)")\n'
               'def observe(db):\n    return {"x": db.execute("select x from t").fetchone()[0]}\n')
        a = engine.load(toy + 'def read(db):\n    return db.execute("select rowid+(x=3) from t").fetchone()[0]\n')
        b = engine.load(toy + 'def read(db):\n    return 1\n')
        sequence, bounds = engine.find_difference(a, b)
        self.assertEqual(len(sequence), 2)
        self.assertTrue(bounds["shortest"])


class Safety(unittest.TestCase):
    def test_code_under_test_cannot_read_process_secrets(self):
        src = "import json\nACTIONS = {}\njson.codecs.builtins.open('/proc/self/environ')\n"
        with self.assertRaisesRegex(ValueError, "blocked"):
            sandbox.call("actions", {"src": src})

    def test_the_process_block_holds_for_other_spellings_of_the_path(self):
        for path in ("//proc/self/environ", "/tmp/../proc/self/environ", b"/proc/self/environ"):
            src = f"import json\nACTIONS = {{}}\njson.codecs.builtins.open({path!r})\n"
            with self.assertRaisesRegex(ValueError, "blocked", msg=repr(path)):
                sandbox.call("actions", {"src": src})

    def test_a_deployment_never_runs_code_on_the_controller(self):
        with mock.patch.dict(os.environ, {"CV_REQUIRE_SPRITES": "1", "CV_UNIVERSE_A": ""}):
            with self.assertRaises(sandbox.Unavailable):
                sandbox.call("actions", {"src": APP})

    def test_an_unreachable_worker_is_not_mistaken_for_a_quiet_change(self):
        case = {"app.py": APP, "test_app.py": TESTS}
        with mock.patch.dict(os.environ, {"CV_UNIVERSE_A": "http://127.0.0.1:9"}):
            with self.assertRaises(sandbox.Unavailable):
                discover.prove(case, {"edits": []})

    def test_the_page_loads_without_the_workers(self):
        with mock.patch.object(sandbox, "call", side_effect=sandbox.Unavailable("down")):
            for cid, case in web.examples().items():
                for q in web.public_case(cid, case)["questions"]:
                    self.assertEqual(len(q["opening"]), 2, cid)  # drawn while the machines wake


class Load(unittest.TestCase):
    def test_a_gateway_hiccup_between_machines_is_retried(self):
        replies = [urllib.error.HTTPError("u", 502, "Bad Gateway", None, None), io.BytesIO(b'{"ok": 1}')]
        with mock.patch.dict(os.environ, {"CV_UNIVERSE_A": "http://worker"}), \
                mock.patch.object(sandbox.time, "sleep"), \
                mock.patch.object(urllib.request, "urlopen", side_effect=replies):
            self.assertEqual(sandbox.call("actions", {"src": ""}), {"ok": 1})

    def test_a_vote_costs_a_handful_of_trips_to_the_workers(self):
        real, trips = sandbox.call, []

        def counting(op, payload, side="a"):
            trips.append(op)
            return real(op, payload, side)

        with mock.patch.object(sandbox, "call", side_effect=counting):
            web.decide({"case": "dinner", "q": 0, "choice": "built"}, owner=False)
        self.assertLessEqual(len(trips), 5, trips)

    def test_the_servers_queue_a_burst_instead_of_refusing_it(self):
        self.assertGreaterEqual(sandbox.Server.request_queue_size, 64)


class Classification(unittest.TestCase):
    def test_the_proposers_claim_of_a_broken_rule_does_not_survive_an_open_verdict(self):
        proposal = {"decisions": [{"question": "q", "built": "b", "rival": "r", "rule": "made up", "edits": []}]}
        proof = {"sequence": [], "bounds": {}, "trace": [{"action": None, "worlds": [{}, {}]}]}
        verdicts = {"verdicts": [{"n": 1, "quote": None, "matters": 4, "headline": "h"}]}
        with mock.patch.object(discover, "ask_json", side_effect=[proposal, verdicts]), \
                mock.patch.object(sandbox, "call", side_effect=lambda op, p, side="a": [] if op == "tests" else proof):
            out = discover.discover(DINNER)
        self.assertIsNone(out["questions"][0]["rule"])


class Saving(Fresh):
    def live(self, sha, suite=TESTS):
        folder = web.DATA / "cases" / sha
        folder.mkdir(parents=True, exist_ok=True)
        for f in ("recorded.json", "REQUEST.md", "RULES.md", "app.py", "before.py"):
            (folder / f).write_bytes((DINNER / f).read_bytes())
        (folder / "meta.json").write_text('{"title": "t", "hook": "h", "sub": "s", "live": true}', encoding="utf-8")
        (folder / "test_app.py").write_text(suite, encoding="utf-8")
        return {"case": sha, "q": 0}

    def test_nothing_is_remembered_when_the_original_tests_fail(self):
        body = self.live("red0000", "def test_red():\n    assert False\n")
        with mock.patch.object(web.connectors, "box_save", return_value=True) as box:
            out = web.decide(dict(body, choice="rival"), owner=True)
        self.assertFalse(out["saved"])
        box.assert_not_called()

    def test_a_new_vote_replaces_the_opposite_older_one(self):
        with mock.patch.object(web.connectors, "box_save", return_value=False):
            web.decide(dict(self.live("aaa1111"), choice="built"), owner=True)
            web.decide(dict(self.live("bbb2222"), choice="rival"), owner=True)
        names = [n for n in agent.remembered() if "aaa1111" in n or "bbb2222" in n]
        self.assertEqual([n.split("_")[1] for n in names], ["bbb2222"])


class Automation(Fresh):
    def test_a_failed_review_is_tried_again_and_then_reported(self):
        commit = {"sha": "deadbeef0", "parents": [], "commit": {"message": "change"}}
        github = lambda method, path, payload=None: commit if path.startswith("/commits/") else [commit]
        with mock.patch.object(connectors, "file_at", return_value=""), \
                mock.patch.object(connectors, "github", side_effect=github), \
                mock.patch.object(agent, "review", side_effect=RuntimeError("outage")) as review:
            for _ in range(5):
                agent.check_once()
        self.assertEqual(review.call_count, 3)
        self.assertEqual(web.timeline(owner=True)["entries"][-1]["kind"], "incomplete")

    def test_no_question_is_posted_without_being_replayed_first(self):
        item = lambda n: {"question": n, "headline": "h", "rival_src": "", "sequence": [], "trace": [{"worlds": [1, 2]}]}
        found = {"questions": [item("first"), item("second")], "defects": [], "harness": ""}
        commit = {"sha": "abc1234def", "parents": [], "commit": {"message": "change"}}
        with mock.patch.object(connectors, "file_at", return_value="x = 1\n"), \
                mock.patch.object(connectors, "box_policy", return_value=""), \
                mock.patch.object(agent, "discover", return_value=found), \
                mock.patch.object(agent, "confirmed", return_value=False), \
                mock.patch.object(agent, "comment", return_value="") as said:
            agent.review(commit, {"service": "app.py", "tests": "t.py", "rules": "R.md"})
        self.assertEqual(said.call_args_list, [], "nothing that failed, or skipped, the replay is posted")

    def test_a_sentence_from_the_commit_message_is_not_called_a_written_rule(self):
        item = lambda rule: {"question": "q", "headline": "h", "rule": rule, "rival_src": "", "sequence": [],
                             "trace": [{"worlds": [1, 2]}]}
        found = {"questions": [], "harness": "", "defects": [item("Give a lone seat away"), item("Nobody jumps the queue.")]}
        commit = {"sha": "abc1234def", "parents": [], "commit": {"message": "Give a lone seat away"}}
        with mock.patch.object(connectors, "file_at", side_effect=lambda path, ref: "Nobody  jumps the\nqueue." if path == "R.md" else "x = 1\n"), \
                mock.patch.object(connectors, "box_policy", return_value=""), \
                mock.patch.object(agent, "discover", return_value=found), \
                mock.patch.object(agent, "confirmed", return_value=True), \
                mock.patch.object(agent, "comment", return_value="") as said:
            agent.review(commit, {"service": "app.py", "tests": "t.py", "rules": "R.md"})
        headings = [call.args[1].split("\n")[0] for call in said.call_args_list]
        self.assertEqual(headings, ["**This does not do what its message says:** Give a lone seat away",
                                    "**This breaks a written rule:** Nobody jumps the queue."])

    def test_a_retry_does_not_comment_twice_or_mention_people(self):
        posted = []

        def github(method, path, payload=None):
            if method == "POST":
                posted.append(payload)
                return {"html_url": "u"}
            return posted

        with mock.patch.object(connectors, "github", side_effect=github), mock.patch.dict(os.environ, {"CV_COMMENT": "1"}):
            for _ in range(2):
                agent.comment("abc", "hello @someone", [])
        self.assertEqual(len(posted), 1)
        self.assertNotIn("@someone", posted[0]["body"])


if __name__ == "__main__":
    unittest.main()
