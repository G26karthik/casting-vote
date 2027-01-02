"""The page in a real browser. Skipped where Playwright is not installed:
    uv run --with playwright python -m unittest tests.test_page"""
import json, os, shutil, tempfile, threading, unittest
from pathlib import Path

from unittest import mock

from castingvote import agent, sandbox, web

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "needs playwright")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.old_data, cls.old_env = Path(tempfile.mkdtemp()), web.DATA, os.environ.get("CV_SHOW_REPO")
        Page.data = cls.data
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

    def test_a_question_from_the_agent_is_answered_on_the_page(self):
        src = lambda name: (web.EXAMPLES / "dinner" / name).read_text(encoding="utf-8")
        code = web.decide({"case": "dinner", "q": 0, "choice": "rival"}, owner=False)["test"]
        (self.data / "decisions").mkdir(exist_ok=True)
        (self.data / "decisions" / "test_q.py").write_text(code, encoding="utf-8")
        before, after = src("later/fairer.py"), src("history/2f005ae.py")
        case = {"REQUEST.md": "Fill freed seats", "RULES.md": src("RULES.md"), "app.py": before,
                "test_app.py": src("test_app.py")}
        with mock.patch.object(agent, "DATA", self.data):
            agent.open_question("q-page", "test_q.py", code, agent.departures(code, None, before, after)[0], case, after,
                                "abc1234ffff", "Fill the seats", "")
        self.addCleanup(shutil.rmtree, self.data / "cases" / "q-page", True)
        page = self.open("?case=q-page")
        page.wait_for_selector("#call:not([hidden])", timeout=60000)
        self.assertIn("One question.", page.inner_text("#call"))
        self.assertIn("Either is fine", page.inner_text("#choices"))
        self.assertTrue(page.is_hidden("#history") and page.is_hidden("#finding") and page.is_hidden("#splitline"))
        self.assertEqual(page.locator("#judge, #findsplit").count(), 0)
        page.click("[data-c=rival]")
        page.wait_for_selector("text=the new behaviour is right. Not a regression.", timeout=60000)
        self.assertIn("Preview only", page.inner_text("#verdict"))
        self.assertEqual((self.data / "decisions" / "test_q.py").read_text(encoding="utf-8"), code)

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

    def test_an_evening_nobody_prepared_judges_the_commits(self):
        page = self.open()
        page.click("#play summary")
        page.click("#reset")
        box = lambda name: page.locator(".move[data-a=join] select[data-p=" + name + "]")
        for name, size in ((0, 1), (1, 0), (2, 0)):  # by position: Ana with a party of two, then Ben and Cy alone
            box("name").select_option(index=name)
            box("size").select_option(index=size)
            page.click(".move[data-a=join] button")
        page.click(".move[data-a=cancel] button")
        page.click("#judge")
        page.wait_for_selector("#own [data-o]", timeout=90000)
        self.assertIn("Which one is right?", page.inner_text("#own"))
        self.assertEqual(page.locator("#own .stamp").count(), 0)  # no commit is named before they choose
        page.click("#own [data-o='0']")
        page.wait_for_selector("#own .stamp", timeout=90000)
        self.assertEqual(page.locator("#own .stamp").count(), 7)
        self.assertIn("Nobody prepared this evening", page.inner_text("#own"))
        page.click("#controls [data-p=seats] >> nth=1")  # another seat count: the old result is gone
        self.assertEqual(page.inner_text("#own").strip(), "")
        page.click("#reset")
        page.wait_for_selector("text=A fresh start. Add arrivals", timeout=60000)

    def test_it_finds_the_evening_that_splits_the_commits_three_ways(self):
        web.SPLITS.clear()
        page = self.open()
        page.click("#splitme")
        page.wait_for_selector("#own [data-o]", timeout=90000)
        self.assertEqual(page.locator("#own [data-o]").count(), 3)
        shown = page.inner_text("#own")
        self.assertIn("None that short splits them more than 3 ways", shown)
        self.assertIn("2 seats free up: offered a table: Ana (party of 2), then Cy (party of 1)", shown)  # one of the three
        self.assertIn("1 seat frees up: offered a table: Cy (party of 1)", shown)  # another
        self.assertIn("1 seat frees up: nobody new", shown)
        self.assertEqual(page.locator("#own .stamp").count(), 0)  # no commit is named before they choose
        page.click("#own [data-o='0']")
        page.wait_for_selector("#own .stamp", timeout=90000)
        self.assertIn("The evening it found", page.inner_text("#own"))

    def test_two_quick_moves_are_both_recorded(self):
        page = self.open()
        page.click("#play summary")
        page.click("#reset")
        page.wait_for_selector("text=A fresh start. Add arrivals", timeout=60000)
        join = page.locator(".move[data-a=join] button")
        join.scroll_into_view_if_needed()
        box = join.bounding_box()
        for _ in range(2):  # the same spot twice, as a person does without looking for the button again
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.wait_for_timeout(1500)
        self.assertEqual(page.inner_text("#sofar").count("joins"), 2)

    def test_an_evening_is_set_beside_what_was_answered_before(self):
        page = self.open()
        page.click("[data-c=rival]")
        page.wait_for_selector("#follow [data-pick]", timeout=90000)
        page.click("#follow [data-pick] >> text=Give Ben")
        page.wait_for_selector("#follow .verdict", timeout=90000)
        page.click("#searchit")
        page.wait_for_selector("#own [data-o]", timeout=90000)
        page.click("#own [data-o='0']")  # the first outcome is the one the first build does
        page.wait_for_selector("#own .stamp", timeout=90000)
        self.assertIn("Together with your answers above: no commit does everything you have said.", page.inner_text("#own"))

    def test_the_vote_is_on_the_first_screen(self):
        for width, height in ((1366, 768), (390, 844)):
            page = self.browser.new_page(viewport={"width": width, "height": height})
            self.addCleanup(page.close)
            page.goto(self.url)
            page.wait_for_selector("#call:not([hidden])", timeout=60000)
            box = page.locator("#choices button >> nth=-1").bounding_box()  # every choice, not only the first
            self.assertLessEqual(box["y"] + box["height"], height, width)

    def test_one_vote_stamps_every_commit_and_says_which_one_it_had_to_guess_about(self):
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
        page.wait_for_selector(".stamp.guess", timeout=60000)
        page.wait_for_timeout(1500)
        self.assertEqual(marks(), "✗✓✗✓?✓✗")
        self.assertIn("7 of 7 just changed sides", page.inner_text("#histline"))
        self.assertIn("2f005ae does what you said, but not what I guessed you meant", page.inner_text("#histline"))
        page.click("#stamps [data-i='4']")
        page.wait_for_selector("#verdict details[open] .world >> nth=1", timeout=60000)  # the guess, run

    def follow_up(self, choice, ben):
        """Vote, then answer the follow-up question; returns the page."""
        page, _ = self.ballot()
        page.click(f"[data-c={choice}]")
        page.wait_for_selector("#follow [data-pick]", timeout=60000)
        self.assertIn("Cy joins the waitlist", page.inner_text("#follow"))
        page.click("#follow [data-pick] >> text=" + ("Give Ben the seat" if ben else "Hold it for"))
        page.wait_for_selector("#follow .verdict", timeout=60000)
        page.wait_for_timeout(1500)
        return page

    def test_two_answers_have_four_different_endings(self):
        for choice, ben, marks, words in (
                ("rival", True, "✗✗✗✗✓✗✗", "Only 2f005ae does what you just said"),
                ("rival", False, "✗✓✗✓✗✓✗", "3 of 7 do what you just said"),
                ("built", True, "✓✗✓✗✗✗✓", "3 of 7 do what you just said"),
                ("built", False, "✗✗✗✗✗✗✗", "None of these 7 commits does what you just said")):
            page = self.follow_up(choice, ben)
            self.assertEqual(self.marks(page), marks, (choice, ben))
            self.assertIn(words, page.inner_text("#follow"), (choice, ben))
            self.assertEqual(page.locator("#verdict .result.ok").count(), marks.count("✓"))

    def test_the_second_answer_can_be_changed_and_a_row_replays_the_evening_it_failed_on(self):
        page = self.follow_up("rival", True)
        page.click("#stamps [data-i='1']")  # 81ed765: kept the first answer, breaks the second
        page.wait_for_selector("#verdict details[open] .world >> nth=1", timeout=60000)
        self.assertIn("Cy joins", page.inner_text("#verdict details[open] .inside"))
        page.click("#follow [data-pick] >> text=Hold it for")
        page.wait_for_selector("#follow .verdict >> text=3 of 7", timeout=60000)
        page.wait_for_timeout(500)
        self.assertEqual(self.marks(page), "✗✓✗✓✗✓✗")

    def test_flipping_the_first_vote_keeps_the_second_answer(self):
        page = self.follow_up("rival", True)
        page.click("#flip")
        page.wait_for_selector("#follow .verdict >> text=3 of 7", timeout=60000)
        page.wait_for_timeout(1500)
        self.assertEqual(self.marks(page), "✓✗✓✗✗✗✓")
        self.assertNotIn("changed sides", page.inner_text("#histline"))

    def test_a_row_that_keeps_both_answers_replays_one_of_them(self):
        page = self.follow_up("rival", True)
        page.click("#stamps [data-i='4']")
        page.wait_for_selector("#verdict details[open] .world >> nth=1", timeout=60000)
        row = page.inner_text("#verdict details[open] .inside")
        self.assertIn("Cy joins the waitlist", row)
        self.assertNotIn("party of 2 · Ben joins the waitlist, party of 2", row)  # never an evening they did not see

    def test_a_follow_up_reply_never_outlives_its_vote(self):
        page, _ = self.ballot()
        held = []
        page.route("**/api/ask", held.append)
        page.click("[data-c=built]")
        page.wait_for_timeout(2000)
        page.click("[data-c=neither]")
        self.release(page, held)
        self.assert_left_alone(page)

    def test_a_written_rule_that_contradicts_an_answer_is_pointed_out(self):
        page = self.follow_up("rival", True)
        page.click("#box button >> nth=1")
        page.wait_for_selector("#follow h3 >> text=disagree", timeout=60000)
        self.assertIn("Give Ben the seat", page.inner_text("#follow"))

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
        page.click("#controls [data-i='1']")  # playing with other moves keeps the finished vote
        page.wait_for_timeout(3000)
        self.assertNotIn("?", page.inner_text("#stamps"))
        self.assertEqual(page.locator("#verdict .result").count(), 7)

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

    def ballot(self, hold=()):
        """A page ready to vote. Vote requests whose choice is in `hold` wait in the returned list."""
        page = self.open()
        page.wait_for_selector("#call:not([hidden])", timeout=60000)
        page.click("#fire")
        page.wait_for_selector(".banner.split", timeout=60000)
        held, wanted = [], list(hold)

        def route(r):
            choice = r.request.post_data_json["choice"]
            if choice in wanted:
                wanted.remove(choice)
                held.append(r)
            else:
                r.continue_()

        if hold:
            page.route("**/api/decide", route)
        return page, held

    def release(self, page, held):
        for r in held:
            with page.expect_response("**/api/decide", timeout=90000):
                r.continue_()
        page.wait_for_timeout(4000)  # the reply, and every stamp's staggered paint

    def marks(self, page):
        return page.eval_on_selector_all(".stamp b", "s => s.map(x => x.textContent).join('')")

    def assert_left_alone(self, page):
        self.assertEqual(self.marks(page), "???????")
        self.assertEqual(page.locator(".stamp.ok, .stamp.reversed").count(), 0)
        self.assertIn("Left alone", page.inner_text("#verdict"))
        self.assertIn("will judge", page.inner_text("#histline"))
        self.assertFalse(page.is_visible("#follow"))
        self.assertEqual(page.eval_on_selector_all("#choices [aria-pressed=true]", "b => b.map(x => x.dataset.c).join()"), "neither")

    def test_neither_while_a_vote_is_on_its_way_wins(self):
        page, held = self.ballot(["built"])
        page.click("[data-c=built]")
        page.click("[data-c=neither]")
        self.release(page, held)
        self.assert_left_alone(page)

    def test_neither_after_a_vote_clears_every_trace_of_it(self):
        page, _ = self.ballot()
        page.click("[data-c=built]")
        page.click("#flip")
        page.wait_for_selector("#follow [data-pick]", timeout=60000)
        page.click("[data-c=neither]")
        page.wait_for_timeout(4000)
        self.assert_left_alone(page)
        page.click("[data-c=built]")
        page.wait_for_selector(".stamp.ok >> nth=0", timeout=60000)
        page.click("[data-c=neither]")  # while the stamps are still being painted one by one
        page.wait_for_timeout(2000)
        self.assert_left_alone(page)

    def test_neither_during_a_flip_wins(self):
        page, held = self.ballot(["rival"])  # the opposite vote is fetched early, so the flip waits on that one
        page.click("[data-c=built]")
        page.wait_for_selector("#flip", timeout=60000)
        page.click("#flip")
        page.click("[data-c=neither]")
        self.release(page, held)
        self.assert_left_alone(page)

    def test_the_last_click_wins(self):
        page, held = self.ballot(["built"])
        page.click("[data-c=built]")
        page.click("[data-c=neither]")
        page.click("[data-c=rival]")
        self.release(page, held)
        page.wait_for_selector(".stamp[data-i='6'].reversed", timeout=60000)  # the last one to be painted
        self.assertEqual(self.marks(page), "✗✓✗✓?✓✗")
        self.assertEqual(page.get_attribute("[data-c=rival]", "aria-pressed"), "true")

    def test_flipping_twice_quickly_ends_on_the_vote_that_is_marked(self):
        page, _ = self.ballot()
        page.click("[data-c=built]")
        page.wait_for_selector("#flip", timeout=60000)
        page.wait_for_timeout(3000)  # the opposite vote has arrived
        page.click("#flip")
        page.click("[data-c=built]")
        page.wait_for_timeout(4000)
        self.assertEqual(self.marks(page), "✓✗✓✗✗✗✓")
        self.assertEqual(page.get_attribute("[data-c=built]", "aria-pressed"), "true")

    def test_a_reply_that_arrives_after_leaving_and_coming_back_is_dropped(self):
        page, held = self.ballot(["built"])
        page.click("[data-c=built]")
        page.click("#calls [data-n='1']")
        page.click("#calls [data-n='0']")
        page.wait_for_selector("#call:not([hidden])", timeout=60000)
        self.release(page, held)
        self.assertEqual(self.marks(page), "???????")
        self.assertEqual(page.inner_text("#verdict"), "")

    def test_a_vote_on_its_way_does_not_follow_to_an_example_with_nothing_to_ask(self):
        page, held = self.ballot(["built"])
        page.click("[data-c=built]")
        page.click("#unseen summary")
        page.click("[data-e=c02]")
        self.release(page, held)
        self.assertEqual(page.inner_text("#verdict"), "")
        self.assertFalse(page.is_visible("#history"))

    def test_other_moves_withdraw_a_vote_that_is_still_on_its_way(self):
        page, held = self.ballot(["built"])
        page.click("[data-c=built]")
        page.click("#controls [data-i='1']")
        page.wait_for_timeout(3000)
        self.release(page, held)
        self.assertEqual(self.marks(page), "???????")
        self.assertNotIn("Writing your test", page.inner_text("#histline"))
        self.assertEqual(page.locator("#stamps.busy").count(), 0)

    def test_a_failed_vote_does_not_leave_the_page_waiting(self):
        page, held = self.ballot(["built"])
        page.click("[data-c=built]")
        page.wait_for_timeout(500)
        held[0].fulfill(status=503, body='{"error": "the replay machines are unavailable right now"}')
        page.wait_for_timeout(1000)
        self.assertIn("unavailable", page.inner_text("#verdict"))
        self.assertNotIn("Writing your test", page.inner_text("#histline"))
        self.assertEqual(page.locator("#stamps.busy").count(), 0)
        page.click("[data-c=built]")
        page.wait_for_selector(".stamp.reversed >> nth=0", timeout=60000)

    def test_an_owner_s_sent_vote_cannot_be_overtaken(self):
        """It is saved on the server as soon as it arrives, so the page must not pretend a later click undid it."""
        old = os.environ.get("CV_OWNER_TOKEN")
        os.environ["CV_OWNER_TOKEN"] = "test-owner"
        self.addCleanup(lambda: os.environ.pop("CV_OWNER_TOKEN") if old is None else os.environ.__setitem__("CV_OWNER_TOKEN", old))
        self.addCleanup(shutil.rmtree, self.data / "decisions", True)
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.add_init_script("localStorage.owner = 'test-owner'")
        page.goto(self.url + "?case=abc1234")
        page.wait_for_selector("#call:not([hidden])", timeout=60000)
        page.click("#fire")
        page.wait_for_selector(".banner.split", timeout=60000)
        held = []
        page.route("**/api/decide", held.append)
        page.click("[data-c=built]")
        page.wait_for_timeout(500)
        self.assertEqual(page.locator("#choices button:disabled").count(), 3)
        page.click("[data-c=neither]", force=True)
        page.click("[data-c=rival]", force=True)
        self.release(page, held)
        self.assertEqual(len(held), 1)
        self.assertIn("Saved as your decision", page.inner_text("#verdict"))
        self.assertEqual(page.locator("#choices button:disabled").count(), 0)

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
