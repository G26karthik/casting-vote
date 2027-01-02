"""Read one change, ask the model for rival implementations, keep only the ones the engine can prove matter."""
import time
from pathlib import Path

from . import engine, harness, sandbox
from .llm import ask_json

FILES = ("REQUEST.md", "RULES.md", "before.py", "app.py", "test_app.py")

PROPOSE = """A coding agent was asked to make a change to a small service. Find the decisions it made silently:
behaviour that the request and the written rules leave open, where two sensible owners of this service could want
different things to happen to a real person.

Do not report anything the request or a written rule already settles. Do not report code style, error text, ids or
formatting. Do not report behaviour that before.py already had and the change did not touch. If nothing consequential
is open, return an empty list: silence is a correct and common answer.

For each decision (at most 3, most consequential first) write the RIVAL implementation a different sensible owner
would have wanted, as exact find/replace edits to app.py. The rival keeps the same functions, signatures, ACTIONS and
observe() keys, still passes test_app.py, and still obeys the request and every rule. Each "find" must appear exactly
once in app.py. Change as little as possible.

If app.py breaks a written rule, report that first, as a decision with "rule" set to the exact quote from RULES.md or
REQUEST.md, and edits that make app.py obey it. Every other decision has "rule": null.

Reply with JSON only:
{"decisions": [{"question": "a yes/no or either/or question to the owner in plain words, no code terms",
                "built": "what the delivered code does, at most 12 words",
                "rival": "what the other owner would want, at most 12 words",
                "rule": null, "edits": [{"find": "...", "replace": "..."}]}]}
"""

JUDGE = """Two versions of a service behave differently. For each numbered difference decide from the REQUEST and
RULES only:
- "quote": the exact sentence from REQUEST.md or RULES.md that bears most directly on the difference, or null.
- "point": the exact thing the two outcomes disagree about, in at most 8 words (for example "who goes first").
- "names_the_point": does the quoted sentence itself say something about that point? A sentence that only says what the
  feature is for ("send reminders to members") names no point about order, timing, ties, limits or what is kept.
- "built_obeys" and "rival_obeys": would a strict lawyer who may use ONLY the words of that sentence accept this
  outcome? Check yourself: could the person who wrote that sentence still sensibly want the other outcome? If so, the
  sentence obeys both. A sentence that states the goal of a feature, and says nothing about the point on which the two outcomes
  differ, is obeyed by both. Do not fill its silence with common sense or with what you would prefer.
- "matters": 1 to 5, how much a real person would care (1 = cosmetic or contrived, 5 = someone loses money, a place,
  data or privacy).
- "headline": one plain sentence, under 22 words, about this exact example with the code as delivered, then what would
  happen otherwise. Start with the person or thing affected ("Ben gets ...", "The wedding photo ..."). Never use the
  words "built", "rival", "you" or "user".

Reply with JSON only:
{"verdicts": [{"n": 1, "quote": null, "point": "...", "names_the_point": false, "built_obeys": true, "rival_obeys": true, "matters": 3, "headline": "..."}]}
"""


def read_case(folder):
    folder = Path(folder)
    return {name: (folder / name).read_text(encoding="utf-8") if (folder / name).exists() else "" for name in FILES}


def documents(case, names):
    return "".join(f"\n===== {n} =====\n{case[n]}" for n in names)


def written(v, case):
    """True when a sentence the documents really contain speaks to the point and one side breaks it."""
    return bool(quoted(v.get("quote"), case) and v.get("names_the_point")
                and bool(v.get("built_obeys", True)) != bool(v.get("rival_obeys", True)))


def by_rule(case, trace):
    """What the owner's written rules already say about one difference (built is before a change, rival after it):
    ("breaks" or "allows", the sentence), or None when they are silent about it."""
    body = f"\n1. built = before the change; rival = after it\n  {describe(trace)}"
    v = ask_json(JUDGE + documents(case, FILES[:2]) + "\n===== DIFFERENCES =====" + body)["verdicts"][0]
    return ("allows" if v.get("rival_obeys", True) else "breaks", v["quote"]) if written(v, case) else None


def apply_edits(src, edits):
    for edit in edits:
        if src.count(edit["find"]) != 1:
            raise ValueError("an edit did not match app.py exactly once")
        src = src.replace(edit["find"], edit["replace"])
    return src


def prove(case, decision, adapter="", remembered=()):
    """Return the decision with a witness attached, or a reason it was discarded."""
    try:
        rival_src = apply_edits(case["app.py"], decision["edits"]) + adapter
        proof = sandbox.call("prove", {"app": case["app.py"] + adapter, "rival": rival_src, "test": case["test_app.py"],
                                       # only the judged example counts there, and many saved tests must still fit
                                       "remembered": [engine.core(t) for t in remembered]})
    except sandbox.Unavailable:
        raise  # our failure, not the rival's: the review must be tried again
    except Exception as e:  # untrusted rival code: any failure discards the candidate, never the run
        return None, f"rival did not run: {e}"
    if "reason" in proof:
        return None, proof["reason"]
    keep = {k: decision.get(k, "") for k in ("question", "built", "rival", "rule")}
    return dict(keep, rival_src=rival_src, **proof), None


def describe(trace):
    moves = [f"{t['action'][0]}({', '.join(f'{k}={v!r}' for k, v in t['action'][1].items())})" for t in trace[1:]]
    built, rival = trace[-1]["worlds"]
    return f"moves from a fresh start: {' -> '.join(moves) or '(none)'}\n  built: {built}\n  rival: {rival}"


def quoted(quote, case):
    squash = lambda s: " ".join(s.split()).lower()
    return bool(quote) and squash(quote) in squash(case["REQUEST.md"] + "\n" + case["RULES.md"])


RECHECK = """The owner of a small service made decisions about its behaviour. A later commit has arrived. For each
numbered decision say what the commit does to it:
- "kept": the chosen behaviour still happens in every situation.
- "reversed": in some reachable situation the commit does exactly what the owner turned down.
- "other": in some situation the point is handled in a way that is neither.
Check other parameter values, items already present, other move orders and boundary cases, not only the obvious one.
A change to behaviour the decision is not about leaves it "kept".

For every decision that is not "kept" also give:
- "moves": a shortest list of [action, {parameter: value}] from a fresh start, using the actions in ACTIONS, after
  which the code before the commit and the code after it visibly differ for this reason. It will be run.
- "now": one plain sentence, under 25 words, on what the commit does in that situation.

Reply with JSON only: {"1": {"verdict": "kept|reversed|other", "moves": [["act", {"p": 1}]], "now": "..."}}
"""


def runnable(actions, moves):
    """The model's moves, if they are safe to run: declared actions, their parameters, plain small values."""
    if not isinstance(moves, list) or not 0 < len(moves) <= 12:
        return None
    for move in moves:
        if not (isinstance(move, list) and len(move) == 2 and isinstance(move[0], str) and move[0] in actions
                and isinstance(move[1], dict) and set(move[1]) == set(actions[move[0]])
                and all(isinstance(v, (str, int)) and len(str(v)) <= 80 for v in move[1].values())):
            return None
    return moves


def shows(before, after, moves):
    """True if running the moves on both versions, each in its own universe, gives anything different."""
    try:
        one, two = (sandbox.call("world", {"src": src, "moves": moves}, side)
                    for src, side in ((before, "a"), (after, "b")))
    except ValueError:
        return False
    return one != two


def recheck(before, after, decisions, message="", harness=""):
    """A second look at a commit against calls the owner made. Claude judges; an alarm is "proven" only if the sandbox
    reproduces a difference with the moves it gave. decisions maps a key to the call in words."""
    actions = sandbox.call("actions", {"src": before + harness})
    numbered = dict(enumerate(decisions, 1))
    said = "".join(f"\n{n}. {decisions[key]}" for n, key in numbered.items())
    prompt = (RECHECK + "\n===== decisions =====" + said + documents(
        {"code before the commit": before + harness, "commit message": message, "code after the commit": after},
        ("code before the commit", "commit message", "code after the commit")))
    reply = ask_json(prompt)
    out = {}
    for n, key in numbered.items():
        answer = reply.get(str(n))
        if not isinstance(answer, dict) or answer.get("verdict") not in ("kept", "reversed", "other"):
            raise RuntimeError("the model's reply skipped a decision")  # never read a gap as "kept"
        moves = None if answer["verdict"] == "kept" else runnable(actions, answer.get("moves"))
        if moves and not shows(before + harness, after + harness, moves):
            moves = None
        out[key] = {"verdict": answer["verdict"], "moves": moves, "now": str(answer.get("now", ""))[:200]}
    return out


def discover(folder, log=lambda message: None, remembered=()):
    started, case = time.time(), read_case(folder)
    failures = sandbox.call("tests", {"src": case["app.py"], "test": case["test_app.py"]})
    if failures:  # no tie to break: say so instead of comparing readings
        return {"questions": [], "defects": [], "discarded": [], "harness": "", "existing_test_failures": failures,
                "blocked": failures[0], "errors": 0, "seconds": round(time.time() - started, 1)}
    adapter = ""
    if not harness.has_interface(case["app.py"]):
        log("writing a harness so the module can be driven")
        adapter = harness.write(case["app.py"], case["test_app.py"])
    log("reading the change")
    proposal = ask_json(PROPOSE + documents(case, FILES)
                        + (f"\n===== harness (appended to app.py at run time; do not edit) =====\n{adapter}" if adapter else ""))
    if not isinstance(proposal.get("decisions"), list):
        raise RuntimeError("the model's reply had no list of decisions")  # not the same as an empty one
    proven, discarded, errors = [], [], 0
    for decision in proposal["decisions"][:3]:
        log(f"running both versions: {decision.get('question', '?')}")
        found, reason = prove(case, decision, adapter, remembered)
        if found and any(found["sequence"] == p["sequence"] and found["trace"] == p["trace"] for p in proven):
            found, reason = None, "same difference as an earlier candidate"
        if found:
            proven.append(found)
        else:
            errors += reason.startswith(("rival did not run", "rival changed"))  # never examined
            discarded.append({"question": decision.get("question", ""), "why": reason})
    questions, defects = [], []
    if proven:
        log("checking the written rules")
        body = "".join(f"\n{i}. built = {p['built']}; rival = {p['rival']}\n  {describe(p['trace'])}"
                       for i, p in enumerate(proven, 1))
        verdicts = ask_json(JUDGE + documents(case, FILES[:2]) + "\n===== DIFFERENCES =====" + body)["verdicts"]
        by_n = {v.get("n"): v for v in verdicts}
        for i, p in enumerate(proven, 1):
            v = by_n.get(i, {})
            p.update(headline=v.get("headline", p["question"]), matters=v.get("matters", 3))
            built_ok, rival_ok = v.get("built_obeys", True), v.get("rival_obeys", True)
            # Settled only by a sentence the documents really contain, that speaks to the point, and that one side breaks.
            # The proposer's own claim of a broken rule is not enough: it has to pass the same check.
            if written(v, case):
                if rival_ok:
                    defects.append(dict(p, rule=v["quote"]))
                else:
                    discarded.append({"question": p["question"], "why": f"already written down: {v['quote']}"})
            elif p["matters"] <= 1:
                discarded.append({"question": p["question"], "why": "too small to interrupt you about"})
            else:
                questions.append(dict(p, rule=None))  # the proposer's claim of a rule did not pass the check
    questions.sort(key=lambda p: -p["matters"])
    return {"questions": questions, "defects": defects, "discarded": discarded, "harness": adapter,
            "existing_test_failures": failures, "errors": errors, "actions": sandbox.call("actions", {"src": case["app.py"] + adapter}),
            "seconds": round(time.time() - started, 1)}
