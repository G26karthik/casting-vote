"""Ordinary code has no ACTIONS or observe(). The model writes them, code checks they work, and you can read them."""
import ast

from . import sandbox
from .llm import ask

WRITE = """Below is a Python module (app.py) and its tests. Write a small harness that will be APPENDED to the end of
app.py so a program can drive the module with moves and watch what a person would see. Define exactly:

ACTIONS = {"act_name": {"param": [2 or 3 sample values]}, ...}   # every way a user can change things; keep it small
def setup(db): ...        # db is an empty autocommit sqlite3 connection; create whatever state is needed in it
def act_name(db, param)   # one per ACTIONS key; calls the module's REAL functions; raise ValueError if not allowed
def observe(db) -> dict   # everything a person would care about, as short readable strings, numbers or lists of them

Rules:
- ALL state must survive in db: the harness is re-run on copies of the database. If the module keeps state in objects
  or globals, store the list of moves in a db table and rebuild fresh objects from it inside every call.
- Never re-implement or alter the module's behaviour; only call it. observe() must not change anything.
- One parameter per real thing, named for it (name, hours, cents), never two values packed into one string. An action
  that takes nothing is {}. Sample values are strings or whole numbers.
- observe() returns at most 5 entries, only what a person would actually look at, with keys in everyday words. No
  running totals or histories that merely repeat the other entries.
- Choose sample values that can actually collide: ties, limits, the same item twice, more wanted than available.
- Deterministic. No files, network, clock or randomness. Do not redefine any name app.py already uses, except that
  you may define setup and observe if app.py has no function of those names.
Reply with Python code only, no explanation and no code fences.
"""


def has_interface(src):
    names = {t.id for n in ast.parse(src).body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    return "ACTIONS" in names


def check(combined):
    """Returns why the harness is unusable, or None."""
    try:
        actions = sandbox.call("actions", {"src": combined})
        if not actions or not all(isinstance(p, dict) and all(isinstance(v, list) and v for v in p.values())
                                  for p in actions.values()):
            return "ACTIONS is empty or a parameter has no sample values"
        first = [[a, {k: v[0] for k, v in p.items()}] for a, p in actions.items()]
        moves = first + first  # twice, to reach states one pass cannot
        one, two = (sandbox.call("world", {"src": combined, "moves": moves}) for _ in range(2))
        crashed = [f"{m[0]}: {s['value']}" for m, s in zip(moves, one[1:]) if s["status"] == "crashed"]
        if crashed:
            return "these moves crashed: " + "; ".join(crashed[:3])
        if one != two:
            return "the same moves gave different results twice"
        if all(s["state"] == one[0]["state"] for s in one):
            return "observe() never changes, so it cannot show anything"
    except ValueError as e:
        return str(e)


def write(app_src, tests):
    """Harness source for app_src, or raise ValueError after two attempts."""
    prompt = WRITE + f"\n===== app.py =====\n{app_src}\n===== test_app.py =====\n{tests}"
    problem = "no answer"
    for _ in range(2):
        harness = ask(prompt).strip()
        if harness.startswith("```"):
            harness = harness.split("\n", 1)[1].rsplit("```", 1)[0]
        harness = "\n\n# ---- harness written by Casting Vote: how it drives and watches this module ----\n" + harness + "\n"
        if not (problem := check(app_src + harness)):
            return harness
        prompt += f"\n\nYour previous attempt did not work: {problem}. Write the whole harness again."
    raise ValueError("could not build a working harness: " + problem)
