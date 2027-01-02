"""Prop library. Every prop returns a root empty; animation helpers live in Prop."""
import math

import bpy
import numpy as np
from mathutils import Vector

from . import anatomy, materials as M
from .rig import _action, _curve, ease

COL = lambda: bpy.context.scene.collection.objects


def link(ob, parent=None):
    COL().link(ob)
    if parent:
        ob.parent = parent
    return ob


def empty(name, parent=None):
    return link(bpy.data.objects.new(name, None), parent)


def shape(kind, size=(1, 1, 1), loc=(0, 0, 0), rot=(0, 0, 0), mat=None, parent=None, bevel=.04, seg=32):
    """Primitive with bevelled edges. size is the full extent in metres; rot in degrees."""
    import bmesh

    bm = bmesh.new()
    if kind == "box":
        bmesh.ops.create_cube(bm, size=1)
    elif kind == "sphere":
        bmesh.ops.create_uvsphere(bm, u_segments=seg * 2, v_segments=seg, radius=.5)
    elif kind in ("cylinder", "cone"):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=seg * 2, radius1=.5, radius2=.5 if kind == "cylinder" else .0, depth=1)
    elif kind == "torus":
        R, r = .4, .1
        n, k = seg * 2, seg // 2
        vs = [[bm.verts.new(((R + r * math.cos(b)) * math.cos(a), (R + r * math.cos(b)) * math.sin(a), r * math.sin(b)))
               for b in np.linspace(0, 2 * math.pi, k, endpoint=False)] for a in np.linspace(0, 2 * math.pi, n, endpoint=False)]
        for i in range(n):
            for j in range(k):
                bm.faces.new((vs[i][j], vs[(i + 1) % n][j], vs[(i + 1) % n][(j + 1) % k], vs[i][(j + 1) % k]))
    elif kind == "capsule":
        bmesh.ops.create_uvsphere(bm, u_segments=seg * 2, v_segments=seg, radius=.5)
        w = max(size[0], size[1])
        stretch = max(0, size[2] / w - 1)
        for v in bm.verts:
            v.co.z += math.copysign(stretch / 2, v.co.z) if abs(v.co.z) > 1e-6 else 0
        size = (size[0], size[1], w)
    else:
        raise ValueError(f"unknown shape {kind}")
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    if kind in ("box", "cylinder") and bevel:
        ed = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > .7]
        bmesh.ops.bevel(bm, geom=ed, offset=min(size) * bevel, segments=3, affect="EDGES", profile=.6)
    me = bpy.data.meshes.new(kind)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", np.array([kind != "box"] * len(me.polygons)))
    if kind in ("cylinder", "cone"):
        me.polygons.foreach_set("use_smooth", np.array([abs(p.normal.z) < .95 for p in me.polygons]))
    if mat:
        me.materials.append(mat)
    ob = link(bpy.data.objects.new(kind, me), parent)
    ob.location = loc
    ob.rotation_euler = [math.radians(a) for a in rot]
    return ob


def tube(points, radius, mat, parent=None, name="tube", sides=12):
    """Mesh tube through points; stores 'flow' = distance along the path."""
    p = np.asarray(points, float)
    r = np.broadcast_to(np.asarray(radius, float), len(p))
    tan = np.gradient(p, axis=0)
    tan /= np.linalg.norm(tan, axis=1, keepdims=True) + 1e-9
    ref = np.array([0, 1, 0]) if abs(tan[0][1]) < .9 else np.array([1, 0, 0])
    V, flow, d = [], [], 0
    n = ref - tan[0] * (ref @ tan[0])
    for i in range(len(p)):
        n = n - tan[i] * (n @ tan[i])
        n /= np.linalg.norm(n)
        b = np.cross(tan[i], n)
        if i:
            d += np.linalg.norm(p[i] - p[i - 1])
        for a in np.linspace(0, 2 * math.pi, sides, endpoint=False):
            V.append(p[i] + r[i] * (math.cos(a) * n + math.sin(a) * b))
            flow.append(d)
    F = [(i * sides + j, i * sides + (j + 1) % sides, (i + 1) * sides + (j + 1) % sides, (i + 1) * sides + j) for i in range(len(p) - 1) for j in range(sides)]
    F += [tuple(range(sides))[::-1], tuple(range((len(p) - 1) * sides, len(p) * sides))]
    me = bpy.data.meshes.new(name)
    me.from_pydata(V, [], F)
    me.polygons.foreach_set("use_smooth", np.ones(len(F), bool))
    a = me.attributes.new("flow", "FLOAT", "POINT")
    a.data.foreach_set("value", np.array(flow, np.float32))
    me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), parent)


# ------------------------------------------------------------------ organs
_cache = {}


def organ_mats():
    return dict(muscle=M.organ("m_muscle", "#7d1518", "#b8393a", 7, attr="fat", attr_color="#dcae62"), artery=M.organ("m_artery", "#b3161b", "#d8322f", 12),
                vein=M.organ("m_vein", "#34508f", "#4e74b8", 12), cortex=M.organ("m_cortex", "#cf8787", "#e6b0a8", 7, wet=.55, attr="sulcus", attr_color="#7c2a38"),
                cerebellum=M.organ("m_cereb", "#b8656c", "#d18b8b", 10, attr="sulcus", attr_color="#8a3f4c"), stem=M.organ("m_stem", "#dba7a0", "#ecc6ba", 10),
                lung=M.organ("m_lung", "#c9696d", "#e59a96", 10, wet=.5), cartilage=M.simple("m_cart", "#e6ddd0", .4, coat=.4),
                bone=M.simple("m_bone", "#e6dcc3", .55, sss=.1, bump=(30, .2, 4, .003), vary=.08))


def organ(kind):
    root = empty(kind)
    for o in getattr(anatomy, kind)(organ_mats()).values():
        o.parent = root
    return root


# ------------------------------------------------------------------ object builders
def _syringe(c):
    r = empty("syringe")
    glass = M.simple("glass", "#dff1fa", .05, alpha=.35, coat=1)
    white, steel = M.simple("sw", "#f4f6f8", .3, coat=.5), M.simple("steel", "#c8ccd2", .2, metal=1)
    shape("cylinder", (.16, .16, .62), (0, 0, 0), mat=glass, parent=r)
    shape("cylinder", (.14, .14, .36), (0, 0, -.12), mat=M.simple("liq", c or "#39b8ff", .2, emit=.4), parent=r)
    shape("cylinder", (.145, .145, .05), (0, 0, .09), mat=M.simple("rub", "#22262b", .6), parent=r)
    shape("cylinder", (.05, .05, .40), (0, 0, .31), mat=white, parent=r)
    shape("cylinder", (.22, .22, .03), (0, 0, .51), mat=white, parent=r)
    shape("box", (.34, .10, .03), (0, 0, .31), mat=white, parent=r)
    shape("cone", (.09, .09, .10), (0, 0, -.36), (180, 0, 0), mat=white, parent=r)
    shape("cylinder", (.014, .014, .34), (0, 0, -.55), mat=steel, parent=r)
    return r


def _planet(c, kind="earth"):
    r = empty(kind)
    m, nt, out = M._mat(kind)
    N, L = nt.nodes.new, nt.links.new
    p = N("ShaderNodeBsdfPrincipled")
    tc, nz = N("ShaderNodeTexCoord"), N("ShaderNodeTexNoise")
    ramp = N("ShaderNodeValToRGB")
    e = ramp.color_ramp.elements
    pal = {"earth": None, "mars": ("#6e2f18", "#c8683a", "#e2a06c"), "moon": ("#55565a", "#9a9a9c", "#cfcfd0"), "venus": ("#a8702c", "#dcae62", "#f3dca0"),
           "jupiter": ("#8a5a3a", "#d8b48c", "#f0e2cc"), "sun": ("#ff5a00", "#ff9d1c", "#ffe27a"), "ice": ("#5b8fb8", "#a9d4ea", "#f2fbff")}
    if kind == "earth":
        from pathlib import Path

        img = bpy.data.images.load(str(Path(__file__).resolve().parent.parent / "assets/earth.png"), check_existing=True)
        tx = N("ShaderNodeTexImage")
        tx.image = img
        L(tc.outputs["UV"], tx.inputs[0])
        L(tx.outputs["Color"], p.inputs["Base Color"])
        p.inputs["Roughness"].default_value = .45
    else:
        cs = [M.rgba(x) for x in pal.get(kind, pal["moon"])]
        e[0].position, e[0].color, e[1].position, e[1].color = .3, cs[0], .72, cs[2]
        e.new(.5).color = cs[1]
        mp = N("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (.35, .35, 5) if kind == "jupiter" else (1, 1, 1)
        nz.inputs["Scale"].default_value = 3.2
        nz.inputs["Detail"].default_value = 8
        nz.inputs["Distortion"].default_value = .6 if kind in ("jupiter", "venus", "sun") else 0
        L(tc.outputs["Object"], mp.inputs[0])
        L(mp.outputs[0], nz.inputs["Vector"])
        L(nz.outputs["Fac"], ramp.inputs[0])
        L(ramp.outputs[0], p.inputs["Base Color"])
        p.inputs["Roughness"].default_value = .85
        if kind == "sun":
            L(ramp.outputs[0], p.inputs["Emission Color"])
            p.inputs["Emission Strength"].default_value = 2.2
        else:
            b = N("ShaderNodeBump")
            b.inputs["Strength"].default_value = .5
            b.inputs["Distance"].default_value = .03
            L(nz.outputs["Fac"], b.inputs["Height"])
            L(b.outputs[0], p.inputs["Normal"])
    L(p.outputs[0], out.inputs[0])
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=.5)
    s = bpy.context.object
    s.data.polygons.foreach_set("use_smooth", np.ones(len(s.data.polygons), bool))
    s.data.materials.append(m)
    s.parent = r
    if kind in ("earth", "venus", "mars", "sun"):
        halo = {"earth": "#6db8ff", "venus": "#ffd27a", "mars": "#ffb08a", "sun": "#ffae3a"}[kind]
        shape("sphere", (1.05,) * 3, mat=M.ghost("halo", halo, 1.1, 0), parent=r)
    return r


def _tree(c):
    r = empty("tree")
    bark, leaf = M.simple("bark", "#6b4a2f", .9, bump=(12, .6, 4, .03)), M.simple("leaf", c or "#4f9a3c", .8, vary=.35, bump=(9, .8, 4, .06))
    tube([(0, 0, 0), (.03, 0, .6), (-.02, .02, 1.2)], [.11, .08, .06], bark, r)
    rng = np.random.default_rng(3)
    for _ in range(9):
        a, h = rng.uniform(0, 6.28), rng.uniform(1.1, 2.0)
        k = .38 * (1.25 - abs(h - 1.5))
        shape("sphere", (rng.uniform(.7, .95),) * 3, (k * math.cos(a), k * math.sin(a), h), mat=leaf, parent=r, seg=16)
    return r


def _pyramid(c):
    r = empty("pyramid")
    m = M.simple("sandstone", c or "#d9b26f", .95, vary=.15, bump=(5, .5, 5, .05))
    n = 22
    for i in range(n):
        w = 2 * (1 - i / n)
        shape("box", (w, w, .066), (0, 0, .033 + i * .064), mat=m, parent=r, bevel=.02)
    return r


def _sword(c):
    r = empty("sword")
    st, gold, lea = M.simple("blade", "#d6dbe2", .16, metal=1), M.simple("gold", "#d8a437", .3, metal=1), M.simple("lea", "#4a2c1a", .8)
    shape("box", (.055, .014, .62), (0, 0, .42), mat=st, parent=r, bevel=.35)
    t = shape("cone", (.055, .014, .09), (0, 0, .775), mat=st, parent=r)
    shape("box", (.17, .035, .035), (0, 0, .10), mat=gold, parent=r)
    shape("cylinder", (.035, .035, .16), (0, 0, .01), mat=lea, parent=r)
    shape("sphere", (.06,) * 3, (0, 0, -.09), mat=gold, parent=r)
    return r


def _shield(c):
    r = empty("shield")
    red, gold = M.simple("shield", c or "#b3261e", .5, coat=.3), M.simple("gold", "#d8a437", .3, metal=1)
    bm = bpy.data.meshes.new("sh")
    n = 25
    a = np.linspace(-.75, .75, n)
    V = [(.42 * math.sin(x), .42 * (1 - math.cos(x)), z) for x in a for z in (-.5, .5)]
    bm.from_pydata(V, [], [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(n - 1)])
    bm.materials.append(red)
    o = link(bpy.data.objects.new("sh", bm), r)
    s = o.modifiers.new("s", "SOLIDIFY")
    s.thickness = .03
    for z in (-.5, .5):
        tube([(.42 * math.sin(x), .42 * (1 - math.cos(x)), z) for x in a], .016, gold, r)
    for x in (a[0], a[-1]):
        tube([(.42 * math.sin(x), .42 * (1 - math.cos(x)), z) for z in (-.5, .5)], .016, gold, r)
    shape("sphere", (.17, .10, .17), (0, -.01, 0), mat=gold, parent=r)
    for s in (1, -1):
        shape("box", (.02, .02, .62), (s * .16, .03, 0), (0, s * 28, 0), mat=gold, parent=r)
    return r


def _roman_helmet(c):
    r = empty("helmet")
    br, red = M.simple("bronze", "#c99a3c", .28, metal=1, bump=(20, .15, 3, .01)), M.simple("crest", c or "#c2281f", .8)
    g = anatomy.Grid((-.75, -.75, -.75), (.75, .8, .8), .025)
    d = np.abs(g.ell((0, 0, .05), (.52, .60, .56))) - .03
    d = anatomy.smax(d, -(g.Z + .05 + .0 * g.Y), .01)
    ch = anatomy.smax(np.abs(g.ell((0, 0, -.05), (.53, .58, .66))) - .025, np.maximum(np.maximum(-g.Y - .50, g.Y + .16), np.maximum(g.Z - .02, -g.Z - .58)), .01)
    nk = anatomy.smax(np.abs(g.ell((0, .12, -.05), (.60, .62, .60))) - .025, np.maximum(-(g.Y - .25), np.maximum(g.Z - .02, -g.Z - .30)), .01)
    d = np.minimum(anatomy.smin(d, ch, .02), nk)
    d = np.minimum(d, g.tube([(-.50, -.20, .0), (-.3, -.52, .02), (0, -.64, .04), (.3, -.52, .02), (.50, -.20, 0)], .045))
    o, _ = g.mesh(d, "galea", br)
    o.parent = r
    for x in np.linspace(-1.05, 1.15, 46):
        q = Vector((0, math.sin(x), math.cos(x)))
        shape("box", (.10, .05, .24), tuple(q * .72 + Vector((0, 0, .04))), (-math.degrees(x), 0, 0), mat=red, parent=r)
    return r


def _virus(c):
    r = empty("virus")
    a, b = M.organ("vbody", c or "#3f9b56", "#7fd08b", 8), M.simple("spike", "#e2573f", .4, coat=.6)
    shape("sphere", (.7,) * 3, mat=a, parent=r)
    n = 46
    for i in range(n):
        z = 1 - 2 * (i + .5) / n
        th = i * 2.39996
        v = Vector((math.sqrt(1 - z * z) * math.cos(th), math.sqrt(1 - z * z) * math.sin(th), z))
        e = (v.to_track_quat("Z", "Y")).to_euler()
        rot = tuple(math.degrees(q) for q in e)
        shape("cylinder", (.03, .03, .13), tuple(v * .40), rot, b, r, seg=8)
        shape("sphere", (.085, .085, .05), tuple(v * .475), rot, b, r, seg=10)
    return r


def _bacteria(c):
    r = empty("bacteria")
    m = M.organ("bact", c or "#4aa36b", "#9be0a4", 10)
    shape("capsule", (.32, .32, .9), rot=(0, 90, 0), mat=m, parent=r)
    rng = np.random.default_rng(1)
    for i in range(40):
        a, x = rng.uniform(0, 6.28), rng.uniform(-.38, .38)
        d = np.array([0, math.cos(a), math.sin(a)])
        q = np.array([x, 0, 0])
        tube([q + d * .15, q + d * .21 + [.02, 0, 0], q + d * .26 + [.05, 0, 0]], .006, m, r, sides=5)
    for k in (-.05, .05):
        t = np.linspace(0, 1, 24)
        tube(np.c_[-.44 - .7 * t, k + .07 * np.sin(t * 14), .07 * np.cos(t * 14)], .012, m, r, sides=6)
    return r


def _dna(c):
    r = empty("dna")
    A, B = M.simple("dA", "#2f8fe0", .3, coat=.6), M.simple("dB", "#e0533f", .3, coat=.6)
    pal = [M.simple(f"base{i}", x, .4, coat=.4) for i, x in enumerate(("#f3c53c", "#58c26a", "#b46be0", "#ff9040"))]
    t = np.linspace(-1, 1, 90)
    a = t * 7
    s1, s2 = np.c_[.25 * np.cos(a), .25 * np.sin(a), t], np.c_[.25 * np.cos(a + 2.5), .25 * np.sin(a + 2.5), t]
    tube(s1, .035, A, r)
    tube(s2, .035, B, r)
    for i in range(2, 89, 4):
        m = (s1[i] + s2[i]) / 2
        tube([s1[i], m], .018, pal[i // 4 % 4], r, sides=8)
        tube([m, s2[i]], .018, pal[(i // 4 + 1) % 4], r, sides=8)
    return r


def _neuron(c):
    r = empty("neuron")
    m = M.organ("neu", c or "#c98a3a", "#f0c070", 6, wet=.5)
    g = anatomy.Grid((-.95, -.7, -.9), (.95, .7, .7), .022)
    rng = np.random.default_rng(5)
    d = g.ell((0, 0, 0), (.20, .18, .19))
    for i in range(8):
        a = i / 8 * 5.2 + .9
        p1 = np.array([math.sin(a) * .33, rng.uniform(-.18, .18), math.cos(a) * .33])
        d = anatomy.smin(d, g.tube([(0, 0, 0), p1], .075, .04), .05)
        for k in (-1, 1):
            p2 = p1 * 1.7 + np.array([math.cos(a) * k * .14, rng.uniform(-.14, .14), -math.sin(a) * k * .14])
            d = anatomy.smin(d, g.tube([p1, (p1 + p2) / 2 + rng.normal(0, .03, 3), p2], .035, .012), .03)
    ob, _ = g.mesh(d, "soma", m)
    ob.parent = r
    ax = anatomy.spline([(0, 0, -.1), (.05, 0, -.7), (-.05, .05, -1.4), (.05, 0, -2.2)], 40)
    tube(ax, .028, m, r)
    my = M.simple("myelin", "#e9e1c6", .4, coat=.5)
    for k in range(6, 35, 6):
        tube(ax[k:k + 5], [.03, .07, .075, .07, .03], my, r)
    return r


def _molecule(c, kind="water"):
    r = empty(kind)
    O, H, C, N_ = (M.simple(n, x, .2, coat=1) for n, x in (("O", "#d9342b"), ("H", "#f1f3f5"), ("C", "#33373d"), ("N", "#2f62d9")))
    if kind == "oxygen":
        a = [(O, .5, (-.26, 0, 0)), (O, .5, (.26, 0, 0))]
    elif kind == "co2":
        a = [(C, .46, (0, 0, 0)), (O, .5, (-.42, 0, 0)), (O, .5, (.42, 0, 0))]
    else:
        a = [(O, .6, (0, 0, .06)), (H, .38, (-.32, 0, -.2)), (H, .38, (.32, 0, -.2))]
    for m, s, p in a:
        shape("sphere", (s,) * 3, p, mat=m, parent=r)
    return r


def _clock(c):
    r = empty("clock")
    dark, wh = M.simple("ck", "#20242a", .3, coat=.6), M.simple("cf", "#f7f7f4", .4)
    shape("cylinder", (1, 1, .12), rot=(90, 0, 0), mat=M.simple("cr", c or "#e3342b", .25, coat=.8), parent=r)
    shape("cylinder", (.88, .88, .13), rot=(90, 0, 0), mat=wh, parent=r)
    for i in range(12):
        a = i / 12 * 2 * math.pi
        shape("box", (.03, .02, .10 if i % 3 == 0 else .05), (.37 * math.sin(a), -.07, .37 * math.cos(a)), (0, math.degrees(a), 0), dark, r)
    hand = empty("hand", r)
    hand.location = (0, -.085, 0)
    shape("box", (.028, .015, .36), (0, 0, .14), mat=M.simple("ch", "#e3342b", .4), parent=hand)
    shape("sphere", (.07, .03, .07), mat=dark, parent=hand)
    shape("cylinder", (.12, .12, .12), (0, 0, .56), mat=dark, parent=r)
    r["hand"] = hand.name
    return r


def _thermometer(c):
    r = empty("thermometer")
    shape("capsule", (.20, .20, 1.2), (0, 0, .1), mat=M.simple("tg", "#e9f4fb", .05, alpha=.35, coat=1), parent=r)
    red = M.simple("tr", c or "#e8281e", .3, emit=.5)
    shape("sphere", (.28,) * 3, (0, 0, -.5), mat=red, parent=r)
    col = empty("col", r)
    col.location = (0, 0, -.45)
    shape("cylinder", (.08, .08, 1), (0, 0, .5), mat=red, parent=col)
    for i in range(9):
        shape("box", (.07, .01, .012), (.03, -.1, -.25 + i * .1), mat=M.simple("tk", "#22262c"), parent=r)
    r["hand"] = col.name
    return r


def _lightning(c):
    r = empty("lightning")
    m = M.emission("bolt", c or "#bfe0ff", 14)
    rng = np.random.default_rng(7)

    def bolt(a, b, rad, depth):
        a, b = np.array(a, float), np.array(b, float)
        n = 14
        p = [a + (b - a) * i / n + (rng.normal(0, .055, 3) * np.linalg.norm(b - a) * (0 < i < n)) for i in range(n + 1)]
        tube(p, np.linspace(rad, rad * .4, n + 1), m, r, sides=5)
        if depth:
            for k in (4, 7, 10):
                bolt(p[k], p[k] + (b - a) * .28 + rng.normal(0, .18, 3) * np.linalg.norm(b - a) * [1, .3, .4], rad * .45, depth - 1)

    bolt((0, 0, 4), (0, 0, 0), .03, 1)
    return r


def _rocket(c):
    r = empty("rocket")
    w, red, dk = M.simple("rw", "#f1f3f5", .25, coat=.8), M.simple("rr", c or "#e0352b", .3, coat=.6), M.simple("rd", "#2c3138", .4, metal=.6)
    z = np.linspace(0, 1, 30)
    prof = .17 * np.sqrt(np.clip(1 - np.clip((z - .45) / .55, 0, 1) ** 2, 0.0004, 1))
    tube(np.c_[z * 0, z * 0, z * 1.5 - .6], prof, w, r, sides=40)
    shape("torus", (.28, .28, .28), (0, -.155, .32), (90, 0, 0), dk, r)
    shape("sphere", (.17, .06, .17), (0, -.15, .32), mat=M.simple("rg", "#59b9ff", .05, coat=1), parent=r)
    for i in range(3):
        a = math.radians(120 * i + 30)
        shape("box", (.24, .03, .36), (.24 * math.cos(a), .24 * math.sin(a), -.55), (0, 0, math.degrees(a)), red, r)
    shape("cone", (.22, .22, .16), (0, 0, -.65), mat=dk, parent=r)
    shape("cone", (.18, .18, .7), (0, 0, -1.02), (180, 0, 0), M.emission("fl", "#ff9a2e", 6), r)
    return r


def _column(c):
    r = empty("column")
    m = M.simple("marble", c or "#e6e0d2", .5, vary=.06, bump=(6, .15, 6, .02))
    n = 80
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    rad = .17 - .012 * np.abs(np.sin(a * 10))
    V = [(rad[j] * math.cos(a[j]) * k, rad[j] * math.sin(a[j]) * k, z) for z, k in ((.12, 1.08), (1.8, .92)) for j in range(n)]
    me = bpy.data.meshes.new("col")
    me.from_pydata(V, [], [(j, (j + 1) % n, n + (j + 1) % n, n + j) for j in range(n)])
    me.materials.append(m)
    link(bpy.data.objects.new("col", me), r)
    for z, s in ((.03, .5), (.09, .42), (1.84, .42), (1.92, .52)):
        shape("box" if s > .45 else "cylinder", (s, s, .07), (0, 0, z), mat=m, parent=r)
    return r


def _bed(c):
    r = empty("bed")
    wh, bl, st = M.fabric("sheet", "#eef2f5", fold=.4), M.fabric("blanket", c or "#5fa9c9", fold=.6), M.simple("bst", "#c9d0d6", .3, metal=.8)
    shape("box", (.95, 2.0, .16), (0, 0, .56), mat=wh, parent=r, bevel=.3)
    shape("box", (1.0, 1.2, .05), (0, -.35, .655), mat=bl, parent=r, bevel=.4)
    shape("box", (.62, .36, .13), (0, .78, .70), mat=wh, parent=r, bevel=.45)
    shape("box", (1.0, 2.1, .08), (0, 0, .43), mat=st, parent=r)
    for y in (1.05, -1.05):
        shape("box", (1.0, .05, .5), (0, y, .72), mat=st, parent=r)
        for x in (-.42, .42):
            shape("cylinder", (.05, .05, .42), (x, y * .9, .21), mat=st, parent=r)
    return r


def _monitor(c):
    r = empty("monitor")
    shape("box", (1.5, .16, .95), (0, .1, 0), mat=M.simple("mb", "#d9dee3", .35, coat=.4), parent=r)
    shape("box", (1.36, .02, .80), (0, .015, 0), mat=M.simple("ms", "#04140f", .12, coat=1), parent=r)
    return r


def _campfire(c):
    r = empty("fire")
    wood = M.simple("log", "#5a3a22", .95, bump=(10, .8, 5, .04))
    for i in range(5):
        a = i * 72
        shape("cylinder", (.12, .12, .75), (.15 * math.cos(math.radians(a)), .15 * math.sin(math.radians(a)), .16), (62, 0, a + 90), wood, r)
    for i, (h, w, col, s) in enumerate(((.75, .34, "#ff5a10", 4), (.55, .24, "#ff9a22", 7), (.34, .15, "#ffe08a", 11))):
        z = np.linspace(0, 1, 16)
        tube(np.c_[.05 * np.sin(z * 5 + i), .04 * np.cos(z * 4), .1 + z * h], w * np.sin(np.pi * np.clip(z * .82 + .16, 0, 1)) * (1 - z) ** .6 + .003, M.emission(f"fl{i}", col, s, .8), r, sides=14)
    l = bpy.data.lights.new("fl", "POINT")
    l.energy, l.color, l.shadow_soft_size = 45, (1, .5, .2), .2
    o = link(bpy.data.objects.new("fl", l), r)
    o.location = (0, 0, .6)
    return r


def _arrow(c):
    r = empty("arrow")
    m = M.simple("arw", c or "#ffd21f", .3, coat=.6, emit=.5)
    shape("cylinder", (.16, .16, .7), (0, 0, .15), mat=m, parent=r)
    shape("cone", (.42, .42, .38), (0, 0, -.36), (180, 0, 0), m, r)
    return r


def _text(c, text="?"):
    r = empty("text")
    cu = bpy.data.curves.new("txt", "FONT")
    from pathlib import Path

    cu.font = bpy.data.fonts.load(str(Path(__file__).resolve().parent.parent / "assets/fonts/caption.ttf"), check_existing=True)
    cu.body, cu.align_x, cu.align_y = str(text), "CENTER", "CENTER"
    cu.space_character = 1.12
    cu.size, cu.extrude, cu.bevel_depth, cu.bevel_resolution = 1, .10, .02, 3
    cu.materials.append(M.simple("txt", c or "#ffd21f", .25, coat=.8, emit=.35))
    o = link(bpy.data.objects.new("txt", cu), r)
    o.rotation_euler = (math.pi / 2, 0, 0)
    return r


def _red_cell(c=None):
    r = empty("cell")
    n, k = 40, 14
    u = np.linspace(0, 1, k)
    h = np.sqrt(np.clip(1 - u ** 2, 0, 1)) * (.0518 + .5065 * u ** 2 - .2807 * u ** 4)  # Evans-Fung red cell profile
    V = [(0, 0, h[0])] + [(.5 * u[i] * math.cos(a), .5 * u[i] * math.sin(a), h[i]) for i in range(1, k) for a in np.linspace(0, 2 * math.pi, n, endpoint=False)]
    V += [(0, 0, -h[0])] + [(x, y, -z) for x, y, z in V[1:1 + (k - 2) * n]]
    F = []
    ring = lambda i, j: 1 + (i - 1) * n + j % n
    base = 1 + (k - 1) * n
    low = lambda i, j: ring(k - 1, j) if i == k - 1 else base + 1 + (i - 1) * n + j % n
    for j in range(n):
        F += [(0, ring(1, j), ring(1, j + 1)), (base, low(1, j + 1), low(1, j))]
        for i in range(1, k - 1):
            F += [(ring(i, j), ring(i + 1, j), ring(i + 1, j + 1), ring(i, j + 1)), (low(i, j), low(i, j + 1), low(i + 1, j + 1), low(i + 1, j))]
    me = bpy.data.meshes.new("rbc")
    me.from_pydata(V, [], F)
    me.polygons.foreach_set("use_smooth", np.ones(len(F), bool))
    me.materials.append(M.organ("rbc", c or "#b01217", "#e03a30", 3, wet=.35))
    link(bpy.data.objects.new("rbc", me), r)
    return r


def _stethoscope(c):
    """In body-height units, origin at the base of the neck."""
    r = empty("stethoscope")
    rub, st = M.simple("rubber", c or "#1f5fae", .35, coat=.6), M.simple("steel", "#c8ccd2", .2, metal=1)
    side = [(.0, .062, .016), (.040, .044, .018), (.056, -.004, .010), (.052, -.064, -.024), (.042, -.094, -.070), (.026, -.107, -.112), (.004, -.112, -.140)]
    for s in (1, -1):
        tube(anatomy.spline([(x * s, y, z) for x, y, z in side], 40), .0042, rub, r)
    tube(anatomy.spline([(.0, -.112, -.138), (.004, -.114, -.165), (.022, -.114, -.190), (.040, -.112, -.180)], 24), .0045, rub, r)
    shape("cylinder", (.026, .026, .009), (.042, -.112, -.172), (90, 0, 0), st, r)
    return r


def _custom(c, parts=()):
    """Objects described by the storyboard itself: a list of primitives."""
    r = empty("custom")
    for i, q in enumerate(parts[:60]):
        m = M.simple(f"cu{i}", q.get("color", "#cccccc"), q.get("rough", .45), q.get("metal", 0), coat=.3, emit=q.get("glow", 0), alpha=q.get("alpha", 1))
        shape(q["shape"], q.get("size", (1, 1, 1)), q.get("loc", (0, 0, 0)), q.get("rot", (0, 0, 0)), m, r)
    return r


def _bubble(c):
    r = empty("bubble")
    shape("sphere", (1, 1, 1), mat=M.simple("bubble", c or "#bfe6ff", .02, 0, coat=.3, alpha=.12), parent=r)
    shape("sphere", (.2, .2, .2), (-.2, -.3, .25), mat=M.simple("bubble_shine", "#ffffff", .05, 0, coat=.3, emit=.3), parent=r)
    return r


BUILDERS = {"bubble": _bubble, "syringe": _syringe, "tree": _tree, "pyramid": _pyramid, "sword": _sword, "shield": _shield, "roman_helmet": _roman_helmet, "virus": _virus,
            "bacteria": _bacteria, "dna": _dna, "neuron": _neuron, "clock": _clock, "thermometer": _thermometer, "lightning": _lightning, "rocket": _rocket,
            "column": _column, "bed": _bed, "monitor": _monitor, "campfire": _campfire, "arrow": _arrow, "text3d": _text, "red_cell": _red_cell, "stethoscope": _stethoscope, "custom": _custom}
ORGANS = ("heart", "brain", "lungs", "ribcage", "skull")
PLANETS = ("earth", "mars", "moon", "venus", "jupiter", "sun", "ice")
MOLECULES = ("water", "oxygen", "co2")
ALL = sorted([*BUILDERS, *ORGANS, *PLANETS, *MOLECULES, "ecg"])


class Prop:
    """Wraps a root object with a list of timed effects that bake() turns into dense keyframes."""

    def __init__(self, spec):
        k = spec["type"]
        c = spec.get("color")
        self.kind, self.spec = k, spec
        if k in ORGANS:
            self.root = organ(k)
        elif k in PLANETS:
            self.root = _planet(c, k)
        elif k in MOLECULES:
            self.root = _molecule(c, k)
        elif k == "text3d":
            self.root = _text(c, spec.get("text", "?"))
        elif k == "custom":
            self.root = _custom(c, spec.get("parts", ()))
        else:
            self.root = BUILDERS[k](c)
        self.loc = np.array(spec.get("loc", (0, 0, 1)), float)
        self.rot = np.array(spec.get("rot", (0, 0, 0)), float)
        self.scale = float(spec.get("scale", 1))
        self.anim = spec.get("anim", [])

    def beats(self, frames, fps):
        """Beat phase per frame. Returns (ventricle, atrium, list of beat times)."""
        ev = sorted([a for a in self.anim if a["do"] in ("beat", "stop", "flutter")], key=lambda a: a.get("t", 0)) or [dict(do="beat", t=0, bpm=66)]
        times, t, end = [], 0.0, frames / fps
        i = 0
        flut = []
        while i < len(ev):
            e = ev[i]
            stop = ev[i + 1].get("t", 0) if i + 1 < len(ev) else end + 1
            t = e.get("t", 0)
            if e["do"] == "beat":
                while t < stop - .05:
                    times.append(t)
                    t += 60 / e.get("bpm", 66)
            elif e["do"] == "flutter":
                flut.append((e.get("t", 0), stop))
            i += 1
        ts = np.arange(frames + 1) / fps
        v, a = np.zeros(frames + 1), np.zeros(frames + 1)
        for b in times:
            d = ts - b
            v = np.maximum(v, np.where((d > 0) & (d < .42), np.sin(np.clip(d / .42, 0, 1) ** .7 * np.pi), 0))
            d = ts - b + .14
            a = np.maximum(a, np.where((d > 0) & (d < .2), np.sin(np.clip(d / .2, 0, 1) * np.pi), 0))
        for s, e in flut:
            m = (ts >= s) & (ts < e)
            v[m] = .16 + .12 * np.sin(ts[m] * 70)
        return v, a, times

    def bake(self, fps, frames):
        ts = np.arange(frames + 1) / fps
        fr = np.arange(frames + 1, dtype=np.float32)
        loc, rot = np.tile(self.loc, (frames + 1, 1)), np.tile(self.rot, (frames + 1, 1))
        sc, flat = np.full(frames + 1, self.scale), np.full(frames + 1, float(self.spec.get("squash", 1)))
        self.beat_times = []
        for a in sorted(self.anim, key=lambda a: a.get("t", 0)):
            t0, d, do = a.get("t", 0), max(a.get("dur", .6), 1e-3), a["do"]
            e = np.array([ease(x) for x in (ts - t0) / d])
            if do == "move":
                loc += (np.array(a["to"], float) - loc[-1]) * e[:, None]
            elif do == "rotate":
                rot += (np.array(a["to"], float) - rot[-1]) * e[:, None]
            elif do == "spin":
                rot[:, 2] += np.clip(ts - t0, 0, a.get("dur", 1e9)) * a.get("speed", 40)
            elif do == "scale":
                sc += (a["to"] * self.scale - sc[-1]) * e
            elif do == "squash":            # wider at the equator and flatter at the poles, same volume
                flat += (a["to"] - flat[-1]) * e
            elif do == "appear":
                x = np.clip((ts - t0) / min(d, .45), 0, 1)
                sc *= np.where(ts < t0, 0, 1 - np.exp(-6 * x) * np.cos(x * 9) * (x < 1))
            elif do == "vanish":
                sc *= 1 - np.array([ease(x) for x in (ts - t0) / min(d, .35)])
            elif do == "shake":
                m = (ts >= t0) & (ts < t0 + d)
                p = a.get("power", 1) * self.scale * .02
                loc[m] += p * np.c_[np.sin(ts * 71), np.sin(ts * 59), np.sin(ts * 83)][m]
            elif do == "drop":
                x = np.clip((ts - t0) / d, 0, 1)
                b = np.abs(np.cos(x * np.pi * 2.5)) * (1 - x) ** 1.6
                loc[:, 2] += np.where(ts < t0, a.get("height", 2), a.get("height", 2) * b)
            elif do == "pulse":
                m = (ts >= t0) & (ts < t0 + a.get("dur", 1e9))
                sc[m] *= 1 + .07 * np.maximum(0, np.sin((ts[m] - t0) * 2 * np.pi * a.get("bpm", 70) / 60)) ** 3
        # nothing on screen is ever perfectly still
        if not self.spec.get("grounded"):
            loc[:, 2] += self.scale * .015 * np.sin(ts * 1.7 + self.loc[0])
        act = _action(self.root, self.kind)
        for i in range(3):
            _curve(act, self.root, "location", i, fr, loc[:, i].astype(np.float32))
            _curve(act, self.root, "rotation_euler", i, fr, np.radians(rot[:, i]).astype(np.float32))
            _curve(act, self.root, "scale", i, fr, np.maximum(sc * (flat if i < 2 else flat ** -2), 1e-4).astype(np.float32))
        self.track = loc
        if self.kind == "heart":
            v, a, self.beat_times = self.beats(frames, fps)
            for ob in self.root.children:
                sk = ob.data.shape_keys
                ac = _action(sk, "beat")
                _curve(ac, sk, 'key_blocks["ventricle"].value', 0, fr, v.astype(np.float32))
                _curve(ac, sk, 'key_blocks["atrium"].value', 0, fr, a.astype(np.float32))
        if self.kind == "lungs":
            ev = sorted([a for a in self.anim if a["do"] in ("breathe", "stop")], key=lambda a: a.get("t", 0)) or [dict(do="breathe", t=0)]
            ph, val, k = 0.0, np.zeros(frames + 1), 0
            for f, t in enumerate(ts):
                cur = [e for e in ev if e.get("t", 0) <= t] or [ev[0]]
                ph += (cur[-1].get("rate", 18) / 60 if cur[-1]["do"] == "breathe" else 0) * 2 * np.pi / fps
                val[f] = .5 - .5 * np.cos(ph)
            for ob in self.root.children:
                if ob.data.shape_keys:
                    sk = ob.data.shape_keys
                    _curve(_action(sk, "br"), sk, 'key_blocks["inhale"].value', 0, fr, val.astype(np.float32))
        # glow and colour drain on organs
        for a in self.anim:
            if a["do"] in ("glow", "fade_color"):
                t0, d = a.get("t", 0), max(a.get("dur", .6), 1e-3)
                e = np.array([ease(x) for x in (ts - t0) / d], np.float32)
                for ob in self.root.children_recursive:
                    for m in getattr(ob.data, "materials", []) or []:
                        self._shade(m, a, e, fr)
        if "hand" in self.root:
            h = bpy.data.objects[self.root["hand"]]
            ac = _action(h, "hand")
            if self.kind == "clock":
                sp = self.spec.get("seconds_per_turn", 60)
                _curve(ac, h, "rotation_euler", 1, fr, (np.floor(ts) + np.minimum(1, (ts % 1) * 8)).astype(np.float32) * 2 * np.pi / sp)
            else:
                lv = np.full(frames + 1, self.spec.get("level", .4))
                for a in self.anim:
                    if a["do"] == "level":
                        e = np.array([ease(x) for x in (ts - a.get("t", 0)) / max(a.get("dur", 1), .01)])
                        lv += (a["to"] - lv[-1]) * e
                _curve(ac, h, "scale", 2, fr, lv.astype(np.float32))

    @staticmethod
    def _shade(m, a, e, fr):
        nt = m.node_tree
        if a["do"] == "glow":
            n = nt.nodes.get("glow")
            if n:
                s = n.inputs["Strength"]
                base = np.full(len(fr), s.default_value, np.float32)
                ac = nt.animation_data.action if nt.animation_data and nt.animation_data.action else _action(nt, m.name)
                _curve(ac, nt, 'nodes["glow"].inputs[1].default_value', 0, fr, base + (a.get("to", .6) - base) * e)
            return
        n = nt.nodes.get("drain")
        if n is None:
            p = next((x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"), None)
            if p is None:
                return
            sk = p.inputs["Base Color"]
            n = nt.nodes.new("ShaderNodeMix")
            n.name, n.data_type = "drain", "RGBA"
            if sk.is_linked:
                nt.links.new(sk.links[0].from_socket, n.inputs["A"])
            else:
                n.inputs["A"].default_value = sk.default_value
            nt.links.new(n.outputs["Result"], sk)
            n.inputs["Factor"].default_value = 0
            n["cur"] = 0.0
        n.inputs["B"].default_value = M.rgba(a.get("color", "#56607a"))
        path = 'nodes["drain"].inputs[0].default_value'
        ac = nt.animation_data.action if nt.animation_data and nt.animation_data.action else _action(nt, m.name)
        old = ac.fcurve_ensure_for_datablock(nt, path, index=0)
        base = np.array([old.evaluate(f) for f in fr], np.float32) if len(old.keyframe_points) else np.zeros(len(fr), np.float32)
        _curve(ac, nt, path, 0, fr, base + (a.get("to", .85) - base) * e)


def ecg(beats, seconds, width=1.6, height=.35, color="#38ff9c", flat=()):
    """ECG trace whose spikes land on the given beat times. Returns (object, material)."""
    n = 1400
    t = np.linspace(0, seconds, n)
    y = np.zeros(n)
    for b in beats:
        d = t - b
        for c, w, h in ((-.16, .028, .13), (-.035, .010, -.14), (0, .013, 1.0), (.035, .012, -.30), (.24, .045, .24)):
            y += h * np.exp(-((d - c) / w) ** 2)
    p = np.c_[(t / seconds - .5) * width, np.zeros(n), y * height]
    m, nt, out = M._mat("ecg")
    N, L = nt.nodes.new, nt.links.new
    at = N("ShaderNodeAttribute")
    at.attribute_name = "when"
    now = N("ShaderNodeValue")
    now.name = "now"
    lt = N("ShaderNodeMath")
    lt.operation = "SUBTRACT"
    L(now.outputs[0], lt.inputs[0])
    L(at.outputs["Fac"], lt.inputs[1])
    vis = N("ShaderNodeMapRange")
    vis.inputs["From Min"].default_value, vis.inputs["From Max"].default_value = 0, .001
    L(lt.outputs[0], vis.inputs[0])
    hot = N("ShaderNodeMapRange")
    for k, v in (("From Min", 0), ("From Max", .25), ("To Min", 14), ("To Max", 3.2)):
        hot.inputs[k].default_value = v
    L(lt.outputs[0], hot.inputs[0])
    em, tr, mx = N("ShaderNodeEmission"), N("ShaderNodeBsdfTransparent"), N("ShaderNodeMixShader")
    em.inputs["Color"].default_value = M.rgba(color)
    L(hot.outputs[0], em.inputs["Strength"])
    L(vis.outputs[0], mx.inputs[0])
    L(tr.outputs[0], mx.inputs[1])
    L(em.outputs[0], mx.inputs[2])
    L(mx.outputs[0], out.inputs[0])
    ob = tube(p, .0055 * width, m, name="ecg", sides=6)
    a = ob.data.attributes.new("when", "FLOAT", "POINT")
    a.data.foreach_set("value", np.repeat(t, 6).astype(np.float32))
    return ob, m


def bake_ecg(m, fps, frames):
    nt = m.node_tree
    fr = np.arange(frames + 1, dtype=np.float32)
    _curve(_action(nt, "ecg"), nt, 'nodes["now"].outputs[0].default_value', 0, fr, fr / fps)
