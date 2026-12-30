# Casting Vote

**My coding agent decided who gets the last seat. I never told it how.**

I asked for freed dinner seats to go to the waitlist. It did that, and the tests passed. But a party of two was first in
line, one seat came free, and the code quietly gave it to the solo guest behind them. Maybe that's right. It's my
call, and nobody asked me.

Both readings pass the tests. That is a tie, and tests cannot break it. Casting Vote watches the changes I hand to coding
agents, finds the choices they made that I never made, shows me the shortest thing that happens differently, and turns
my deciding vote into a test that stops the next agent undoing it.

<!-- DEMO: public URL and video go here at submission -->

## What it does on its own

On a schedule, on a Fly Sprite:

1. Reads new commits from a GitHub repository.
2. Reads my written house rules from a file in Box.
3. Asks Claude for the version another sensible owner would have wanted.
4. Runs both versions on two sealed Sprites and searches for moves where they differ.
5. Comments on the commit: a broken written rule, one question, or nothing.
6. When I vote, keeps the answer as a test, files a copy in Box, and stops any later commit that undoes it.

The page shows that history under "What it did on its own".

## Where Fly comes in

| Sprite | Runs | Can reach |
|---|---|---|
| `casting-vote` | the page and the agent (a Sprite automation wakes it every 30 minutes) | GitHub, Box and Anthropic connectors; the two universes |
| `casting-vote-universe-a` | what your agent built, and the difference search | nothing: deny-all egress, connectors answer 403 |
| `casting-vote-universe-b` | the other reading (forked from universe-a) | nothing, the same way |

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

1. **Read the change.** Request (the commit message), written rules, the code before and after, the tests.
2. **Drive it.** If the module has no list of actions, the model writes a small harness. It is checked (every action
   runs, the same moves give the same result, something observable changes) and shown to you.
3. **Propose a rival.** The model writes the version another sensible owner would have wanted, as small edits that
   still pass your tests.
4. **Prove it.** Plain code, not the model, searches move sequences breadth-first through both versions until they
   behave differently. No difference, no question. Within the exhaustive bound the first one found is a shortest one;
   past it, random search takes over and the page says so.
5. **Check the writing.** A written rule only settles a question if the quoted sentence really exists in your files,
   speaks to the point, and one side obeys it while the other does not.
6. **Remember.** Your choice becomes a self-contained test. A later change is stopped only if the behaviour you turned
   down comes back; the same moves in other orders are checked too and reported as "worth a look". Candidates your
   answer already covers are not asked again.

The model only ever proposes. Everything you are told about behaviour comes from running the code.

## Does it find things, and does it keep quiet?

Cases were written by separate agents that never saw the tool, and the code was frozen before each first run.

First run of each set, on code that had never seen it (one run each):

| Cases | Open decisions found | Control cases left alone | Plain text review by the same model |
|---|---|---|---|
| 12 changes written to the harness interface | 6 of 6 (1 wrongly labelled "breaks your rule") | 6 of 6 | found 6 of 6, also asked on 2 of 6 controls |
| 6 ordinary modules, harness written by the agent | 4 of 4 | 2 of 2 | found 4 of 4, asked on 0 of 2 controls |

So a good text review finds these questions too. What Casting Vote adds is that each question comes with moves you can run,
silence when nothing behaves differently, and a test that keeps your answer.

Rerunning all 18 on the final code (no longer blind) gave the same counts. An intermediate version did worse: it
trusted the model's own claim that a rule was broken and mislabelled two open questions. Every such claim now has to
pass the same independent check as the rest.

Discovery took 5 to 140 seconds per change. All 18 cases are on the page under "changes it had never seen".

The generated tests are checked mechanically: each passes on the chosen version, fails on the other, and the old tests
still pass.

## Limits

- Small, deterministic, stdlib-only Python. No network, clock or randomness in the code under test.
- "No difference found" means none within the search bound shown on the page, not a proof of equivalence.
- The harness is model-written. It can hide a difference by watching too little, so read it.
- A test pins the examples it was made from, not every case your sentence about it might cover.
- The model can propose nothing and miss a real decision. A plain text review by the same model raises many of the same
  questions; what this adds is the proof, the silence when there is nothing to show, and the test.
- The code fence on model-written code is a first line only. The sealed Sprite is the real boundary.
