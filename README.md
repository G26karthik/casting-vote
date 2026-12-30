# Casting Vote

**My coding agent decided who gets the last seat. I never told it how.**

I asked for freed dinner seats to go to the waitlist. It did that, and the tests passed. But a party of two was first in
line, one seat came free, and the code quietly gave it to the solo guest behind them. Maybe that's right. It's my
call, and nobody asked me.

Both readings pass the tests. That is a tie, and tests cannot break it. Casting Vote watches the commits my coding agents
push, finds a choice they made that I never made, shows me a small example where the outcomes differ, and turns my
deciding vote into a test that flags a later commit bringing back what I turned down.

It runs after a push. It warns; it does not block a merge.

<!-- DEMO: public URL and video go here at submission -->

## What it does on its own

On a schedule, on a Fly Sprite:

1. Reads new commits from a GitHub repository.
2. Reads my written house rules from a file in Box.
3. Asks Claude for the version another sensible owner would have wanted.
4. Searches, on a sealed Sprite, for moves where the two versions differ, then replays that example on two Sprites.
5. Comments on the commit: a broken written rule, one question, or nothing.
6. When I vote, keeps the answer as a test and files a copy in Box.
7. On every later commit, runs that test.

A saved vote speaks only about what the two readings disagreed on. A later commit can land three ways:

| The later commit gives | It says |
|---|---|
| what I chose | nothing |
| exactly what I turned down | **flagged**: this brings back what you turned down |
| anything else on that point (someone silently dropped, say) | **worth a look** |

A failed or unfinished check is reported as that, never as quiet, and is retried up to three times.
The page shows the history under "What it did on its own".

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

The model only ever proposes. Everything you are told about behaviour comes from running the code.

## Does it find things, and does it keep quiet?

**Finding questions.** Cases were written by separate agents that never saw the tool, and the code of the time was
frozen before each first run. These are small sets, one run each, on two different earlier versions.

| Cases | Open decisions found | Control cases left alone | Plain text review by the same model |
|---|---|---|---|
| 12 changes written to the harness interface | 6 of 6 (1 of them wrongly labelled "breaks your rule") | 6 of 6 | found 6 of 6, also asked on 2 of 6 controls |
| 6 ordinary modules, harness written by the agent | 4 of 4 | 2 of 2 | found 4 of 4, asked on 0 of 2 controls |

**Keeping an answer.** A separate agent that never saw the tool wrote 12 later commits against three decisions and
labelled them before anything ran. All 12 were written to pass the existing tests.

| Later commit | Saved test | Plain text review given the same decision |
|---|---|---|
| 4 bring back the rejected behaviour | flagged 4 | named 4 |
| 4 are harmless | quiet on 4 | named 4 |
| 4 do something else | said "worth a look" on 2, "flagged" on 1, missed 1 | named 3 |

The miss only misbehaves when there is a second photo in the folder, which the example never had. The disagreement
left out a part with exactly zero stock, which is what the owner turned down in that exact situation.

So on this set a good text review does about as well. What the saved test adds: it runs the code, costs no model call,
gives the same answer every time, and can be read.

## Limits

- Small, deterministic, stdlib-only Python. No network, clock or randomness in the code under test.
- It reviews commits after they are pushed. It does not block anything.
- A saved test pins one example and its reorderings, not every case your sentence about it might cover.
- "No difference found" means none within the search bound, not a proof of equivalence.
- The harness is model-written. It can hide a difference by watching too little, so read it.
- The model can propose nothing and miss a real decision.
- The code fence on model-written code is a first line only. The sealed Sprite is the real boundary.
