"""One pass of the personal agent: look at new commits, keep remembered promises, ask about what is still undecided.

Run it from a Sprite automation (or by hand): python -m castingvote.agent
The repository holds castingvote.json: {"service": "app.py", "tests": "test_app.py", "rules": "RULES.md"}"""
import hashlib, json, os, sys, textwrap

from . import connectors, engine, harness, sandbox
from .discover import by_rule, discover, recheck
from .web import DATA, broken_guesses, note, run_both, write

TRIES, OUTAGE_TRIES = 3, 12  # half an hour apart: model-made failures are dear to repeat, a machine outage is not


def remembered():
    folder = DATA / "decisions"
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("test_*.py"))} if folder.is_dir() else {}


def comment(sha, text, said, once=(), dedup=True):
    """Comment on the commit once, however often the review is retried. Returns the comment's address.
    once: the heading, then the calls it names. An old comment with the same heading that already names them all stands
    for this one, for text a model may word differently next time."""
    said.append(text)
    print(text, flush=True)
    if os.environ.get("CV_COMMENT") != "1":
        return ""
    body = text.replace("@", "@\N{ZERO WIDTH SPACE}")  # model-written text must not notify anyone
    once = [part.replace("@", "@\N{ZERO WIDTH SPACE}") for part in once]
    for old in connectors.github("GET", f"/commits/{sha}/comments?per_page=100") if dedup else ():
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


ASK = "**Before I call this a regression, one question.**"


def departures(test, look, before, after):
    """Situations the owner was never asked about where this commit, and not the code before it, goes against a saved
    call: where one of the test's guesses breaks, or where the second look shows it. Shortest first."""
    found = broken_guesses(test, before, after)
    if look and look["verdict"] == "reversed" and look["moves"]:
        trace = run_both(before, after, look["moves"])
        if trace[-1]["worlds"][0] != trace[-1]["worlds"][1]:
            found.append(trace)
    return sorted((t for t in found if not engine.answered(test, [x["action"] for x in t[1:]])), key=len)


def answer_of(value):
    status, said = value
    return "refused" if status == "rejected" else status if status != "ok" else "accepted" if said is None else json.dumps(said)


def facts(world, keys):
    return "; ".join(f"answer to the last move: {answer_of(v)}" if k == engine.ANSWER else f"{k}: {json.dumps(v)}"
                     for k, v in engine.values(world, keys).items())


def open_question(qid, name, test, trace, case, after, sha, title, extra):
    """Put one unasked situation on the page as a question with both outcomes, for the owner to answer there."""
    folder, moves = DATA / "cases" / qid, [t["action"] for t in trace[1:]]
    folder.mkdir(parents=True, exist_ok=True)
    for file, text in case.items():
        (folder / file).write_text(text, encoding="utf-8")
    actions = {a: {k: list(v) for k, v in params.items()} for a, params in
               sandbox.call("actions", {"src": case["app.py"] + extra}).items()}
    for action, params in moves:  # the second look may use a value the samples lack; the page must still replay it
        for k, v in params.items():
            if v not in actions[action][k]:
                actions[action][k].append(v)
    meta = {"title": f"Question about {sha[:7]}", "hook": "Before I call this a regression", "live": True,
            "sub": f"Commit {sha[:7]}: {title}. You answered one case. This is another one, and the commit changes it",
            "sha": sha[:7], "stamped": [], "mine": "Before this commit", "theirs": f"With commit {sha[:7]}",
            "ask": [{"built": "Keep what it did before", "rival": "What it does now is right"}],
            "settles": {"test": name, "sha": sha, "title": title, "decided": engine.decided(test)}}
    question = {"question": "Did your answer cover this case too?",
                "headline": "You were never asked about this one, and the commit changes what happens.",
                "built": "the old behaviour", "rival": "the new behaviour", "rule": None, "sequence": moves,
                "trace": trace, "rival_src": after + extra,
                "bounds": {"states": 0, "shortest": False}}
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    write(folder / "recorded.json", json.dumps({"questions": [question], "defects": [], "discarded": [], "seconds": 0,
                                                "actions": actions, "harness": extra}))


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

    calls, asks = {kind: [] for kind in CALLS}, []
    for name, test in promises.items():
        outcome, line, look = outcomes[name], engine.decided(test), looked.get(name)
        # only what the owner was actually asked can be proof; the rest is the test's guess or the model's reading
        held = engine.weight(failed[name]) == 0  # the example the owner judged still does what they chose
        proof = engine.weight(failed[name]) == 2
        shown = look and look["verdict"] == "reversed" and look["moves"]
        if shown and held and engine.answered(test, look["moves"]):  # refuted by running their own answer
            said.append("The second look read this as reversing a call. On the very case it gave, this change does what "
                        "you answered, so nothing is raised: " + line)
            look, shown = dict(look, verdict="kept", moves=None), False
        if not proof and before and (outcome == "reversed" or shown):
            extra = "" if harness.has_interface(app) else engine.carried(test)
            try:
                traces = departures(test, look, before + extra, app + extra)
            except ValueError:  # the code before this commit does not run: nothing to set it against
                pass
            else:
                asks += [(name, test, trace, extra) for trace in traces]
                if held and (traces or outcome == "reversed"):  # else the voted example moved too: say so below
                    if not traces:
                        said.append("Nothing new to ask, this commit changed nothing there: " + line)
                    continue
        if look and look["verdict"] != "kept":
            if not proof:
                outcome = "changed"
            line += ("\n  Run on a sealed Sprite, before and after differ on: " + engine.steps(look["moves"]) + ". "
                     if look["moves"] else "\n  Suspected, not reproduced: ") + look["now"]
        elif look and outcome == "changed":  # a fixed example moved for a reason that is not this call
            said.append("A saved example changed, but the second look found this call still holds: " + line)
            continue
        if outcome == "reversed" and not proof:  # only a guess is broken, whatever else moved
            outcome = "changed"
            if held:  # and there is no earlier version to set it against
                line += "\n  On the example you voted on, this change still does what you chose."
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
    tests = connectors.file_at(config["tests"], sha)
    followup, ruled, waiting = False, [], []
    asks.sort(key=lambda a: len(a[2]))
    if asks:
        # a commit must not settle its own case: only rules that stood before it, and the owner's file in Box
        standing = connectors.file_at(config["rules"], parent) + (f"\n\n{policy}" if policy else "")
        for i, (name, test, trace, extra) in enumerate(asks):  # shortest first; one new question per commit
            moves, keys = [t["action"] for t in trace[1:]], engine.scope(trace)
            old, new = (facts(world, keys) for world in trace[-1]["worlds"])
            example = f"`{engine.steps(moves)}`\n\n- Before this commit: {old}\n- With this commit: {new}"
            try:
                settled = by_rule({"REQUEST.md": "", "RULES.md": standing}, trace)
            except Exception as e:  # unsure whether it is written down: asking is the safe side
                print(f"{short}: rule check failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
                settled = None
            if settled:
                verdict, quote = settled
                if verdict == "breaks":
                    heading = f"**This breaks a written rule:** {quote}"
                    urls.append(comment(sha, f"{heading}\n\n{example}", said, [heading]))
                    ruled.append(quote)
                else:
                    said.append(f"Not asked: your written rules already allow it. “{quote}”")
                continue
            qid = "q-" + hashlib.sha256(json.dumps([name, moves]).encode()).hexdigest()[:10]
            asked = DATA / "cases" / qid / "meta.json"
            prior = json.loads(asked.read_text(encoding="utf-8")) if asked.exists() else None
            if prior and (prior.get("answered") or prior["settles"]["sha"] != sha):
                if not prior.get("answered"):
                    waiting.append("Still waiting for your answer: " + engine.decided(test))
            else:  # new, or this commit again: comment() posts it once however often this runs
                followup = True
                open_question(qid, name, test, trace, {"REQUEST.md": message, "RULES.md": rules, "app.py": before,
                                                       "test_app.py": tests}, app, sha, title, extra)
                read = " The second look reads this change as reversing it." if (looked.get(name) or {}).get("verdict") == "reversed" else ""
                urls.append(comment(sha, f"{ASK}\n\nYou decided: {engine.decided(test)}\n\nThat answer was about one "
                                         f"case.{read} Here is another one, which you were never asked about:\n\n{example}\n\n"
                                         f"Which is right? Your answer joins the test.\n{link}?case={qid}".rstrip(), said,
                                    [ASK, engine.decided(test)]))
                said += dict.fromkeys("Also changed in a case you were not asked about, not raised now: " + engine.decided(t)
                                      for n, t, *_ in asks[i + 1:] if n != name)
                break
    said += dict.fromkeys(waiting)
    case = {"REQUEST.md": message, "RULES.md": rules, "app.py": app,
            "before.py": before, "test_app.py": tests}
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
    if result["questions"] and not calls["reversed"] and not followup:  # one interruption at a time
        q = result["questions"][0]
        urls.append(comment(sha, f"**Your casting vote:** {q['question']}\n\n{q['headline']}\n\n{link}?case={short}".rstrip(), said,
                            ["**Your casting vote:**"]))
    unfinished = bool(errors and not sure)  # nothing to show, and something went unexamined: ask again
    incomplete = bool(result.get("blocked") or unfinished or unlooked)
    kind = ("regression" if calls["reversed"] else "rule" if result["defects"] or ruled
            else "followup" if followup else "asked" if result["questions"]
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
