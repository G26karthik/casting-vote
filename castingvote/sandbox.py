"""The only door to executing code. Locally: a throwaway subprocess. On Fly: a Sprite with no connectors and no egress.

The controller (which holds the connectors) never imports a change or a model-written rival."""
import re, json, os, secrets, subprocess, sys, urllib.request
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


def op_tests(p):
    return engine.run_tests(engine.load(p["src"]), p["test"])


def op_prove(p):
    built, rival = engine.load(p["app"]), engine.load(p["rival"])
    if rival.ACTIONS != built.ACTIONS:
        return {"reason": "rival changed the actions"}
    broken = {f.split(":", 1)[0] for f in engine.run_tests(built, p["test"])}
    if failures := [f for f in engine.run_tests(rival, p["test"]) if f.split(":", 1)[0] not in broken]:
        return {"reason": "rival fails the existing tests: " + failures[0]}
    # A promise that separates the two versions means this point is settled (and if broken, is reported as broken).
    # Only the example the owner actually judged counts here, not its reorderings.
    def undone(mod, test):
        return any("_order" not in f.split(":", 1)[0] for f in engine.run_tests(mod, test))

    if any(undone(built, t) != undone(rival, t) for t in p.get("remembered", [])):
        return {"reason": "you already decided this"}
    sequence, bounds = engine.find_difference(built, rival)
    if sequence is None:
        return {"reason": f"no observable difference in {bounds['states']} states"}
    return {"sequence": sequence, "bounds": bounds, "trace": engine.replay((built, rival), sequence)}


OPS = {"actions": op_actions, "world": op_world, "tests": op_tests, "prove": op_prove}


def seal():
    """Second fence, below the source check: once code under test can run, the interpreter refuses to write files,
    open a database on disk, start programs or use the network, however the code got hold of the function."""
    def refuse(event, args):
        writing = event == "open" and (any(c in str(args[1]) for c in "wax+") or
                                       (isinstance(args[2], int) and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)))
        disk_db = event == "sqlite3.connect" and str(args[0]) != ":memory:"
        outside = (event.startswith(("os.", "subprocess.", "socket.", "shutil.", "ctypes.", "winreg.", "pty."))
                   and event not in ("os.listdir", "os.scandir"))
        if writing or disk_db or outside or event == "sqlite3.load_extension":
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


def call(op, payload, side="a"):
    """side picks which universe: "a" runs what was built, "b" the rival."""
    url = os.environ.get(f"CV_UNIVERSE_{side.upper()}")
    if not url:
        return run_child(op, payload)
    headers = {"content-type": "application/json"}
    if token := os.environ.get("CV_UNIVERSE_TOKEN"):
        headers["authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"{url.rstrip('/')}/{op}", json.dumps(payload).encode(), headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT + 30) as response:
            return json.load(response)
    except OSError as e:
        raise ValueError(f"universe {side} did not answer: {e}") from e


class Universe(BaseHTTPRequestHandler):
    timeout = 30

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
                result = run_child(op, json.loads(self.rfile.read(length)))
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
        ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", 8080))), Universe).serve_forever()
    else:
        real_stdout, sys.stdout = sys.stdout, sys.stderr  # prints inside the code under test never corrupt the reply
        sys.dont_write_bytecode = True
        request = json.load(sys.stdin)
        seal()
        reply = OPS[sys.argv[1]](request)
        real_stdout.write(json.dumps(reply))
