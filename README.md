# Casting Vote

**My coding agent decided who gets the last seat. I never told it how.**

**[Try it live](https://casting-vote-cap3d.sprites.app)** ·
**[The question it asked on its own](https://github.com/G26karthik/casting-vote-demo/commit/a86039693ef08f96083798376c37aa2295eb54e6#commitcomment-218260098)** ·
[30-second video](https://github.com/G26karthik/casting-vote/raw/main/docs/demo.mp4) (1 MB download)

![Two answers judge seven commits.](docs/vote.gif)

I asked for freed dinner seats to go to the waitlist. It did that, and the tests passed. But a party of two was first in
line, one seat came free, and the code quietly gave it to the solo guest behind them. Maybe that's right. It's my
call, and nobody asked me.

Both readings pass the tests. That is a tie, and tests cannot break it. Casting Vote watches the commits my coding agents
push, finds a choice they made that I never made, shows me a small example where the outcomes differ, and turns my
deciding vote into a test. Every later commit is checked against that test and given a second look against the
decision itself.

It runs after a push. It warns; it does not block a merge.

## One minute on the page

1. **Vote.** One seat frees up while a party of two is first in line. Give it to the solo guest, or hold it?
2. **Watch seven commits get judged.** They are from my demo repository (I stage them), and all seven pass its tests.
3. **Answer the follow-up.** One answer is one evening, not a rule. So it searches for the closest evening to yours
   where commits that behaved alike until now part ways (here: somebody has already been seated) and asks about that.
   Your two answers become a test of those two cases and nothing else, and it runs on all seven.
4. **The four endings.** Hold both times: three commits keep it. Give Ben the seat both times: three others. Hold,
   then give: only `2f005ae` does both. Give, then hold: none of the seven does.
5. **Let it find where they disagree most.** Plain code covers every evening of up to 5 moves (37,448 of them) on a
   sealed Sprite and finds one where the seven commits, all passing their tests, do three different things: seat the
   solo guest ahead of the queue, hold the seat, or hold it only until someone has been seated.
6. **Think it was set up? Make up your own evening.** Add your own arrivals and freed seats; all seven commits run
   them on a Sprite. You say which outcome is right before any commit is named, and your test judges all seven.
7. **Watch it find the difference.** Claude's other version is recorded; the search that proves the two versions differ
   runs again in front of you on a sealed Sprite.

**Why the second question exists.** My one vote was "hold". The agent wrote it down as a general rule, and later
flagged `2f005ae`, which holds the seat in the case I was asked about and gives it away in one I never was. The tool
built to catch unasked decisions had made one. The test it writes from a single vote still guesses about other cases;
a verdict that rests on that guess is now marked on the page, and the agent on the repository asks
before it calls it anything.

Steps 2 to 4 are today's code replayed over that history (`tests/test_followup.py` pins the four endings). The page
shows what happened at the time under "The commit my agent flagged on a guess".

## What it does on its own

On a schedule, on a Fly Sprite:

1. Reads new commits from a GitHub repository.
2. Reads my written house rules from a file in Box.
3. Asks Claude for the version another sensible owner would have wanted.
4. Searches, on a sealed Sprite, for moves where the two versions differ, then replays that example on two Sprites.
5. Comments on the commit: a broken written rule, one question about an open choice, or nothing.
6. When I vote, keeps the answer as a test, files a copy in Box, and runs it over the commits it has already checked.
7. On every later commit, runs that test, and asks Claude to judge the commit against each decision. When Claude
   says a decision no longer holds and gives the moves to show it, a sealed Sprite tries to reproduce them.

**What I said and what it guessed are kept apart.** A vote is about one case. The saved test also guesses that I meant
the same in other cases where the two readings differ, and the second look reads the decision as worded. Neither is
something I said, so neither is proof.

| The later commit | It says |
|---|---|
| keeps what I chose | nothing (also when the saved example moved for an unrelated reason) |
| does what I turned down, on a case I answered | **flagged** as a regression |
| departs only on a case I was never asked about | **asks me** first: before and after, side by side, with a link to answer |
| does something else on that point, or nothing could be reproduced | **worth a look**, saying which of the two |

My answer joins the test as something I said. "Keep what it did before" makes that commit a regression. "What it does
now is right" or "either is fine" clears it, and the guesses that commit contradicted are dropped rather than turned
into answers. It asks only when a commit actually lands on an unasked case, one question per commit, never the same
one twice, never about a case I have already answered (even if the model misreads it), and not at all when my written rules (the ones from before the commit, and the Box file) already answer it.

A failed or unfinished check is reported as that, never as quiet, and is retried up to three times.
The page shows the history under "What it did on its own".

**Unattended, with timestamps.** On 31 December I pushed two commits to the demo repository at 15:31 UTC and started nothing.
The 16:00 schedule stayed quiet on the one that restored my call and flagged the one that broke it; its comment on
commit `e41e073` is stamped 16:00:19 UTC. The earlier entries in the history I had started by hand.

**The question, asked for real.** The seven commits above are the original experiment. On 2 January I added two more,
labelled as staged: [`4fa1e13`](https://github.com/G26karthik/casting-vote-demo/commit/4fa1e13bf968a7e4feacfc6e8bd0fb2616284b4e)
holds the seats again and [`a860396`](https://github.com/G26karthik/casting-vote-demo/commit/a86039693ef08f96083798376c37aa2295eb54e6)
repeats the change that keeps tables turning. I started nothing by hand. The 03:30 UTC schedule stayed quiet on the
first and, on the second,
[asked before calling it a regression](https://github.com/G26karthik/casting-vote-demo/commit/a86039693ef08f96083798376c37aa2295eb54e6#commitcomment-218260098).
[The question is on the page](https://casting-vote-cap3d.sprites.app/?case=q-98a479c0a0); there anyone can try each
answer, which changes nothing.

## Why Box

My rules and my decisions have to outlive any one commit, and I have to be able to read them without this tool.

- **Rules go in.** A policy file in Box is read on every new commit, and before any follow-up is asked. When it
  already answers the point, there is no question: the commit is reported as breaking my sentence. The page shows two recorded runs of one change, with and
  without that line; with it, that one sentence judges the same seven commits.
- **Decisions come out.** Each vote is a runnable test, filed in Box.
- **No Box token on the machine.** The Fly connector adds it. The two machines that run code cannot reach Box at all.

## Where Fly comes in

| Sprite | Runs | Can reach |
|---|---|---|
| `casting-vote` | the page and the agent (a Sprite automation wakes it every 30 minutes) | GitHub, Box and Anthropic connectors; the two universes |
| `casting-vote-universe-a` | what your agent built, and the difference search | nothing: deny-all egress, connectors answer 403 |
| `casting-vote-universe-b` | the other reading (forked from universe-a) | nothing, the same way |

The Sprites are persistent on purpose: the controller's disk holds the last commit it read, my saved tests and the
history, so it can sleep for days and pick up where it stopped, and the two sealed machines stay set up between checks.

Model-written code is untrusted, so it never runs on the machine that can reach your accounts. No API key or token is
stored for GitHub, Box or Claude: the connectors add them outside the Sprite. Each world on the page says which Sprite
ran it and how long it took.

`deploy.py` sets this up with flyctl:

    python deploy.py --org ORG --config deploy.json           # private URL
    python deploy.py --org ORG --config deploy.json --public

The docstring in `deploy.py` lists the keys of `deploy.json`. Grant the three connectors to the label `yc-controller`.
With `"show_repo": true` visitors see the watched repository's history, code and written rules (read-only), so use it
only on a repository and a policy file that may be public.

## Try it locally

Python 3.11 or newer. No dependencies.

    python -m castingvote.web          # http://localhost:8080

The page replays discoveries already made (recorded in `examples/`), and runs both versions live on every click.
To make new ones you need a model: by default the Claude Code CLI, or set `CV_LLM`, `CV_BASE_URL`, `CV_MODEL`
(`anthropic` or any OpenAI-compatible endpoint).

    python -m castingvote examples/dinner      # find the decisions in one change
    python -m unittest discover -s tests

## How it works

1. **Read the change.** Request (the commit message), written rules, the code before and after, the tests. If the tests
   do not pass, or none run, it says so and compares nothing.
2. **Drive it.** If the module has no list of actions, the model writes a small harness. It is checked (every action
   runs, the same moves give the same result, something observable changes) and shown to you.
3. **Propose a rival.** The model writes the version another sensible owner would have wanted, as small edits that
   still pass your tests.
4. **Prove it.** Plain code, not the model, searches move sequences until the two versions behave differently. No
   difference, no question. Where it is affordable, every shorter sequence is then replayed from scratch before the
   page calls the example shortest.
5. **Check the writing.** A written rule only settles a question if the quoted sentence really exists in your files,
   speaks to the point, and one side obeys it while the other does not.
6. **Remember.** Your choice becomes a self-contained test. It is saved only if your existing tests pass on the version
   you chose, the new test passes there and fails on the other, and a second run agrees. A newer vote that reverses an
   older one replaces it.
7. **Look again.** For each later commit the model reads the code before and after and your decisions. A claim of
   "reversed" or "something else" comes with moves. Plain code runs them on the code before and after, and the comment
   lists them only when the two behave differently there; otherwise it says "suspected".

8. **Ask instead of assuming.** In the repository, a commit that departs only from a guess (or from the model's
   reading) is replayed on the code before and after; if they differ there, I am asked about the shortest such case.
   On the page, after a vote, plain code searches for the closest unanswered case on which versions that behaved alike
   so far differ, and writes a test of only the answered cases.

New questions come from running code. The second look is a model's judgement: reproducing its moves shows that
behaviour changed, not that the judgement about your decision is right.

## Does it find things, and does it keep quiet?

**Finding questions.** Cases were written by separate agents that never saw the tool, and the code of the time was
frozen before each first run. These are small sets, one run each, on two different earlier versions.

| Cases | Open decisions found | Control cases left alone | Plain text review by the same model |
|---|---|---|---|
| 12 changes written to the harness interface | 6 of 6 (1 of them wrongly labelled "breaks your rule") | 6 of 6 | found 6 of 6, also asked on 2 of 6 controls |
| 6 ordinary modules, harness written by the agent | 4 of 4 | 2 of 2 | found 4 of 4, asked on 0 of 2 controls |

**Keeping an answer.** Separate agents wrote later commits against decisions and labelled each (commit, decision)
pair before anything ran. The main result is a set the frozen code saw exactly once: 6 services, 42 commits, 126
pairs, of which 20 bring back the rejected behaviour, 11 do something else and 95 are harmless.

| On that set | Exactly right | Reversals alarmed | Third outcomes alarmed | False alarms |
|---|---|---|---|---|
| Saved test alone | 98 of 126 | 12 of 20 | 7 of 11 | 16 of 95 |
| Plain text review by Claude, told the decision (3 runs) | 124 to 125 | 20 of 20 | 11 of 11 | 0 to 1 of 95 |
| Second look (1 run) | 125 | 20 of 20 | 11 of 11 | 0 of 95 |

**A plain review clearly beats the saved test alone, and the second look is no more accurate than a plain review.**
What the second look adds is evidence: all 31 of its alarms came with moves that reproduced a difference when run.
What the saved test adds: no model call, the same answer every time, a file you can read, and it still speaks when the
model is down. On these sets it caught nothing the second look missed, and on the earlier set it added one false alarm.

These count what gets raised. The agent has since started to ask, not flag, when an alarm rests only on a guess or a
reading. I then ran the main set through the agent's own review code, with the second look's recorded replies, a faked
GitHub, no written rules and no new model calls: all 20 commits that reverse a decision got a comment, 7 as a flag and
13 as a question, and none of the 95 harmless pairs was mentioned. That is a replay, not a live run.

I also tried having plain code look for unasked cases by itself on every commit, and left it out: it would have raised
questions on harmless commits and found nothing the second look had missed.

The earlier blind set (84 pairs) said the same about the first two: plain review 82 to 83 exactly right, saved test 56,
with 16 false alarms of 60. The second look was built after that run, so its 83 of 84 there does not count as blind.

The sets are small, written and labelled by AI agents, with no human second reviewer.

**Replaying my own history.** I gave the tool old versions of code, before a bug was fixed, with a one-line request,
and asked whether it raised the question the fix later answered. My payment planner: 3 of 5 runs. A fix I contributed
to Kinto: 5 of 6 (the sixth failed to build a harness). My deadline agent: 0 of 6, it asked about something else.
These are replays made afterwards, not live use; the payment planner one is an example on the page.

## Limits

- Small, deterministic, stdlib-only Python. No network, clock or randomness in the code under test.
- It reviews commits after they are pushed. It does not block anything.
- A saved test pins the examples it was built from, not every case your sentence might cover. Its guesses can be wrong,
  which is why they are asked about. A real regression on an unasked case therefore arrives as a question, not a flag.
- The second look costs one model call per commit (about 12 s on my laptop) and its judgement can be wrong.
- "No difference found" means none within the search bound, not a proof of equivalence.
- The harness is model-written. It can hide a difference by watching too little, so read it.
- The model can propose nothing and miss a real decision.
- The code fence on model-written code is a first line only. The sealed Sprite is the real boundary.
