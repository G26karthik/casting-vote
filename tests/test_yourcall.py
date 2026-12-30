import json, os, sys, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["YC_DATA"] = tempfile.mkdtemp()

from yourcall import discover, engine, sandbox, web

APP = (ROOT / "examples/dinner/app.py").read_text(encoding="utf-8")
TESTS = (ROOT / "examples/dinner/test_app.py").read_text(encoding="utf-8")
STRICT = (ROOT / "examples/dinner/later/fairer.py").read_text(encoding="utf-8")  # nobody jumps the queue
SAME = (ROOT / "examples/dinner/later/tidy.py").read_text(encoding="utf-8")      # behaves like APP


class Proof(unittest.TestCase):
    def test_finds_the_shortest_difference_and_the_test_it_writes_separates_them(self):
        built, rival = engine.load(APP), engine.load(STRICT)
        sequence, _ = engine.find_difference(built, rival)
        self.assertEqual([a for a, _ in sequence], ["join", "join", "cancel"])
        trace = engine.replay((built, rival), sequence)
        for chosen, mine, theirs in ((0, APP, STRICT), (1, STRICT, APP)):
            code = engine.TEST_HEADER + "\n\n" + engine.make_test("t", "who goes first", trace, chosen)
            self.assertEqual(engine.run_tests(engine.load(mine), code), [])
            self.assertTrue(engine.run_tests(engine.load(theirs), code))
        kept = engine.TEST_HEADER + engine.make_test("t", "x", trace, 0)
        self.assertEqual(engine.run_tests(engine.load(SAME), kept), [], "an equivalent rewrite must stay quiet")

    def test_identical_behaviour_is_silence(self):
        self.assertIsNone(engine.find_difference(engine.load(APP), engine.load(SAME), max_states=500, walks=200)[0])

    def test_contradicting_an_earlier_call_is_not_asked_again(self):
        built, rival = engine.load(APP), engine.load(STRICT)
        trace = engine.replay((built, rival), engine.find_difference(built, rival)[0])
        promise = engine.TEST_HEADER + engine.make_test("t", "x", trace, 0)
        result = sandbox.OPS["prove"]({"app": APP, "rival": STRICT, "test": TESTS, "remembered": [promise]})
        self.assertEqual(result["reason"], "you already decided this")
        undone = sandbox.OPS["prove"]({"app": STRICT, "rival": APP, "test": TESTS, "remembered": [promise]})
        self.assertEqual(undone["reason"], "you already decided this", "a broken promise is not a new question")


class Safety(unittest.TestCase):
    def test_untrusted_source_is_fenced(self):
        for src in ("import os", "from subprocess import run", "x = open('a')", "x = ().__class__", "eval('1')"):
            with self.assertRaises(ValueError, msg=src):
                engine.load(src)

    def test_a_hanging_rival_is_stopped(self):
        old, sandbox.TIMEOUT = sandbox.TIMEOUT, 2
        try:
            with self.assertRaises(ValueError):
                sandbox.call("actions", {"src": "while True: pass"})
        finally:
            sandbox.TIMEOUT = old

    def test_visitors_can_only_send_declared_moves(self):
        actions = engine.load(APP).ACTIONS
        for bad in ([["drop_table", {}]], [["cancel", {"seats": 99}]], [["cancel", {}]], [["cancel", {"seats": 1}]] * 41):
            with self.assertRaises((ValueError, KeyError)):
                web.checked_moves(actions, bad)


class Universes(unittest.TestCase):
    def test_the_two_worlds_run_on_separate_servers(self):
        servers = [ThreadingHTTPServer(("127.0.0.1", 0), sandbox.Universe) for _ in range(2)]
        for s in servers:
            s.RequestHandlerClass.log_message = lambda *a: None
            threading.Thread(target=s.serve_forever, daemon=True).start()
        env = {"YC_UNIVERSE_A": f"http://127.0.0.1:{servers[0].server_port}",
               "YC_UNIVERSE_B": f"http://127.0.0.1:{servers[1].server_port}", "YC_UNIVERSE_TOKEN": "t0k"}
        os.environ.update(env)
        try:
            trace = web.run_both(APP, STRICT, [["join", {"name": "Ana", "size": 2}], ["cancel", {"seats": 1}]])
            self.assertEqual(len(trace), 3)
            with self.assertRaises(ValueError):
                urllib_post(env["YC_UNIVERSE_A"] + "/actions", {"src": APP})
        finally:
            for key in env:
                os.environ.pop(key, None)
            for s in servers:
                s.shutdown()
                s.server_close()


def urllib_post(url, payload):
    """A caller without the universe token must be turned away."""
    try:
        urllib.request.urlopen(urllib.request.Request(url, json.dumps(payload).encode()), timeout=10)
    except urllib.error.HTTPError as e:
        raise ValueError(e.code) from e


class Regressions(unittest.TestCase):
    def test_a_rival_cannot_write_files_even_through_a_back_door(self):
        target = Path(tempfile.mkdtemp()) / "pwned"
        src = f"import json\nACTIONS = {{}}\njson.codecs.builtins.open({str(target)!r}, 'w')\n"
        with self.assertRaises(ValueError):
            sandbox.call("actions", {"src": src})
        self.assertFalse(target.exists())

    def test_a_change_to_something_never_decided_does_not_undo_a_call(self):
        app = (ROOT / "examples/photos/app.py").read_text(encoding="utf-8")
        newest = (ROOT / "examples/photos/later/newest.py").read_text(encoding="utf-8")
        cases = web.load_cases()["photos"]["recorded"]["questions"]
        q = next(i for i, x in enumerate(cases) if "deleted list" in x["question"])
        out = web.decide({"case": "photos", "q": q, "choice": "built"}, owner=True)
        self.assertFalse(out["saved"], "samples are never remembered")
        undone = [f for f in engine.run_tests(engine.load(newest), out["test"]) if "_order" not in f.split(":")[0]]
        self.assertEqual(undone, [], "keeping the newest copy still keeps a deleted list")
        self.assertEqual(engine.run_tests(engine.load(app), out["test"]), [])


class Page(unittest.TestCase):
    def test_every_recorded_decision_on_the_page_becomes_a_test_that_separates_the_two(self):
        for cid, case in web.load_cases().items():
            for q in range(len(case["recorded"]["questions"])):
                for choice, other in (("built", "rival"), ("rival", "built")):
                    out = web.decide({"case": cid, "q": q, "choice": choice}, owner=False)
                    self.assertEqual(out["results"][choice], [], f"{cid} q{q} {choice}")
                    self.assertTrue(out["results"][other], f"{cid} q{q} {choice}")
                    self.assertEqual(out["original_failures"], [], f"{cid} q{q} {choice}")

    def test_recorded_example_replays_and_decides_without_saving_for_visitors(self):
        case = web.public_case("dinner", web.load_cases()["dinner"])
        self.assertTrue(case["questions"])
        out = web.decide({"case": "dinner", "q": 0, "choice": "built"}, owner=False)
        self.assertEqual(out["results"]["built"], [])
        self.assertTrue(out["results"]["rival"])
        self.assertFalse(out["saved"])
        self.assertFalse((web.DATA / "decisions").exists())

    def test_quote_must_really_be_in_the_documents(self):
        case = {"REQUEST.md": "Serve people\nin order.", "RULES.md": ""}
        self.assertTrue(discover.quoted("serve people in  order.", case))
        self.assertFalse(discover.quoted("smallest first", case))


if __name__ == "__main__":
    unittest.main()
