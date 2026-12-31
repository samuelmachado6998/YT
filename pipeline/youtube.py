"""Uploads with the YouTube Data API v3 over plain HTTPS (resumable protocol)."""
import os
from pathlib import Path

import requests

from .util import Fatal, log, retry, secret

TOKEN = os.environ.get("YT_TOKEN_URL", "https://oauth2.googleapis.com/token")
UPLOAD = os.environ.get("YT_UPLOAD_URL", "https://www.googleapis.com/upload/youtube/v3/videos")
CHUNK = 8 * 1024 * 1024
KEYS = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")


def configured():
    return all(secret(k) for k in KEYS)


@retry(tries=5)
def token():
    r = requests.post(TOKEN, data=dict(client_id=secret("YT_CLIENT_ID"), client_secret=secret("YT_CLIENT_SECRET"), refresh_token=secret("YT_REFRESH_TOKEN"),
                                       grant_type="refresh_token"), timeout=40)
    if r.status_code in (400, 401):
        raise Fatal(f"YouTube sign-in refused ({r.json().get('error')}). Create a new refresh token: see docs/INSTALACAO.md, step 4.")
    r.raise_for_status()
    return r.json()["access_token"]


def visible(vid):
    """Can anyone open the video? True, False, or None when YouTube gives no clear answer."""
    try:
        r = requests.get("https://www.youtube.com/oembed", params=dict(format="json", url=f"https://www.youtube.com/watch?v={vid}"), timeout=30)
    except requests.RequestException:
        return None
    log(f"public page of {vid}: HTTP {r.status_code}")
    return True if r.status_code == 200 else False if r.status_code in (401, 403, 404) else None


def clean(s, n):
    return s.replace("<", "").replace(">", "").strip()[:n]


@retry(tries=5)
def _open(tok, body, size, notify):
    r = requests.post(UPLOAD, params=dict(uploadType="resumable", part="snippet,status", notifySubscribers=str(notify).lower()), json=body, timeout=60,
                      headers={"Authorization": f"Bearer {tok}", "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"})
    if r.status_code in (400, 401, 403):
        raise Fatal(f"YouTube refused the upload: HTTP {r.status_code} {r.text[:400]}")
    r.raise_for_status()
    return r.headers["Location"]


class _Net(RuntimeError):
    pass


def upload(path, title, description, tags, privacy="private", category="27", synthetic=False, notify=True, language="en"):
    """Returns the video id. An interrupted transfer resumes where it stopped, so a retry never creates a second video."""
    path = Path(path)
    size = path.stat().st_size
    body = {"snippet": dict(title=clean(title, 100), description=clean(description, 4900), tags=tags[:15], categoryId=category, defaultLanguage=language, defaultAudioLanguage=language),
            "status": dict(privacyStatus=privacy, selfDeclaredMadeForKids=False, containsSyntheticMedia=synthetic, embeddable=True)}
    tok = token()
    url = _open(tok, body, size, notify)

    @retry(tries=8)
    def step(first):
        off = 0
        if not first[0]:
            q = requests.put(url, headers={"Authorization": f"Bearer {tok}", "Content-Range": f"bytes */{size}"}, timeout=60)
            if q.status_code in (200, 201):
                return q.json()["id"]
            if q.status_code != 308:
                raise _Net(f"status query HTTP {q.status_code}")
            off = int(q.headers["Range"].split("-")[1]) + 1 if "Range" in q.headers else 0
        first[0] = False
        with open(path, "rb") as f:
            while off < size:
                f.seek(off)
                b = f.read(CHUNK)
                r = requests.put(url, data=b, timeout=300, headers={"Authorization": f"Bearer {tok}", "Content-Range": f"bytes {off}-{off + len(b) - 1}/{size}"})
                if r.status_code in (200, 201):
                    return r.json()["id"]
                if r.status_code == 308:
                    off = int(r.headers["Range"].split("-")[1]) + 1 if "Range" in r.headers else 0
                    log(f"uploaded {off / size:.0%}")
                    continue
                if r.status_code in (400, 401, 403):
                    raise Fatal(f"YouTube refused the upload: HTTP {r.status_code} {r.text[:400]}")
                raise _Net(f"HTTP {r.status_code}")
        raise _Net("no final answer")

    return step([True])
