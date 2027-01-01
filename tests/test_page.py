"""The page in a real browser. Skipped where Playwright is not installed:
    uv run --with playwright python -m unittest tests.test_page"""
import json, os, shutil, tempfile, threading, unittest
from pathlib import Path

from castingvote import sandbox, web

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "needs playwright")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.old_data, cls.old_env = Path(tempfile.mkdtemp()), web.DATA, os.environ.get("CV_SHOW_REPO")
        web.DATA, os.environ["CV_SHOW_REPO"] = cls.data, "1"
        shutil.copytree(web.EXAMPLES / "dinner", cls.data / "cases" / "abc1234")
        meta = {"title": "Fill the seats", "hook": "Your agent made a call you did not.", "sub": "Commit abc1234", "live": True}
        (cls.data / "cases" / "abc1234" / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        web.note("asked", "Fill the seats", ["**Your casting vote:** who sits?"], "abc1234")
        web.note("vote", "Who sits?", ["Hold the seats."], "abc1234", ["test written"])
        cls.server = sandbox.Server(("127.0.0.1", 0), web.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/"
        cls.play = sync_playwright().start()
        cls.browser = cls.play.chromium.launch(channel="chrome")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.play.stop()
        cls.server.shutdown()
        web.DATA = cls.old_data
        os.environ.pop("CV_SHOW_REPO") if cls.old_env is None else os.environ.__setitem__("CV_SHOW_REPO", cls.old_env)

    def open(self, query=""):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.goto(self.url + query)
        page.wait_for_selector(".world", timeout=60000)
        return page

    def test_touching_the_page_does_not_cancel_the_first_reveal(self):
        page = self.open()
        page.click("h1")  # a tap, or the start of a scroll on a phone
        page.wait_for_selector(".banner.split", timeout=15000)

    def test_an_earlier_vote_reply_never_replaces_a_later_one(self):
        page = self.open()
        page.click("#fire")
        page.wait_for_selector("#call:not([hidden])", timeout=60000)
        sent, held = [], []

        def hold_the_first(route):
            sent.append(route.request.post_data_json["choice"])
            held.append(route) if len(sent) == 1 else route.continue_()

        page.route("**/api/decide", hold_the_first)
        page.click("[data-c=built]")
        page.click("[data-c=rival]")
        page.wait_for_timeout(5000)
        held[0].continue_()
        page.wait_for_timeout(8000)
        shown = "rival" if "change that would fix it" in page.inner_text("#verdict") else "built"
        self.assertIn("Your test keeps", page.inner_text("#verdict"))
        self.assertEqual(page.get_attribute("[data-c=" + shown + "]", "aria-pressed"), "true")  # what shows is what is marked

    def test_a_visitor_is_not_told_they_cast_the_owner_s_votes(self):
        page = self.open()
        page.wait_for_selector("#entries .commit", timeout=60000)
        headers = page.inner_text("#entries").lower()
        for wrong in ("your vote", "you voted", "asked you"):
            self.assertNotIn(wrong, headers)
        page = self.open("?case=abc1234")
        self.assertNotIn("you did not", page.inner_text("#hook"))
        page.click("#fire")
        page.wait_for_selector("#call:not([hidden])", timeout=60000)
        page.click("[data-c=built]")
        page.wait_for_selector("#verdict .pass", timeout=60000)
        self.assertNotIn("owner link", page.inner_text("#verdict"))

    def test_the_vote_is_on_the_first_screen(self):
        for width, height in ((1366, 768), (390, 844)):
            page = self.browser.new_page(viewport={"width": width, "height": height})
            self.addCleanup(page.close)
            page.goto(self.url)
            page.wait_for_selector("#call:not([hidden])", timeout=60000)
            box = page.locator("#choices button >> nth=0").bounding_box()
            self.assertLessEqual(box["y"] + box["height"], height, width)

    def test_one_vote_stamps_every_commit_and_flipping_finds_the_one_wrong_either_way(self):
        page = self.open()
        marks = lambda: page.eval_on_selector_all(".stamp b", "s => s.map(x => x.textContent).join('')")
        page.wait_for_selector("#call:not([hidden])", timeout=60000)
        self.assertEqual(marks(), "???????")
        page.click("[data-c=built]")
        page.wait_for_selector(".stamp.ok >> nth=2", timeout=60000)
        page.wait_for_timeout(1500)
        self.assertEqual(marks(), "✓✗✓✗✗✗✓")
        self.assertEqual(page.get_attribute("[data-c=built]", "aria-pressed"), "true")
        page.click("#flip")
        page.wait_for_selector("#why", timeout=60000)
        page.wait_for_timeout(1500)
        self.assertEqual(marks(), "✗✓✗✓✗✓✗")
        self.assertIn("6 of 7 just changed sides", page.inner_text("#histline"))
        self.assertIn("2f005ae breaks it whichever way you vote", page.inner_text("#either"))
        page.click("#why")
        page.wait_for_selector("#verdict details[open] .world >> nth=3", timeout=60000)  # both reasons, both run

    def test_a_visitor_can_vote_before_the_reveal_and_the_reveal_does_not_wipe_it(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        held = []
        page.route("**/api/run", held.append)  # asleep: nothing has been replayed yet
        page.goto(self.url)
        page.wait_for_selector("#call:not([hidden])", timeout=2000)
        page.click("[data-c=built]")
        page.wait_for_selector("#verdict .result", timeout=60000)
        page.wait_for_timeout(3000)  # past the moment the page reveals the difference by itself
        for route in list(held):
            route.continue_()
        page.wait_for_timeout(3000)
        self.assertEqual(page.locator("#verdict .result").count(), 7)
        self.assertNotIn("?", page.inner_text("#stamps"))
        page.unroute("**/api/run")
        page.click("#controls [data-i='1']")  # other moves: the old stamps would no longer be about what is shown
        page.wait_for_timeout(3000)
        self.assertEqual(page.inner_text("#stamps").count("?"), 7)

    def test_the_timeline_and_the_vote_say_only_what_happened(self):
        page = self.open()
        page.wait_for_selector("#entries .commit", timeout=60000)
        self.assertEqual(page.locator("#entries .commit:not(:has(.fix)) s").count(), 0)  # no struck-out text of its own
        page.wait_for_selector("#call:not([hidden])", timeout=60000)
        page.click("[data-c=rival]")  # the other way first: nothing has been flipped yet
        page.wait_for_selector("#flip", timeout=60000)
        self.assertIn("Flip my vote", page.inner_text("#flip"))
        page.click("#findit")
        page.wait_for_selector("#found .moves", timeout=60000)

    def test_the_split_shows_while_the_machines_are_still_waking(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        held = []
        page.route("**/api/run", held.append)  # asleep: no live answer yet
        page.goto(self.url)
        page.wait_for_selector(".banner.split", timeout=12000)
        self.assertIn("recorded earlier, not run now", page.inner_text("#worlds"))
        for route in held:
            route.continue_()
        page.wait_for_selector("#call:not([hidden])", timeout=60000)


if __name__ == "__main__":
    unittest.main()
