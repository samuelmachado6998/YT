"""Gathers source text from Wikipedia, whose API is free and needs no key."""
import re

import requests

from .util import retry

API = "https://en.wikipedia.org/w/api.php"
UA = {"User-Agent": "curi-shorts/1.0 (educational video script checker)"}


@retry(tries=5)
def _get(**p):
    r = requests.get(API, params={"format": "json", "formatversion": 2, **p}, headers=UA, timeout=40)
    r.raise_for_status()
    return r.json()


def article(query):
    hits = _get(action="query", list="search", srsearch=query, srlimit=3)["query"]["search"]
    for h in hits:
        pg = _get(action="query", prop="extracts|info|pageprops", explaintext=1, inprop="url", redirects=1, titles=h["title"])["query"]["pages"][0]
        if "disambiguation" in pg.get("pageprops", {}) or len(pg.get("extract", "")) < 600:
            continue
        return {"title": pg["title"], "url": pg["fullurl"], "text": pg["extract"]}
    return None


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
        a = article(q)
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
