"""Topic -> researched script -> fact check -> storyboard. Every factual claim must quote its source word for word."""
import json
import random
from pathlib import Path

from . import lang, research, validate
from .board import prune
from .llm import ask
from .util import ROOT, config, log

QUEUE = ROOT / "data/topics.txt"

VOICE = """You write and direct viral, truthful 3D-animated YouTube Shorts for viewers who speak {language}.
Style: short spoken sentences, second person, concrete numbers, curiosity that builds. No greetings, no channel intro, no "did you know", no cliches, no hype that the facts cannot carry.
Never invent facts. Never give medical, legal or financial advice. No gore, no self-harm, no dangerous stunts to copy, no politics, no real living people.
{style}""".replace("{language}", lang.LANGS[lang.current()]["name"]).replace("{style}", lang.LANGS[lang.current()]["style"])
LANGUAGE = lang.LANGS[lang.current()]["name"]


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


def pick_topic(db, V, forced=None):
    want = forced or queued_topic(db)
    cats = config()["channel"]["categories"]
    if want:
        return ask(f"""The channel owner asked for a video about: {want!r}
Keep the owner's idea. Write every field in English here, for our records and for searching the sources; translate the idea if needed. Return JSON:
{{"question": "the hook question in English", "category": one of {cats}, "angle": "the most surprising true angle", "queries": ["3 to 5 Wikipedia searches that would verify it"]}}""", VOICE, simple=True) | {"owner_topic": want}
    recent = db.recent_categories()
    pool = [c for c in cats if c not in recent[:4]] or cats
    used = db.used()[-250:]
    for attempt in range(5):
        cat = random.choice(pool)
        r = ask(f"""Suggest 6 topics, written in English for our records, in the category {cat!r} for a 40-second animated Short.
Each must be surprising, checkable on Wikipedia, easy to SHOW with 3D people, organs, planets or simple objects, and different from all of these already used:
{json.dumps(used, ensure_ascii=False)}
The film can show ONLY these well, so at least three quarters of the story must play out with them: people ({', '.join(V['characters'])}), organs inside them ({', '.join(V['organs'])}), props ({', '.join(p for p in V['props'] if p not in ('custom', 'text3d'))}), places ({', '.join(V['sets'])}). There are no animals, vehicles, machines or crowds: do not suggest topics about them.
The best topics have one clear cause and effect that unfolds step by step ("what happens if..."), not a biography, a list or a famous anecdote.
Return JSON: {{"topics": [{{"question": "hook question", "angle": "the surprising true answer in one sentence", "queries": ["exact title of the English Wikipedia article whose text states that answer", "2 more article titles"], "appeal": 1-10, "easy_to_animate": 1-10}}]}}""", VOICE, temperature=1.1, simple=True)
        ideas = [t for t in r.get("topics", []) if t.get("question") and t.get("queries") and not db.duplicate_of(t["question"])]
        ideas.sort(key=lambda t: -(t.get("appeal", 0) + t.get("easy_to_animate", 0)))
        t = supported(ideas[:4])
        if t:
            return {**t, "category": cat}
        log(f"no suggestion in {cat!r} is new and answered by its sources, trying again")
    raise RuntimeError("no fresh topic found")


def supported(ideas):
    """Reads the sources first and keeps the idea whose surprising answer they really state, proven by a quote."""
    for t in ideas:
        t["src"] = research.gather(t["question"] + " " + t.get("angle", ""), t["queries"][:3])
    ideas = [t for t in ideas if t["src"]]
    if not ideas:
        return None
    text = "\n\n".join(f"### IDEA {i + 1}: {t['question']}\nExpected answer: {t.get('angle', '')}\n" + "\n".join(f"[{s['title']}] {s['text'][:6000]}" for s in t["src"])
                       for i, t in enumerate(ideas))
    r = ask(f"""Below are video ideas, each followed by its sources. For each idea decide whether the sources themselves answer the question directly and hold enough detail for a forty-second step-by-step explanation. Ignore what you know from elsewhere.
{text}

Return JSON: {{"ideas": [{{"idea": 1, "answered": true, "answer": "the answer according to the sources", "quote": "6 to 30 consecutive words copied from the sources that state it", "surprise": 1-10}}]}}""", VOICE, temperature=.2, simple=True)
    ok = []
    for x in r.get("ideas", []):
        i = int(x.get("idea", 0)) - 1
        if x.get("answered") is True and 0 <= i < len(ideas) and research.quote_found(x.get("quote") or "", ideas[i]["src"]):
            ok.append((x.get("surprise", 0), -i, {**ideas[i], "angle": x.get("answer") or ideas[i].get("angle", "")}))
    log(f"{len(ok)} of {len(ideas)} ideas are answered by their sources")
    return max(ok, key=lambda o: o[:2])[2] if ok else None


def write_script(topic):
    src = topic.get("src") or research.gather(topic["question"], topic["queries"])
    if len(src) < 1:
        raise RuntimeError("no usable sources for this topic")
    pack = "\n\n".join(f"[{s['id']}] {s['title']}\n{s['text']}" for s in src)
    notes, good = "", None

    def again(r, what):   # repair the same draft: a fresh one would only bring fresh mistakes
        return ("YOUR PREVIOUS DRAFT:\n" + json.dumps({k: r.get(k) for k in ("title", "scenes", "claims")}, ensure_ascii=False) + "\n\nEdit that draft. Change only what these points need and copy every other sentence unchanged. " + what)

    for attempt in range(6):
        r = ask(f"""Question: {topic['question']}
Angle: {topic.get('angle', '')}

SOURCES (your only source of facts):
{pack}

Write the narration in {LANGUAGE}, 100 to 130 words in 8 to 11 scenes:
- Scene 1 (3 seconds): the question above, shortened to what a viewer cannot scroll past.
- Tell ONE story: every scene is a step towards answering that question, in the order things happen. No biography, no list of loose facts, no side stories.
- Next: set the situation quickly, then escalate step by step, one visual idea per scene.
- About three quarters in: the most surprising fact, which must be part of the answer.
- Last scene: a complete, natural sentence that closes the story with its consequence for the viewer. Never an unfinished phrase, never a mention of the question or the video.
Write all numbers, units and symbols as words. If the sources contradict the angle, follow the sources, but still answer the question.
List every factual claim with an exact quote of 6 to 30 consecutive words copied from the source.
{notes}
Return JSON: {{"title": "under 60 characters, curious and honest", "scenes": [{{"narration": "...", "idea": "what we see"}}],
"claims": [{{"claim": "...", "scene": 1, "source": "S1", "quote": "exact words"}}], "description": "2 sentences", "hashtags": ["#shorts", "3 to 5 more"], "keywords": ["3 to 6 words from the narration worth highlighting"]}}""", VOICE, temperature=.8)
        bad = [c for c in r.get("claims", []) if not research.quote_found(c.get("quote", ""), src)]
        if len(r.get("claims", [])) < 3:
            notes = again(r, "It listed too few claims. List every factual claim.")
            continue
        if bad:
            log(f"script attempt {attempt + 1}: {len(bad)} quotes not found in the sources")
            notes = again(r, "These quotes were NOT found word for word in the sources. Remove or correct the claims:\n" + json.dumps(bad))
            continue
        problems = fact_check(r, src, topic["question"])
        log(f"script attempt {attempt + 1}: fact checker objected: {problems}" if problems else f"script attempt {attempt + 1}: approved")
        if not any(p.get("serious", True) for p in problems):
            good = r
        if not problems or (good and attempt >= 2):   # after two repairs, points of style alone no longer hold it back
            break
        notes = again(r, "A fact checker rejected these points. Fix them:\n" + json.dumps(problems))
    if not good:
        raise RuntimeError("could not produce a script that passes the fact check")
    good["sources"] = [{"claim": c["claim"], "quote": c["quote"], "url": next(s["url"] for s in src if research.quote_found(c["quote"], [s]))} for c in good["claims"]]
    return good


def fact_check(script, src, question):
    """A second, sceptical pass that sees only the narration and the sources."""
    pack = "\n\n".join(f"[{s['id']}] {s['title']}\n{s['text']}" for s in src)
    r = ask(f"""You are a strict fact checker and story editor. Compare the narration, which is in {LANGUAGE}, with the sources, which are in English.
QUESTION THE VIDEO PROMISES TO ANSWER: {question}
NARRATION:
{chr(10).join(f"{i + 1}. {s['narration']}" for i, s in enumerate(script['scenes']))}

SOURCES:
{pack}

Report statements that are wrong, exaggerated, or not supported by the sources. Allow what a fair editor allows in a forty-second video for the general public: plain words instead of technical ones, rounding, short background needed to follow the story, and leaving out detail that would not change what the viewer believes. Ignore pure rhetoric, questions and common knowledge.
Also report a narration that never answers the question, that is mostly about another subject, whose order would confuse a listener, or that has an unfinished, illogical or ungrammatical sentence, or wording that a native speaker of {LANGUAGE} would never use.
Return JSON: {{"problems": [{{"scene": 1, "statement": "...", "why": "...", "serious": true}}]}}
"serious" is true when a viewer would come away believing something false, or could not follow the story; false for matters of wording or completeness. Return an empty list when all is well.""", "You are precise and fair.", temperature=.1)
    return r.get("problems", [])


GUIDE = (Path(__file__).parent / "director_guide.md").read_text(encoding="utf-8")


def who(V):
    """The cast in words, so that the narration and the clothes fit the person."""
    from engine.characters import PRESETS

    def one(n):
        p = PRESETS[n]
        return f"{n} ({'older ' if p['age'] > .75 else ''}{'man' if p['gender'] > .5 else 'woman'})"
    return ", ".join(one(n) for n in V["characters"])


def storyboard(topic, script, V):
    demo = json.loads((ROOT / "boards/demo_heart.json").read_text())
    base = f"""{GUIDE}

AVAILABLE NOW
{json.dumps(V)}
sfx: {validate.SFX}
fx: {validate.FX}; transitions: {validate.TRANS}; music: {validate.MOODS}; prop anim "do": {validate.DO}

EXAMPLE OF THE FORMAT (another topic: never reuse its shots, colours or order)
{json.dumps(demo['scenes'])}

NOW DIRECT THIS VIDEO. The narration is in {LANGUAGE}: anchors use its own words, and any text3d is in {LANGUAGE}. Use the narration exactly as written, one storyboard scene per narration scene. Give the lead to one of these people and keep them through the video: {who(V)}.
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

Judge only real defects: main subject out of frame, cut off, tiny or hidden; objects intersecting faces; empty or black frames; picture unrelated to the narration; a subject built from primitives that a viewer would not recognise without the narration (replace it with a person, an organ or a library prop).
For each defective scene return the complete corrected scene with the same narration. Return JSON: {{"defects": [{{"scene": 1, "problem": "...", "serious": true, "fixed": {{...}}}}]}}; an empty list if all is fine.
"serious" is true when a viewer would notice at once that something is broken, missing or misleading; false for an edge slightly cropped, a light overlap or a matter of taste.""", VOICE, images=[b for _, b in stills], temperature=.3)
    r = prune(r) or {}
    if not isinstance(r.get("defects", []), list):
        raise RuntimeError("the picture review came back in the wrong form")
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
    return new, changed, [d for d in r.get("defects", []) if isinstance(d, dict)]
