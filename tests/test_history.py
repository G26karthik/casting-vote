import json, shutil, sys, tempfile, unittest, unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from castingvote import web  # noqa: E402

SHAS = "5ad3ac2 81ed765 8d1c4ff 06b3934 2f005ae 56e1b19 e41e073".split()
SKIP = dict(zip(SHAS, "ok reversed ok reversed reversed reversed ok".split()))  # "give the smaller party the seat"
HOLD = dict(zip(SHAS, "reversed ok reversed ok reversed ok reversed".split()))  # "hold it for the first party"


def vote(choice, case="dinner"):
    return web.decide({"case": case, "q": 0, "choice": choice}, False)


class History(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.votes = {choice: {x["sha"]: x for x in vote(choice)["later"]} for choice in ("built", "rival")}

    def test_one_vote_judges_every_real_commit(self):
        self.assertEqual({s: x["verdict"] for s, x in self.votes["built"].items()}, SKIP)
        self.assertEqual({s: x["verdict"] for s, x in self.votes["rival"].items()}, HOLD)

    def test_every_commit_passes_the_repository_s_own_tests(self):
        """The page says so before the vote, so it has to be true."""
        self.assertEqual([x["passed"] for x in self.votes["built"].values()], [True] * 7)

    def test_a_red_commit_comes_with_moves_that_show_it(self):
        for choice, results in self.votes.items():
            for sha, x in results.items():
                if x["verdict"] == "ok":
                    self.assertIsNone(x["moves"])
                    continue
                reply = web.run({"case": "dinner", "q": 0, "against": sha, "choice": choice, "moves": x["moves"]}, False)
                mine, theirs = reply["trace"][-1]["worlds"]
                self.assertNotEqual(mine["state"], theirs["state"], (choice, sha))

    def test_one_commit_is_wrong_either_way_for_different_reasons(self):
        both = [s for s in SHAS if all(v[s]["verdict"] == "reversed" for v in self.votes.values())]
        self.assertEqual(both, ["2f005ae"])
        self.assertNotEqual(self.votes["built"]["2f005ae"]["moves"], self.votes["rival"]["2f005ae"]["moves"])

    def test_the_search_that_finds_the_difference_runs_again_on_request(self):
        found = web.find({"case": "dinner", "q": 0}, False)
        self.assertEqual([a for a, _ in found["sequence"]], ["join", "join", "cancel"])
        self.assertGreater(found["bounds"]["states"], 0)

    def test_only_listed_commits_can_be_replayed(self):
        for bad in ({"against": "../../app"}, {"against": "2f005ae", "choice": "neither"}):
            with self.assertRaises((ValueError, KeyError)):
                web.run({"case": "dinner", "q": 0, "choice": "built", **bad}, False)


class Watched(unittest.TestCase):
    """The same for a question found in the watched repository: the commits the agent has checked are its history."""

    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data, True)
        old, web.DATA = web.DATA, self.data
        self.addCleanup(setattr, web, "DATA", old)
        dinner = ROOT / "examples/dinner"
        for sha in SHAS[:3]:
            folder = self.data / "cases" / sha
            folder.mkdir(parents=True)
            shutil.copy(dinner / "history" / (sha + ".py"), folder / "app.py")
            (folder / "REQUEST.md").write_text("Message of " + sha, encoding="utf-8")
            (folder / "RULES.md").write_text("Never overbook.", encoding="utf-8")
            shutil.copy(dinner / "before.py", folder / "before.py")
            shutil.copy(dinner / "test_app.py", folder / "test_app.py")
        shutil.copy(dinner / "recorded.json", self.data / "cases" / SHAS[0] / "recorded.json")
        (self.data / "cases" / SHAS[0] / "meta.json").write_text(json.dumps({"title": "t", "live": True}), encoding="utf-8")
        for sha in SHAS[:3]:
            web.note("quiet", "t", [], sha)

    def test_a_vote_on_a_live_question_judges_the_checked_commits_in_order(self):
        with unittest.mock.patch.dict("os.environ", {"CV_SHOW_REPO": "1"}):
            later = vote("rival", SHAS[0])["later"]
        self.assertEqual([(x["sha"], x["verdict"]) for x in later], [(s, HOLD[s]) for s in SHAS[:3]])
        self.assertEqual(later[1]["commit"], "Message of 81ed765")

    def test_the_old_wording_in_the_timeline_carries_a_correction(self):
        web.note("rule", "Give a lone spare seat to a solo guest",
                 ["**This breaks a written rule:** Give a lone spare seat to a solo guest\n\nx"], "e41e073")
        web.note("rule", "Other", ["**This breaks a written rule:** Never overbook\n\nx"], SHAS[1])
        with unittest.mock.patch.dict("os.environ", {"CV_SHOW_REPO": "1"}):
            entries = {e["sha"]: e for e in web.timeline(False)["entries"]}
        self.assertIn("not a written rule", entries["e41e073"]["correction"])
        self.assertNotIn("correction", entries[SHAS[1]])

    def test_a_promise_from_the_commit_message_is_not_offered_as_a_written_rule(self):
        case = {"folder": self.data / "cases" / SHAS[0], "meta": {},
                "case": {"app.py": (ROOT / "examples/dinner/app.py").read_text(encoding="utf-8"),
                         "REQUEST.md": "Nobody jumps the queue", "RULES.md": "Never overbook.", "before.py": ""},
                "recorded": json.loads((ROOT / "examples/dinner/recorded.json").read_text(encoding="utf-8"))}
        base = case["recorded"]["questions"][0]
        case["recorded"]["questions"] = [dict(base, rule="Nobody jumps the queue"), dict(base, rule="Never overbook"),
                                         dict(base, rule="From Box", policy=True)]
        self.assertEqual([q["from_message"] for q in web.public_case("x", case)["questions"]], [True, False, False])


if __name__ == "__main__":
    unittest.main()
