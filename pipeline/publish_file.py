"""Publishes a finished video made elsewhere (for example in DaVinci AI). Run by .github/workflows/publish-file.yml.

Kept apart from the daily video: it writes only data/external.json, never the SQLite register, because two runs that change
the same binary file cannot be merged and the daily run would then upload its video again."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests

from . import youtube
from .util import ROOT, Fatal, config, gh_output, log, retry, save

LIST = ROOT / "data/external.json"
MAX_BYTES = 500 * 1024 * 1024


def entries(path=None):
    p = path or LIST
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


@retry(tries=4)
def download(url, out):
    if not url.startswith("https://"):
        raise Fatal("the video address must start with https://")
    n = 0
    with requests.get(url, stream=True, timeout=60) as r, open(out, "wb") as f:
        if r.status_code in (401, 403, 404, 410):
            raise Fatal(f"the video address does not work any more (HTTP {r.status_code}); a new one is needed")
        r.raise_for_status()
        for b in r.iter_content(1 << 20):
            n += len(b)
            if n > MAX_BYTES:
                raise Fatal("the video is too large")
            f.write(b)


def unlock(f, key):
    """The repository is public, so a video that must stay private travels encrypted (openssl enc -aes-256-cbc -pbkdf2)."""
    out = f.with_suffix(".open")
    r = subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-pass", "env:VIDEO_KEY", "-in", str(f), "-out", str(out)],
                       env={**os.environ, "VIDEO_KEY": key}, capture_output=True)
    if r.returncode:
        raise Fatal("the key does not open this file")
    out.replace(f)


def event_key():
    """Read from the event file, not from an env line of the workflow, because GitHub prints those in the public log."""
    p = os.environ.get("GITHUB_EVENT_PATH")
    return ((json.loads(Path(p).read_text(encoding="utf-8")).get("inputs") or {}).get("key") or "").strip() if p else ""


def problems(probe):
    """What would stop this file from being a proper Short."""
    v = next((s for s in probe.get("streams", []) if s["codec_type"] == "video"), None)
    if not v:
        return ["there is no picture"]
    bad, sec = [], float(probe["format"].get("duration", 0))
    if v["height"] <= v["width"]:
        bad.append(f"not vertical ({v['width']}x{v['height']})")
    if not 3 <= sec <= 180:
        bad.append(f"{sec:.0f} seconds long; a Short has 3 to 180")
    if not any(s["codec_type"] == "audio" for s in probe["streams"]):
        bad.append("there is no sound")
    return bad


def publish(url, title, description, tags, privacy, synthetic=True, key=""):
    if privacy not in ("public", "unlisted", "private"):
        raise Fatal(f"unknown privacy: {privacy}")
    if not title.strip():
        raise Fatal("a title is needed")
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "video.mp4"
        download(url, f)
        if key:
            unlock(f, key)
        sha = hashlib.sha256(f.read_bytes()).hexdigest()
        old = next((e for e in entries() if e["sha256"] == sha), None)
        if old:
            raise Fatal(f"this file is already on the channel: https://www.youtube.com/shorts/{old['youtube_id']}")
        probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(f)], check=True, capture_output=True).stdout)
        bad = problems(probe)
        if bad:
            raise Fatal("not uploaded: " + "; ".join(bad))
        p = config()["publish"]
        yt = youtube.upload(f, title, description, tags, privacy, p["category_id"], synthetic, p["notify_subscribers"], "pt-BR")
    log(f"uploaded: https://www.youtube.com/shorts/{yt} ({privacy})")
    save(LIST, entries() + [dict(youtube_id=yt, title=title.strip(), privacy=privacy, sha256=sha, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))])
    gh_output(youtube=yt)
    return yt


if __name__ == "__main__":
    e = os.environ
    try:
        publish(e["VIDEO_URL"].strip(), e["TITLE"], e.get("DESCRIPTION", "").replace("\\n", "\n"), [t.strip(" #") for t in e.get("TAGS", "").split(",") if t.strip(" #")],
                e.get("PRIVACY", "private"), e.get("SYNTHETIC", "true") != "false", event_key())
    except Fatal as x:
        sys.exit(f"ERROR: {x}")
