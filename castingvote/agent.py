"""One pass of the personal agent: look at new commits, keep remembered promises, ask about what is still undecided.

Run it from a Sprite automation (or by hand): python -m castingvote.agent
The repository holds castingvote.json: {"service": "app.py", "tests": "test_app.py", "rules": "RULES.md"}"""
import json, os, sys, textwrap

from . import connectors, engine, harness, sandbox
from .discover import discover, recheck
from .web import DATA, note, run_both, write

TRIES, OUTAGE_TRIES = 3, 12  # half an hour apart: model-made failures are dear to repeat, a machine outage is not


def remembered():
    folder = DATA / "decisions"
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("test_*.py"))} if folder.is_dir() else {}


def comment(sha, text, said, once=()):
    """Comment on the commit once, however often the review is retried. Returns the comment's address.
    once: the heading, then the calls it names. An old comment with the same heading that already names them all stands
    for this one, for text a model may word differently next time."""
    said.append(text)
    print(text, flush=True)
    if os.environ.get("CV_COMMENT") != "1":
        return ""
    body = text.replace("@", "@\N{ZERO WIDTH SPACE}")  # model-written text must not notify anyone
    once = [part.replace("@", "@\N{ZERO WIDTH SPACE}") for part in once]
    for old in connectors.github("GET", f"/commits/{sha}/comments?per_page=100"):
        if old["body"] == body or once and old["body"].startswith(once[0]) and all(x in old["body"] for x in once[1:]):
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


def second_look(before, app, message, promises):
    """Claude reads the commit against the calls the owner made; see discover.recheck for what counts as shown."""
    groups = {}  # a module without moves of its own is driven by the harness each call was saved with
    for name, test in promises.items():
        extra = "" if harness.has_interface(app) else engine.carried(test)
        groups.setdefault(extra, {})[name] = engine.decided(test)
    found = {}
    for extra, decisions in groups.items():
        found.update(recheck(before, app, decisions, message, extra))
    return found


def steps(moves):
    return ", ".join(f"{a}({', '.join(f'{k}={v!r}' for k, v in p.items())})" for a, p in moves)


def review(commit, config, last_try=False):
    sha = commit["sha"]
    short, parent = sha[:7], commit["parents"][0]["sha"] if commit["parents"] else None
    message = commit["commit"]["message"]
    app = connectors.file_at(config["service"], sha)
    link = os.environ.get("CV_PUBLIC_URL", "")
    title = textwrap.shorten((message.strip().splitlines() or [short])[0], 80, placeholder="…")
    used = ["commit read from GitHub"]
    promises, said, urls = remembered(), [], []

    try:  # what can never run is said once, plainly: asking again cannot change it
        if not app:
            raise ValueError(f"{config['service']} is not in this commit")
        engine.check_source(app)
    except (ValueError, SyntaxError, RecursionError) as e:
        why = f"Casting Vote cannot run this change ({str(e)[:200]})"
        if promises:  # the owner is relying on these: silence on the commit would read as "they hold"
            urls.append(comment(sha, f"**Not checked:** {why}, so the calls you made were not tested against it.", said))
        else:
            said.append(why + ".")
        note("incomplete", title, said, short, used, urls[0] if urls else "")
        return {"sha": sha, "kind": "unsupported", "questions": 0, "broken": 0, "retry": False}

    # calls already made come first: an outage at Box never delays them
    failed = {name: sandbox.call("tests", {"src": app, "test": test}) for name, test in promises.items()}
    outcomes = {name: engine.verdict(failures) for name, failures in failed.items()}
    before = connectors.file_at(config["service"], parent) if parent else ""
    looked, unlooked = {}, False
    if promises and before and before != app:
        try:
            looked = second_look(before, app, message, promises)
            used.append("second look by Claude")
        except Exception as e:  # an outage too: the saved tests still speak; the look is asked for again
            print(f"{short}: second look failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            unlooked = True
            said.append("The second look could not run, so only your saved tests were checked.")

    calls = {kind: [] for kind in CALLS}
    for name, test in promises.items():
        outcome, line, look = outcomes[name], engine.decided(test), looked.get(name)
        if look and look["verdict"] != "kept":
            if outcome != "reversed":  # a saved test that fails is proof already; otherwise a shown difference is needed
                outcome = "reversed" if look["verdict"] == "reversed" and look["moves"] else "changed"
            line += ("\n  Run on a sealed Sprite, before and after differ on: " + steps(look["moves"]) + ". " if look["moves"]
                     else "\n  Suspected, not reproduced: ") + look["now"]
        elif look and outcome == "changed":  # a fixed example moved for a reason that is not this call
            said.append("A saved example changed, but the second look found this call still holds: " + line)
            continue
        if outcome == "reversed" and engine.weight(failed[name]) != 2:  # the example the owner judged still holds
            line += ("\n  On the example you voted on, this change still does what you chose. The difference is elsewhere: "
                     "applying your answer there is my reading, not something you said.")
        if outcome in calls:
            calls[outcome].append(line)
    for kind, lines in calls.items():
        if lines:
            named = [line.split("\n", 1)[0] for line in lines]
            urls.append(comment(sha, CALLS[kind] + "\n\n" + "\n".join("- " + line for line in lines), said,
                                [CALLS[kind], *named]))

    rules = connectors.file_at(config["rules"], sha)
    if policy := connectors.box_policy():
        used.append("house rules read from Box")
        rules += "\n\nFrom the owner's policy document in Box:\n" + policy
    case = {"REQUEST.md": message, "RULES.md": rules, "app.py": app,
            "before.py": before,
            "test_app.py": connectors.file_at(config["tests"], sha)}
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
    squash = lambda text: " ".join(text.split()).lower()
    for d in result["defects"]:
        # the quote was checked against the commit message and the rules; only one of those is a written rule
        written = squash(d["rule"]) in squash(rules)
        heading = f"**This {'breaks a written rule' if written else 'does not do what its message says'}:** {d['rule']}"
        urls.append(comment(sha, f"{heading}\n\n{d['headline']}\n\n{link}?case={short}".rstrip(), said, [heading]))
    if result["questions"] and not calls["reversed"]:  # one interruption at a time: a broken call comes first
        q = result["questions"][0]
        urls.append(comment(sha, f"**Your casting vote:** {q['question']}\n\n{q['headline']}\n\n{link}?case={short}".rstrip(), said,
                            ["**Your casting vote:**"]))
    unfinished = bool(errors and not sure)  # nothing to show, and something went unexamined: ask again
    incomplete = bool(result.get("blocked") or unfinished or unlooked)
    kind = ("regression" if calls["reversed"] else "rule" if result["defects"] else "asked" if result["questions"]
            else "changed" if calls["changed"] else "incomplete" if incomplete or calls["error"] else "quiet")
    if errors:
        again = " It will be tried again." if unfinished and not last_try else ""
        said.append(f"{errors} other reading(s) could not be run"
                    + (", so silence here proves nothing." if unfinished else ", so there may be more.") + again)
    if kind == "quiet":
        print(f"{short}: nothing to ask", flush=True)
    urls = [u for u in urls if u]
    note(kind, title, said, short, used + ["answered on the commit"] * bool(urls), urls[0] if urls else "")
    return {"sha": sha, "kind": kind, "questions": len(result["questions"]), "broken": len(calls["reversed"]),
            "retry": unfinished or unlooked}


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
        tries, limit = retry.get(sha, {}).get("tries", 0) + 1, TRIES
        try:
            result = review(commit, config, last_try=tries >= TRIES)
            unfinished = result.get("retry", False)
        except Exception as e:  # one commit, whatever it does, never holds up the ones after it
            print(f"{sha[:7]}: could not check: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            result, unfinished = {"sha": sha, "error": str(e)}, True
            limit = OUTAGE_TRIES if isinstance(e, sandbox.Unavailable) else TRIES
            if tries >= limit:
                note("incomplete", commit.get("commit", {}).get("message", "").split("\n", 1)[0][:80],
                     [f"Could not check this commit after {tries} tries."], sha[:7])
        done.append(result)
        if unfinished and tries < limit:
            keep = {"sha": sha, "parents": commit.get("parents", [])[:1], "commit": commit.get("commit", {"message": ""})}
            retry[sha] = {"tries": tries, "commit": keep}
        else:
            retry.pop(sha, None)
        if commit in fresh:
            last = sha
        write(state, json.dumps({"last": last, "retry": retry}))  # per commit, so a crash resumes here
    return done


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    print(json.dumps(check_once()))
