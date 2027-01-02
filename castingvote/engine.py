"""The deterministic half: the model only proposes a rival; this file proves (or fails to prove) a difference."""
import ast, itertools, json, random, re, sqlite3, sys, types, unittest

ALLOWED_IMPORTS = {"sqlite3", "json", "math", "re", "datetime", "collections", "itertools", "functools",
                   "heapq", "bisect", "dataclasses", "enum", "typing", "string", "operator"}
BANNED_NAMES = {"open", "exec", "eval", "compile", "__import__", "input", "globals", "vars", "breakpoint",
                "getattr", "setattr", "delattr"}


def check_source(src):
    """Model-written code is untrusted. This is a cheap first fence; the Sprite with no network is the real one."""
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            bad = [n for n in names if n.split(".")[0] not in ALLOWED_IMPORTS]
            if bad:
                raise ValueError(f"import not allowed: {bad[0]}")
        if isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            raise ValueError(f"name not allowed: {node.id}")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise ValueError("dunder access not allowed")


def load(src, name="app"):
    check_source(src)
    mod = types.ModuleType(name)
    exec(compile(src, name + ".py", "exec"), mod.__dict__)
    return mod


def connect(blob=None):
    db = sqlite3.connect(":memory:", isolation_level=None)
    if blob:
        db.deserialize(blob)
    return db


def jsonable(v):
    return json.loads(json.dumps(v))


def apply(mod, db, action, params):
    try:
        return "ok", jsonable(getattr(mod, action)(db, **params))
    except ValueError:
        return "rejected", None
    except Exception as e:  # a crash is an observable outcome too
        return "crashed", type(e).__name__


def moves(actions):
    for name, params in actions.items():
        for values in itertools.product(*params.values()):
            yield name, dict(zip(params, values))


def rows(db, table):
    try:  # row ids are state too: code can read them
        return tuple(db.execute(f'select rowid, * from "{table}"').fetchall())
    except sqlite3.OperationalError:  # a table without row ids
        return tuple(db.execute(f'select * from "{table}"').fetchall())


def state(db):
    tables = [r[0] for r in db.execute("select name from sqlite_master where type='table' order by name")]
    return tuple((t, rows(db, t)) for t in tables)


def step(mods, dbs, action, params):
    """Run one move in both worlds; return what a person would see in each."""
    out = []
    for mod, db in zip(mods, dbs):
        status, value = apply(mod, db, action, params)
        out.append({"status": status, "value": value, "state": jsonable(mod.observe(db))})
    return out


def replay(mods, sequence):
    dbs = [connect(), connect()]
    for mod, db in zip(mods, dbs):
        mod.setup(db)
    trace = [{"action": None, "worlds": [{"status": "ok", "value": None, "state": jsonable(m.observe(d))}
                                         for m, d in zip(mods, dbs)]}]
    for action, params in sequence:
        trace.append({"action": [action, params], "worlds": step(mods, dbs, action, params)})
    return trace


def find_difference(a, b, max_depth=8, max_states=20000, walks=3000, walk_len=30, seed=0, check=5000):
    """search(), then an independent second pass: replay every shorter sequence from a fresh start, without the
    search's shortcuts. Only then may bounds say "shortest" (when there are at most `check` such sequences)."""
    sequence, bounds = search(a, b, max_depth, max_states, walks, walk_len, seed)
    if sequence is None:
        return sequence, bounds
    all_moves = list(moves(a.ACTIONS))
    bounds["shortest"] = sum(len(all_moves) ** n for n in range(1, len(sequence))) <= check
    if bounds["shortest"]:
        for n in range(1, len(sequence)):
            for shorter in itertools.product(all_moves, repeat=n):
                if differs((a, b), list(shorter)):
                    return list(shorter), bounds
    return sequence, bounds


def search(a, b, max_depth, max_states, walks, walk_len, seed):
    """Breadth-first over move sequences, skipping states already visited.
    Past max_states it switches to seeded random walks. Returns (sequence or None, bounds)."""
    mods, all_moves = (a, b), list(moves(a.ACTIONS))
    dbs = [connect(), connect()]
    for mod, db in zip(mods, dbs):
        mod.setup(db)
    bounds = {"states": 1, "depth": 0, "exhaustive": True, "walks": 0}
    if jsonable(a.observe(dbs[0])) != jsonable(b.observe(dbs[1])):
        return [], bounds
    frontier = [(dbs[0].serialize(), dbs[1].serialize(), [])]
    seen = {(state(dbs[0]), state(dbs[1]))}
    for depth in range(1, max_depth + 1):
        next_frontier = []
        for blob_a, blob_b, seq in frontier:
            for action, params in all_moves:
                dbs = [connect(blob_a), connect(blob_b)]
                wa, wb = step(mods, dbs, action, params)
                if wa != wb:
                    bounds["depth"] = depth
                    return seq + [(action, params)], bounds
                key = (state(dbs[0]), state(dbs[1]))
                if key not in seen:
                    seen.add(key)
                    next_frontier.append((dbs[0].serialize(), dbs[1].serialize(), seq + [(action, params)]))
            if len(seen) >= max_states:
                break
        bounds.update(states=len(seen), depth=depth)
        if len(seen) >= max_states:
            bounds.update(depth=depth - 1, exhaustive=False)
            break
        if not next_frontier:  # every reachable state has been visited
            return None, dict(bounds, closed=True)
        frontier = next_frontier
    else:
        bounds["exhaustive"] = True
    rng = random.Random(seed)
    for _ in range(walks):
        dbs, seq = [connect(), connect()], []
        for mod, db in zip(mods, dbs):
            mod.setup(db)
        for _ in range(walk_len):
            action, params = rng.choice(all_moves)
            seq.append((action, params))
            wa, wb = step(mods, dbs, action, params)
            if wa != wb:
                return shrink(mods, seq), dict(bounds, walks=_ + 1)
    return None, dict(bounds, walks=walks)


def differs(mods, seq):
    last = replay(mods, seq)[-1]["worlds"]
    return last[0] != last[1]


def shrink(mods, seq):
    """Drop moves while the two worlds still end up different."""
    i = 0
    while i < len(seq):
        shorter = seq[:i] + seq[i + 1:]
        if differs(mods, shorter):
            seq, i = shorter, 0
        else:
            i += 1
    return seq


def elsewhere(a, b, sequence, limit=6, max_states=300, max_found=30):  # 10x larger found no more, 3x slower
    """Other situations where the two readings still disagree, so a choice is checked in more than the one example.
    First minimal ones (every move is needed), then busy ones: a minimal one with something else already there.
    Each pick is the one that brings the most moves and values not yet covered. Returns (minimal, busy) move lists."""
    mods, all_moves = (a, b), list(moves(a.ACTIONS))
    dbs = [connect(), connect()]
    for mod, db in zip(mods, dbs):
        mod.setup(db)
    frontier, seen, found = [(dbs[0].serialize(), dbs[1].serialize(), [])], {(state(dbs[0]), state(dbs[1]))}, []
    for _ in range(min(len(sequence) + 1, 6)):
        next_frontier = []
        for blob_a, blob_b, seq in frontier:
            for move in all_moves:
                dbs = [connect(blob_a), connect(blob_b)]
                wa, wb = step(mods, dbs, *move)
                if wa != wb:
                    found.append(seq + [move])
                elif len(seen) < max_states and (key := (state(dbs[0]), state(dbs[1]))) not in seen:
                    seen.add(key)
                    next_frontier.append((dbs[0].serialize(), dbs[1].serialize(), seq + [move]))
            if len(found) >= max_found:
                break
        frontier = next_frontier
        if len(found) >= max_found:
            break

    def tokens(seq):
        return {json.dumps(m) for m in seq} | {"shape " + " ".join(m[0] for m in seq)}

    def pick(candidates, covered):
        chosen = []
        while candidates and len(chosen) < limit:
            best = max(candidates, key=lambda s: (len(tokens(s) - covered), -len(s)))
            candidates.remove(best)
            covered |= tokens(best)
            chosen.append(best)
        return chosen

    def unique(sequences, taken):
        out = []
        for s in sequences:
            if s not in taken and s not in out:
                out.append(s)
        return out

    sequence = [tuple(m) for m in sequence]
    minimal = pick(unique((shrink(mods, s) for s in found), [sequence]), tokens(sequence))
    busy = [s for core in [sequence, *minimal] for move in all_moves if move not in core
            for s in ([move, *core], [*core[:-1], move, core[-1]]) if differs(mods, s)]
    return minimal, pick(unique(busy, [sequence, *minimal]), set().union(*map(tokens, [sequence, *minimal])))


def outcome(mod, sequence):
    """What a person sees after the last of these moves."""
    db = connect()
    mod.setup(db)
    status, value = "ok", None
    for action, params in sequence:
        status, value = apply(mod, db, action, params)
    return {"status": status, "value": value, "state": jsonable(mod.observe(db))}


def widest_split(mods, max_len=5, max_moves=60000):
    """The shortest evening on which these versions do the most different things. Covers every sequence of up to
    max_len moves: two that leave every version in the same state behave alike from then on, so one is enough.
    Moves are undone with savepoints. shortcut: code that commits by itself would break that; deserialize then."""
    all_moves = list(moves(mods[0].ACTIONS))
    dbs = [connect() for _ in mods]
    for mod, db in zip(mods, dbs):
        mod.setup(db)
    seen, path, best, tried, complete = {}, [], [1, None], 0, True

    def walk(left):
        nonlocal tried, complete
        for move in all_moves:
            if tried >= max_moves:
                complete = False
                return
            tried += 1
            for db in dbs:
                db.execute("savepoint cv")
            path.append(move)
            shown = len({json.dumps(world, sort_keys=True) for world in step(mods, dbs, *move)})
            if shown > best[0] or (best[1] and shown == best[0] and len(path) < len(best[1])):
                best[:] = shown, list(path)
            if left > 1:
                key = tuple(state(db) for db in dbs)
                if seen.get(key, 0) < left - 1:
                    seen[key] = left - 1
                    walk(left - 1)
            path.pop()
            for db in dbs:
                db.execute("rollback to cv")
                db.execute("release cv")

    walk(max_len)
    return {"moves": best[1], "outcomes": best[0], "tried": tried, "complete": complete, "max_len": max_len,
            "covers": sum(len(all_moves) ** n for n in range(1, max_len + 1))}


def next_question(mods, base, asked, max_len=None):
    """One answer is about one situation. Find the closest other one, something happening first and then the same
    moves again, where versions that behaved alike in every answered situation (asked) part ways. Closest means fewest
    moves in front, and new names before ones already in the question. Returns (moves or None, situations tried)."""
    def seen(mod, sequence):
        return json.dumps(outcome(mod, sequence), sort_keys=True)

    alike = {}
    for mod in mods:
        alike.setdefault(tuple(seen(mod, s) for s in asked), []).append(mod)
    groups = [group for group in alike.values() if len(group) > 1]
    if not groups:
        return None, 0
    used = {v for _, params in base for v in params.values() if isinstance(v, str)}
    all_moves, tried = list(moves(mods[0].ACTIONS)), 0
    max_len = max_len or (3 if len(asked) == 1 else 2)  # after an answer the visitor is waiting on screen
    for n in range(1, max_len + 1):
        for first in sorted(itertools.product(all_moves, repeat=n),
                            key=lambda p: sum(v in used for _, params in p for v in params.values())):
            sequence = [*(list(m) for m in first), *base]
            tried += 1
            if any(len({seen(mod, sequence) for mod in group}) > 1 for group in groups):
                return sequence, tried
    return None, tried


def said_test(answers, harness=""):
    """A test of exactly what the owner answered, and of nothing they were not asked. answers: (moves, keys, values),
    one per situation."""
    lines = ["def look(moves, keys):",
             "    db, answer = fresh(), None",
             "    for action, params in moves:",
             "        answer = step(db, action, **params)",
             "    now = seen(db)",
             f"    return {{k: answer if k == {ANSWER!r} else now.get(k) for k in keys}}"]
    for n, (moved, keys, values) in enumerate(answers, 1):
        lines += ["", "", f"def test_kept_you_said_{n}():",
                  f"    assert look({[(a, p) for a, p in moved]!r}, {keys!r}) == {values!r}"]
    return test_file("\n".join(lines) + "\n", harness)


SAID_HEAD = "# What you answered when a change did something else: (moves, what you turned down, what you chose)"
SAID = SAID_HEAD + '''
SAID = [
]


def heard(moves, keys):
    db, answer = fresh(), None
    for action, params in moves:
        answer = step(db, action, **params)
    now = seen(db)
    return {k: answer if k == ''' + "ANSWER" + ''' else now.get(k) for k in keys}


def test_kept_you_said():
    for moves, theirs, _ in SAID:
        assert heard(moves, theirs) != theirs, moves


def test_review_you_said():
    for moves, _, mine in SAID:
        assert heard(moves, mine) == mine, moves
'''


def listed(test, name):
    """The entries of one `NAME = [...]` list in a saved test, one to a line as it is written."""
    block = re.search(rf"^{name} = \[\n(.*?)^\]$", test, re.M | re.S)
    return [ast.literal_eval(line.strip().rstrip(",")) for line in block[1].splitlines()] if block else []


def guesses(test):
    """The situations a saved test only assumes: (moves, what was turned down, what was chosen or both kept)."""
    return listed(test, "ELSEWHERE") + listed(test, "BUSY")


def voted(test):
    """The moves the owner was shown when they voted."""
    line = re.search(r"^MOVES = (.*)$", test, re.M)
    return [(a, p) for a, p in ast.literal_eval(line[1])] if line else []


def answered(test, moves):
    """The invariant: a case the owner has spoken about is judged only by what they said. It is never asked again,
    never answered over, and a model's reading of it counts for nothing while their own answer holds."""
    moves = [(a, p) for a, p in moves]
    said = [voted(test), *([(a, p) for a, p in entry[0]] for entry in listed(test, "SAID"))]
    return moves in said or f"# Asked later, after {steps(moves)}:" in test  # the note covers "either is fine"


def steps(moves):
    return ", ".join(f"{a}({', '.join(f'{k}={v!r}' for k, v in p.items())})" for a, p in moves)


def noted(test, note):
    """Put a note beside the decision, where decided() reads it."""
    return re.sub(r"^( *# You decided: .*)$", lambda m: f"{m[1]}\n    # Asked later, {note}", test, count=1, flags=re.M)


def settle(test, moves, said, note, wrong=()):
    """Record what the owner answered about one situation they had not been asked about. said: (turned down, chose), or
    None for "either is fine". Either way the guess about that situation goes: only their own words judge it now.
    wrong: other situations whose guess that answer showed to be mistaken. They go too, without becoming answers."""
    moves = [(a, p) for a, p in moves]
    if moves == voted(test):  # both answers at once would reject every version
        raise ValueError("you answered this case when you voted; to change that answer, vote on it again")
    wrong = [[(a, p) for a, p in other] for other in wrong]
    about = f"after {steps(moves)}:"
    out, inside = [], ""
    for line in test.split("\n"):
        if line.endswith(" = ["):
            inside = line[:-4]
        elif line == "]":
            inside = ""
        elif inside in ("ELSEWHERE", "BUSY", "SAID"):
            entry = ast.literal_eval(line.strip().rstrip(","))[0]
            if entry == moves or inside != "SAID" and entry in wrong:
                continue
        if not line.strip().startswith(f"# Asked later, {about}"):
            out.append(line)
    test = "\n".join(out).rstrip("\n") + "\n"
    if said:
        if SAID_HEAD not in test:
            test += "\n\n" + SAID.replace("== ANSWER", f"== {ANSWER!r}")
        test = test.replace("SAID = [\n", f"SAID = [\n    {(moves, *said)!r},\n", 1)
    return noted(test, f"{about} {note}")


def core(test):
    """A saved test without its guesses: only what the owner was actually asked."""
    head, mark, said = test.partition("\n" + SAID_HEAD)
    return head.split("\n# The same disagreement")[0] + mark + said


def values(world, keys):
    """What one version shows of the things a choice is about."""
    return {k: [world["status"], world["value"]] if k == ANSWER else world["state"].get(k) for k in keys}


def run_tests(app_mod, test_src):
    """Run plain test_* functions with `import app` bound to app_mod. Returns failures, one "name: Type: message" each.
    A suite that runs nothing is a failure: it shows nothing about either version."""
    previous = sys.modules.get("app")
    sys.modules["app"] = app_mod
    failures, ran = [], 0
    try:
        ns = {"__name__": "test_app"}
        exec(compile(test_src, "test_app.py", "exec"), ns)
        for name, fn in list(ns.items()):
            if name.startswith("test_") and callable(fn):
                ran += 1
                try:
                    fn()
                except Exception as e:
                    failures.append(f"{name}: {type(e).__name__}: {e}")
            elif isinstance(fn, type) and issubclass(fn, unittest.TestCase):
                result = unittest.TestResult()
                unittest.defaultTestLoader.loadTestsFromTestCase(fn).run(result)
                ran += result.testsRun - len(result.skipped)
                failures += [f"{t.id()}: {err.strip().splitlines()[-1]}" for t, err in result.failures + result.errors]
        if not ran:
            failures.append("suite: NoTests: no test ran")
    except Exception as e:  # the suite itself would not load against this version
        failures.append(f"suite: {type(e).__name__}: {e}")
    finally:
        if previous is None:
            sys.modules.pop("app", None)
        else:
            sys.modules["app"] = previous
    return failures


TEST_HEADER = '''import json, sqlite3
import app


def fresh():
    db = sqlite3.connect(":memory:", isolation_level=None)
    app.setup(db)
    return db


def step(db, action, **params):
    try:
        return ["ok", json.loads(json.dumps(getattr(app, action)(db, **params)))]
    except ValueError:
        return ["rejected", None]
    except Exception as e:
        return ["crashed", type(e).__name__]


def seen(db):
    return json.loads(json.dumps(app.observe(db)))
'''


def orderings(sequence, limit=5):
    """The same moves in other orders. They pin the choice harder than the one example that revealed it."""
    found = []
    for perm in itertools.permutations(sequence[:5]):
        perm = list(perm) + sequence[5:]
        if perm != sequence and perm not in found:
            found.append(perm)
            if len(found) == limit:
                break
    return found


def test_file(body, harness=""):
    """A self-contained test module; the harness travels inside it, so it runs against any later version of app.py."""
    carried = f"\nHARNESS = {harness!r}\nexec(compile(HARNESS, 'harness', 'exec'), app.__dict__)\n" if harness else ""
    return TEST_HEADER + carried + "\n\n" + body


def make_test(name, decision, trace, chosen, reorderings=(), others=(), busy=()):
    """Executable memory of a choice, limited to what the two readings disagreed about at the end of the example
    (the answer to the last move and/or some things observe() shows). Three outcomes: what you chose passes,
    exactly what you turned down fails test_kept_*, anything else fails only test_review_*. reorderings are traces
    of the same moves in other orders; a difference there is for review, not proof the call was undone. others and
    busy are traces of further situations where the two readings disagree (see elsewhere). Exactly what you turned
    down is a reversal in any of them. A busy one has something extra in it, which may belong to a different question,
    so there only something both readings keep going missing is worth a look."""
    mine, theirs = (trace[-1]["worlds"][side] for side in (chosen, 1 - chosen))
    keys = scope(trace)
    moved = [t["action"] for t in trace[1:]]

    mine_of = lambda world: values(world, keys)
    lines = [f"MOVES = {[(a, p) for a, p in moved]!r}", "", "",
             "def outcome(moves):",
             "    db, answer = fresh(), None",
             "    for action, params in moves:",
             "        answer = step(db, action, **params)",
             "    now = seen(db)",
             "    return {" + ", ".join(f"{k!r}: answer" if k == ANSWER else f"{k!r}: now.get({k!r})" for k in keys) + "}",
             "", "",
             f"def test_kept_{name}():",
             f"    # You decided: {' '.join(decision.split())}",
             "    # Fails only if exactly what you turned down comes back.",
             f"    assert outcome(MOVES) != {mine_of(theirs)!r}",
             "", "",
             f"def test_review_{name}():",
             "    # Fails when the result is neither what you chose nor what you turned down.",
             f"    assert outcome(MOVES) == {mine_of(mine)!r}"]
    for n, again in enumerate(reorderings, 2):
        lines += ["", "", f"def test_review_{name}_order{n}():",
                  f"    assert outcome({[t['action'] for t in again[1:]]!r}) == {mine_of(again[-1]['worlds'][chosen])!r}"]
    def situation(other):
        keys = scope(other)
        return ([tuple(t["action"]) for t in other[1:]],
                values(other[-1]["worlds"][1 - chosen], keys), values(other[-1]["worlds"][chosen], keys))

    def agreed(theirs, mine):
        """List entries both readings show, as often as both show them."""
        return {k: both for k, v in mine.items() if k != ANSWER and isinstance(v, list) and isinstance(theirs[k], list)
                and (both := [x for i, x in enumerate(v) if v[:i + 1].count(x) <= theirs[k].count(x)])}

    cases = [situation(other) for other in others]
    crowded = [(moves, theirs, agreed(theirs, mine)) for moves, theirs, mine in map(situation, busy)]
    if cases or crowded:
        lines += ["", "", "# The same disagreement in other situations: (moves, what you turned down, what you chose)",
                  "# My guess that you meant the same there. You were not asked: a change that breaks one is asked about.",
                  "ELSEWHERE = [", *(f"    {case!r}," for case in cases), "]",
                  "# With something else going on: (moves, what you turned down, what both versions kept)",
                  "BUSY = [", *(f"    {case!r}," for case in crowded), "]",
                  "", "",
                  "def look(moves, keys):",
                  "    db, answer = fresh(), None",
                  "    for action, params in moves:",
                  "        answer = step(db, action, **params)",
                  "    now = seen(db)",
                  f"    return {{k: answer if k == {ANSWER!r} else now.get(k) for k in keys}}",
                  "", "",
                  f"def test_kept_{name}_elsewhere():",
                  "    for moves, theirs, _ in ELSEWHERE + BUSY:",
                  "        assert look(moves, theirs) != theirs, moves",
                  "", "",
                  f"def test_review_{name}_elsewhere():",
                  "    for moves, theirs, mine in ELSEWHERE:",
                  "        assert look(moves, mine) == mine, moves",
                  "    for moves, theirs, both in BUSY:",
                  "        now = look(moves, both)",
                  "        for key, items in both.items():",
                  "            assert isinstance(now[key], list) and all(now[key].count(i) >= items.count(i) for i in items), moves"]
    return "\n".join(lines) + "\n"


def broken_moves(failures, moves):
    """The moves a failing saved test broke on, so a person can watch them. Its own example first, then the others
    it tried, which name their moves in the failure; None when it says neither."""
    found = [f.split(": AssertionError: ", 1) for f in failures]
    for kind in ("test_kept_", "test_review_"):
        named = [part for part in found if part[0].startswith(kind) and not re.search(r"_order\d+$", part[0])]
        for part in sorted(named, key=lambda p: p[0].endswith("_elsewhere")):
            if not part[0].endswith(("_elsewhere", "_you_said")):
                return moves
            if len(part) == 2 and part[1].startswith("["):
                return [list(move) for move in ast.literal_eval(part[1])]
    return None


ANSWER = "the answer to the last move"


def scope(trace):
    """What the two versions disagree about at the end of the example. A saved choice speaks about nothing else."""
    a, b = trace[-1]["worlds"]
    keys = [k for k in a["state"] if a["state"][k] != b["state"].get(k)]
    return keys + [ANSWER] * ([a["status"], a["value"]] != [b["status"], b["value"]])


def weight(failures):
    """How far a result is from a saved call, on the example its owner actually judged: 0 it holds, 1 something else,
    2 exactly what was turned down, None the test did not run. Reordered and other situations are left out: nobody
    was shown them, and they can carry behaviour that belongs to a different question."""
    seen = [f for f in failures if not re.match(r"test_\w*_(order\d+|elsewhere):", f)]
    return {"ok": 0, "changed": 1, "reversed": 2}.get(verdict(seen))


def decided(test):
    """The call a saved test keeps, in words, with what was answered about it since."""
    first = test.split("# You decided: ", 1)[-1].split("\n", 1)[0]
    return first + "".join(" Asked later, " + note for note in re.findall(r"# Asked later, (.*)", test))


def carried(test):
    """The harness a saved test carries for a module that cannot drive itself, or ""."""
    line = next((line for line in test.splitlines() if line.startswith("HARNESS = ")), "")
    return ast.literal_eval(line[len("HARNESS = "):]) if line else ""


def verdict(failures):
    """What the failures of a saved decision mean: "ok", "reversed", "changed" (worth a look) or "error"."""
    found = [f.split(": ", 2) for f in failures]
    if any(f[1] == "AssertionError" and "test_kept_" in f[0] for f in found):
        return "reversed"
    if any(f[1] != "AssertionError" for f in found):
        return "error"
    return "changed" if found else "ok"
