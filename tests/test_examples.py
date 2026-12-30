"""The two things the page promises about the commit a saved test missed."""
import json, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from castingvote import engine

CAUGHT = ROOT / "examples/caught"
read = lambda name: (CAUGHT / name).read_text(encoding="utf-8")


class CaughtExample(unittest.TestCase):
    def test_the_saved_test_passes_but_the_behaviour_differs(self):
        q = json.loads(read("recorded.json"))["questions"][0]
        before, after = read("app.py"), q["rival_src"]
        for src in (before, after):  # the stored test from the live agent does not see the change
            self.assertEqual(engine.run_tests(engine.load(src), read("saved_test.py")), [])
        trace = engine.replay((engine.load(before), engine.load(after)), q["sequence"])
        self.assertEqual(json.loads(json.dumps(trace)), q["trace"])
        self.assertEqual(json.loads(read("recorded.json"))["actions"], engine.load(before).ACTIONS)  # no Sprite needed to list
        held, jumped = (world["state"] for world in trace[-1]["worlds"])
        self.assertEqual(held["waiting"], ["Ben (party of 2)", "Cy (party of 1)"])
        self.assertEqual(jumped["offered a table"], ["Ana (party of 1)", "Cy (party of 1)"])


if __name__ == "__main__":
    unittest.main()
