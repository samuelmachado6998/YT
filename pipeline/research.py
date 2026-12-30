"""Gathers source text from Wikipedia, whose API is free and needs no key."""
import os
import re
import time

import requests

from .util import log, retry

API = "https://en.wikipedia.org/w/api.php"
UA = {"User-Agent": "curi-shorts/1.0 (educational video script checker)"}


GAP = 2.0      # seconds between requests: Wikipedia limits bursts, and GitHub machines share addresses
_last = [0.0]
_seen = {}


class Limited(RuntimeError):
    retry_after = 0


@retry(tries=6, base=5)
def _get(**p):
    pause = GAP * float(os.environ.get("CURI_BACKOFF", 1)) - (time.monotonic() - _last[0])
    if pause > 0:
        time.sleep(pause)
    r = requests.get(API, params={"format": "json", "formatversion": 2, "maxlag": 5, **p}, headers=UA, timeout=40)
    _last[0] = time.monotonic()
    if r.status_code in (429, 503):
        e = Limited(f"Wikipedia is busy (HTTP {r.status_code})")
        w = r.headers.get("Retry-After", "")
        e.retry_after = min(120, int(w)) if w.isdigit() else 0
        raise e
    r.raise_for_status()
    j = r.json()
    if j.get("error", {}).get("code") == "maxlag":
        raise Limited("Wikipedia is catching up")
    return j


def article(query):
    """The best matching article, in one request."""
    if query not in _seen:
        ps = _get(action="query", generator="search", gsrsearch=query, gsrlimit=1, prop="extracts|info|pageprops", explaintext=1, exlimit=1, inprop="url").get("query", {}).get("pages", [])
        pg = ps[0] if ps else {}
        ok = "disambiguation" not in pg.get("pageprops", {}) and len(pg.get("extract", "")) >= 600
        _seen[query] = {"title": pg["title"], "url": pg["fullurl"], "text": pg["extract"]} if ok else None
    return _seen[query]


def relevant(text, query, limit=9000):
    """Keep the introduction and the paragraphs that share most words with the question."""
    ps = [p.strip() for p in re.split(r"\n+", text) if len(p.strip()) > 80]
    q = set(re.findall(r"[a-z]{4,}", query.lower()))
    order = sorted(range(len(ps)), key=lambda i: (-(i < 3) * 100 - len(q & set(re.findall(r"[a-z]{4,}", ps[i].lower()))) / (1 + len(ps[i]) / 900), i))
    keep, n = [], 0
    for i in order:
        if n + len(ps[i]) > limit:
            continue
        keep.append(i)
        n += len(ps[i])
    return "\n".join(ps[i] for i in sorted(keep))


def gather(question, queries):
    out, seen = [], set()
    for q in queries[:6]:
        try:
            a = article(q)
        except Exception as e:   # one missing article must not end the run
            log(f"source skipped ({q}): {e}")
            continue
        if a and a["title"] not in seen:
            seen.add(a["title"])
            out.append({"id": f"S{len(out) + 1}", "title": a["title"], "url": a["url"], "text": relevant(a["text"], question + " " + q)})
    return out


flat = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def quote_found(quote, sources):
    """True only when the quoted words really are in one of the sources."""
    q = flat(quote)
    if len(q.split()) < 5:
        return False
    return any(q in flat(s["text"]) for s in sources)
