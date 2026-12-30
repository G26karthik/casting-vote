"""One pass of the personal agent: look at new commits, keep remembered promises, ask about what is still undecided.

Run it from a Sprite automation (or by hand): python -m castingvote.agent
The repository holds castingvote.json: {"service": "app.py", "tests": "test_app.py", "rules": "RULES.md"}"""
import json, os, sys, textwrap

from . import connectors, engine, sandbox
from .discover import discover
from .web import DATA, note, run_both


def remembered():
    folder = DATA / "decisions"
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("test_*.py"))} if folder.is_dir() else {}


def comment(sha, text, said):
    """Comment on the commit once, however often the review is retried. Returns the comment's address."""
    said.append(text)
    print(text, flush=True)
    if os.environ.get("CV_COMMENT") != "1":
        return ""
    body = text.replace("@", "@\N{ZERO WIDTH SPACE}")  # model-written text must not notify anyone
    for old in connectors.github("GET", f"/commits/{sha}/comments?per_page=100"):
        if old["body"] == body:
            return old.get("html_url", "")
    return connectors.github("POST", f"/commits/{sha}/comments", {"body": body}).get("html_url", "")


CALLS = {
    "reversed": "**This change brings back something you turned down.**",
    "changed": "**Worth a look:** on a call you made, this change does neither what you chose nor what you turned down.",
    "error": "**Could not check a call you made:** its test does not run against this version.",
}


def confirmed(app_src, item):
    """Show the example on the two universes, side by side, before saying anything about it."""
    worlds = run_both(app_src, item["rival_src"], item["sequence"])[-1]["worlds"]
    return worlds == item["trace"][-1]["worlds"]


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
    title = textwrap.shorten((message.strip().splitlines() or [short])[0], 80, placeholder="…")

    promises, said, urls = remembered(), [], []
    calls = {kind: [] for kind in CALLS}
    for test in promises.values():
        outcome = engine.verdict(sandbox.call("tests", {"src": case["app.py"], "test": test}))
        if outcome in calls:
            calls[outcome].append(test.split("# You decided: ", 1)[-1].split("\n", 1)[0])
    for kind, lines in calls.items():
        if lines:
            urls.append(comment(sha, CALLS[kind] + "\n\n" + "\n".join("- " + line for line in lines), said))

    folder = DATA / "cases" / short
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in case.items():
        (folder / name).write_text(text, encoding="utf-8")
    result = discover(folder, log=lambda m: print("..", m, file=sys.stderr, flush=True), remembered=list(promises.values()))
    errors = result.get("errors", 0)
    if result.get("blocked"):
        urls.append(comment(sha, "**Not compared:** your tests do not pass on this change, so there is no tie to "
                                 f"break yet ({result['blocked'][:200]}).", said))
    else:
        used += ["other reading proposed by Claude", "difference searched on a sealed Sprite"]
    driven_src = case["app.py"] + result.get("harness", "")
    shown = result["defects"] + result["questions"]  # any of them can end up on the page
    sure = [item for item in shown if confirmed(driven_src, item)]
    errors += len(shown) - len(sure)
    result["defects"] = [d for d in result["defects"] if d in sure]
    result["questions"] = [q for q in result["questions"] if q in sure]
    if sure:
        used.append("replayed on two Sprites side by side")
        meta = {"title": title, "hook": "Your agent made a call you did not.", "sub": f"Commit {short}: {title}", "live": True}
        (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        (folder / "recorded.json").write_text(json.dumps(result), encoding="utf-8")
    for d in result["defects"]:
        urls.append(comment(sha, f"**This breaks a written rule:** {d['rule']}\n\n{d['headline']}\n\n{link}?case={short}".rstrip(), said))
    if result["questions"]:
        q = result["questions"][0]
        urls.append(comment(sha, f"**Your casting vote:** {q['question']}\n\n{q['headline']}\n\n{link}?case={short}".rstrip(), said))
    incomplete = bool(result.get("blocked") or (errors and not sure))
    kind = ("regression" if calls["reversed"] else "rule" if result["defects"] else "asked" if result["questions"]
            else "changed" if calls["changed"] else "incomplete" if incomplete or calls["error"] else "quiet")
    if errors and not said:
        said.append(f"{errors} other reading(s) could not be run, so silence here proves nothing.")
    if kind == "quiet":
        print(f"{short}: nothing to ask", flush=True)
    urls = [u for u in urls if u]
    note(kind, title, said, short, used + ["answered on the commit"] * bool(urls), urls[0] if urls else "")
    return {"sha": sha, "kind": kind, "questions": len(result["questions"]), "broken": len(calls["reversed"])}


def new_commits(branch, path, last):
    """Commits to the service since `last`, newest first. A first run looks only at the latest."""
    fresh = []
    for page in range(1, 6):
        batch = connectors.github("GET", f"/commits?sha={branch}&path={path}&per_page=10&page={page}")
        for commit in batch:
            if commit["sha"] == last:
                return fresh
            fresh.append(commit)
        if last is None:
            return fresh[:1]
        if len(batch) < 10:
            return fresh
    note("incomplete", "Too many new commits", [f"Only the newest {len(fresh)} were checked."])
    return fresh


def check_once():
    branch = os.environ.get("CV_BRANCH", "main")
    config = json.loads(connectors.file_at("castingvote.json", branch) or
                        '{"service": "app.py", "tests": "test_app.py", "rules": "RULES.md"}')
    state = DATA / "agent.json"
    saved = json.loads(state.read_text()) if state.exists() else {}
    last, retry = saved.get("last"), saved.get("retry", {})
    fresh = new_commits(branch, config["service"], last)
    again = [entry["commit"] for entry in retry.values()]
    done = []
    for commit in again + fresh[::-1]:  # retries first, then oldest first
        sha = commit["sha"]
        try:
            done.append(review(commit, config))
            retry.pop(sha, None)
        except (ValueError, RuntimeError, KeyError, IndexError, TypeError, AttributeError, SyntaxError, OSError) as e:
            print(f"{sha[:7]}: could not check: {e}", file=sys.stderr, flush=True)
            done.append({"sha": sha, "error": str(e)})
            tries = retry.get(sha, {}).get("tries", 0) + 1
            if tries < 3:
                keep = {"sha": sha, "parents": commit.get("parents", [])[:1], "commit": commit.get("commit", {"message": ""})}
                retry[sha] = {"tries": tries, "commit": keep}
            else:
                retry.pop(sha, None)
                note("incomplete", commit.get("commit", {}).get("message", "").split("\n", 1)[0][:80],
                     [f"Could not check this commit after {tries} tries."], sha[:7])
        if commit in fresh:
            last = sha
        state.write_text(json.dumps({"last": last, "retry": retry}))  # per commit, so a crash resumes here
    return done


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    print(json.dumps(check_once()))
