"""The deterministic half: the model only proposes a rival; this file proves (or fails to prove) a difference."""
import ast, itertools, json, random, sqlite3, sys, types, unittest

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


def state(db):
    tables = [r[0] for r in db.execute("select name from sqlite_master where type='table' order by name")]
    return tuple((t, tuple(db.execute(f'select * from "{t}"').fetchall())) for t in tables)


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


def find_difference(a, b, max_depth=8, max_states=20000, walks=3000, walk_len=30, seed=0):
    """Breadth-first over every move sequence, so the first difference found is a shortest one.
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


def run_tests(app_mod, test_src):
    """Run plain test_* functions with `import app` bound to app_mod. Returns failures."""
    previous = sys.modules.get("app")
    sys.modules["app"] = app_mod
    failures = []
    try:
        ns = {"__name__": "test_app"}
        exec(compile(test_src, "test_app.py", "exec"), ns)
        for name, fn in list(ns.items()):
            if name.startswith("test_") and callable(fn):
                try:
                    fn()
                except Exception as e:
                    failures.append(f"{name}: {type(e).__name__}: {e}")
            elif isinstance(fn, type) and issubclass(fn, unittest.TestCase):
                result = unittest.TestResult()
                unittest.defaultTestLoader.loadTestsFromTestCase(fn).run(result)
                failures += [f"{t.id()}: {err.strip().splitlines()[-1]}" for t, err in result.failures + result.errors]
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


def make_test(name, decision, trace, chosen, reorderings=()):
    """Executable memory of a choice. The main test replays the example and fails only if what you turned down comes
    back, so later changes to things you never decided stay quiet. The *_order tests replay the same moves in other
    orders: a failure there is worth a look, not proof that the call was undone. reorderings are traces of those."""
    other = 1 - chosen
    lines = [f"def test_{name}():", f"    # You decided: {' '.join(decision.split())}", "    db = fresh()"]
    steps = trace[1:]
    for i, t in enumerate(steps):
        action, params = t["action"]
        args = "".join(f", {k}={v!r}" for k, v in params.items())
        call = f"step(db, {action!r}{args})"
        last = i == len(steps) - 1
        mine, theirs = t["worlds"][chosen], t["worlds"][other]
        if last and [mine["status"], mine["value"]] != [theirs["status"], theirs["value"]]:
            lines.append(f"    assert {call} != {[theirs['status'], theirs['value']]!r}")
        else:
            lines.append(f"    {call}")
    mine, theirs = trace[-1]["worlds"][chosen]["state"], trace[-1]["worlds"][other]["state"]
    keys = [k for k in mine if mine[k] != theirs.get(k)]
    lines += [f"    assert seen(db)[{k!r}] != {theirs.get(k)!r}" for k in keys]
    for n, again in enumerate(reorderings, 2):
        lines += ["", "", f"def test_{name}_order{n}():", "    db = fresh()"]
        lines += [f"    step(db, {t['action'][0]!r}{''.join(f', {k}={v!r}' for k, v in t['action'][1].items())})"
                  for t in again[1:]]
        here, there = (again[-1]["worlds"][side]["state"] for side in (chosen, other))
        lines += [f"    assert seen(db)[{k!r}] != {there[k]!r}" if here[k] != there[k] else
                  f"    assert seen(db)[{k!r}] == {here[k]!r}" for k in keys]
    return "\n".join(lines) + "\n"
