"""Turns one storyboard scene (all times in seconds) into an animated Blender scene and renders frames.

usage: python -m engine.scene storyboard.json SCENE_INDEX OUT_DIR [--frames a:b] [--scale 0.667] [--samples 10] [--step 1]
"""
import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import characters, materials as M, sets
from .props import Prop, bake_ecg, ecg, empty, link, tube
from .rig import Actor, _action, _curve, ease

SHOTS = {"extreme_close": (.62, 0, 0), "close": (1.05, 6, 0), "medium": (1.75, 8, 2), "full": (4.1, 14, 4), "wide": (6.2, 18, 7), "low": (2.4, 12, -14), "top": (3.2, 10, 48), "side": (2.6, 72, 3)}


def world_to_window(mat, ctrl, ghost_color, grow=1.0, rim_on=True):
    """Cut a soft-edged spherical window into a material around the `ctrl` empty; its rim glows."""
    nt = mat.node_tree
    N, L = nt.nodes.new, nt.links.new
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    src = out.inputs[0].links[0].from_socket
    tc = N("ShaderNodeTexCoord")
    tc.object = ctrl
    ln = N("ShaderNodeVectorMath")
    ln.operation = "LENGTH"
    L(tc.outputs["Object"], ln.inputs[0])
    lw = N("ShaderNodeMapRange")            # 1 inside, 0 outside (ctrl is scaled so radius = 1)
    for k, v in (("From Min", grow), ("From Max", grow * .965), ("To Min", 0), ("To Max", 1)):
        lw.inputs[k].default_value = v
    L(ln.outputs["Value"], lw.inputs[0])
    rim = N("ShaderNodeMapRange")
    for k, v in (("From Min", .90), ("From Max", 1.0), ("To Min", 0), ("To Max", 1)):
        rim.inputs[k].default_value = v
    L(ln.outputs["Value"], rim.inputs[0])
    tr, em, mx = N("ShaderNodeBsdfTransparent"), N("ShaderNodeEmission"), N("ShaderNodeMixShader")
    em.inputs["Color"].default_value = M.rgba(ghost_color)
    em.inputs["Strength"].default_value = 1.6
    if rim_on:
        L(rim.outputs[0], mx.inputs[0])
    else:
        mx.inputs[0].default_value = 0
    L(tr.outputs[0], mx.inputs[1])
    L(em.outputs[0], mx.inputs[2])
    m2 = N("ShaderNodeMixShader")
    L(lw.outputs[0], m2.inputs[0])
    L(src, m2.inputs[1])
    L(mx.outputs[0], m2.inputs[2])
    L(m2.outputs[0], out.inputs[0])


class Stage:
    def __init__(self, spec, fps, seconds):
        self.spec, self.fps, self.seconds = spec, fps, seconds
        self.frames = int(round(seconds * fps))
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.sc = bpy.context.scene
        self.fr = np.arange(self.frames + 1, dtype=np.float32)
        self.actors, self.props = {}, {}
        self.beat_times = []

    def build(self):
        s = self.spec
        st = dict(s.get("set", {"type": "studio"}))
        kind = st.pop("type", "studio")
        self.set_kind = kind
        self.info = sets.SETS[kind](**{k: v for k, v in st.items() if v is not None})
        self.sc["set"] = kind
        for i, a in enumerate(s.get("actors", [])):
            self._actor(a, i)
        for i, p in enumerate(s.get("props", [])):
            self._prop(p, i)
        if "cells" in self.info:
            sets.bake_cells(self.info, self.fps, self.frames)
        if "particles" in self.info:
            sets.bake_particles(self.info, self.fps, self.frames)
        self._lights()
        self._camera()

    # ------------------------------------------------------------ actors
    def _actor(self, a, i):
        over = {k: a[k] for k in ("top", "bottom", "hair", "hair_color", "tone") if k in a}
        name = a.get("id", f"actor{i}")
        rig = characters.build(a.get("character", "adam"), name=name, **over)
        ac = Actor(rig, a.get("loc", (0, 0, 0)), a.get("facing", 0), seed=a.get("seed", i + 1))
        for q in a.get("poses", [{"t": 0, "pose": "stand"}]):
            ac.pose(q.get("t", 0), q["pose"], q.get("dur", .5))
        for q in a.get("expressions", []):
            ac.express(q.get("t", 0), q["name"], q.get("dur", .25))
        for q in a.get("looks", []):
            ac.look(q.get("t", 0), q.get("yaw", 0), q.get("pitch", 0), q.get("dur", .18))
        for q in a.get("walks", []):
            ac.walk(q["t"], q["until"], q["to"], q.get("run", False))
        for q in a.get("flies", []):
            ac.fly(q["t"], q["until"], q["to"])
        for q in a.get("jolts", []):
            ac.jolt(q["t"], q.get("power", 1))
        for q in a.get("shakes", []):
            ac.shake.append((q["t"], q["until"], q.get("power", 1)))
        if "breath" in a:
            ac.breath = [tuple(x) for x in a["breath"]]
        if a.get("blink") is False:
            ac.blink = False
        ac.bake(self.fps, self.frames)
        self.actors[name] = ac
        parts = {k: bpy.data.objects[v] for k, v in rig["parts"].to_dict().items()}
        if a.get("pallor"):
            n = parts["body"].data.materials[0].node_tree
            v = np.interp(self.fr / self.fps, [q["t"] for q in a["pallor"]], [q["to"] for q in a["pallor"]])
            _curve(_action(n, "pallor"), n, 'nodes["pallor"].outputs[0].default_value', 0, self.fr, v.astype(np.float32))
        # how far the top of this person's skull is above the head bone: heads differ, and the brain has to fit inside
        ac.head["crown"] = max(v.co.z for v in parts["body"].data.vertices) - ac.head["head"].z
        for x in a.get("xray", []):
            self._xray(ac, parts, x)
        if a.get("fern_marks"):
            self._fern_marks(ac, parts["body"], a["fern_marks"])
        if a.get("ghost"):
            self._ghost(ac, parts, a["ghost"])
        for p in a.get("holds", []):
            self._attach(ac, p)
        for p in a.get("wears", []):
            if p["type"] == "stethoscope":
                pr = Prop({**p, "loc": (0, 0, 0), "grounded": True})
                pr.scale = 1
                pr.bake(self.fps, self.frames)
                self._bone_parent(pr.root, ac, "spine01", ac.head["neck01"], scale=ac.H)
            else:
                self._attach(ac, {**p, "bone": "head"})

    def _bone_parent(self, ob, ac, bone, at, rot=(0, 0, 0), scale=1.0):
        """Parent ob to a bone so that in the rest pose it sits at `at` in character space."""
        b = ac.rig.data.bones[bone]
        holder = empty(ob.name + "_h")
        holder.parent, holder.parent_type, holder.parent_bone = ac.rig, "BONE", bone
        holder.matrix_parent_inverse = (b.matrix_local @ Matrix.Translation((0, b.length, 0))).inverted()
        holder.matrix_basis = Matrix.Translation(at) @ Matrix.Rotation(math.radians(rot[2]), 4, "Z") @ Matrix.Rotation(math.radians(rot[1]), 4, "Y") @ Matrix.Rotation(math.radians(rot[0]), 4, "X") @ Matrix.Scale(scale, 4)
        ob.parent = holder
        return holder

    def _attach(self, ac, p):
        pr = Prop({**p, "loc": (0, 0, 0), "grounded": True})
        pr.scale = 1
        pr.bake(self.fps, self.frames)
        bone = p.get("bone", "wrist." + p.get("hand", "R")[0].upper())
        H = ac.H
        if bone == "head":
            at = ac.head["head"] + Vector((0, -.006, .078 * H)) + Vector(p.get("offset", (0, 0, 0)))
        else:
            s = bone[-1]
            at = (ac.head["finger3-1." + s] + ac.head["wrist." + s]) / 2 + Vector(p.get("offset", (0, 0, 0)))
        self._bone_parent(pr.root, ac, bone, at, p.get("rot", (0, 0, 0)), p.get("scale", .2))
        self.props[p.get("id", p["type"])] = pr

    ORGAN_AT = {"heart": ("spine01", lambda h, H: h["spine01"] + Vector((.012 * H, -.030 * H, .003 * H)), .080),
                "lungs": ("spine01", lambda h, H: h["spine01"] + Vector((0, .004 * H, .012 * H)), .118),
                "ribcage": ("spine01", lambda h, H: h["spine01"] + Vector((0, .002 * H, .010 * H)), .128),
                "brain": ("head", lambda h, H: h["head"] + Vector((0, .0005 * H, h["crown"] - .0455 * H)), .081),
                "skull": ("head", lambda h, H: h["head"] + Vector((0, -.004 * H, .060 * H)), .150)}

    def _organ_in(self, ac, o):
        pr = Prop({**o, "loc": (0, 0, 0), "rot": (0, 0, 0), "scale": 1, "grounded": True})
        bone, at, k = self.ORGAN_AT[o["type"]]
        pr.bake(self.fps, self.frames)
        self._bone_parent(pr.root, ac, bone, at(ac.head, ac.H), (0, 0, 0), k * ac.H * (min(o.get("scale", 1), 1.03) if o["type"] == "brain" else o.get("scale", 1)))
        self.props[o.get("id", o["type"])] = pr
        self.beat_times = getattr(pr, "beat_times", None) or self.beat_times
        return pr

    def _xray(self, ac, parts, x):
        """A window that opens in the chest or head and shows the organs moving inside."""
        region = x.get("region", "chest")
        bone, at, r = {"chest": ("spine01", ac.head["spine01"] + Vector((.012 * ac.H, -.095 * ac.H, .006 * ac.H)), .105),
                       "head": ("head", ac.head["head"] + Vector((0, 0, ac.head["crown"] + .10 * ac.H)), .142)}[region]
        ctrl = empty("window")
        self._bone_parent(ctrl, ac, bone, at)
        t = self.fr / self.fps
        R = r * ac.H * x.get("size", 1)
        e = np.array([ease((q - x.get("t", 0)) / .45) - ease((q - x.get("until", 1e9)) / .35) for q in t]) if x.get("t", 0) > 0 or "until" in x else np.ones(len(t))
        act = _action(ctrl, "window")
        for i in range(3):
            _curve(act, ctrl, "scale", i, self.fr, np.maximum(1e-4, e * R).astype(np.float32))
        done = set()
        for k, ob in parts.items():
            if region == "chest" and k not in ("body", "top"):
                continue
            if region == "head" and k in ("top", "bottom", "shoeL", "shoeR", "teeth", "tongue"):
                continue
            for m in ob.data.materials:
                if m.name not in done:
                    done.add(m.name)
                    skin_in_chest = region == "chest" and k == "body"
                    world_to_window(m, ctrl, x.get("color", "#8fdcff"), 1.05 if skin_in_chest else 1.0, region == "chest" and not skin_in_chest)
        if region == "head":
            self._skull_edge(ac, parts["body"], ctrl)
        for o in x.get("organs", [{"type": "heart"}] if region == "chest" else [{"type": "brain"}]):
            pr = self._organ_in(ac, o)
            if region == "head" and o["type"] == "brain":   # it settles just above the rim, still inside the skull
                _curve(_action(pr.root, "rise"), pr.root, "delta_location", 2, self.fr, (e * .03).astype(np.float32))

    def _skull_edge(self, ac, body, ctrl):
        """Bone and the lining under it, just inside the skin, so that the open head has a real edge around the brain."""
        for nm, inset, col, grow in (("bone", .0045, "#efe3c8", .955), ("lining", .0085, "#a8434a", .935)):
            ob = body.copy()
            ob.data = body.data.copy()
            ob.name = "skull_" + nm
            self.sc.collection.objects.link(ob)
            ob.shape_key_clear()
            me = ob.data
            co = np.empty(len(me.vertices) * 3, np.float32)
            no = np.empty_like(co)
            me.vertices.foreach_get("co", co)
            me.vertices.foreach_get("normal", no)
            co, no = co.reshape(-1, 3), no.reshape(-1, 3)
            low = ac.head["head"].z + ac.head["crown"] - .050 * ac.H
            me.vertices.foreach_set("co", (co - no * inset * ac.H / 1.75).ravel())
            bm = bmesh.new()
            bm.from_mesh(me)
            bm.verts.ensure_lookup_table()
            bmesh.ops.delete(bm, geom=[v for v, z in zip(list(bm.verts), co[:, 2]) if z < low], context="VERTS")
            bm.to_mesh(me)
            bm.free()
            m = M.simple("skull_" + nm, col, .5 if nm == "bone" else .35, coat=.3, vary=.06)
            me.materials.clear()
            me.materials.append(m)
            world_to_window(m, ctrl, "#ffffff", grow, False)

    def _fern_marks(self, ac, body, q):
        """Lichtenberg figure: fine red branches on the inner side of the left forearm, lying on the skin and moving with it."""
        from mathutils.bvhtree import BVHTree

        me = body.data
        bv = BVHTree.FromPolygons([v.co[:] for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
        A, B = ac.head["lowerarm01.L"], ac.head["wrist.L"]
        ax = (B - A).normalized()
        L0 = (B - A).length
        side = ax.cross(Vector((0, 1, 0))).normalized()
        up = side.cross(ax)
        rng = np.random.default_rng(4)
        R = .022 * ac.H                     # typical radius of the arm: turns sideways distance into an angle
        mid = math.radians(q.get("turn", 12))
        m = M.simple("fern", "#b0242f", .5, vary=.1)
        nt = m.node_tree
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        src = out.inputs[0].links[0].from_socket
        lv, mx, tr = nt.nodes.new("ShaderNodeValue"), nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent")
        lv.name = "shown"
        nt.links.new(lv.outputs[0], mx.inputs[0])
        nt.links.new(tr.outputs[0], mx.inputs[1])
        nt.links.new(src, mx.inputs[2])
        nt.links.new(mx.outputs[0], out.inputs[0])
        v = [ease((f / self.fps - q.get("t", 0)) / .6) * (1 - ease((f / self.fps - q.get("until", 1e9)) / 1.2)) for f in self.fr]
        _curve(_action(nt, "fern"), nt, 'nodes["shown"].outputs[0].default_value', 0, self.fr, np.array(v, np.float32))
        vg = {g.index: g.name for g in body.vertex_groups if g.name in ac.head}

        def line(x, y, ang, length, rad, depth):
            """A wandering branch on the unrolled arm: x along it, y around it, both in metres."""
            n = max(5, int(length / (.004 * ac.H)))
            pts, hits, kids = [], [], []
            for i in range(n):
                hit = None
                if .02 * L0 < x < .97 * L0 and abs(y / R) < 1.9:
                    th = mid + y / R
                    d = side * math.cos(th) + up * math.sin(th)
                    hit = bv.ray_cast(A + ax * x + d * .05 * ac.H, -d)
                if not hit or hit[0] is None:
                    break
                pts.append(np.array(hit[0][:]))
                hits.append(hit[2])
                if depth and i and i % 2 == 0:
                    kids.append((x, y, ang + rng.choice((-1, 1)) * rng.uniform(.55, .95), length * rng.uniform(.3, .55) * (1 - .6 * i / n), rad * .62, depth - 1))
                ang += rng.normal(0, .16)
                x += math.cos(ang) * length / n
                y += math.sin(ang) * length / n
            if len(pts) > 2:
                ob = tube(pts, np.linspace(rad, rad * .35, len(pts)), m, name="fern", sides=6)
                for i, h in enumerate(hits):
                    for g in me.vertices[me.polygons[h].vertices[0]].groups:
                        if g.group in vg:
                            (ob.vertex_groups.get(vg[g.group]) or ob.vertex_groups.new(name=vg[g.group])).add(list(range(i * 6, i * 6 + 6)), g.weight, "ADD")
                ob.modifiers.new("arm", "ARMATURE").object = ac.rig
                ob.parent = ac.rig
            for k in kids:
                line(*k)

        for y, a in ((0, .0), (.1 * R, .42), (-.1 * R, -.42)):
            line(.06 * L0, y, a, .85 * L0 if a == 0 else .5 * L0, .0011 * ac.H, 3 if a == 0 else 2)

    def _ghost(self, ac, parts, g):
        """Whole-body x-ray with glowing vessels; blood pulses run outwards from the heart."""
        gm = M.ghost("ghost", g.get("color", "#7fd0ff"), .9, .05)
        for k, ob in parts.items():
            if k in ("body",):
                ob.data.materials.clear()
                ob.data.materials.append(gm)
                for md in ob.modifiers:
                    if md.type == "MASK":
                        md.show_render = md.show_viewport = False
            else:
                ob.hide_render = True
        for o in g.get("organs", [{"type": "heart"}, {"type": "brain"}]):
            self._organ_in(ac, o)
        if g.get("vessels", True):
            self._vessels(ac, g)

    def _vessels(self, ac, g):
        h, H = ac.head, ac.H
        V = lambda n, dx=0, dy=0, dz=0: np.array(h[n][:]) + np.array([dx, dy, dz]) * H
        heart = V("spine01", .012, -.030, .02)
        paths = []
        for s, x in (("L", 1), ("R", -1)):
            paths.append(([heart, V("spine01", .0, -.01, .055), V("clavicle." + s, x * .05, -.005, -.005), V("upperarm01." + s), V("lowerarm01." + s), V("wrist." + s), V("finger3-2." + s)],
                          ["spine01", "spine01", "clavicle." + s, "upperarm02." + s, "lowerarm01." + s, "wrist." + s, "wrist." + s], .0050))
            paths.append(([heart, V("spine01", 0, -.012, .06), V("neck01", x * .022, -.012), V("head", x * .024, -.006, 0), V("head", x * .018, 0, .022)],
                          ["spine01", "spine01", "neck01", "head", "head"], .0045))
            paths.append(([heart, V("spine02", .0, .012), V("spine04", .0, .008), V("upperleg01." + s, -x * .012, -.012), V("lowerleg01." + s, 0, .008), V("foot." + s), V("foot." + s, x * .01, -.07, -.03)],
                          ["spine01", "spine02", "spine04", "upperleg01." + s, "lowerleg01." + s, "foot." + s, "foot." + s], .0062))
        t = self.fr / self.fps
        kt = [q["t"] for q in g.get("flow", [{"t": 0, "to": 1}])]
        kv = [q["to"] for q in g.get("flow", [{"t": 0, "to": 1}])]
        speed = np.interp(t, kt, kv)
        phase = np.cumsum(speed) / self.fps
        from .anatomy import spline

        for col, off, sign, nm in (("#ff3b30", 0.0, 1, "art"), ("#4f8dff", .011, -1, "vein")):
            m, nt, out = M._mat(nm)
            N, L = nt.nodes.new, nt.links.new
            at = N("ShaderNodeAttribute")
            at.attribute_name = "flow"
            ph = N("ShaderNodeValue")
            ph.name = "phase"
            sub = N("ShaderNodeMath")
            sub.operation = "MULTIPLY_ADD"
            sub.inputs[1].default_value = 3.6 * sign
            L(at.outputs["Fac"], sub.inputs[0])
            L(ph.outputs[0], sub.inputs[2])
            fr = N("ShaderNodeMath")
            fr.operation = "FRACT"
            L(sub.outputs[0], fr.inputs[0])
            rp = N("ShaderNodeValToRGB")
            e = rp.color_ramp.elements
            e[0].position, e[0].color, e[1].position, e[1].color = 0, (.25, .25, .25, 1), 1, (.25, .25, .25, 1)
            e.new(.72).color = (.3, .3, .3, 1)
            e.new(.88).color = (1, 1, 1, 1)
            L(fr.outputs[0], rp.inputs[0])
            lv = N("ShaderNodeValue")
            lv.name = "level"
            mu = N("ShaderNodeMath")
            mu.operation = "MULTIPLY"
            L(rp.outputs[0], mu.inputs[0])
            L(lv.outputs[0], mu.inputs[1])
            em = N("ShaderNodeEmission")
            em.inputs["Color"].default_value = M.rgba(col)
            L(mu.outputs[0], em.inputs["Strength"])
            L(em.outputs[0], out.inputs[0])
            a = _action(nt, nm)
            _curve(a, nt, 'nodes["phase"].outputs[0].default_value', 0, self.fr, (-phase * 1.35).astype(np.float32))
            _curve(a, nt, 'nodes["level"].outputs[0].default_value', 0, self.fr, (.4 + 1.9 * np.minimum(1, speed)).astype(np.float32))
            for pts, bones, rad in paths:
                sp = spline(np.array(pts) + np.array([off * .8, off, 0]) * H, 64)
                ob = tube(sp, np.linspace(rad, rad * .55, 64) * H, m, name=nm, sides=8)
                k = len(bones)
                for b in dict.fromkeys(bones):
                    ob.vertex_groups.new(name=b)
                for ring in range(64):
                    u = ring / 63 * (k - 1)
                    i = min(int(u), k - 2)
                    w = u - i
                    idx = list(range(ring * 8, ring * 8 + 8))
                    ob.vertex_groups[bones[i]].add(idx, 1 - w, "ADD")
                    ob.vertex_groups[bones[i + 1]].add(idx, w, "ADD")
                md = ob.modifiers.new("arm", "ARMATURE")
                md.object = ac.rig
                ob.parent = ac.rig

    # ------------------------------------------------------------ props
    def _prop(self, p, i):
        if p["type"] == "ecg":
            beats = p.get("beats")
            if beats is None:
                beats = self.beat_times
            ob, m = ecg(beats, self.seconds, p.get("width", 1.6), p.get("height", .35), p.get("color", "#38ff9c"))
            ob.location = p.get("loc", (0, 0, 1))
            ob.rotation_euler = [math.radians(a) for a in p.get("rot", (0, 0, 0))]
            bake_ecg(m, self.fps, self.frames)
            return
        pr = Prop(p)
        pr.bake(self.fps, self.frames)
        self.props[p.get("id", p["type"])] = pr
        if getattr(pr, "beat_times", None):
            self.beat_times = pr.beat_times

    # ------------------------------------------------------------ light and camera
    def _area(self, loc, energy, size, color, aim):
        l = bpy.data.lights.new("a", "AREA")
        l.energy, l.size, l.color = energy, size, color
        o = link(bpy.data.objects.new("a", l))
        o.location = loc
        o.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

    def _lights(self):
        i = self.info
        if i.get("inside"):
            return
        k = self.spec.get("light", 1.0)
        aim = (0, .2, 1.1)
        if i.get("sun"):
            l = bpy.data.lights.new("sun", "SUN")
            l.energy, l.angle, l.color = i["sun"] * k, .05, (1, .95, .86)
            o = link(bpy.data.objects.new("sun", l))
            o.rotation_euler = (math.radians(48), 0, math.radians(-38))
            self._area((2.6, -3, 2.2), 45 * k * i.get("fill", 1), 2.5, (.85, .92, 1), aim)
            self._area((-1.4, 2.4, 2.8), 90 * k, 1.4, i["rim"], aim)
            return
        k *= i.get("dim", 1)
        self._area((-1.9, -2.8, 3.0), 170 * k, 1.5, (1, .95, .88), aim)
        self._area((2.6, -2.2, 1.9), 55 * k * i.get("fill", 1), 2.4, (.86, .93, 1), aim)
        self._area((1.7, 1.9, 2.7), 170 * k, 1.1, i.get("rim", (1, 1, 1)), aim)
        self._area((-1.9, 1.8, 2.2), 90 * k, 1.1, i.get("rim", (1, 1, 1)), aim)

    def _target(self, name):
        """Per-frame world position of 'actor.part', 'prop' or a literal point."""
        n = self.frames + 1
        if isinstance(name, (list, tuple)):
            return np.tile(np.array(name, float), (n, 1))
        who, _, part = str(name).partition(".")
        if who in self.actors:
            tr = self.actors[who].track
            return tr.get(part or "chest", tr["chest"])
        if who in self.props and hasattr(self.props[who], "track"):
            pr = self.props[who]
            if pr.root.parent is None:
                return pr.track
        if self.actors:
            return next(iter(self.actors.values())).track["chest"]
        if self.props:
            return next(iter(self.props.values())).track
        return np.tile([0.0, 0, 1], (n, 1))

    def _camera(self):
        cam = bpy.data.cameras.new("cam")
        ob = link(bpy.data.objects.new("cam", cam))
        self.sc.camera = ob
        cam.sensor_fit = "VERTICAL"
        cam.sensor_height = 36
        t = self.fr / self.fps
        n = len(t)
        keys = sorted(self.spec.get("camera") or [{"t": 0, "shot": "medium"}], key=lambda k: k.get("t", 0))
        P = np.zeros((n, 3))
        A = np.zeros((n, 3))
        Ln = np.zeros(n)
        prev = None
        for j, k in enumerate(keys):
            t0, end = k.get("t", 0), keys[j + 1].get("t", 0) if j + 1 < len(keys) else 1e9
            m = (t >= t0 - 1e-6) & (t < end - 1e-6) if j else (t < end - 1e-6)
            base = SHOTS.get(k.get("shot", "medium"), SHOTS["medium"])
            u = np.clip((t - t0) / max(.1, min(end, self.seconds) - t0), 0, 1)
            push = k.get("push", .10)           # fraction the camera drifts in (or out if negative)
            dist = k.get("dist", base[0]) * (1 - push * u)
            az = np.radians(k.get("az", base[1]) + k.get("orbit", 8) * (u - .5))
            el = np.radians(k.get("el", base[2]) + k.get("tilt", 0) * u)
            aim = self._target(k.get("target", "actor.chest")) + np.array(k.get("offset", (0, 0, 0)), float)
            if k.get("smooth", True) and n > 9:
                w = max(1, int(self.fps * .2))
                aim = np.stack([np.convolve(np.pad(aim[:, i], (w, w), "edge"), np.ones(2 * w + 1) / (2 * w + 1), "valid") for i in range(3)], 1)
            pos = aim + np.c_[dist * np.sin(az) * np.cos(el), -dist * np.cos(az) * np.cos(el), dist * np.sin(el)]
            if not self.info.get("inside"):
                pos[:, 2] = np.maximum(pos[:, 2], .10)
            lens = np.full(n, float(k.get("lens", 50)))
            if prev is not None and not k.get("cut", True):
                e = np.array([ease((x - t0) / k.get("dur", .7)) for x in t])
                pos = prev[0] * (1 - e[:, None]) + pos * e[:, None]
                aim = prev[1] * (1 - e[:, None]) + aim * e[:, None]
                lens = prev[2] * (1 - e) + lens * e
            prev = (pos, aim, lens)
            P[m], A[m], Ln[m] = pos[m], aim[m], lens[m]
            for q in k.get("shakes", []):
                a = np.where(t >= q["t"], np.exp(-(t - q["t"]) * 5), 0) * q.get("power", 1) * .02 * k.get("dist", base[0])
                sh = np.c_[a * np.sin(t * 68), a * 0, a * np.sin(t * 83)]
                P[m] += sh[m]
                A[m] += sh[m]
        P += .004 * np.c_[np.sin(t * 1.1), np.cos(t * .8), np.sin(t * .9 + 1)]
        act = _action(ob, "cam")
        pr = None
        R = np.zeros((n, 3))
        for f in range(n):
            e = (Vector(A[f]) - Vector(P[f])).to_track_quat("-Z", "Y").to_euler("XYZ", pr) if pr else (Vector(A[f]) - Vector(P[f])).to_track_quat("-Z", "Y").to_euler()
            pr = e
            R[f] = e[:]
        for i in range(3):
            _curve(act, ob, "location", i, self.fr, P[:, i].astype(np.float32))
            _curve(act, ob, "rotation_euler", i, self.fr, R[:, i].astype(np.float32))
        _curve(_action(cam, "lens"), cam, "lens", 0, self.fr, Ln.astype(np.float32))
        cam.clip_end = 200
        cam.clip_start = .02

    # ------------------------------------------------------------ render
    def render(self, out, a, b, step, scale, samples):
        sc = self.sc
        sc.render.engine = "CYCLES"
        c = sc.cycles
        c.device = "CPU"
        c.samples = samples
        c.use_adaptive_sampling = True
        c.adaptive_threshold = .06
        c.use_denoising = True
        c.denoiser = "OPENIMAGEDENOISE"
        c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        c.denoising_prefilter, c.denoising_quality = "FAST", "BALANCED"
        c.use_light_tree = False                 # 30% faster here: every scene has only a handful of lights
        c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces = 2, 1, 1, 2
        c.transparent_max_bounces = 128
        c.caustics_reflective = c.caustics_refractive = False
        c.sample_clamp_indirect = 3
        c.seed = 1
        sc.render.use_persistent_data = True
        sc.render.resolution_x, sc.render.resolution_y = int(round(1080 * scale / 2)) * 2, int(round(1920 * scale / 2)) * 2
        sc.render.fps = self.fps
        sc.render.use_motion_blur = False
        sc.view_settings.view_transform = "AgX"
        try:
            sc.view_settings.look = "AgX - Medium High Contrast"
        except TypeError:
            pass
        sc.view_settings.exposure = self.spec.get("exposure", .35)
        im = sc.render.image_settings
        im.file_format, im.quality = "JPEG", 95
        Path(out).mkdir(parents=True, exist_ok=True)
        for f in range(a, b, step):
            p = Path(out) / f"{f:05d}.jpg"
            if p.exists() and p.stat().st_size > 2000:
                continue
            sc.frame_set(f)
            tmp = p.with_name(f".{p.stem}.tmp.jpg")
            sc.render.filepath = str(tmp)
            bpy.ops.render.render(write_still=True)
            os.replace(tmp, p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("board")
    ap.add_argument("scene", type=int)
    ap.add_argument("out")
    ap.add_argument("--frames", default=None)
    ap.add_argument("--scale", type=float, default=2 / 3)
    ap.add_argument("--samples", type=int, default=10)
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--save", default=None)
    q = ap.parse_args()
    board = json.load(open(q.board))
    s = board["scenes"][q.scene]
    fps = board.get("fps", 30)
    t = time.time()
    st = Stage(s, fps, s["duration"])
    st.build()
    a, b = (int(x) for x in q.frames.split(":")) if q.frames else (0, st.frames)
    print(f"[scene {q.scene}] built in {time.time() - t:.1f}s, rendering {a}:{b}", flush=True)
    if q.save:
        bpy.ops.wm.save_as_mainfile(filepath=q.save)
    t = time.time()
    st.render(q.out, a, min(b, st.frames), q.step, q.scale, q.samples)
    n = len(range(a, min(b, st.frames), q.step))
    print(f"[scene {q.scene}] {n} frames in {time.time() - t:.1f}s", flush=True)


if __name__ == "__main__":
    main()
