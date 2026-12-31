"""SQLite register of every video. The file lives in the repository, so its history is the backup."""
import json
import re
import sqlite3
import time
from difflib import SequenceMatcher

from .board import plain
from .util import ROOT

SCHEMA = """
create table if not exists videos(
  id text primary key, topic text not null, category text, title text, description text, tags text,
  status text not null, youtube_id text unique, privacy text, seconds real, qa text, sources text, board text,
  error text, created text not null, updated text not null);
create table if not exists events(at text, video text, what text);
"""
STOP = set("a an and are at be by can could did do does for from happen happened happens has have how if in into is it its of on or so than that the their they o os as um uma de do da dos das em no na nos nas ao se que como quando porque seu sua teu tua voce acontece aconteceria acontecia faz fica com por para sem e ou this to was were what when where which who why will with would you your really actually".split())
now = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def stems(s):
    w = [x for x in re.findall(r"[a-z0-9]+", plain(s)) if x not in STOP]
    return {re.sub(r"(ing|ed|es|s)$", "", x) if len(x) > 4 else x for x in w}


def similarity(a, b):
    A, B = stems(a), stems(b)
    if not A or not B:
        return 0.0
    overlap = len(A & B) / min(len(A), len(B)) if min(len(A), len(B)) > 1 else len(A & B) / max(len(A), len(B))
    jac = len(A & B) / len(A | B)
    return max(.5 * overlap + .5 * jac, SequenceMatcher(None, " ".join(sorted(A)), " ".join(sorted(B))).ratio() * .9)


class DB:
    def __init__(self, path=None):
        self.c = sqlite3.connect(path or ROOT / "data/curi.sqlite")
        self.c.row_factory = sqlite3.Row
        self.c.executescript(SCHEMA)

    def used(self):
        """Topics that count as taken. A failed video frees its topic."""
        return [r["topic"] for r in self.c.execute("select topic from videos where status != 'failed' order by created")]

    def duplicate_of(self, topic, limit=.62, ignore=None):
        best = max(((similarity(topic, r["topic"]), r["topic"]) for r in self.c.execute("select id, topic from videos where status != 'failed'") if r["id"] != ignore), default=(0, None))
        return best[1] if best[0] >= limit else None

    def recent_categories(self, n=6):
        return [r[0] for r in self.c.execute("select category from videos where status != 'failed' order by created desc limit ?", (n,))]

    def recent_casts(self, n=4):
        """Characters seen in each of the last n videos, newest first."""
        out = []
        for r in self.c.execute("select board from videos where status not in ('failed', 'rejected') and board is not null order by created desc limit ?", (n,)):
            try:
                scenes = json.loads(r["board"]).get("scenes", [])
            except (ValueError, AttributeError):
                continue
            out.append({a.get("character", "adam") for s in scenes for a in s.get("actors", [])})
        return out

    def put(self, id, **k):
        k = {a: json.dumps(b, ensure_ascii=False) if isinstance(b, (dict, list)) else b for a, b in k.items()}
        row = self.c.execute("select 1 from videos where id=?", (id,)).fetchone()
        k["updated"] = now()
        with self.c:
            if row:
                self.c.execute(f"update videos set {','.join(a + '=?' for a in k)} where id=?", (*k.values(), id))
            else:
                k = {"id": id, "created": now(), "status": "planned", **k}
                self.c.execute(f"insert into videos({','.join(k)}) values({','.join('?' * len(k))})", tuple(k.values()))
            self.c.execute("insert into events values(?,?,?)", (now(), id, k.get("status", "update")))

    def get(self, id):
        r = self.c.execute("select * from videos where id=?", (id,)).fetchone()
        return dict(r) if r else None
