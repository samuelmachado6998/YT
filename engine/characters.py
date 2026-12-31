"""Builds a rigged, dressed human with hair, eyes and facial shape keys from a small preset."""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import materials as M
from . import mpfb

PRESETS = {
    "adam": dict(gender=1.0, age=0.5, muscle=0.62, weight=0.5, height=0.55, race="caucasian", tone="#d9925f", iris="#4c6470",
                 hair="short", hair_color="#20140d", top=("tshirt", "#17181b"), bottom=("jeans", "#33537d"), shoes="#e9e9ea", stubble=0.25,
                 face={"head/head-oval": .5, "chin/chin-jaw-drop-incr": .1, "nose/nose-scale-horiz-decr": .3}),
    "maya": dict(gender=0.0, age=0.48, muscle=0.5, weight=0.45, height=0.5, race="asian", tone="#d8955f", iris="#3a2415",
                 hair="long", hair_color="#120c0a", top=("tshirt", "#c8453b"), bottom=("jeans", "#24324a"), shoes="#f2f2f2",
                 face={"head/head-oval": .7}),
    "kofi": dict(gender=1.0, age=0.52, muscle=0.7, weight=0.52, height=0.6, race="african", tone="#6b432c", iris="#2a170d",
                 hair="buzz", hair_color="#0c0908", top=("tshirt", "#e0a52b"), bottom=("jeans", "#2b2f36"), shoes="#f2f2f2", stubble=0.2,
                 face={"head/head-square": .3}),
    "elena": dict(gender=0.0, age=0.55, muscle=0.5, weight=0.5, height=0.5, race="caucasian", tone="#e2a57c", iris="#4d6b3c",
                  hair="long", hair_color="#5a3018", top=("tshirt", "#2f8f83"), bottom=("jeans", "#33537d"), shoes="#d9d9d9",
                  face={"head/head-round": .3}),
    "walter": dict(gender=1.0, age=0.85, muscle=0.45, weight=0.58, height=0.5, race="caucasian", tone="#d69a74", iris="#6a8296",
                   hair="buzz", hair_color="#8b8782", top=("tshirt", "#4a5c44"), bottom=("jeans", "#4c4a45"), shoes="#3a2c22", stubble=0.1,
                   face={"head/head-rectangular": .4}),
    "leo": dict(gender=1.0, age=0.42, muscle=0.5, weight=0.42, height=0.52, race="asian", tone="#dba274", iris="#2b1a10",
                hair="short", hair_color="#0e0b0a", top=("longsleeve", "#e4e1d8"), bottom=("jeans", "#2c3a4f"), shoes="#c94f3d",
                face={"head/head-round": .35, "nose/nose-scale-horiz-incr": .2}),
    "nia": dict(gender=0.0, age=0.5, muscle=0.55, weight=0.48, height=0.52, race="african", tone="#7d4d31", iris="#23140b",
                hair="buzz", hair_color="#120b08", top=("tshirt", "#e2683c"), bottom=("jeans", "#2f3e63"), shoes="#f2f2f2",
                face={"head/head-oval": .5}),
    "ravi": dict(gender=1.0, age=0.58, muscle=0.5, weight=0.62, height=0.5, race="caucasian", tone="#a8693f", iris="#2a190e",
                 hair="short", hair_color="#120d0b", top=("tshirt", "#6a4c93"), bottom=("jeans", "#3b3f47"), shoes="#2b2b2e", stubble=0.6,
                 face={"head/head-square": .35, "nose/nose-scale-horiz-incr": .25, "chin/chin-jaw-drop-incr": .15}),
    "sofia": dict(gender=0.0, age=0.46, muscle=0.5, weight=0.55, height=0.46, race="caucasian", tone="#bd8055", iris="#3b2414",
                  hair="long", hair_color="#1d100b", top=("tshirt", "#f0c23b"), bottom=("jeans", "#3f6a9a"), shoes="#ffffff",
                  face={"head/head-round": .5, "nose/nose-scale-horiz-decr": .2}),
    "bruno": dict(gender=1.0, age=0.6, muscle=0.55, weight=0.82, height=0.58, race="caucasian", tone="#dba486", iris="#5a7a8c",
                  hair="short", hair_color="#8a4a22", top=("tshirt", "#2e7d5b"), bottom=("jeans", "#394b66"), shoes="#6b4a33", stubble=0.7,
                  face={"head/head-round": .6}),
    "helena": dict(gender=0.0, age=0.86, muscle=0.42, weight=0.55, height=0.46, race="caucasian", tone="#e0ab8c", iris="#54707f",
                   hair="short", hair_color="#c9c5bf", top=("longsleeve", "#7a3b57"), bottom=("jeans", "#4a4f5c"), shoes="#40312a",
                   face={"head/head-oval": .5}),
}

FACE_UNITS = ["eye-left-closure", "eye-right-closure", "eye-left-opened-up", "eye-right-opened-up", "eyebrows-left-down",
              "eyebrows-right-down", "eyebrows-left-up", "eyebrows-right-up", "eyebrows-left-inner-up", "eyebrows-right-inner-up",
              "mouth-open", "mouth-corner-puller", "mouth-depression", "mouth-retraction", "mouth-parling", "mouth-compression", "mouth-pursing"]


def _extract(src, name, keep_face):
    """Copy `src` keeping only faces accepted by keep_face(face, group_index_lookup). Shape keys and weights survive."""
    ob = src.copy()
    ob.data = src.data.copy()
    ob.name = name
    bpy.context.scene.collection.objects.link(ob)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.verts.ensure_lookup_table()
    drop = [f for f in bm.faces if not keep_face(f)]
    bmesh.ops.delete(bm, geom=drop, context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.to_mesh(ob.data)
    bm.free()
    for md in list(ob.modifiers):
        if md.type == "MASK":
            ob.modifiers.remove(md)
    ob.data.materials.clear()
    for p in ob.data.polygons:
        p.use_smooth = True
        p.material_index = 0
    return ob


def _attr(me, name, values, kind="FLOAT"):
    a = me.attributes.get(name) or me.attributes.new(name, kind, "POINT")
    if kind == "FLOAT":
        a.data.foreach_set("value", np.asarray(values, np.float32))
    else:
        a.data.foreach_set("vector", np.asarray(values, np.float32).ravel())


def _co(me):
    a = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", a)
    return a.reshape(-1, 3)


def _subsurf(ob, render=1):
    md = ob.modifiers.new("sub", "SUBSURF")
    md.levels = render
    md.render_levels = render


def _garment(human, name, tights, planes, offset, relax, body_bvh, mat, loosen=None, thickness=0.004):
    ob = _extract(human, name, tights)
    if ob.data.shape_keys:
        ob.shape_key_clear()
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    for co, no, region in planes:
        co, no = Vector(co), Vector(no)
        vs = {v for v in bm.verts if region(v.co)}
        geom = [e for e in list(bm.verts) + list(bm.edges) + list(bm.faces)
                if (e in vs if isinstance(e, bmesh.types.BMVert) else all(v in vs for v in e.verts))]
        bmesh.ops.bisect_plane(bm, geom=geom, plane_co=co, plane_no=no, clear_outer=True, dist=1e-5)
    # keep the largest island
    seen, best = set(), []
    for v in bm.verts:
        if v in seen:
            continue
        st, isl = [v], []
        seen.add(v)
        while st:
            x = st.pop()
            isl.append(x)
            for e in x.link_edges:
                o = e.other_vert(x)
                if o not in seen:
                    seen.add(o)
                    st.append(o)
        best = max(best, isl, key=len)
    keep = set(best)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v not in keep], context="VERTS")
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * offset
    inner = [v for v in bm.verts if not v.is_boundary]
    for _ in range(relax):
        bmesh.ops.smooth_vert(bm, verts=inner, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    if loosen:
        for v in bm.verts:
            v.co = loosen(v.co)
    # never let relaxed cloth sink into the body
    for v in bm.verts:
        hit, no, _, dist = body_bvh.find_nearest(v.co)
        if hit is not None:
            d = (v.co - hit).dot(no)
            if d < offset * 0.7:
                v.co = hit + no * offset * 0.7
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(ob.data)
    bm.free()
    sol = ob.modifiers.new("solid", "SOLIDIFY")
    sol.thickness = thickness
    sol.offset = 1
    _subsurf(ob, 1)
    ob.data.materials.append(mat)
    return ob


def _strands(name, roots, normals, flow, length, segs, radius, mat, seed=0, clump=0.15, gravity=0.0, avoid=None, lift=0.35):
    """Hair curves as numpy strands: grow along the surface flow, bend with gravity and stay outside `avoid`."""
    rng = np.random.default_rng(seed)
    n = len(roots)
    ln = length * rng.uniform(0.75, 1.1, n)
    pts = np.zeros((n, segs, 3), np.float32)
    pts[:, 0] = roots
    d = normals * lift + flow * (1 - lift) + rng.normal(0, clump, (n, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    step = (ln / (segs - 1))[:, None]
    for s in range(1, segs):
        p = pts[:, s - 1] + d * step
        d = d + flow * 0.25 + np.array([0, 0, -gravity])
        if avoid is not None:
            for i in range(n):
                h, no, _, _ = avoid.find_nearest(p[i])
                if h is not None:
                    gap = (Vector(p[i]) - h).dot(no)
                    want = 0.004 + 0.008 * min(1, s / segs * 2) * (0.4 + 0.6 * ((i * 7919) % 97) / 97)
                    if gap < want:
                        p[i] += np.array(no) * (want - gap)
        pts[:, s] = p
        d = pts[:, s] - pts[:, s - 1] + (flow * 0.15 + np.array([0, 0, -gravity])) * step
        d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
    hc = bpy.data.hair_curves.new(name)
    hc.add_curves([segs] * n)
    hc.attributes["position"].data.foreach_set("vector", pts.ravel())
    rad = hc.attributes.get("radius") or hc.attributes.new("radius", "FLOAT", "POINT")
    taper = np.linspace(1, 0.25, segs, dtype=np.float32) * radius
    rad.data.foreach_set("value", np.tile(taper, n).astype(np.float32))
    hc.materials.append(mat)
    ob = bpy.data.objects.new(name, hc)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _sample_surface(verts, tris, dens, n, rng):
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    cr = np.cross(b - a, c - a)
    area = np.linalg.norm(cr, axis=1)
    w = area * dens[tris].mean(1)
    idx = rng.choice(len(tris), n, p=w / w.sum())
    u, v = rng.random(n), rng.random(n)
    f = u + v > 1
    u[f], v[f] = 1 - u[f], 1 - v[f]
    p = a[idx] + (b - a)[idx] * u[:, None] + (c - a)[idx] * v[:, None]
    no = cr[idx] / area[idx][:, None]
    return p, no, idx, u, v


def build(preset="adam", name=None, **over):
    P = {**PRESETS[preset], **over}
    name = name or preset
    HS, TS, tdir = mpfb.load()
    info = TS.get_default_macro_info_dict()
    info.update(gender=P["gender"], age=P["age"], muscle=P["muscle"], weight=P["weight"], height=P["height"], proportions=0.7)
    info["race"] = {k: 1.0 if k == P["race"] else 0.0 for k in ("asian", "caucasian", "african")}
    h = HS.create_human(macro_detail_dict=info)
    for t, w in P.get("face", {}).items():
        f = tdir / f"{t}.target.gz"
        if f.exists():
            TS.load_target(h, str(f), weight=w)
    TS.bake_targets(h)
    rig = HS.add_builtin_rig(h, "default")
    rig.name = name
    for u in FACE_UNITS:
        TS.load_target(h, str(tdir / f"expression/units/{P['race']}/{u}.target.gz"), weight=0.0, name=u)
    B = rig.data.bones
    gi = {g.name: g.index for g in h.vertex_groups}
    member = {}
    for v in h.data.vertices:
        for g in v.groups:
            if g.weight > 0.5:
                member.setdefault(g.group, set()).add(v.index)
    grp = lambda n: member.get(gi[n], set())
    inside = lambda s: (lambda f: all(v.index in s for v in f.verts))
    parts = {}

    # --- skin
    t0 = M.rgba(P["tone"])
    skin_mat = M.skin(name + "_skin", P["tone"], lip=(t0[0] * .72, t0[1] * .42, t0[2] * .50),
                      blush=(min(1, t0[0] * 1.02), t0[1] * .62, t0[2] * .62))
    body = _extract(h, name + "_body", inside(grp("body")))
    me = body.data
    co = _co(me)
    eyeL, eyeR = B["eye.L"].head_local, B["eye.R"].head_local
    lips = np.zeros(len(co))
    ears = np.zeros(len(co))
    for v in me.vertices:
        for g in v.groups:
            if g.group == gi["lips"]:
                lips[v.index] = g.weight
            if g.group == gi["ears"]:
                ears[v.index] = g.weight
    mouth = co[lips > 0.5].mean(0)
    tip = co[(np.abs(co[:, 0]) < 0.01) & (co[:, 2] > mouth[2]) & (co[:, 2] < eyeL.z)]
    tip = tip[tip[:, 1].argmin()]
    blob = lambda c, r: np.exp(-(np.linalg.norm(co - np.array(c), axis=1) / r) ** 2)
    blush = 0.30 * blob(tip, .014) + ears * 0.25
    for e in (eyeL, eyeR):
        blush += 0.30 * blob((e.x * 1.35, e.y - .02, (e.z + mouth[2]) / 2 - .002), .02) + 0.22 * blob((e.x, e.y - .03, e.z - .012), .012)
    _attr(me, "lips", np.clip(lips, 0, 1) * 0.55)
    _attr(me, "blush", np.clip(blush, 0, 1))
    jaw = np.clip((mouth[2] + .012 - co[:, 2]) / .03, 0, 1) * (co[:, 2] > mouth[2] - .07) * (co[:, 1] < eyeL.y + .07) * (1 - np.clip(lips, 0, 1))
    _attr(me, "stubble", jaw * P.get("stubble", 0))
    body.data.materials.append(skin_mat)
    _subsurf(body, 1)
    parts["body"] = body
    bvh = BVHTree.FromPolygons([v.co for v in me.vertices], [p.vertices[:] for p in me.polygons])

    # --- eyes, teeth, lashes
    em = M.eye(name + "_eye", P["iris"])
    for s in "lr":
        ob = _extract(h, f"{name}_eye_{s}", inside(grp(f"helper-{s}-eye")))
        c = _co(ob.data)
        ctr = (c.max(0) + c.min(0)) / 2
        _attr(ob.data, "eyepos", (c - ctr) / ((c.max(0) - c.min(0))[0] / 2), "FLOAT_VECTOR")
        ob.data.materials.append(em)
        _subsurf(ob, 2)
        parts["eye_" + s] = ob
    teeth = _extract(h, name + "_teeth", inside(grp("helper-upper-teeth") | grp("helper-lower-teeth")))
    teeth.data.materials.append(M.simple(name + "_teeth", "#e8e2d4", 0.25, coat=.5))
    tongue = _extract(h, name + "_tongue", inside(grp("helper-tongue")))
    tongue.data.materials.append(M.simple(name + "_tongue", "#a84848", 0.35))
    lash = _extract(h, name + "_lashes", inside(set().union(*(grp(f"helper-{s}-eyelashes-{i}") for s in "lr" for i in (1, 2)))))
    lash.data.materials.append(M.simple(name + "_lash", "#1a100c", 0.6, alpha=0.38))
    parts.update(teeth=teeth, tongue=tongue, lashes=lash)

    # --- hair
    hm = M.hair(name + "_hair", P["hair_color"])
    rng = np.random.default_rng(4)
    me.calc_loop_triangles()
    tris = np.array([t.vertices[:] for t in me.loop_triangles])
    scalp = np.zeros(len(co))
    for v in me.vertices:
        for g in v.groups:
            if g.group == gi["scalp"]:
                scalp[v.index] = g.weight
    top = co[scalp > .5]
    ctr = top.mean(0)
    crown = np.array([0, top[:, 1].max() * .55 + top[:, 1].min() * .45, top[:, 2].max()])
    style = P["hair"]
    if style != "none" and len(top):
        cnt = {"buzz": 26000, "short": 20000, "long": 13000}[style]
        p, no, *_ = _sample_surface(co, tris, scalp, cnt, rng)
        out = p - crown
        flow = out - (out * no).sum(1, keepdims=True) * no
        flow[:, 0] += 0.6 * (0.035 - p[:, 0]) if style == "short" else 0   # soft side sweep
        flow /= np.linalg.norm(flow, axis=1, keepdims=True) + 1e-9
        if style == "buzz":
            hr = _strands(name + "_hair", p, no, flow, .006, 3, .00035, hm, lift=.7)
        elif style == "short":
            ln = .022 + .03 * np.clip((p[:, 2] - ctr[2] + .02) / .08, 0, 1)
            hr = _strands(name + "_hair", p, no, flow, ln, 7, .00034, hm, gravity=.22, avoid=bvh, lift=.18, clump=.09)
        else:
            side = np.sign(p[:, 0] + 1e-6) * np.clip(np.abs(p[:, 0]) / .03, .3, 1)
            flow = np.c_[side * .42, .8 + 0 * side, -.5 + 0 * side]
            flow -= (flow * no).sum(1, keepdims=True) * no
            flow /= np.linalg.norm(flow, axis=1, keepdims=True) + 1e-9
            hr = _strands(name + "_hair", p, no, flow, .25, 14, .0005, hm, gravity=1.3, avoid=bvh, lift=.12, clump=.05)
        parts["hair"] = hr
        # a dark undercoat hides the scalp between strands
        cap = _extract(h, name + "_cap", inside(grp("scalp")))
        cap.shape_key_clear()
        c2 = _co(cap.data)
        nn = np.array([v.normal[:] for v in cap.data.vertices])
        cap.data.vertices.foreach_set("co", (c2 + nn * .0012).ravel())
        cap.data.materials.append(M.simple(name + "_cap", P["hair_color"], .7))
        parts["cap"] = cap

    # --- eyebrows as strands that follow the face shape keys
    kb = me.shape_keys.key_blocks
    base = np.empty(len(co) * 3, np.float32)
    kb[0].data.foreach_get("co", base)
    base = base.reshape(-1, 3)
    verts, faces, carry = [], [], []
    fem = P["gender"] < .5
    for sx in (1, -1):
        e = eyeL if sx > 0 else eyeR
        for i in range(420 if fem else 560):
            t = rng.random()
            x = e.x + sx * (-.017 + .043 * t)
            arch = .0150 + .0028 * math.sin(math.pi * min(1, t * .9 + .05)) - .0035 * t
            half = (.0016 if fem else .0023) * (1 - .65 * t) * min(1, .45 + t * 4)
            z = e.z + arch + rng.uniform(-half, half)
            hit, no, fi, _ = bvh.ray_cast(Vector((x, e.y - .12, z)), Vector((0, 1, 0)))
            if hit is None:
                continue
            up = .9 * (1 - t) - .25
            d = Vector((sx * 1.0, .25, up + rng.normal(0, .15)))
            d = (d - d.dot(no) * no).normalized()
            w = no.cross(d).normalized() * .00014
            L = .0085 * rng.uniform(.7, 1.1)
            r = hit + no * .0004
            k = len(verts)
            verts += [r - w, r + w, r + d * L * .6 + w * .8 + no * .0009, r + d * L * .6 - w * .8 + no * .0009, r + d * L + no * .0007]
            faces += [(k, k + 1, k + 2, k + 3), (k + 3, k + 2, k + 4)]
            carry += [min(me.polygons[fi].vertices, key=lambda q: (me.vertices[q].co - hit).length)] * 5
    bme = bpy.data.meshes.new(name + "_brows")
    bme.from_pydata(verts, [], faces)
    br = bpy.data.objects.new(name + "_brows", bme)
    bpy.context.scene.collection.objects.link(br)
    vc = np.array([v[:] for v in verts], np.float32)
    br.shape_key_add(name="Basis")
    carry = np.array(carry)
    for u in FACE_UNITS:
        a = np.empty(len(co) * 3, np.float32)
        kb[u].data.foreach_get("co", a)
        dlt = (a.reshape(-1, 3) - base)[carry]
        if np.abs(dlt).max() > 1e-4:
            br.shape_key_add(name=u).data.foreach_set("co", (vc + dlt).ravel())
    bme.materials.append(M.simple(name + "_brow", P["hair_color"], .6))
    parts["brows"] = br

    # --- clothes cut from the helper bodysuit
    tset = grp("helper-tights")
    intights = inside(tset)
    hip = B["upperleg01.L"].head_local.z
    ua, ub = B["upperarm01.L"].head_local, B["lowerarm01.L"].head_local
    neck = B["neck01"].head_local
    ankle = B["foot.L"].head_local.z
    planes = [((0, 0, hip - .035), (0, 0, -1), lambda c: abs(c.x) < .3 and c.z < hip + .3)]
    kind, col = P["top"]
    cut = {"tshirt": .62, "longsleeve": 1.85, "tank": .02}[kind]
    for sx in (1, -1):
        a, b = Vector((sx * ua.x, ua.y, ua.z)), Vector((sx * ub.x, ub.y, ub.z))
        if cut > 1:
            w = B["wrist.L"].head_local
            a, b, k = b, Vector((sx * w.x, w.y, w.z)), .93
        else:
            k = cut
        dr = (b - a).normalized()
        planes.append((a + (b - a) * k, dr, lambda c, sx=sx: c.x * sx > .165 and c.z > hip + .16))
    planes.append((neck + Vector((0, -.02, -.012)), (0, -.5, 1), lambda c: abs(c.x) < .14 and c.z > neck.z - .14))
    chest = neck.z

    def loosen(c):
        t = max(0, min(1, (chest - .12 - c.z) / .3)) * (abs(c.x) < .24)
        return Vector((c.x * (1 + .05 * t), c.y * (1 + .05 * t) , c.z))

    parts["top"] = _garment(h, name + "_top", intights, planes, .009, 3, bvh, M.fabric(name + "_top", col), loosen)
    waist = hip + .075
    pp = [((0, 0, waist), (0, 0, 1), lambda c: abs(c.x) < .25)]
    pp.append(((0, 0, ankle + .015), (0, 0, -1), lambda c: c.z < .4))
    knee = B["lowerleg01.L"].head_local
    foot = B["foot.L"].head_local

    def straight(c):
        if c.z > hip - .12:
            return c
        sx = 1 if c.x > 0 else -1
        up, lo = (B["upperleg01.L"].head_local, knee) if c.z > knee.z else (knee, foot)
        k = (up.z - c.z) / (up.z - lo.z)
        ax = up.lerp(lo, k)
        t = min(1, (hip - .12 - c.z) / .3)
        want = 1 + t * (.10 if c.z > knee.z else .10 + .32 * min(1, k * 1.4))
        return Vector((sx * ax.x + (c.x - sx * ax.x) * want, ax.y + (c.y - ax.y) * want, c.z))

    skirt = P["bottom"][0] == "skirt"
    if skirt:       # tunics, kilts and robes: the figure's own skirt helper, cut at the knee
        pants = _garment(h, name + "_bottom", inside(grp("helper-skirt")),
                         [((0, 0, waist), (0, 0, 1), lambda c: True), ((0, 0, knee.z + .02), (0, 0, -1), lambda c: True)], .008, 2, bvh,
                         M.fabric(name + "_bottom", P["bottom"][1], fold=.8))
    else:
        pants = _garment(h, name + "_bottom", intights, pp, .006, 2, bvh, M.fabric(name + "_bottom", P["bottom"][1], fold=.6), straight)
    parts["bottom"] = pants

    def sole(c):
        return Vector((c.x, c.y * 1.04 - .003, max(c.z, .0) if c.z > .02 else .0))

    for sx, s in ((1, "L"), (-1, "R")):
        sh = _garment(h, f"{name}_shoe{s}", lambda f, sx=sx: intights(f) and f.calc_center_median().x * sx > 0,
                      [((0, 0, ankle + .025), (0, 0, 1), lambda c: True)], .010, 4, bvh, M.simple(f"{name}_shoe{s}", P["shoes"], .55), sole)
        parts["shoe" + s] = sh

    # --- hide skin under cloth so nothing pokes through
    zc, zp = hip, ankle + .05
    g = body.vertex_groups.new(name="covered")
    ax = np.array(((ub - ua).normalized())[:])
    s = ((np.abs(co) * [1, 0, 0] + co * [0, 1, 1]) - np.array(ua[:])) @ ax / (ub - ua).length
    torso = (co[:, 2] < neck.z - .11) & (co[:, 2] > zp) & (np.abs(co[:, 0]) < .165)
    leg = (co[:, 2] < hip) & (np.abs(co[:, 0]) < .27) & ((co[:, 2] > hip - .12) | (not skirt))
    if skirt:
        torso &= co[:, 2] > hip - .12
    arm = (np.abs(co[:, 0]) >= .165) & (s < cut - .22) & (co[:, 2] > hip + .1)
    hide = np.where(torso & ((co[:, 2] < hip + .3) | (np.abs(co[:, 0]) < .3)) | leg | arm)[0]
    handish = np.zeros(len(co), bool)
    armbones = {x.index for x in body.vertex_groups if x.name.startswith(("lowerarm", "wrist", "finger", "metacarpal"))}
    for v in me.vertices:
        if any(q.group in armbones and q.weight > .3 for q in v.groups):
            handish[v.index] = True
    g.add([int(i) for i in hide if not handish[i]], 1.0, "REPLACE")
    mk = body.modifiers.new("hide", "MASK")
    mk.vertex_group, mk.invert_vertex_group = "covered", True
    body.modifiers.move(len(body.modifiers) - 1, 0)

    bpy.data.objects.remove(h)
    for k, ob in parts.items():
        ob.parent = rig
        if k in ("hair", "brows"):
            ob.parent_type, ob.parent_bone = "BONE", "head"
            bone = B["head"]
            ob.matrix_parent_inverse = (rig.matrix_world @ bone.matrix_local @ __import__("mathutils").Matrix.Translation((0, bone.length, 0))).inverted()
        else:
            if not any(m.type == "ARMATURE" for m in ob.modifiers):
                am = ob.modifiers.new("Armature", "ARMATURE")
                am.object = rig
            i = [m.type for m in ob.modifiers].index("ARMATURE")
            first = 1 if ob.modifiers[0].type == "MASK" else 0
            ob.modifiers.move(i, first)
    rig["parts"] = {k: o.name for k, o in parts.items()}
    rig["height"] = float(co[:, 2].max())
    rig.hide_render = True
    return rig
