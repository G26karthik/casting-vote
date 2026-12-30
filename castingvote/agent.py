"""One pass of the personal agent: look at new commits, keep remembered promises, ask about what is still undecided.

Run it from a Sprite automation (or by hand): python -m castingvote.agent
The repository holds castingvote.json: {"service": "app.py", "tests": "test_app.py", "rules": "RULES.md"}"""
import json, os, sys, textwrap

from . import connectors, sandbox
from .discover import discover
from .web import DATA, note


def remembered():
    folder = DATA / "decisions"
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("test_*.py"))} if folder.is_dir() else {}


def comment(sha, text, said):
    said.append(text)
    print(text, flush=True)
    if os.environ.get("CV_COMMENT") == "1":
        connectors.github("POST", f"/commits/{sha}/comments", {"body": text})


def review(commit, config):
    sha = commit["sha"]
    short, parent = sha[:7], commit["parents"][0]["sha"] if commit["parents"] else None
    message = commit["commit"]["message"]
    rules = connectors.file_at(config["rules"], sha)
    used = ["commit read from GitHub"]
    if policy := connectors.box_policy():
        used.append("house rules read from Box")
        rules += "\n\nFrom the owner's policy document in Box:\n" + policy
    case = {"REQUEST.md": message, "RULES.md": rules, "app.py": connectors.file_at(config["service"], sha),
            "before.py": connectors.file_at(config["service"], parent) if parent else "",
            "test_app.py": connectors.file_at(config["tests"], sha)}
    link = os.environ.get("CV_PUBLIC_URL", "")

    promises, said = remembered(), []
    failed = {name: sandbox.call("tests", {"src": case["app.py"], "test": test}) for name, test in promises.items()}
    broken = [n for n, f in failed.items() if any("_order" not in x.split(":", 1)[0] for x in f)]
    for name in [n for n, f in failed.items() if f and n not in broken]:
        decided = promises[name].split("# You decided: ", 1)[-1].split("\n", 1)[0]
        comment(sha, f"**Worth a look:** the moves from a call you made, in another order, now end differently.\n\n- {decided}", said)
    if broken:
        lines = [promises[n].split("# You decided: ", 1)[-1].split("\n", 1)[0] for n in broken]
        comment(sha, "**This change undoes a call you made.**\n\n" + "\n".join("- " + line for line in lines), said)

    folder = DATA / "cases" / short
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in case.items():
        (folder / name).write_text(text, encoding="utf-8")
    result = discover(folder, log=lambda m: print("..", m, file=sys.stderr, flush=True), remembered=list(promises.values()))
    (folder / "recorded.json").write_text(json.dumps(result), encoding="utf-8")
    title = textwrap.shorten(message.strip().splitlines()[0], 80, placeholder="…")
    used += ["second reading from Claude", "both versions run on the universe Sprites"]
    meta = {"title": title, "hook": "Your agent made a call you did not.", "sub": f"Commit {short}: {title}", "live": True}
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    for d in result["defects"]:
        comment(sha, f"**This breaks a written rule:** {d['rule']}\n\n{d['headline']}\n\n{link}?case={short}".rstrip(), said)
    if result["questions"]:
        q = result["questions"][0]
        comment(sha, f"**Your casting vote:** {q['question']}\n\n{q['headline']}\n\n{link}?case={short}".rstrip(), said)
    elif not broken and not result["defects"]:
        print(f"{short}: nothing to ask", flush=True)
    note("stopped" if broken else "rule" if result["defects"] else "asked" if said else "quiet", title, said, short,
         used + ["answered on the commit"] * bool(said and os.environ.get("CV_COMMENT") == "1"))
    return {"sha": sha, "questions": len(result["questions"]), "broken": broken}


def check_once():
    branch = os.environ.get("CV_BRANCH", "main")
    config = json.loads(connectors.file_at("castingvote.json", branch) or
                        '{"service": "app.py", "tests": "test_app.py", "rules": "RULES.md"}')
    state = DATA / "agent.json"
    last = json.loads(state.read_text())["last"] if state.exists() else None
    commits = connectors.github("GET", f"/commits?sha={branch}&path={config['service']}&per_page=10")
    fresh = []
    for commit in commits:  # newest first
        if commit["sha"] == last:
            break
        fresh.append(commit)
    if last is None:
        fresh = fresh[:1]  # first run: only the latest change, not the whole history
    done = []
    for commit in reversed(fresh):
        try:
            done.append(review(commit, config))
        except (ValueError, RuntimeError, KeyError, SyntaxError, OSError) as e:
            print(f"{commit['sha'][:7]}: could not check: {e}", file=sys.stderr, flush=True)
            done.append({"sha": commit["sha"], "error": str(e)})
        state.write_text(json.dumps({"last": commit["sha"]}))  # per commit, so a crash resumes here
    return done


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    print(json.dumps(check_once()))
