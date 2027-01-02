"""Command line used by the GitHub workflow and by hand.

  python -m pipeline.main plan   [--topic "..."] [--board boards/demo_heart.json]   research, script, storyboard, voice
  python -m pipeline.main render --shard 0                                          render one share of the frames
  python -m pipeline.main finish [--no-publish]                                     captions, sound, checks, upload, register
  python -m pipeline.main fail   --error "..."                                      free the topic after a failed run
  python -m pipeline.main local  --board boards/demo_heart.json                     everything on this computer, no upload
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import soundfile as sf

from . import board as B
from . import lang
from .db import DB
from .util import ROOT, Fatal, config, gh_output, log, save

WORK = Path(os.environ.get("CURI_WORK", ROOT / "work"))
DRAFT = ROOT / "data/draft.json"


SLOW = {"meadow": 3.5, "snow": 1.6, "room": 1.3}   # render time per frame, studio = 1


def shards(tb, n):
    """Split all frames into n contiguous shares: [[(scene, first, last), ...], ...]."""
    cells = [(i, f) for i, s in enumerate(tb["scenes"]) for f in range(int(round(s["duration"] * tb["fps"])))]
    n = max(1, min(n, len(cells)))
    # a landscape takes several times longer per frame than a studio, so its frames count for more
    cost = [0.0]
    for i, _ in cells:
        cost.append(cost[-1] + SLOW.get(tb["scenes"][i].get("set", {}).get("type"), 1))
    cut = [min(range(len(cost)), key=lambda q: abs(cost[q] - cost[-1] * k / n)) for k in range(n + 1)]
    out = []
    for k in range(n):
        part = cells[cut[k]: cut[k + 1]]
        if not part:
            continue
        seg = []
        for i, f in part:
            if seg and seg[-1][0] == i:
                seg[-1][2] = f + 1
            else:
                seg.append([i, f, f + 1])
        out.append(seg)
    return out


def scene_cmd(board_path, scene, out, *extra):
    r = subprocess.run([sys.executable, "-m", "engine.scene", str(board_path), str(scene), str(out), *map(str, extra)], cwd=ROOT)
    if r.returncode:
        raise RuntimeError(f"rendering scene {scene + 1} failed with code {r.returncode}")


def timed(board, cfg):
    from . import tts

    return B.time_board({**board, "fps": cfg["video"]["fps"]}, lambda t: tts.speak(t, board["voice"], cfg["voice"]["speed"], lang.of(board)["tts"]))


def stills(tb, scenes=None):
    """Two cheap test frames per scene."""
    p = WORK / "test/board.json"
    save(p, tb)
    out = []
    for i, s in enumerate(tb["scenes"]):
        if scenes is not None and i not in scenes:
            continue
        n = int(s["duration"] * tb["fps"])
        d = WORK / f"test/{i}-{time.time_ns()}"
        a = int(n * .3)
        scene_cmd(p, i, d, "--frames", f"{a}:{n}", "--step", max(1, int(n * .5)), "--scale", .25, "--samples", 4)
        out += [(i + 1, f.read_bytes()) for f in sorted(d.glob("*.jpg"))]
    return out


def keep(t, **done):
    save(DRAFT, {**{k: v for k, v in t.items() if k != "src"}, "done": done})


def draft(topic):
    """The unfinished video of an earlier attempt, unless another topic was asked for."""
    if DRAFT.exists():
        t = json.loads(DRAFT.read_text(encoding="utf-8"))
        if not topic or topic == t.get("owner_topic"):
            log("continuing the unfinished video:", t["question"])
            return t
    return None


def develop(t, V, cfg):
    """Everything from an idea to a timed, test-rendered storyboard."""
    from . import writer

    done = t.get("done", {})   # work saved by an attempt that ran out of allowance
    s = done.get("script") or writer.write_script(t)
    log("title:", s["title"])
    b = done.get("board")
    if b:   # an unfinished video keeps the people it already has
        V = {**V, "characters": sorted({*V.get("characters", []), *(a.get("character", "adam") for x in b["scenes"] for a in x.get("actors", []))})}
    else:
        keep(t, script=s)
        b = writer.storyboard(t, s, V)
        b.update(language=lang.current(), voice=random.choice(lang.LANGS[lang.current()]["voices"]), keywords=s.get("keywords", []))
        keep(t, script=s, board=b)
    tb, au = timed(b, cfg)
    if not cfg["video"]["min_seconds"] <= tb["seconds"] <= cfg["video"]["max_seconds"]:
        raise RuntimeError(f"narration lasts {tb['seconds']:.0f}s, outside the allowed range")
    # Nobody watches the video before it goes live, so the pictures must pass here or the topic is dropped.
    show = None
    for turn in range(0 if done.get("approved") else 5):   # approved: the pictures already passed, by eye or in an earlier attempt
        b2, changed, defects = writer.review(b, V, stills(tb, show))
        log(f"picture review {turn + 1}: {len(defects)} defects")
        bad = [d for d in defects if d.get("serious", True)]
        if not defects or (turn and not bad):   # after one round of repairs, small flaws of framing are left alone
            break
        if turn == 4 or not changed:
            if len(bad) > 1:
                raise RuntimeError("the pictures are not good enough: " + "; ".join(str(d.get("problem")) for d in defects)[:300])
            break
        b, show = b2, changed
        tb, au = timed(b, cfg)
        keep(t, script=s, board=b)
    return b, tb, au, s


def plan(topic=None, board_path=None):
    cfg, db = config(), DB()
    vid = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    if board_path:
        b = B.load(ROOT / board_path)
        b.setdefault("voice", lang.of(b)["voices"][0])
        meta = dict(topic=b["topic"], category=b.get("category"), title=b["title"], description=b.get("description", b["topic"]), hashtags=b.get("hashtags", ["#shorts"]), sources=b.get("sources", []))
        tb, au = timed(b, cfg)
    else:
        from . import validate, writer

        V = validate.vocabulary()
        V["characters"] = validate.cast(V["characters"], db.recent_casts())   # other faces than in the last videos
        for attempt in range(4):
            t = draft(topic) or writer.pick_topic(db, V, topic)
            log("topic:", t["question"], "|", t.get("category"))
            try:
                b, tb, au, s = develop(t, V, cfg)
                DRAFT.unlink(missing_ok=True)
                break
            except Fatal:
                raise
            except Exception as e:
                # Remember the topic as rejected, so neither the queue nor tomorrow's run gets stuck on it.
                log(f"topic given up: {e}")
                DRAFT.unlink(missing_ok=True)
                db.put(f"{vid}-x{attempt}", status="rejected", topic=t.get("owner_topic") or t["question"], category=t.get("category"), error=str(e)[:500])
                if topic or attempt == 3:
                    raise
        # an owner topic is stored in the owner's own words too, so the queue moves on
        meta = dict(topic=t.get("owner_topic") or t["question"], category=t.get("category"), title=s["title"], description=s["description"], hashtags=s["hashtags"], sources=s["sources"])
    tb["meta"], tb["id"] = meta, vid
    save(WORK / "plan.json", tb)
    for i, a in enumerate(au):
        sf.write(WORK / f"n{i:02d}.wav", a, 24000)
    n = len(shards(tb, cfg["shards"]))
    if not board_path:
        db.put(vid, status="planned", topic=meta["topic"], category=meta["category"], title=meta["title"], description=meta["description"], tags=meta["hashtags"],
               sources=meta["sources"], board=b, seconds=tb["seconds"])
    gh_output(id=vid, shards=list(range(n)))
    log(f"planned {vid}: {tb['seconds']:.1f}s, {len(tb['scenes'])} scenes, {n} shards")


def split(seg, n):
    """Cut one shard into n contiguous parts of equal length."""
    cells = [(i, f) for i, a, b in seg for f in range(a, b)]
    out = []
    for k in range(n):
        part = []
        for i, f in cells[len(cells) * k // n: len(cells) * (k + 1) // n]:
            if part and part[-1][0] == i:
                part[-1][2] = f + 1
            else:
                part.append([i, f, f + 1])
        if part:
            out.append(part)
    return out


def render(shard):
    cfg = config()
    tb = B.load(WORK / "plan.json")
    v = cfg["video"]

    def work(part):
        for i, a, b in part:
            for attempt in range(3):   # frames already on disk are skipped, so a retry continues where it stopped
                try:
                    scene_cmd(WORK / "plan.json", i, WORK / f"frames/{i}", "--frames", f"{a}:{b}", "--scale", v["render_scale"], "--samples", v["samples"])
                    break
                except RuntimeError as e:
                    log(e)
                    if attempt == 2:
                        raise

    # Two renders side by side finish about a third sooner than one: each frame has steps that use a single core.
    with ThreadPoolExecutor(v.get("workers", 2)) as pool:
        list(pool.map(work, split(shards(tb, cfg["shards"])[shard], v.get("workers", 2))))


def text(meta, L=lang.EN):
    tags = [t if t.startswith("#") else "#" + t for t in meta["hashtags"]]
    tags = list(dict.fromkeys(["#shorts"] + [re.sub(r"[^#\w]", "", t).lower() for t in tags]))[:6]
    urls = list(dict.fromkeys(s["url"] for s in meta["sources"]))
    d = meta["description"].strip() + "\n\n" + " ".join(tags)
    if urls:
        d += f"\n\n{L['sources']}:\n" + "\n".join(urls)
    return meta["title"], d + "\n\n" + L["footer"], [t[1:] for t in tags]


def finish(publish=True):
    from . import compose, qa, youtube

    cfg, db = config(), DB()
    tb = B.load(WORK / "plan.json")
    vid = tb["id"]
    row = db.get(vid)
    if row and row["youtube_id"]:
        log("already published as", row["youtube_id"])
        return
    missing = [(i, f) for i, s in enumerate(tb["scenes"]) for f in range(int(round(s["duration"] * tb["fps"]))) if not (WORK / f"frames/{i}/{f:05d}.jpg").exists()]
    if missing:
        raise RuntimeError(f"{len(missing)} frames missing, first: scene {missing[0][0] + 1} frame {missing[0][1]}")
    voices = [sf.read(WORK / f"n{i:02d}.wav")[0] for i in range(len(tb["scenes"]))]
    out = WORK / "video.mp4"
    compose.compose(tb, WORK / "frames", voices, out, seed=int(re.sub(r"\D", "", vid)) % 100000)
    ok, rep = qa.check(out, tb)
    log("quality check:", json.dumps(rep))
    title, desc, tags = text(tb["meta"], lang.of(tb))
    save(WORK / "video.json", dict(id=vid, title=title, description=desc, tags=tags, quality=rep))
    if not ok:
        raise RuntimeError("quality check failed: " + "; ".join(rep["errors"]))
    if row:
        db.put(vid, status="rendered", qa=rep)
    if not publish:
        log("not publishing, as requested")
    elif not youtube.configured():
        log("YouTube is not connected yet; the video stays in this run's files")
    else:
        p = cfg["publish"]
        yt = youtube.upload(out, title, desc, tags, p["privacy"], p["category_id"], p["synthetic_media_label"], p["notify_subscribers"], lang.of(tb)["youtube"])
        log(f"uploaded: https://www.youtube.com/shorts/{yt} ({p['privacy']})")
        if row:
            db.put(vid, status="published" if p["privacy"] == "public" else "uploaded", youtube_id=yt, privacy=p["privacy"])
        gh_output(youtube=yt)


def check():
    """Tests the four keys without making or uploading anything. Prints only whether each one works."""
    from . import llm, youtube
    from .util import secret

    bad = 0
    for k in ("GEMINI_API_KEY", *youtube.KEYS):
        ok = bool(secret(k))
        bad += not ok
        log(f"{k}: {'present' if ok else 'MISSING'}")
    body = {"contents": [{"parts": [{"text": 'Return JSON: {"ok": true}'}]}], "generationConfig": {"responseMimeType": "application/json"}}
    for m in config()["llm"]["models"]:   # one model out of allowance is no fault: the next one takes over
        try:
            llm._call(m, body)
            log(f"{m}: works")
        except Exception as e:
            log(f"{m}: not now: {str(e)[:300]}")
    for name, fn in (("Gemini", lambda: llm.ask('Return JSON: {"ok": true}')), ("YouTube sign-in", youtube.token)):
        try:
            fn()
            log(f"{name}: works")
        except Exception as e:
            bad += 1
            log(f"{name}: FAILED: {str(e)[:300]}")
    last = next((r["youtube_id"] for r in DB().c.execute("select youtube_id from videos where youtube_id is not null order by created desc limit 1")), None)
    if last:
        log(f"last video {last}: {({True: 'anyone can watch it', False: 'NOT visible to the public'}).get(youtube.visible(last), 'visibility unknown')}")
    if bad:
        raise SystemExit(1)


def fail(msg):
    db = DB()
    p = WORK / "plan.json"
    if p.exists():
        vid = B.load(p)["id"]
        r = db.get(vid)
        if r and not r["youtube_id"]:
            db.put(vid, status="failed", error=msg[:500])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["plan", "render", "finish", "fail", "local", "check"])
    ap.add_argument("--topic")
    ap.add_argument("--board")
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--no-publish", action="store_true")
    ap.add_argument("--error", default="failed")
    q = ap.parse_args()
    if q.cmd == "plan":
        plan(q.topic or None, q.board or None)
    elif q.cmd == "render":
        render(q.shard)
    elif q.cmd == "finish":
        finish(not q.no_publish)
    elif q.cmd == "check":
        check()
    elif q.cmd == "fail":
        fail(q.error)
    else:
        plan(q.topic or None, q.board or None)
        tb = B.load(WORK / "plan.json")
        for k in range(len(shards(tb, config()["shards"]))):
            render(k)
        finish(False)


if __name__ == "__main__":
    main()
