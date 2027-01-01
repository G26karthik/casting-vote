#!/usr/bin/env python3
"""Deploy Casting Vote to three Fly Sprites (the Free plan's limit) with flyctl >= 0.5.34.

    casting-vote  the page and the agent; the only Sprite with connector grants
    universe-a    runs what was built (and the difference search); no connectors, no internet
    universe-b    forked from universe-a; runs the rival

Usage:  python deploy.py --org ORG --config deploy.json [--public] [--dry-run]
The URL stays private unless --public is given.
deploy.json (not committed): {"github_repo": "me/repo", "github_url": "...gateway/github/conn_x",
  "llm_provider": "anthropic", "llm_url": "...gateway/anthropic/conn_y", "llm_model": "...",
  "box_url": "...gateway/box/conn_z", "box_policy_file": "123", "box_folder": "456",
  "show_repo": true}      # optional: visitors see the watched repo (code and rules, Box policy included), read-only"""
import argparse, json, re, secrets, shlex, shutil, subprocess, sys, tarfile, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTROLLER, A, B = "casting-vote", "casting-vote-universe-a", "casting-vote-universe-b"
SIZE = ("--max-cpus", "2", "--max-ram-gb", "4")
SEALED = {"rules": [{"domain": "*", "action": "deny"}]}
SECRETS = []  # values never echoed
HOME = "/home/sprite/castingvote"
FLY = shutil.which("fly") or shutil.which("flyctl") or "fly"


def fly(*args, dry, org, check=True):
    cut = args.index("--") if "--" in args else len(args)  # -o belongs to flyctl, not to the remote command
    command = [FLY, "sprites", *args[:cut], "-o", org, *args[cut:]]
    line = " ".join(shlex.quote(c) for c in command[1:])
    for secret in SECRETS:
        line = line.replace(secret, "***")
    print("$", line, flush=True)
    if dry:
        return ""
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode and check:
        sys.exit(f"failed: {done.stderr or done.stdout}")
    return done.stdout


def bundle():
    keep = lambda info: None if "__pycache__" in info.name or "/data" in info.name else info
    path = Path(tempfile.gettempdir()) / "castingvote.tgz"
    with tarfile.open(path, "w:gz") as tar:
        for name in ("castingvote", "examples"):
            tar.add(ROOT / name, arcname=name, filter=keep)
    return path


def install(sprite, package, run):
    run("file", "push", "-s", sprite, str(package), "/tmp/castingvote.tgz")
    run("exec", "-s", sprite, "--", "sh", "-c",
        f"mkdir -p {HOME} && tar xzf /tmp/castingvote.tgz -C {HOME} && chown -R sprite:sprite {HOME}")


def serve(sprite, module, env, run):
    settings = " ".join(f"{k}={shlex.quote(str(v))}" for k, v in env.items())
    run("services", "register", "-s", sprite, "http", "--port", "8080", "--",
        "sh", "-c", f"cd {HOME} && exec env {settings} PORT=8080 PYTHONUTF8=1 python3 -m {module}")
    run("services", "restart", "-s", sprite, "http")  # register alone keeps the old code running


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--org", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--public", action="store_true")
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    run = lambda *a, **k: fly(*a, dry=args.dry_run, org=args.org, **k)
    token_file = Path(args.config).with_name("deploy.tokens.json")
    tokens = json.loads(token_file.read_text()) if token_file.exists() else {
        "owner": secrets.token_urlsafe(24), "universe": secrets.token_urlsafe(24)}
    token_file.write_text(json.dumps(tokens))
    SECRETS.extend(tokens.values())
    package = bundle()

    # universe-a first: install, serve, seal, checkpoint; universe-b is literally a fork of it
    run("create", A, "--skip-console", "--label", "cv-universe", *SIZE, check=False)
    seal = Path(tempfile.gettempdir()) / "sealed.json"
    seal.write_text(json.dumps(SEALED))
    run("network-policy", "set", "-s", A, "--file", str(seal), "--yes")  # before the fork, so B inherits it
    install(A, package, run)
    serve(A, "castingvote.sandbox serve", {"CV_UNIVERSE_TOKEN": tokens["universe"]}, run)
    run("checkpoint", "create", "-s", A, "--comment", "clean")
    run("fork", A, "--name", B, check=False)
    run("network-policy", "set", "-s", B, "--file", str(seal), "--yes")
    install(B, package, run)
    serve(B, "castingvote.sandbox serve", {"CV_UNIVERSE_TOKEN": tokens["universe"]}, run)

    run("create", CONTROLLER, "--skip-console", "--label", "yc-controller", *SIZE, check=False)  # connector label
    run("grants", "create", "cv-universes", "--service", "http", "--source-label", "yc-controller",
        "--target-label", "cv-universe", check=False)
    install(CONTROLLER, package, run)
    env = {"CV_DATA": f"{HOME}/data", "CV_REQUIRE_SPRITES": "1", "CV_OWNER_TOKEN": tokens["owner"], "CV_UNIVERSE_TOKEN": tokens["universe"],
           "CV_UNIVERSE_A": f"http://http--{A}--default.sprite.internal",
           "CV_UNIVERSE_B": f"http://http--{B}--default.sprite.internal",
           "CV_LLM": config["llm_provider"], "CV_BASE_URL": config["llm_url"], "CV_MODEL": config["llm_model"],
           "CV_GITHUB_REPO": config["github_repo"], "CV_GITHUB_URL": config["github_url"], "CV_COMMENT": "1"}
    found = re.search(r"https://\S+", run("url", CONTROLLER))
    if found:
        env["CV_PUBLIC_URL"] = found.group()
    for key, name in (("box_url", "CV_BOX_URL"), ("box_policy_file", "CV_BOX_POLICY_FILE"),
                      ("box_folder", "CV_BOX_FOLDER")):
        if config.get(key):
            env[name] = config[key]
    if config.get("show_repo"):  # visitors see the watched repository's timeline, read-only
        env["CV_SHOW_REPO"] = "1"
    serve(CONTROLLER, "castingvote.web", env, run)
    # the scheduled agent never checks who is asking, so its definition (listed in plain text) leaves the owner token out
    settings = " ".join(f"{k}={shlex.quote(str(v))}" for k, v in env.items() if k != "CV_OWNER_TOKEN")
    run("automations", "create", CONTROLLER, "watch-repo", "--cron", "*/30 * * * *", "--timezone", "UTC", "--exec",
        "--after", "sleep_if_woken", "--timeout", "10m", "--",
        "/bin/sh", "-c", f"cd {HOME} && env {settings} python3 -m castingvote.agent", check=False)
    for sprite in (CONTROLLER, A, B):
        run("spend-limit", "set", "-s", sprite, "1.5")
    run("config", "update", CONTROLLER, "--url-auth", "public" if args.public else "sprite")
    print("\nIn the dashboard: grant the GitHub, Box and model connectors to the label yc-controller only.")
    print(f"Owner link: {env.get('CV_PUBLIC_URL', '<url>')}/#owner=<owner token in {token_file.name}>")


if __name__ == "__main__":
    main()
