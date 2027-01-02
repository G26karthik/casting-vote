"""The page. Stateless on purpose: a visitor's world is just their list of moves, replayed from a fresh start."""
import difflib, functools, gzip, hashlib, json, os, re, secrets, textwrap, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from . import connectors, engine, sandbox
from .discover import read_case

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES, STATIC = ROOT / "examples", Path(__file__).parent / "static"
DATA = Path(os.environ.get("CV_DATA", ROOT / "data"))
MAX_MOVES, MAX_BODY = 40, 20_000
lock = threading.Lock()
busy = threading.BoundedSemaphore(6)  # each request runs code; a burst must queue, not fork-bomb a small Sprite


def write(path, text):
    """All or nothing: a half-written decision or state file would break every later run."""
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8")
    part.replace(path)


def shared(owner):
    """The watched repository is shown to its owner; CV_SHOW_REPO=1 opens it, read-only, to visitors."""
    return owner or os.environ.get("CV_SHOW_REPO") == "1"


def note(kind, title, said, sha="", used=(), url=""):
    """One line of the timeline: a commit the agent checked, or a vote the owner cast."""
    with lock:
        DATA.mkdir(parents=True, exist_ok=True)
        entry = {"kind": kind, "title": title, "said": said, "sha": sha, "used": list(used), "url": url, "at": time.time()}
        with (DATA / "log.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")


def timeline(owner):
    path = DATA / "log.jsonl"
    if not (shared(owner) and path.exists()):
        return {"repo": "", "entries": []}
    latest = {}  # a commit that was retried keeps its place and shows only its last result
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        entry = json.loads(line)
        key = entry["sha"] if entry["kind"] != "vote" and entry["sha"] else n
        was = latest.get(key, {})
        posted = was.get("kind") in ("regression", "rule", "asked", "changed", "followup", "answered")  # a comment is up
        # an answer clears its own question, never a break found on the same commit (an earlier answer's it may)
        cleared = (entry["kind"] == "answered" and was.get("kind") in ("regression", "rule")
                   and "your answer" not in was.get("used", []))
        if not (posted and entry["kind"] in ("quiet", "incomplete") or cleared):
            latest[key] = entry
    entries = list(latest.values())
    for e in entries:
        correct(e)
    return {"repo": os.environ.get("CV_GITHUB_REPO", ""), "entries": entries[-12:]}


def squash(text):
    return " ".join(text.split()).lower()


def correct(entry):
    """The log is history and is never rewritten. An early version called a sentence of a commit message "a written
    rule"; where an entry still says so, say what is wrong with it beside it."""
    heading = "**This breaks a written rule:** "
    said = [t.split("\n", 1)[0][len(heading):] for t in entry["said"] if t.startswith(heading)]
    rules = DATA / "cases" / (entry["sha"] or "-") / "RULES.md"
    written = squash(rules.read_text(encoding="utf-8")) if rules.is_file() else ""
    if any(squash(x) in squash(entry["title"]) and squash(x) not in written for x in said):
        entry["correction"] = ("Correction: that sentence is the commit's own message, not a written rule. The comment "
                               "is shown as it was posted; the agent now words it “does not do what its message says”.")


def history(c):
    """The real commits a vote on this question is judged against, oldest first, as (description, source). An example
    ships its own; a question from the watched repository gets every commit the agent has checked."""
    folder = c["folder"]
    if listed := c["meta"].get("later"):
        return [(x, (folder / ("history" if "sha" in x else "later") / x["file"]).read_text(encoding="utf-8"))
                for x in listed]
    log = DATA / "log.jsonl"
    if folder.parent != DATA / "cases" or not log.exists():
        return []
    shas = dict.fromkeys(e["sha"] for e in map(json.loads, log.read_text(encoding="utf-8").splitlines())
                         if e["kind"] != "vote" and e["sha"])
    found = []
    for sha in [s for s in shas if (DATA / "cases" / s / "app.py").is_file()][-12:]:
        message = (DATA / "cases" / sha / "REQUEST.md").read_text(encoding="utf-8").strip().splitlines() or [sha]
        found.append(({"sha": sha, "commit": textwrap.shorten(message[0], 80, placeholder="…"), "file": sha},
                      (DATA / "cases" / sha / "app.py").read_text(encoding="utf-8")))
    return found


def load_cases(owner=False):
    """Public examples, plus the decisions found in the watched repository."""
    if shared(owner) and (DATA / "cases").is_dir():
        return {**read_cases(sorted((DATA / "cases").iterdir(), key=lambda p: -p.stat().st_mtime)), **examples()}
    return examples()


@functools.lru_cache(maxsize=1)
def examples():  # shipped with the code, so they never change while the server runs
    return read_cases(sorted(EXAMPLES.iterdir()) + sorted((EXAMPLES / "unseen").glob("*")))


def read_cases(folders):
    cases = {}
    for folder in folders:
        if (folder / "recorded.json").exists():
            recorded = json.loads((folder / "recorded.json").read_text(encoding="utf-8"))
            extra = folder / "with_policy.json"  # the same change, judged against a written policy
            defects = recorded.get("defects", [])
            if extra.exists():
                defects = defects + [dict(d, policy=True) for d in json.loads(extra.read_text(encoding="utf-8"))["defects"]]
            recorded["questions"] = recorded["questions"] + defects  # both are playable; defects carry "rule"
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
            cases[folder.name] = {"folder": folder, "case": read_case(folder), "recorded": recorded, "meta": meta}
    return cases


def diff(a, b, a_name="built", b_name="rival"):
    return "".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), a_name, b_name, n=2))


@functools.lru_cache(maxsize=128)
def actions_of(src):
    return sandbox.call("actions", {"src": src})


def driven(c):
    """The delivered module plus the harness the agent wrote for it, if it needed one."""
    return c["case"]["app.py"] + c["recorded"].get("harness", "")


def actions(c):
    """Recorded at discovery time, so the page loads without asking the machines that run code."""
    return c["recorded"].get("actions") or actions_of(driven(c))


def public_case(cid, c):
    saved = c["folder"] / "saved_test.py"
    return {"harness": c["recorded"].get("harness", ""), "saved_test": saved.read_text(encoding="utf-8") if saved.exists() else "",
            "id": cid, "meta": c["meta"], "request": c["case"]["REQUEST.md"], "rules": c["case"]["RULES.md"],
            "actions": actions(c), "seconds": c["recorded"]["seconds"],
            "history": [x for x, _ in history(c)],
            "questions": [{**{k: q[k] for k in ("question", "headline", "built", "rival", "sequence", "bounds")},
                           "rule": q.get("rule"), "policy": q.get("policy", False),
                           # a promise quoted from the commit message is not one of the owner's written rules
                           "from_message": bool(q.get("rule")) and not q.get("policy", False)
                           and squash(q["rule"]) not in squash(c["case"]["RULES.md"]),
                           "recorded": q["trace"][-1]["worlds"],  # shown, and labelled, if the live replay is down
                           "opening": q["trace"][-2:][0]["worlds"],  # shown, and labelled, while the machines wake
                           "diff": diff(driven(c), q["rival_src"])} for q in c["recorded"]["questions"]],
            "discarded": c["recorded"]["discarded"]}


def public_cases(owner):
    found = []
    for cid, c in load_cases(owner).items():
        try:
            found.append(public_case(cid, c))
        except (ValueError, KeyError, IndexError, sandbox.Unavailable) as e:  # one bad case never hides the rest
            print(f"case {cid} not shown:", e)
    return found


def checked_moves(actions, moves):
    """Trust boundary: only declared actions with declared sample values ever reach the code."""
    if not isinstance(moves, list) or len(moves) > MAX_MOVES:
        raise ValueError("too many moves")
    for action, params in moves:
        domain = actions[action]
        if set(params) != set(domain) or any(params[k] not in domain[k] for k in domain):
            raise ValueError("not an allowed move")
    return moves


def paired(moves, built_world, rival_world):
    return [{"action": move, "worlds": [a, b]} for move, a, b in zip([None, *moves], built_world, rival_world)]


def run_both(built_src, rival_src, moves, took=None):
    """The same moves, at the same time, in the two universes. took collects milliseconds per side."""
    def one(args):
        src, side = args
        start = time.perf_counter()
        world = sandbox.call("world", {"src": src, "moves": moves}, side)
        if took is not None:
            took[side] = round((time.perf_counter() - start) * 1000)
        return world

    with ThreadPoolExecutor(2) as pool:
        return paired(moves, *pool.map(one, ((built_src, "a"), (rival_src, "b"))))


def run_each(built_src, rival_src, sequences, extra=()):
    """run_both for several move lists, in one trip to each universe. extra jobs ride along to universe a; returns
    (traces, their results)."""
    def one(args):
        src, side, more = args
        return sandbox.call_many([["world", {"src": src, "moves": m}] for m in sequences] + list(more), side)

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(one, ((built_src, "a", extra), (rival_src, "b", ())))
    return [paired(m, x, y) for m, x, y in zip(sequences, a, b)], a[len(sequences):]


def lookup(body, owner):
    c = load_cases(owner)[body["case"]]
    q = int(body["q"])  # examples() is shared between requests: read it, never change it
    if q < 0:
        raise ValueError("no such question")
    question = c["recorded"]["questions"][q]
    built_src = driven(c)
    moves = checked_moves(actions(c), body.get("moves", question["sequence"]))
    return c, question, built_src, moves


def run(body, owner):
    c, question, built_src, moves = lookup(body, owner)
    rival_src = question["rival_src"]
    if "against" in body:  # what was voted for, beside one of the listed commits
        built_src = (built_src, rival_src)[{"built": 0, "rival": 1}[body["choice"]]]
        rival_src = {x.get("sha") or x["file"]: src for x, src in history(c)}[body["against"]]
    took = {}
    trace = run_both(built_src, rival_src, moves, took)
    return {"trace": trace, "ran": [{"sprite": sandbox.sprite(side), "ms": took[side]} for side in "ab"]}


def slug(text):
    name = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:50] or "decision"
    # engine.weight tells extra tests apart by these endings, so a question's own name must not have them
    return name + "_call" if re.search(r"(^|_)(order\d+|elsewhere)$", name) else name


def find(body, owner):
    """The part of discovery that is plain code, run again now: search for moves on which the two versions differ."""
    started = time.perf_counter()
    c, question, built_src, _ = lookup(body, owner)
    found = sandbox.call("prove", {"app": built_src, "rival": question["rival_src"], "test": c["case"]["test_app.py"]})
    return {**{k: found.get(k) for k in ("sequence", "bounds", "reason")},
            "sprite": sandbox.sprite("a"), "ms": round((time.perf_counter() - started) * 1000)}


def broken_guesses(test, before, after):
    """Traces of the saved test's guesses that the second version breaks and the first one does not."""
    tried = [([list(m) for m in moves], theirs) for moves, theirs, _ in engine.guesses(test)]
    if not tried:
        return []
    traces, _ = run_each(before, after, [moves for moves, _ in tried])
    return [trace for (_, theirs), trace in zip(tried, traces)
            if engine.values(trace[-1]["worlds"][1], theirs) == theirs != engine.values(trace[-1]["worlds"][0], theirs)]


ANSWERED = {"built": "You answered: keep what it did before. So this is a regression.",
            "rival": "You answered: the new behaviour is right. Not a regression.",
            "neither": "You answered: either is fine. I will not ask about this case again."}


def settle(c, question, built_src, body, owner):
    """An answer about a case the agent asked about: it joins the saved test of the call it came from."""
    started, where, choice = time.perf_counter(), c["meta"]["settles"], body["choice"]
    moves = question["sequence"]
    if choice not in ANSWERED or body.get("moves", moves) != moves:
        raise ValueError("the question is about the moves it was asked with: open it again")
    trace = run_both(built_src, question["rival_src"], moves)
    keys = engine.scope(trace)
    if not keys:
        raise ValueError("both versions agree here now, so there is nothing to answer")
    old, new = (engine.values(world, keys) for world in trace[-1]["worlds"])
    said = {"built": (new, old), "rival": (old, new), "neither": None}[choice]
    words = "either is fine" if not said else "you said " + "; ".join(
        f"{k}: {json.dumps(v)}" for k, v in said[1].items())
    path = DATA / "decisions" / where["test"]
    if not path.is_file():
        raise ValueError("that call has since been replaced by a newer one, so there is nothing to add this to")
    test = path.read_text(encoding="utf-8")
    # "the old behaviour" confirms the guess; anything else shows it was wrong wherever this change contradicts it
    # shortcut: guesses dropped here do not come back if the answer is changed; vote the call again to rebuild them
    wrong = [] if choice == "built" else [[x["action"] for x in t[1:]] for t in
                                          broken_guesses(test, built_src, question["rival_src"])]
    dropped = len([g for g in wrong if g != moves])
    with lock:
        code = engine.settle(path.read_text(encoding="utf-8"), moves, said, words, wrong)
        if owner:
            write(path, code)
    filed, url = False, ""
    if owner:
        write(c["folder"] / "meta.json", json.dumps(dict(c["meta"], answered=choice)))
        try:
            filed = connectors.box_save(f"casting-vote-{path.stem}-{int(time.time())}.py.txt", code)
        except RuntimeError as e:  # the answer is already saved; Box is the copy
            print("box upload failed:", e)
        from .agent import comment  # the agent imports this module
        try:
            url = "" if c["meta"].get("answered") == choice else comment(where["sha"], f"**{ANSWERED[choice]}**\n\nAbout: {where['decided']}\n\n`{engine.steps(moves)}`"
                          + (f"\n\nThis change also contradicted {dropped} other guess{'es' * (dropped > 1)} of mine. Dropped: you "
                             "were not asked there, so I no longer assume anything." if dropped else ""), [], dedup=False)  # changed back is news
        except Exception as e:  # saved either way
            print("comment failed:", type(e).__name__, e)
        # in the timeline this replaces the question asked on the commit
        note("regression" if choice == "built" else "answered", where["title"], [ANSWERED[choice]],
             where["sha"][:7], ["your answer", "test extended"] + ["filed in Box"] * bool(filed), url)
    return {"settled": ANSWERED[choice], "test": code, "saved": owner, "filed_in_box": filed, "url": url,
            "dropped": dropped,
            "ran": {"sprite": sandbox.sprite("a"), "ms": round((time.perf_counter() - started) * 1000)}}


def decide(body, owner):
    started = time.perf_counter()
    c, question, built_src, moves = lookup(body, owner)
    if c["meta"].get("settles"):
        return settle(c, question, built_src, body, owner)
    chosen = {"built": 0, "rival": 1}[body["choice"]]
    (trace, *again), (more,) = run_each(built_src, question["rival_src"], [moves, *engine.orderings(moves)], [
        ["elsewhere", {"app": built_src, "rival": question["rival_src"], "sequence": moves}]])
    if trace[-1]["worlds"][0] == trace[-1]["worlds"][1]:
        raise ValueError("both versions agree on these moves, so there is nothing to decide here")
    decision = (f"{question['question']} -> {(question['built'], question['rival'])[chosen]} "
                f"(turned down: {(question['rival'], question['built'])[chosen]})")
    code = engine.test_file(engine.make_test(slug(question["question"]), decision, trace, chosen, again, **more),
                            c["recorded"].get("harness", ""))
    sources = (built_src, question["rival_src"])
    changes = history(c)
    other = ("rival", "built")[chosen]
    jobs = [["tests", {"src": s, "test": t}] for s, t in
            ((sources[0], code), (sources[1], code), (sources[chosen], c["case"]["test_app.py"]))]
    built_f, rival_f, original, *judged_later = judged(jobs, [src for _, src in changes], code, moves)
    results = {"built": built_f, "rival": rival_f}
    keys = engine.scope(trace)

    def shown(world):
        return [[k, [world["status"], world["value"]] if k == engine.ANSWER else world["state"].get(k)] for k in keys]

    later, before = [], c["case"].get("before.py") or built_src
    for (x, src), (failures, world, suite) in zip(changes, judged_later):
        verdict = engine.verdict(failures)
        real = "sha" in x  # a real commit is shown against the one before it, an invented change against today's code
        later.append({**x, "verdict": verdict, "passed": not suite, "got": shown(world[-1]) if world else [],
                      "moves": None if verdict == "ok" else engine.broken_moves(failures, moves),
                      "diff": diff(before, src, "before", x["file"]) if real else diff(built_src, src, "today", x["file"])})
        before = src
    live = c["folder"].parent == DATA / "cases"  # never the samples: only the owner's own changes are remembered
    problem = ""
    if original:
        problem = "your existing tests fail on the version you chose"
    elif engine.verdict(results[body["choice"]]) != "ok" or engine.verdict(results[other]) != "reversed":
        problem = "the new test does not tell the two versions apart"
    elif run_both(built_src, question["rival_src"], moves) != trace:
        problem = "running the same moves again gave a different result"
    saved, filed, replaced = owner and live and not problem, False, []
    if saved:
        # one file per question and example: two questions that start alike, or two examples, never share one
        example = hashlib.sha256(json.dumps([question["question"], moves]).encode()).hexdigest()[:8]
        path, replaced = remember(f"test_{body['case']}_{slug(question['question'])}_{example}.py", code,
                                  sources[chosen], sources[1 - chosen])
        try:
            filed = connectors.box_save(f"casting-vote-{path.stem}-{int(time.time())}.py.txt", code)
        except RuntimeError as e:  # the decision is already saved; Box is the copy
            print("box upload failed:", e)
        note("vote", question["question"], [(question["built"], question["rival"])[chosen],
                                            *("Replaces your earlier call: " + r for r in replaced)], body["case"],
             ["test written"] + ["filed in Box"] * bool(filed))
    kept = shown(trace[-1]["worlds"][chosen])
    return {"test": code, "results": results, "original_failures": original, "later": later, "saved": saved,
            "filed_in_box": filed, "live": live, "problem": problem, "kept": kept, "replaced": replaced,
            "situations": 1 + len(more["others"]) + len(more["busy"]),
            "ran": {"sprite": sandbox.sprite("a"), "ms": round((time.perf_counter() - started) * 1000)}}


MAX_ANSWERS = 5


def follow(body, owner):
    """After a vote: the next situation the owner has not been asked about, and every commit judged by a test of
    exactly the answers so far. Nothing is saved."""
    started = time.perf_counter()
    c, question, built_src, moves = lookup(body, owner)
    chosen = {"built": 0, "rival": 1}[body["choice"]]
    more = body.get("more", [])
    if not isinstance(more, list) or len(more) >= MAX_ANSWERS:
        raise ValueError("too many answers")
    asked = [moves, *(checked_moves(actions(c), x["moves"]) for x in more)]
    if len(moves) > 10 or any(len(m) > len(moves) + 3 for m in asked):  # the search replays them hundreds of times
        raise ValueError("too many moves to ask about")
    sources = [built_src, question["rival_src"], *(src for _, src in history(c))]
    found = sandbox.call("ask", {"sources": sources, "base": moves, "asked": asked})
    first = found["answered"][0]
    picks = [first["of"][chosen], *(x["pick"] for x in more)]
    answers = []
    for n, (situation, pick) in enumerate(zip(found["answered"], picks)):
        worlds = situation["worlds"]
        if type(pick) is not int or not 0 <= pick < len(worlds):
            raise ValueError("not one of the answers")
        # the first answer speaks only about what the two readings disagreed on; a later one about every difference
        between = [worlds[first["of"][0]], worlds[first["of"][1]]] if n == 0 else worlds
        keys = sorted({k for a in between for b in between for k in engine.scope([{"worlds": [a, b]}])})
        if not keys:
            raise ValueError("every version does the same here, so there is nothing to answer")
        values = {k: [worlds[pick]["status"], worlds[pick]["value"]] if k == engine.ANSWER else
                  worlds[pick]["state"].get(k) for k in keys}
        answers.append((situation["moves"], keys, values))
    code = engine.said_test(answers, c["recorded"].get("harness", ""))
    failed = sandbox.call_many([["tests", {"src": src, "test": code}] for src in sources[2:]])
    return {"test": code, "verdicts": [engine.verdict(f) for f in failed], "next": found["next"], "answered": found["answered"],
            "tried": found["tried"],
            "ran": {"sprite": sandbox.sprite("a"), "ms": round((time.perf_counter() - started) * 1000)}}


SPLITS, splitting = {}, threading.Lock()  # one search at a time, and one per set of commits: it always ends the same way


def split(body, owner):
    """Search for the short evening on which an example's commits do the most different things. Shipped examples
    only: their commits never change, so a visitor can cause one search and no more."""
    sources = [src for _, src in history(examples()[body["case"]])]
    if len(sources) < 3:
        raise ValueError("there are no commits here to tell apart")
    key, fresh = tuple(sources), False
    if key not in SPLITS:
        with splitting:  # whoever arrives meanwhile waits for this one
            if key not in SPLITS:
                started, fresh = time.perf_counter(), True
                found = sandbox.call("split", {"sources": sources})
                SPLITS[key] = dict(found, sprite=sandbox.sprite("a"), at=time.time(),
                                   ms=round((time.perf_counter() - started) * 1000))
    return dict(SPLITS[key], fresh=fresh)


def own(body, owner):
    """The visitor's own moves: what each listed commit does with them and, once they say which is right, a test of
    that call run on every commit. Nothing is saved."""
    c, _, _, moves = lookup(body, owner)
    sources = [src for _, src in history(c)]
    if not sources or not 0 < len(moves) <= 10:
        raise ValueError("make between 1 and 10 moves, on an example that has commits to judge")
    outcomes, of, paths = [], [], []
    for trace in sandbox.call_many([["world", {"src": src, "moves": moves}] for src in sources]):
        if trace[-1] not in outcomes:
            outcomes.append(trace[-1])
            paths.append(trace)  # how the first commit that ends here got there
        of.append(outcomes.index(trace[-1]))
    result, pick = {"outcomes": outcomes, "of": of, "paths": paths}, body.get("pick")
    if pick is not None:
        if type(pick) is not int or not 0 <= pick < len(outcomes) or len(outcomes) < 2:
            raise ValueError("not one of the outcomes")
        keys = sorted({k for a in outcomes for b in outcomes for k in engine.scope([{"worlds": [a, b]}])})
        code = engine.said_test([(moves, keys, engine.values(outcomes[pick], keys))], c["recorded"].get("harness", ""))
        failed = sandbox.call_many([["tests", {"src": src, "test": code}] for src in sources])
        result.update(test=code, verdicts=[engine.verdict(f) for f in failed])
    return result


def judged(jobs, sources, code, moves):
    """Run the jobs, then the new test and the example moves on each later version, in one trip. A version that will
    not even load must not take the vote down with it: then each is asked for alone."""
    repo_tests = jobs[2][1]["test"]
    pair = lambda src: [["tests", {"src": src, "test": code}], ["world", {"src": src, "moves": moves}],
                        ["tests", {"src": src, "test": repo_tests}]]
    try:
        done = sandbox.call_many(jobs + [job for src in sources for job in pair(src)])
        each = [done[i:i + 3] for i in range(len(jobs), len(done), 3)]
    except ValueError:
        done, each = sandbox.call_many(jobs), []
        for src in sources:
            try:
                each.append(sandbox.call_many(pair(src)))
            except ValueError as e:
                broken = [f"suite: {type(e).__name__}: {e}"]
                each.append([broken, None, broken])
    return done[:len(jobs)] + each


def remember(name, code, chosen_src, other_src):
    """Keep the decision beside the ones already made. An older one is set aside only if this vote answered the same
    point the other way: the version turned down now stays closer to it than the one chosen. A version that simply has
    not adopted the older call scores the same on both sides, so that call stays. Returns (file, calls replaced)."""
    with lock:
        folder = DATA / "decisions"
        folder.mkdir(parents=True, exist_ok=True)
        replaced = []
        if (folder / name).is_file():  # same name, same example: voted again the same way, the later answers stay
            old = (folder / name).read_text(encoding="utf-8")
            if engine.decided(old).startswith(engine.decided(code) + " Asked later, "):
                code = old
        for old in sorted(folder.glob("test_*.py")):
            test = old.read_text(encoding="utf-8")
            if test == code:
                continue
            chosen, other = map(engine.weight, sandbox.call_many(
                [["tests", {"src": src, "test": test}] for src in (chosen_src, other_src)]))
            if old.name == name or (None not in (chosen, other) and chosen > other):
                replaced.append(engine.decided(test))
                old.replace(old.with_name(f"{old.stem}.{time.time_ns()}.superseded"))  # kept, never overwritten
        write(folder / name, code)
        return folder / name, replaced


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def owner(self):
        token = os.environ.get("CV_OWNER_TOKEN", "")
        given = self.headers.get("x-owner-token", "").encode()
        return bool(token) and secrets.compare_digest(given, token.encode())

    def send(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        packed = len(data) > 2000 and "gzip" in self.headers.get("accept-encoding", "")  # a phone gets 20 KB, not 100
        if packed:
            data = gzip.compress(data, 5)
        self.send_response(status)
        if packed:
            self.send_header("content-encoding", "gzip")
        for k, v in (("content-type", kind + "; charset=utf-8"), ("content-length", str(len(data))),
                     ("x-content-type-options", "nosniff"), ("cache-control", "no-store"),
                     ("content-security-policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                 "script-src 'self' 'unsafe-inline'; img-src 'self' data:")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0]  # ?case=... links come from the agent's commit comments
        if path in ("/", "/index.html"):
            return self.send(200, (STATIC / "index.html").read_bytes(), "text/html")
        if path == "/api/cases":
            return self.send(200, public_cases(self.owner()))
        if path == "/api/log":
            return self.send(200, timeline(self.owner()))
        self.send(404, {"error": "not found"})

    def do_POST(self):
        try:
            length = int(self.headers.get("content-length", 0))
            if not 0 < length <= MAX_BODY:
                return self.send(413, {"error": "request too large"})
            body = json.loads(self.rfile.read(length))
            handler = {"/api/run": run, "/api/decide": decide, "/api/find": find,
                       "/api/ask": follow, "/api/own": own, "/api/split": split}.get(self.path)
            if not handler:
                return self.send(404, {"error": "not found"})
            queues = handler is split  # on its own lock: waiting there must not hold one of the voters' turns
            if not queues and not busy.acquire(timeout=15):
                return self.send(503, {"error": "busy with other visitors, try again in a moment"})
            try:
                result = handler(body, self.owner())
            finally:
                if not queues:
                    busy.release()
            self.send(200, result)
        except (ValueError, KeyError, TypeError, IndexError, RecursionError) as e:
            self.send(400, {"error": str(e)})
        except sandbox.Unavailable as e:
            print(e)
            self.send(503, {"error": "the replay machines are unavailable right now"})


def serve(port=8080):
    print(f"Casting Vote on http://localhost:{port}")
    sandbox.Server(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    serve(int(os.environ.get("PORT", 8080)))
