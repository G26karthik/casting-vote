"""The only door to executing code. Locally: a throwaway subprocess. On Fly: a Sprite with no connectors and no egress.

The controller (which holds the connectors) never imports a change or a model-written rival."""
import re, json, os, secrets, subprocess, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import engine

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
TIMEOUT, MAX_BODY, MAX_OUTPUT = 120, 400_000, 2_000_000


def op_actions(p):
    return engine.load(p["src"]).ACTIONS


def op_world(p):
    """One world's history for a list of moves."""
    mod, db = engine.load(p["src"]), engine.connect()
    mod.setup(db)
    trace = [{"status": "ok", "value": None, "state": engine.jsonable(mod.observe(db))}]
    for action, params in p["moves"]:
        status, value = engine.apply(mod, db, action, params)
        trace.append({"status": status, "value": value, "state": engine.jsonable(mod.observe(db))})
    return trace


def op_elsewhere(p):
    """Replays of further situations where the two versions disagree: {"others": minimal, "busy": crowded}."""
    built, rival = engine.load(p["app"]), engine.load(p["rival"])
    found = engine.elsewhere(built, rival, p["sequence"])
    return {name: [engine.replay((built, rival), seq) for seq in group] for name, group in zip(("others", "busy"), found)}


def op_tests(p):
    return engine.run_tests(engine.load(p["src"]), p["test"])


def op_prove(p):
    built, rival = engine.load(p["app"]), engine.load(p["rival"])
    if rival.ACTIONS != built.ACTIONS:
        return {"reason": "rival changed the actions"}
    for who, mod in (("delivered code", built), ("rival", rival)):
        if failures := engine.run_tests(mod, p["test"]):  # "both pass your tests" must be true of both
            return {"reason": f"the {who} does not pass the existing tests: {failures[0]}"}
    # A promise that separates the two versions means this point is settled (and if broken, is reported as broken).
    # Only the example the owner actually judged counts here, not its reorderings.
    def undone(mod, test):
        return engine.weight(engine.run_tests(mod, test)) == 2

    if any(undone(built, t) != undone(rival, t) for t in p.get("remembered", [])):
        return {"reason": "you already decided this"}
    built, rival = engine.load(p["app"]), engine.load(p["rival"])  # clean instances for the search
    sequence, bounds = engine.find_difference(built, rival)
    if sequence is None:
        return {"reason": f"no observable difference in {bounds['states']} states"}
    return {"sequence": sequence, "bounds": bounds, "trace": engine.replay((built, rival), sequence)}


def op_ask(p):
    """The next situation worth asking about, and what every version does in it and in the ones already answered."""
    mods = [engine.load(src) for src in p["sources"]]

    def shown(sequence):
        worlds, of = [], []
        for mod in mods:
            world = engine.outcome(mod, sequence)
            if world not in worlds:
                worlds.append(world)
            of.append(worlds.index(world))
        return {"moves": sequence, "worlds": worlds, "of": of}

    sequence, tried = engine.next_question(mods, p["base"], p["asked"])
    return {"answered": [shown(s) for s in p["asked"]], "next": shown(sequence) if sequence else None, "tried": tried}


def op_split(p):
    return engine.widest_split([engine.load(src) for src in p["sources"]])


def op_batch(p):
    return [OPS[op](payload) for op, payload in p["jobs"] if op != "batch"]


OPS = {"actions": op_actions, "world": op_world, "tests": op_tests, "prove": op_prove, "elsewhere": op_elsewhere,
       "ask": op_ask, "split": op_split, "batch": op_batch}


def seal():
    """Second fence, below the source check: once code under test can run, the interpreter refuses to write files,
    open a database on disk, start programs or use the network, however the code got hold of the function."""
    def refuse(event, args):
        writing = event == "open" and (any(c in str(args[1]) for c in "wax+") or
                                       (isinstance(args[2], int) and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)))
        disk_db = event == "sqlite3.connect" and str(args[0]) != ":memory:"
        secret = (event == "open" and not isinstance(args[0], int)  # the parent's environment, however it is spelled
                  and ("/" + os.path.realpath(os.fsdecode(args[0])).replace("\\", "/").split(":")[-1].lstrip("/"))
                  .startswith(("/proc/", "/sys/")))
        outside = (event.startswith(("os.", "subprocess.", "socket.", "shutil.", "ctypes.", "winreg.", "pty."))
                   and event not in ("os.listdir", "os.scandir"))
        if writing or disk_db or secret or outside or event == "sqlite3.load_extension":
            raise PermissionError(f"blocked in the sandbox: {event}")

    sys.addaudithook(refuse)


def run_child(op, payload):
    """Fresh interpreter per operation: a hang or a crash costs that one operation."""
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "HOME", "TEMP") if k in os.environ}  # no tokens
    try:
        done = subprocess.run([sys.executable, "-m", "castingvote.sandbox", op], input=json.dumps(payload),
                              capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT,
                              cwd=PACKAGE_ROOT, env={**env, "PYTHONUTF8": "1"})
    except subprocess.TimeoutExpired:
        raise ValueError("the code took too long and was stopped")
    if done.returncode or len(done.stdout) > MAX_OUTPUT:
        raise ValueError("the code did not run: " + (done.stderr.strip().splitlines() or ["too much output"])[-1])
    return json.loads(done.stdout.rsplit("\n", 1)[-1])


def sprite(side):
    """Name of the Sprite behind a universe, or None when the code runs on this machine."""
    found = re.search(r"//http--(.+?)--", os.environ.get(f"CV_UNIVERSE_{side.upper()}", ""))
    return found[1] if found else None


class Unavailable(RuntimeError):
    """The machine that runs code could not be used. Says nothing about the code: try again, never call it quiet."""


def call(op, payload, side="a"):
    """side picks which universe: "a" runs what was built, "b" the rival."""
    url = os.environ.get(f"CV_UNIVERSE_{side.upper()}")
    if not url:
        if os.environ.get("CV_REQUIRE_SPRITES"):  # a deployment never runs code where the connectors are
            raise Unavailable(f"universe {side} is not configured")
        return run_child(op, payload)
    headers = {"content-type": "application/json"}
    if token := os.environ.get("CV_UNIVERSE_TOKEN"):
        headers["authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"{url.rstrip('/')}/{op}", json.dumps(payload).encode(), headers)
    for attempt in range(6):  # every operation is a pure function of its payload, so it is safe to ask again
        try:
            with in_flight, urllib.request.urlopen(request, timeout=TIMEOUT + 30) as response:
                return json.load(response)
        except urllib.error.HTTPError as e:
            if e.code == 400:  # the code's own fault
                raise ValueError(json.load(e).get("error", "the code did not run")) from e
            if e.code not in (502, 503, 504) or attempt == 5:  # the private network drops some calls in a burst
                raise Unavailable(f"universe {side} answered HTTP {e.code}") from e
        except (OSError, ValueError) as e:
            if not isinstance(getattr(e, "reason", e), ConnectionError) or attempt == 5:
                raise Unavailable(f"universe {side} did not answer: {e}") from e
        print(f"universe {side} {op}: asking again, attempt {attempt + 2}", flush=True)
        time.sleep(0.2 * 2 ** attempt)
    raise Unavailable(f"universe {side} did not answer")  # not reached: the last attempt raises above


in_flight = threading.BoundedSemaphore(4)  # the private network resets connections when many open at once


def call_many(jobs, side="a"):
    """Several [op, payload] in one trip. The network between machines drops calls when a vote makes dozens."""
    return call("batch", {"jobs": jobs}, side)


class Server(ThreadingHTTPServer):
    request_queue_size = 128  # the default of 5 refuses connections when a few visitors vote at once


slots = threading.BoundedSemaphore(8)  # code runs at once on a small machine; the rest wait their turn


class Universe(BaseHTTPRequestHandler):
    timeout = 30
    protocol_version = "HTTP/1.1"  # the controller reuses connections: opening many in a row gets some reset

    def do_POST(self):
        op, length = self.path.strip("/"), int(self.headers.get("content-length", 0))
        token = os.environ.get("CV_UNIVERSE_TOKEN", "")
        status, result = 200, None
        if token and not secrets.compare_digest(self.headers.get("authorization", ""), f"Bearer {token}"):
            status, result = 403, {"error": "forbidden"}
        elif op not in OPS or not 0 < length <= MAX_BODY:
            status, result = 400, {"error": "bad request"}
        else:
            try:
                payload = json.loads(self.rfile.read(length))
                with slots:
                    result = run_child(op, payload)
            except (ValueError, KeyError, TypeError) as e:
                status, result = 400, {"error": str(e)}
        data = json.dumps(result).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        Server(("0.0.0.0", int(os.environ.get("PORT", 8080))), Universe).serve_forever()
    else:
        real_stdout, sys.stdout = sys.stdout, sys.stderr  # prints inside the code under test never corrupt the reply
        sys.dont_write_bytecode = True
        request = json.load(sys.stdin)
        seal()
        reply = OPS[sys.argv[1]](request)
        real_stdout.write(json.dumps(reply))
