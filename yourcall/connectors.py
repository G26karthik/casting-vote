"""GitHub and Box. On a Sprite the base URLs are connector gateway URLs and no token exists on the machine."""
import json, os, time, urllib.error, urllib.parse, urllib.request, uuid


def http(method, url, body=None, headers=None, tries=4):
    """Retry 429/5xx with growing waits (Box's connector drops for about a minute when its token rolls over)."""
    for attempt in range(tries):
        request = urllib.request.Request(url, body, {"user-agent": "yourcall", **(headers or {})}, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise RuntimeError(f"{method} {url.split('?')[0]}: HTTP {e.code}") from e
        except OSError as e:
            if attempt == tries - 1 or method != "GET":
                raise RuntimeError(f"{method} {url.split('?')[0]}: {e}") from e
        time.sleep(5 * 3 ** attempt)


def github(method, path, payload=None, raw=False):
    base = os.environ.get("YC_GITHUB_URL", "https://api.github.com").rstrip("/")
    headers = {"accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json"}
    if token := os.environ.get("YC_GITHUB_TOKEN"):  # local development only
        headers["authorization"] = f"Bearer {token}"
    repo = os.environ["YC_GITHUB_REPO"]
    data = http(method, f"{base}/repos/{repo}{path}", json.dumps(payload).encode() if payload else None, headers)
    return data.decode("utf-8") if raw else json.loads(data)


def file_at(path, ref):
    """File contents at a commit, or "" if it did not exist there."""
    try:
        return github("GET", f"/contents/{urllib.parse.quote(path)}?ref={ref}", raw=True)
    except RuntimeError as e:
        if "HTTP 404" in str(e):
            return ""
        raise


def _box(method, path, body=None, headers=None):
    base = os.environ["YC_BOX_URL"].rstrip("/")
    if token := os.environ.get("YC_BOX_TOKEN"):  # local development only
        headers = {**(headers or {}), "authorization": f"Bearer {token}"}
    return http(method, base + path, body, headers)


def box_policy():
    """The owner's written house rules, if a Box file is configured."""
    file_id = os.environ.get("YC_BOX_POLICY_FILE")
    return _box("GET", f"/2.0/files/{int(file_id)}/content").decode("utf-8") if file_id else ""


def box_save(name, text):
    """File the decision packet in the owner's Box folder. Returns False if Box is not configured."""
    folder = os.environ.get("YC_BOX_FOLDER")
    if not folder:
        return False
    boundary = uuid.uuid4().hex
    attributes = json.dumps({"name": name, "parent": {"id": folder}})
    body = (f'--{boundary}\r\ncontent-disposition: form-data; name="attributes"\r\n\r\n{attributes}\r\n'
            f'--{boundary}\r\ncontent-disposition: form-data; name="file"; filename="{name}"\r\n'
            f"content-type: text/plain\r\n\r\n{text}\r\n--{boundary}--\r\n").encode()
    _box("POST", "/upload/files/content", body, {"content-type": f"multipart/form-data; boundary={boundary}"})
    return True
