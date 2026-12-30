"""Topic -> researched script -> fact check -> storyboard. Every factual claim must quote its source word for word."""
import json
import random
from pathlib import Path

from . import research, validate
from .board import prune
from .llm import ask
from .util import ROOT, config, log

QUEUE = ROOT / "data/topics.txt"

VOICE = """You write and direct viral, truthful 3D-animated YouTube Shorts for a worldwide English-speaking audience.
Style: short spoken sentences, second person, concrete numbers, curiosity that builds. No greetings, no channel intro, no "did you know", no cliches, no hype that the facts cannot carry.
Never invent facts. Never give medical, legal or financial advice. No gore, no self-harm, no dangerous stunts to copy, no politics, no real living people."""


def queued_topic(db):
    """Topics the owner wrote in data/topics.txt come first, top to bottom."""
    if QUEUE.exists():
        for line in QUEUE.read_text(encoding="utf-8").splitlines():
            t = line.strip()
            if t and not t.startswith("#"):
                d = db.duplicate_of(t)
                if not d:
                    return t
                if d != t:
                    log(f"queued topic skipped, too close to {d!r}: {t}")
    return None


def pick_topic(db, forced=None):
    want = forced or queued_topic(db)
    cats = config()["channel"]["categories"]
    if want:
        return ask(f"""The channel owner asked for a video about: {want!r}
Keep the owner's idea. If it is not in English, translate it. Return JSON:
{{"question": "the hook question in English", "category": one of {cats}, "angle": "the most surprising true angle", "queries": ["3 to 5 Wikipedia searches that would verify it"]}}""", VOICE) | {"owner_topic": want}
    recent = db.recent_categories()
    pool = [c for c in cats if c not in recent[:4]] or cats
    used = db.used()[-250:]
    for attempt in range(5):
        cat = random.choice(pool)
        r = ask(f"""Suggest 6 topics in the category {cat!r} for a 40-second animated Short.
Each must be surprising, checkable on Wikipedia, easy to SHOW with 3D people, organs, planets or simple objects, and different from all of these already used:
{json.dumps(used, ensure_ascii=False)}
Return JSON: {{"topics": [{{"question": "hook question", "angle": "the surprising true answer in one sentence", "queries": ["3 to 5 Wikipedia searches"], "appeal": 1-10, "easy_to_animate": 1-10}}]}}""", VOICE, temperature=1.2)
        for t in sorted(r.get("topics", []), key=lambda t: -(t.get("appeal", 0) + t.get("easy_to_animate", 0))):
            if t.get("question") and t.get("queries") and not db.duplicate_of(t["question"]):
                return {**t, "category": cat}
        log("every suggestion was too close to an earlier video, trying again")
    raise RuntimeError("no fresh topic found")


def write_script(topic):
    src = research.gather(topic["question"], topic["queries"])
    if len(src) < 1:
        raise RuntimeError("no usable sources for this topic")
    pack = "\n\n".join(f"[{s['id']}] {s['title']}\n{s['text']}" for s in src)
    notes = ""
    for attempt in range(4):
        r = ask(f"""Question: {topic['question']}
Angle: {topic.get('angle', '')}

SOURCES (your only source of facts):
{pack}

Write the narration, 100 to 140 words in 8 to 11 scenes:
- Scene 1 (3 seconds): the question or a startling true statement.
- Next: set the situation quickly, then escalate step by step, one visual idea per scene.
- About three quarters in: the most surprising fact.
- Last scene: a line that flows straight back into scene 1's opening words, so the video loops.
Write all numbers as words. If the sources contradict the angle, follow the sources.
List every factual claim with an exact quote of 6 to 30 consecutive words copied from the source.
{notes}
Return JSON: {{"title": "under 60 characters, curious and honest", "scenes": [{{"narration": "...", "idea": "what we see"}}],
"claims": [{{"claim": "...", "scene": 1, "source": "S1", "quote": "exact words"}}], "description": "2 sentences", "hashtags": ["#shorts", "3 to 5 more"], "keywords": ["3 to 6 words from the narration worth highlighting"]}}""", VOICE, temperature=.8)
        bad = [c for c in r.get("claims", []) if not research.quote_found(c.get("quote", ""), src)]
        if len(r.get("claims", [])) < 3:
            notes = "Your last answer listed too few claims. List every factual claim."
            continue
        if bad:
            log(f"script attempt {attempt + 1}: {len(bad)} quotes not found in the sources")
            notes = "These quotes were NOT found word for word in the sources. Remove or correct the claims:\n" + json.dumps(bad)
            continue
        problems = fact_check(r, src)
        if not problems:
            r["sources"] = [{"claim": c["claim"], "quote": c["quote"], "url": next(s["url"] for s in src if research.quote_found(c["quote"], [s]))} for c in r["claims"]]
            return r
        log(f"script attempt {attempt + 1}: fact checker objected: {problems}")
        notes = "A fact checker rejected these points. Fix them:\n" + json.dumps(problems)
    raise RuntimeError("could not produce a script that passes the fact check")


def fact_check(script, src):
    """A second, sceptical pass that sees only the narration and the sources."""
    pack = "\n\n".join(f"[{s['id']}] {s['title']}\n{s['text']}" for s in src)
    r = ask(f"""You are a strict fact checker. Compare the narration with the sources.
NARRATION:
{chr(10).join(f"{i + 1}. {s['narration']}" for i, s in enumerate(script['scenes']))}

SOURCES:
{pack}

Report every statement that is wrong, exaggerated, missing important context, or not supported by the sources. Ignore pure rhetoric, questions and common knowledge.
Return JSON: {{"problems": [{{"scene": 1, "statement": "...", "why": "..."}}]}} with an empty list when all is well.""", "You are precise and hard to impress.", temperature=.1)
    return r.get("problems", [])


GUIDE = (Path(__file__).parent / "director_guide.md").read_text(encoding="utf-8")


def storyboard(topic, script, V):
    demo = json.loads((ROOT / "boards/demo_heart.json").read_text())
    base = f"""{GUIDE}

AVAILABLE NOW
{json.dumps(V)}
sfx: {validate.SFX}
fx: {validate.FX}; transitions: {validate.TRANS}; music: {validate.MOODS}; prop anim "do": {validate.DO}

EXAMPLE OF THE FORMAT (another topic: never reuse its shots, colours or order)
{json.dumps(demo['scenes'])}

NOW DIRECT THIS VIDEO. Use the narration exactly as written, one storyboard scene per narration scene.
{json.dumps(script['scenes'], ensure_ascii=False)}

Return JSON: {{"music": "...", "accent": "#ffe13a", "scenes": [...]}}"""
    notes, last = "", None
    for attempt in range(5):
        b = prune(ask(base + notes, VOICE, temperature=.9 if not notes else .4))
        if isinstance(b, list):
            b = {"scenes": b, "music": "wonder"}
        for s, t in zip(b.get("scenes", []), script["scenes"]):
            s["narration"] = t["narration"]
        err = validate.check(b, V)
        if len(b.get("scenes", [])) != len(script["scenes"]):
            err.insert(0, f"need exactly {len(script['scenes'])} scenes")
        if not err:
            return b
        last = err
        log(f"storyboard attempt {attempt + 1}: {len(err)} problems, e.g. {err[0]}")
        notes = "\n\nYOUR PREVIOUS STORYBOARD:\n" + json.dumps(b) + "\n\nPROBLEMS TO FIX (keep everything else):\n- " + "\n- ".join(err)
    raise RuntimeError(f"storyboard never became valid: {last}")


def review(board, V, stills):
    """The model looks at test frames and repairs framing. `stills` = [(scene number, jpeg bytes)]."""
    r = ask(f"""These are test frames of an animated Short, in this order (scene numbers): {[n for n, _ in stills]}. Vertical 9:16, low resolution on purpose, captions are added later at about 73% height.
Storyboard:
{json.dumps([{k: s[k] for k in ('narration', 'set', 'actors', 'props', 'camera') if k in s} for s in board['scenes']])}

{GUIDE}

Judge only real defects: main subject out of frame, cut off, tiny or hidden; objects intersecting faces; empty or black frames; picture unrelated to the narration.
For each defective scene return the complete corrected scene with the same narration. Return JSON: {{"defects": [{{"scene": 1, "problem": "...", "fixed": {{...}}}}]}}; an empty list if all is fine.""", VOICE, images=[b for _, b in stills], temperature=.3)
    r = prune(r)
    new = json.loads(json.dumps(board))
    changed = []
    for d in r.get("defects", []):
        i = int(d.get("scene", 0)) - 1
        if 0 <= i < len(new["scenes"]) and isinstance(d.get("fixed"), dict):
            keep = new["scenes"][i]
            new["scenes"][i] = {**d["fixed"], "narration": keep["narration"]}
            if validate.check(new, V):
                new["scenes"][i] = keep
            else:
                changed.append(i)
                log(f"scene {i + 1} corrected: {d.get('problem')}")
    return new, changed
