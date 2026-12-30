#!/usr/bin/env python3
"""Deploy Your Call to three Fly Sprites (the Free plan's limit) with flyctl >= 0.5.34.

    controller    the page and the agent; the only Sprite with connector grants
    universe-a    runs what was built (and the difference search); no connectors, no internet
    universe-b    forked from universe-a; runs the rival

Usage:  python deploy.py --org ORG --config deploy.json [--dry-run]
deploy.json (not committed): {"github_repo": "me/repo", "github_url": "...gateway/github/conn_x",
  "llm_provider": "anthropic", "llm_url": "...gateway/anthropic/conn_y", "llm_model": "...",
  "box_url": "...gateway/box/conn_z", "box_policy_file": "123", "box_folder": "456"}"""
import argparse, io, json, secrets, shlex, shutil, subprocess, sys, tarfile, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTROLLER, A, B = "yourcall", "yourcall-universe-a", "yourcall-universe-b"
HOME = "/home/sprite/yourcall"
FLY = shutil.which("fly") or shutil.which("flyctl") or "fly"


def fly(*args, dry, org, check=True):
    cut = args.index("--") if "--" in args else len(args)  # -o belongs to flyctl, not to the remote command
    command = [FLY, "sprites", *args[:cut], "-o", org, *args[cut:]]
    print("$", " ".join(shlex.quote(c) for c in command[1:]), flush=True)
    if dry:
        return ""
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode and check:
        sys.exit(f"failed: {done.stderr or done.stdout}")
    return done.stdout


def bundle():
    keep = lambda info: None if "__pycache__" in info.name or "/data" in info.name else info
    path = Path(tempfile.gettempdir()) / "yourcall.tgz"
    with tarfile.open(path, "w:gz") as tar:
        for name in ("yourcall", "examples"):
            tar.add(ROOT / name, arcname=name, filter=keep)
    return path


def install(sprite, package, run):
    run("file", "push", "-s", sprite, str(package), "/tmp/yourcall.tgz")
    run("exec", "-s", sprite, "--", "sh", "-c",
        f"mkdir -p {HOME} && tar xzf /tmp/yourcall.tgz -C {HOME} && chown -R sprite:sprite {HOME}")


def serve(sprite, module, env, run):
    settings = " ".join(f"{k}={shlex.quote(str(v))}" for k, v in env.items())
    run("services", "register", "-s", sprite, "http", "--port", "8080", "--",
        "sh", "-c", f"cd {HOME} && exec env {settings} PORT=8080 PYTHONUTF8=1 python3 -m {module}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--org", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    run = lambda *a, **k: fly(*a, dry=args.dry_run, org=args.org, **k)
    token_file = Path(args.config).with_name("deploy.tokens.json")
    tokens = json.loads(token_file.read_text()) if token_file.exists() else {
        "owner": secrets.token_urlsafe(24), "universe": secrets.token_urlsafe(24)}
    token_file.write_text(json.dumps(tokens))
    package = bundle()

    # universe-a first: install, serve, seal, checkpoint; universe-b is literally a fork of it
    run("create", A, "--skip-console", check=False)
    install(A, package, run)
    serve(A, "yourcall.sandbox serve", {"YC_UNIVERSE_TOKEN": tokens["universe"]}, run)
    run("checkpoint", "create", "-s", A, "--comment", "clean")
    run("fork", A, "--name", B, check=False)
    install(B, package, run)
    serve(B, "yourcall.sandbox serve", {"YC_UNIVERSE_TOKEN": tokens["universe"]}, run)

    run("create", CONTROLLER, "--skip-console", "--label", "yc-controller", check=False)  # connectors are granted by label
    install(CONTROLLER, package, run)
    env = {"YC_DATA": f"{HOME}/data", "YC_OWNER_TOKEN": tokens["owner"], "YC_UNIVERSE_TOKEN": tokens["universe"],
           "YC_UNIVERSE_A": f"http://http--{A}--default.sprite.internal",
           "YC_UNIVERSE_B": f"http://http--{B}--default.sprite.internal",
           "YC_LLM": config["llm_provider"], "YC_BASE_URL": config["llm_url"], "YC_MODEL": config["llm_model"],
           "YC_GITHUB_REPO": config["github_repo"], "YC_GITHUB_URL": config["github_url"], "YC_COMMENT": "1"}
    for key, name in (("box_url", "YC_BOX_URL"), ("box_policy_file", "YC_BOX_POLICY_FILE"),
                      ("box_folder", "YC_BOX_FOLDER"), ("public_url", "YC_PUBLIC_URL")):
        if config.get(key):
            env[name] = config[key]
    serve(CONTROLLER, "yourcall.web", env, run)
    settings = " ".join(f"{k}={shlex.quote(str(v))}" for k, v in env.items())
    run("automations", "create", CONTROLLER, "watch-repo", "--cron", "*/30 * * * *", "--timezone", "UTC", "--exec",
        "--after", "sleep_if_woken", "--timeout", "10m", "--",
        "/bin/sh", "-c", f"cd {HOME} && env {settings} python3 -m yourcall.agent", check=False)
    for sprite in (CONTROLLER, A, B):
        run("spend-limit", "set", sprite, "1.5", check=False)
    run("config", "update", CONTROLLER, "--url-auth", "public")
    print("\nDone by hand in the dashboard (check each):")
    print(f"  1. Grant the GitHub, Box and model connectors to '{CONTROLLER}' only.")
    print(f"  2. Let '{CONTROLLER}' reach service http on {A} and {B} (internal network grant).")
    print(f"  3. Block all outbound traffic on {A} and {B} (egress policy).")
    print(f"Owner link: https://<controller url>/#owner=<owner token in {token_file.name}>")


if __name__ == "__main__":
    main()
