import json, os, sys, tempfile, unittest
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


class Page(unittest.TestCase):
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
