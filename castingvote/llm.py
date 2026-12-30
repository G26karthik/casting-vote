"""One function, three ways to reach a model. On a Sprite the base URL is a connector gateway, so no key lives here."""
import json, os, shutil, subprocess, tempfile, time, urllib.error, urllib.request


def ask(prompt):
    provider = os.environ.get("CV_LLM", "cli")
    if provider == "cli":  # local development adapter: the Claude Code CLI, with every customisation off
        cmd = [shutil.which("claude"), "-p", "--safe-mode", "--tools=", "--no-session-persistence",
               "--model", os.environ.get("CV_MODEL", "sonnet")]
        done = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                              cwd=tempfile.gettempdir(), timeout=600)
        if done.returncode:
            raise RuntimeError(f"claude CLI failed: {(done.stderr or done.stdout)[-500:]}")
        return done.stdout
    base, model = os.environ["CV_BASE_URL"].rstrip("/"), os.environ["CV_MODEL"]
    key = os.environ.get("CV_API_KEY", "")  # empty on a Sprite: the gateway adds the credential
    message = {"role": "user", "content": prompt}
    if provider == "anthropic":
        url, body = base + "/v1/messages", {"model": model, "max_tokens": 8000, "messages": [message]}
        headers = {"anthropic-version": "2023-06-01", **({"x-api-key": key} if key else {})}
    else:  # any OpenAI-compatible endpoint
        url, body = base + "/chat/completions", {"model": model, "messages": [message]}
        headers = {"authorization": f"Bearer {key}"} if key else {}
    request = urllib.request.Request(url, json.dumps(body).encode(), {"content-type": "application/json", **headers})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                data = json.load(response)
            if provider == "anthropic":
                return "".join(block.get("text", "") for block in data["content"])
            return data["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 529) or attempt == 2:
                raise RuntimeError(f"model call failed: HTTP {e.code} {e.read()[:300]!r}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == 2:
                raise RuntimeError(f"model call failed: {e}") from e
        time.sleep(3 * (attempt + 1))


def ask_json(prompt):
    for attempt in range(2):
        text = ask(prompt)
        start, end = text.find("{"), text.rfind("}")
        try:
            return json.loads(text[start:end + 1])
        except ValueError:
            if attempt:
                raise RuntimeError(f"model did not return JSON: {text[:300]!r}")
