"""The page. Stateless on purpose: a visitor's world is just their list of moves, replayed from a fresh start."""
import difflib, functools, json, os, re, secrets, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import connectors, engine, sandbox
from .discover import read_case

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES, STATIC = ROOT / "examples", Path(__file__).parent / "static"
DATA = Path(os.environ.get("CV_DATA", ROOT / "data"))
MAX_MOVES, MAX_BODY = 40, 20_000
lock = threading.Lock()
busy = threading.BoundedSemaphore(6)  # each request runs code; a burst must queue, not fork-bomb a small Sprite


def shared(owner):
    """The watched repository is shown to its owner; CV_SHOW_REPO=1 opens it, read-only, to visitors."""
    return owner or os.environ.get("CV_SHOW_REPO") == "1"


def note(kind, title, said, sha="", used=()):
    """One line of the timeline: a commit the agent checked, or a vote the owner cast."""
    with lock:
        DATA.mkdir(parents=True, exist_ok=True)
        entry = {"kind": kind, "title": title, "said": said, "sha": sha, "used": list(used), "at": time.time()}
        with (DATA / "log.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")


def timeline(owner):
    path = DATA / "log.jsonl"
    if not (shared(owner) and path.exists()):
        return {"repo": "", "entries": []}
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {"repo": os.environ.get("CV_GITHUB_REPO", ""), "entries": entries[-12:]}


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
                defects = defects + json.loads(extra.read_text(encoding="utf-8"))["defects"]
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


def public_case(cid, c):
    return {"harness": c["recorded"].get("harness", ""),
            "id": cid, "meta": c["meta"], "request": c["case"]["REQUEST.md"], "rules": c["case"]["RULES.md"],
            "actions": actions_of(driven(c)), "seconds": c["recorded"]["seconds"],
            "questions": [{**{k: q[k] for k in ("question", "headline", "built", "rival", "sequence", "bounds")}, "rule": q.get("rule"),
                           "diff": diff(driven(c), q["rival_src"])} for q in c["recorded"]["questions"]],
            "discarded": c["recorded"]["discarded"]}


def checked_moves(actions, moves):
    """Trust boundary: only declared actions with declared sample values ever reach the code."""
    if not isinstance(moves, list) or len(moves) > MAX_MOVES:
        raise ValueError("too many moves")
    for action, params in moves:
        domain = actions[action]
        if set(params) != set(domain) or any(params[k] not in domain[k] for k in domain):
            raise ValueError("not an allowed move")
    return moves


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
        worlds = list(pool.map(one, ((built_src, "a"), (rival_src, "b"))))
    return [{"action": move, "worlds": [a, b]} for move, a, b in zip([None, *moves], *worlds)]


def lookup(body, owner):
    c = load_cases(owner)[body["case"]]
    q = int(body["q"])  # examples() is shared between requests: read it, never change it
    if q < 0:
        raise ValueError("no such question")
    question = c["recorded"]["questions"][q]
    built_src = driven(c)
    moves = checked_moves(actions_of(built_src), body.get("moves", question["sequence"]))
    return c, question, built_src, moves


def run(body, owner):
    _, question, built_src, moves = lookup(body, owner)
    took = {}
    trace = run_both(built_src, question["rival_src"], moves, took)
    return {"trace": trace, "ran": [{"sprite": sandbox.sprite(side), "ms": took[side]} for side in "ab"]}


def slug(text):
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:50] or "decision"


def decide(body, owner):
    c, question, built_src, moves = lookup(body, owner)
    chosen = {"built": 0, "rival": 1}[body["choice"]]
    trace = run_both(built_src, question["rival_src"], moves)
    if trace[-1]["worlds"][0] == trace[-1]["worlds"][1]:
        raise ValueError("both versions agree on these moves, so there is nothing to decide here")
    decision = f"{question['question']} -> {(question['built'], question['rival'])[chosen]}"
    with ThreadPoolExecutor(5) as pool:
        again = list(pool.map(lambda order: run_both(built_src, question["rival_src"], order), engine.orderings(moves)))
    code = engine.test_file(engine.make_test(slug(question["question"]), decision, trace, chosen, again),
                            c["recorded"].get("harness", ""))
    sources = (built_src, question["rival_src"])
    changes = c["meta"].get("later", [])
    texts = [(c["folder"] / "later" / x["file"]).read_text(encoding="utf-8") for x in changes]
    jobs = [(sources[0], code), (sources[1], code), (sources[chosen], c["case"]["test_app.py"]), *((s, code) for s in texts)]
    with ThreadPoolExecutor(5) as pool:
        built_f, rival_f, original, *later_f = pool.map(lambda j: sandbox.call("tests", {"src": j[0], "test": j[1]}), jobs)
    results = {"built": built_f, "rival": rival_f}
    later = [{**x, "failures": f, "diff": diff(built_src, src, "today", x["file"])}
             for x, f, src in zip(changes, later_f, texts)]
    saved = owner and c["folder"].parent == DATA / "cases"  # never the samples: only the owner's own changes
    if saved:
        with lock:
            (DATA / "decisions").mkdir(parents=True, exist_ok=True)
            path = DATA / "decisions" / f"test_{body['case']}_{slug(question['question'])}.py"
            path.write_text(code, encoding="utf-8")
    filed = False
    if saved:
        try:
            filed = connectors.box_save(f"casting-vote-{path.stem}-{int(time.time())}.py.txt", code)
        except RuntimeError as e:  # the decision is already saved; Box is the copy
            print("box upload failed:", e)
        note("vote", question["question"], [(question["built"], question["rival"])[chosen]], body["case"],
             ["test written"] + ["filed in Box"] * bool(filed))
    return {"test": code, "results": results, "original_failures": original, "later": later, "saved": saved,
            "filed_in_box": filed}


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def owner(self):
        token = os.environ.get("CV_OWNER_TOKEN", "")
        given = self.headers.get("x-owner-token", "").encode()
        return bool(token) and secrets.compare_digest(given, token.encode())

    def send(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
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
            return self.send(200, [public_case(cid, c) for cid, c in load_cases(self.owner()).items()])
        if path == "/api/log":
            return self.send(200, timeline(self.owner()))
        self.send(404, {"error": "not found"})

    def do_POST(self):
        try:
            length = int(self.headers.get("content-length", 0))
            if not 0 < length <= MAX_BODY:
                return self.send(413, {"error": "request too large"})
            body = json.loads(self.rfile.read(length))
            handler = {"/api/run": run, "/api/decide": decide}.get(self.path)
            if not handler:
                return self.send(404, {"error": "not found"})
            if not busy.acquire(timeout=15):
                return self.send(503, {"error": "busy with other visitors, try again in a moment"})
            try:
                result = handler(body, self.owner())
            finally:
                busy.release()
            self.send(200, result)
        except (ValueError, KeyError, TypeError, IndexError, RecursionError) as e:
            self.send(400, {"error": str(e)})


def serve(port=8080):
    def warm():  # fetch the action lists so the first visitor does not wait
        for cid, c in load_cases().items():
            try:
                public_case(cid, c)
            except ValueError as e:  # a universe still asleep; the first request will try again
                print("warm-up:", e)
                return
    threading.Thread(target=warm, daemon=True).start()
    print(f"Casting Vote on http://localhost:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    serve(int(os.environ.get("PORT", 8080)))
