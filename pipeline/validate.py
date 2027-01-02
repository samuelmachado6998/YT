"""Checks a storyboard against what the 3D engine can really build. Its messages are fed back to the writer model."""
import re

from .board import norm

SFX = "heartbeat fastbeat boom impact bodyfall whoosh riser powerdown flatline ringing zap gasp pop ding sparkle tick clang explosion thunder splash wind rumble fire".split()
MOODS = "tension wonder epic playful dark space".split()
TRANS = "whip zoom flash cut".split()
FX = "flash darken tunnel shake cold".split()
DO = "move rotate spin scale appear vanish shake drop pulse beat stop flutter breathe glow fade_color level squash".split()


def vocabulary():
    from engine import characters, props, rig, scene, sets

    return dict(characters=list(characters.PRESETS), poses=list(rig.POSES), expressions=list(rig.EXPRESSIONS), props=props.ALL, sets=list(sets.SETS), shots=list(scene.SHOTS),
                organs=list(props.ORGANS), shapes=["box", "sphere", "cylinder", "cone", "torus", "capsule"])


def cast(names, recent, size=4):
    """The characters a new video may use: those not seen lately, in random order. `recent` = casts of the last videos, newest first."""
    import random

    age = {n: next((i for i, c in enumerate(recent) if n in c), len(recent)) for n in names}
    names = random.sample(list(names), len(names))
    return sorted(names, key=lambda n: -age[n])[:size]


def check(b, V, seconds=(28, 58)):
    """List of problems, empty when the storyboard can be built."""
    try:
        return _check(b, V, seconds)
    except (TypeError, AttributeError, KeyError, ValueError) as x:
        return [f"a field has the wrong type or shape ({type(x).__name__}: {x})"]


def _check(b, V, seconds):
    e = []

    def one(v, allowed, where):
        if v not in allowed:
            e.append(f"{where}: {v!r} is not available. Use one of: {', '.join(allowed)}")

    def vec(v, where, lim=30):
        if not (isinstance(v, (list, tuple)) and len(v) == 3 and all(isinstance(x, (int, float)) and abs(x) <= lim for x in v)):
            e.append(f"{where}: needs three numbers within +-{lim}, got {v!r}")

    def hexc(v, where):
        if v is not None and not (isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v)):
            e.append(f"{where}: colour must look like #1668d8, got {v!r}")

    def times(node, words, where):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("t", "until") and isinstance(v, str):
                    m = re.fullmatch(r"@((?:[^+\-#]|-(?=[A-Za-z]))+)(?:#(\d+))?([+-]\d*\.?\d+)?", v.strip())
                    if m:
                        if norm(m[1]) not in words:
                            e.append(f"{where}: anchor {v!r} is not a word of this scene's narration")
                    elif not re.fullmatch(r"-?\d+(\.\d+)?%?", v.strip()):
                        e.append(f"{where}: bad time {v!r}")
                else:
                    times(v, words, where)
        elif isinstance(node, list):
            for x in node:
                times(x, words, where)

    if not isinstance(b.get("scenes"), list) or not 5 <= len(b["scenes"]) <= 14:
        return ["scenes: need between 5 and 14 scenes"]
    one(b.get("music"), MOODS, "music")
    plain = [i + 1 for i, s in enumerate(b["scenes"]) if not s.get("actors") and (s.get("set") or {}).get("type") != "vessel" and all(p.get("type") in ("custom", "text3d") for p in s.get("props", []))]
    if len(plain) > len(b["scenes"]) // 4:
        e.append(f"scenes {plain} show only custom shapes or text, which look crude. At most {len(b['scenes']) // 4} scenes may; put a person, an organ or a library prop at the centre of the others")
    total = 0
    for i, s in enumerate(b["scenes"]):
        w = f"scene {i + 1}"
        if not str(s.get("narration", "")).strip():
            e.append(f"{w}: narration is empty")
            continue
        words = {norm(x) for x in s["narration"].split()}
        total += len(s["narration"].split())
        if len(s["narration"].split()) > 26:
            e.append(f"{w}: narration has more than 26 words; split the scene so the picture changes more often")
        if re.search(r"\d", s["narration"]):
            e.append(f"{w}: write numbers as words in the narration, so voice and captions stay in step")
        times({k: v for k, v in s.items() if k not in ("narration", "description")}, words, w)
        st = s.get("set") or {}
        one(st.get("type", "studio"), V["sets"], f"{w} set")
        hexc(st.get("color"), f"{w} set colour")
        ids = set()
        if not s.get("actors") and not s.get("props") and st.get("type") != "vessel":
            e.append(f"{w}: nothing to look at; add an actor or a prop")
        if len(s.get("actors", [])) > 3:
            e.append(f"{w}: at most 3 actors")
        for a in s.get("actors", []):
            n = f"{w} actor {a.get('id')}"
            ids.add(a.get("id"))
            one(a.get("character", "adam"), V["characters"], n)
            if "loc" in a:
                vec(a["loc"], n + " loc", 8)
            for q in a.get("poses", []):
                one(q.get("pose"), V["poses"], n + " pose")
            for q in a.get("expressions", []):
                one(q.get("name"), V["expressions"], n + " expression")
            for q in a.get("walks", []):
                vec(q.get("to"), n + " walk to", 12)
                if "t" not in q or "until" not in q:
                    e.append(f"{n}: a walk needs t and until")
            for q in a.get("flies", []):
                vec(q.get("to"), n + " flies to", 12)
                if "t" not in q or "until" not in q:
                    e.append(f"{n}: flies needs t and until")
            for x in a.get("xray", []):
                one(x.get("region", "chest"), ["chest", "head"], n + " xray region")
                for o in x.get("organs", []):
                    one(o.get("type"), V["organs"], n + " xray organ")
            for p in a.get("holds", []) + a.get("wears", []):
                one(p.get("type"), V["props"], n + " held/worn prop")
            for g, val in (("top", ["tshirt", "longsleeve", "tank"]), ("bottom", ["jeans", "skirt"])):
                if g in a:
                    if not (isinstance(a[g], list) and len(a[g]) == 2):
                        e.append(f"{n}: {g} must be [kind, colour]")
                    else:
                        one(a[g][0], val, f"{n} {g}")
                        hexc(a[g][1], f"{n} {g}")
        for p in s.get("props", []):
            n = f"{w} prop {p.get('type')}"
            ids.add(p.get("id", p.get("type")))
            one(p.get("type"), V["props"], n)
            hexc(p.get("color"), n)
            if "loc" in p:
                vec(p["loc"], n + " loc")
            if not .01 <= float(p.get("scale", 1)) <= 40:
                e.append(f"{n}: scale out of range")
            for a in p.get("anim", []):
                one(a.get("do"), DO, n + " anim")
                if a.get("do") in ("move", "rotate"):
                    vec(a.get("to"), n + " anim to", 720)
                if a.get("do") in ("scale", "glow", "fade_color", "level") and not isinstance(a.get("to"), (int, float)):
                    e.append(f"{n}: {a.get('do')} needs a number in 'to'")
            if p.get("type") == "custom":
                if not p.get("parts"):
                    e.append(f"{n}: custom needs parts")
                for q in p.get("parts", []):
                    one(q.get("shape"), V["shapes"], n + " part")
                    vec(q.get("size", [1, 1, 1]), n + " part size")
                    vec(q.get("loc", [0, 0, 0]), n + " part loc")
                    hexc(q.get("color"), n + " part")
        cams = s.get("camera") or []
        if not cams:
            e.append(f"{w}: camera is missing")
        for c in cams:
            t = c.get("target")
            if isinstance(t, str):
                if t.split(".")[0] not in ids:
                    e.append(f"{w} camera: target {t!r} is not an actor or prop of this scene ({', '.join(map(str, ids))})")
            else:
                vec(t, f"{w} camera target")
            if "shot" in c:
                one(c["shot"], V["shots"], f"{w} camera shot")
            if "dist" in c and not .3 <= float(c["dist"]) <= 40:
                e.append(f"{w} camera: dist out of range")
        for q in s.get("sfx", []):
            one(q.get("name"), SFX, f"{w} sfx")
        for q in s.get("fx", []):
            one(q.get("type"), FX, f"{w} fx")
        one(s.get("transition", "cut"), TRANS, f"{w} transition")
        one(s.get("captions", "low"), ["low", "top"], f"{w} captions")
    if not 75 <= total <= 165:
        e.append(f"the whole narration has {total} words; aim for 100 to 140 (35 to 50 seconds)")
    return e[:25]
