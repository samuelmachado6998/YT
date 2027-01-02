"""Character animation: poses are described by where hands and feet go, and IK is solved every frame.

Units are fractions of the character's height. The character faces -Y; +X is its left side.
Pose fields (all optional, missing fields fall back to STAND):
  hip   (x, y, z) offset of the pelvis      hiprot (pitch, yaw, roll) degrees, +pitch leans forward
  spine / head  (pitch, yaw, roll) degrees  handL/R (x, y, z) from the shoulder, in chest space, arm length = 1
  elbowL/R  elbow direction hint            palmL/R  direction the palm faces, in chest space
  fingL/R   direction the fingers point     curlL/R  0 open .. 1 fist
  footL/R   (x, y, z) ankle offset from rest, used when `free`=0;  legL/R (x, y, z) from the hip, leg length = 1, used when `free`=1
  toeL/R    foot pitch in degrees, + is toes up
"""
import math

import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector

STAND = dict(hip=(0, 0, 0), hiprot=(0, 0, 0), spine=(0, 0, 0), head=(0, 0, 0), handL=(.17, -.10, -.96), handR=(-.17, -.10, -.96),
             elbowL=(.5, 1, 0), elbowR=(-.5, 1, 0), palmL=(-1, -.15, 0), palmR=(1, -.15, 0), fingL=(0, -.15, -1), fingR=(0, -.15, -1),
             curlL=.28, curlR=.28, footL=(-.028, 0, 0), footR=(.028, 0, 0), legL=(.05, 0, -1), legR=(-.05, 0, -1), toeL=0, toeR=0, free=0,
             kneeL=(.12, -1, 0), kneeR=(-.12, -1, 0))

POSES = {
    "stand": {},
    "hands_on_hips": dict(handL=(.16, -.12, -.72), handR=(-.16, -.12, -.72), elbowL=(1, .5, 0), elbowR=(-1, .5, 0), palmL=(-1, 0, 0), palmR=(1, 0, 0),
                          fingL=(-.5, -.6, -.5), fingR=(.5, -.6, -.5)),
    "clutch_chest": dict(spine=(14, 0, 3), head=(14, 0, 0), handR=(.16, -.36, -.30), elbowR=(-1, .1, -.7), palmR=(.2, 1, 0), fingR=(1, .1, .35), curlR=.45,
                         handL=(-.28, -.42, -.36), elbowL=(1, .1, -.7), palmL=(-.2, 1, 0), fingL=(-1, .1, .3), curlL=.4),
    "hand_on_chest": dict(handR=(.22, -.36, -.30), elbowR=(-1, .1, -.8), palmR=(.2, 1, 0), fingR=(1, .1, .35), curlR=.12, head=(6, 0, 0)),
    "shrug": dict(handL=(.55, -.42, -.42), handR=(-.55, -.42, -.42), elbowL=(.3, .8, -1), elbowR=(-.3, .8, -1), palmL=(0, -.2, 1), palmR=(0, -.2, 1),
                  fingL=(.7, -.7, .1), fingR=(-.7, -.7, .1), curlL=.12, curlR=.12, head=(0, 0, 8)),
    "check_pulse": dict(handL=(-.12, -.62, -.30), elbowL=(.6, .2, -1), palmL=(0, .2, 1), fingL=(-1, -.3, 0), curlL=.2,
                        handR=(.32, -.58, -.34), elbowR=(-.8, .1, -.8), palmR=(0, .3, -1), fingR=(1, -.2, .1), curlR=.4, head=(24, 0, 0)),
    "think": dict(handR=(.17, -.36, .08), elbowR=(-.2, -.3, -1), palmR=(.3, 1, 0), fingR=(.3, .2, 1), curlR=.7,
                  handL=(-.30, -.40, -.50), elbowL=(1, .1, -.6), palmL=(0, 1, .3), fingL=(-1, .1, 0), head=(-4, 8, 6)),
    "point_up": dict(handR=(-.15, -.45, .40), elbowR=(-.6, .1, -1), palmR=(0, -1, 0), fingR=(0, 0, 1), curlR=.6, head=(-6, 0, 0)),
    "present": dict(handL=(.25, -.75, -.22), elbowL=(.4, .5, -1), palmL=(0, -.1, 1), fingL=(.2, -1, .1), curlL=.1,
                    handR=(-.25, -.75, -.22), elbowR=(-.4, .5, -1), palmR=(0, -.1, 1), fingR=(-.2, -1, .1), curlR=.1),
    "hold_front": dict(handL=(-.10, -.66, -.38), elbowL=(1, .3, -.7), palmL=(-1, 0, .25), fingL=(-.1, -1, .1), curlL=.28,
                       handR=(.10, -.66, -.38), elbowR=(-1, .3, -.7), palmR=(1, 0, .25), fingR=(.1, -1, .1), curlR=.28, head=(24, 0, 0)),
    "arms_up": dict(handL=(.45, -.1, .85), handR=(-.45, -.1, .85), elbowL=(1, .2, 0), elbowR=(-1, .2, 0), palmL=(0, -1, 0), palmR=(0, -1, 0),
                    fingL=(.2, 0, 1), fingR=(-.2, 0, 1), curlL=.1, curlR=.1, head=(-12, 0, 0)),
    "cover_ears": dict(handL=(-.10, -.12, .27), handR=(.10, -.12, .27), elbowL=(1, -.2, .1), elbowR=(-1, -.2, .1), palmL=(-1, .1, 0), palmR=(1, .1, 0),
                       fingL=(0, .3, 1), fingR=(0, .3, 1), curlL=.15, curlR=.15, head=(14, 0, 0), spine=(8, 0, 0)),
    "hold_head": dict(handL=(-.12, -.16, .38), handR=(.12, -.16, .38), elbowL=(1, -.5, .1), elbowR=(-1, -.5, .1), palmL=(-1, .3, 0), palmR=(1, .3, 0),
                      fingL=(-.2, .5, 1), fingR=(.2, .5, 1), curlL=.2, curlR=.2, head=(16, 0, 0), spine=(10, 0, 0)),
    "sway": dict(hiprot=(4, 0, 7), spine=(6, 0, 9), head=(16, 6, 16), handL=(.38, -.30, -.82), handR=(-.30, -.16, -.88), hip=(.035, 0, -.01), curlL=.15, curlR=.15),
    "sway_back": dict(hiprot=(-3, 0, -6), spine=(-5, 0, -8), head=(-10, -4, -14), handL=(.30, -.20, -.86), handR=(-.42, -.26, -.80), hip=(-.03, .01, -.01),
                      curlL=.1, curlR=.1),
    "buckle": dict(hip=(.02, .03, -.17), hiprot=(12, 0, 6), spine=(20, 0, 10), head=(30, 0, 18), handL=(.34, -.30, -.78), handR=(-.28, -.35, -.80), curlL=.15, curlR=.15,
                   legL=(.12, -.42, -.55), legR=(-.12, -.42, -.55)),
    "falling": dict(hip=(.03, .17, -.425), hiprot=(-38, 0, 8), spine=(16, 0, 8), head=(14, 0, 18), handL=(.55, -.45, -.55), handR=(-.55, -.45, -.50), free=1,
                    legL=(.13, -.10, -.72), legR=(-.12, -.18, -.66), toeL=20, toeR=20, curlL=.12, curlR=.12),
    "lying": dict(hip=(.03, .26, -.463), hiprot=(-90, 0, 0), spine=(0, 0, 0), head=(0, 26, 6), handL=(.62, .16, -.60), handR=(-.66, .16, -.45), free=1,
                  elbowL=(1, .2, 0), elbowR=(-1, .2, 0), palmL=(0, -1, 0), palmR=(0, -1, 0), fingL=(.3, 0, -1), fingR=(-.3, 0, -1), curlL=.42, curlR=.42,
                  legL=(.14, .02, -.985), legR=(-.12, -.10, -.88), kneeR=(-.6, -1, 0), toeL=-22, toeR=-26),
    "prop_up": dict(hip=(.03, .26, -.455), hiprot=(-62, 0, 0), spine=(34, 0, 0), head=(16, 0, 0), handL=(.40, .52, -.55), handR=(-.40, .52, -.55), free=1,
                    elbowL=(.4, 1, 0), elbowR=(-.4, 1, 0), palmL=(0, 0, -1), palmR=(0, 0, -1), fingL=(.6, .5, 0), fingR=(-.6, .5, 0), curlL=.1, curlR=.1,
                    legL=(.12, -.30, -.90), legR=(-.12, -.62, -.55), toeL=-5, toeR=20),
    "sit": dict(hip=(0, .10, -.245), hiprot=(0, 0, 0), spine=(3, 0, 0), handL=(.0, -.55, -.62), handR=(.0, -.55, -.62), palmL=(0, 0, -1), palmR=(0, 0, -1),
                fingL=(-.1, -1, -.2), fingR=(.1, -1, -.2), legL=(.08, -.62, -.5), legR=(-.08, -.62, -.5), footL=(0, -.12, 0), footR=(0, -.12, 0)),
    "crouch": dict(hip=(0, .05, -.22), hiprot=(24, 0, 0), spine=(22, 0, 0), head=(-26, 0, 0), handL=(-.05, -.55, -.60), handR=(.05, -.55, -.60), footL=(.03, 0, 0), footR=(-.03, 0, 0)),
    "shiver": dict(spine=(16, 0, 0), head=(14, 0, 0), handL=(-.45, -.36, -.28), handR=(.42, -.42, -.34), elbowL=(.7, -.2, -1), elbowR=(-.7, -.2, -1),
                   palmL=(-.2, 1, 0), palmR=(.2, 1, 0), fingL=(-1, .3, .2), fingR=(1, .3, .2), curlL=.35, curlR=.35),
    "float": dict(hip=(0, 0, .10), hiprot=(12, 0, 6), spine=(10, 0, 0), head=(-10, 0, 0), handL=(.60, -.45, -.25), handR=(-.62, -.40, -.15), free=1, elbowL=(.4, .4, -1), elbowR=(-.4, .4, -1),
                  palmL=(0, 0, -1), palmR=(0, 0, -1), fingL=(.6, -.8, -.2), fingR=(-.6, -.8, -.2), legL=(.14, .22, -.80), legR=(-.10, -.18, -.88), toeL=-25, toeR=-25),
    "soldier": dict(handR=(-.12, -.50, -.10), elbowR=(-.6, .5, -1), palmR=(1, 0, 0), fingR=(0, -1, .1), curlR=.95,
                    handL=(-.10, -.52, -.42), elbowL=(1, 0, -.6), palmL=(0, 1, 0), fingL=(-1, 0, 0), curlL=.95),
    "look_up": dict(head=(-26, 0, 0), spine=(-6, 0, 0)),
}

EXPRESSIONS = {
    "neutral": {"mouth-corner-puller": .22}, "calm": {"mouth-corner-puller": .38},
    "smile": {"mouth-corner-puller": .65, "eye-left-closure": .12, "eye-right-closure": .12},
    "happy": {"mouth-corner-puller": .9, "mouth-open": .22, "eyebrows-left-up": .35, "eyebrows-right-up": .35},
    "curious": {"eyebrows-left-up": .75, "eyebrows-right-up": .25, "mouth-corner-puller": .12},
    "worried": {"eyebrows-left-inner-up": .9, "eyebrows-right-inner-up": .9, "mouth-depression": .45, "eye-left-opened-up": .25, "eye-right-opened-up": .25, "mouth-parling": .3},
    "shocked": {"eyebrows-left-up": 1, "eyebrows-right-up": 1, "eye-left-opened-up": .9, "eye-right-opened-up": .9, "mouth-open": .34},
    "scared": {"eyebrows-left-inner-up": 1, "eyebrows-right-inner-up": 1, "eye-left-opened-up": .9, "eye-right-opened-up": .9, "mouth-open": .3, "mouth-retraction": .5},
    "pain": {"eyebrows-left-down": .9, "eyebrows-right-down": .9, "eyebrows-left-inner-up": .4, "eyebrows-right-inner-up": .4, "eye-left-closure": .5, "eye-right-closure": .5,
             "mouth-open": .3, "mouth-retraction": .7},
    "dizzy": {"eye-left-closure": .5, "eye-right-closure": .42, "eyebrows-left-inner-up": .6, "eyebrows-right-inner-up": .6, "mouth-open": .22},
    "asleep": {"eye-left-closure": 1, "eye-right-closure": 1, "mouth-open": .10},
    "tired": {"eye-left-closure": .5, "eye-right-closure": .5, "mouth-depression": .4},
    "angry": {"eyebrows-left-down": 1, "eyebrows-right-down": 1, "mouth-compression": .5, "eye-left-closure": .15, "eye-right-closure": .15},
    "determined": {"eyebrows-left-down": .6, "eyebrows-right-down": .6, "mouth-compression": .3},
}

CHAIN = ["root", "spine05", "spine04", "spine03", "spine02", "spine01", "neck01", "neck02", "neck03", "head"]


def full(p):
    return {k: np.array(p.get(k, v), float) for k, v in STAND.items()}


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)


def _noise(t, seed, f=1.0):
    return (math.sin(t * f * 1.3 + seed * 2.1) + .6 * math.sin(t * f * 2.17 + seed * 5.3) + .35 * math.sin(t * f * 3.7 + seed * 1.7)) / 1.95


def _eul(p):
    # pitch about X (forward lean is negative X-rotation for a -Y facing body), yaw about Z, roll about Y
    return Euler((math.radians(p[0]), math.radians(p[2]), math.radians(p[1])), "XYZ").to_quaternion()


def _frame(a, n):
    a = a.normalized()
    n = (n - a * n.dot(a)).normalized()
    return Matrix((a, n, a.cross(n))).transposed()


class Actor:
    def __init__(self, rig, loc=(0, 0, 0), facing=0.0, seed=1):
        self.rig, self.seed = rig, seed
        rig.location = loc
        rig.rotation_euler = (0, 0, math.radians(facing))
        b = rig.data.bones
        self.H = rig["height"]
        self.rest = {x.name: x.matrix_local.to_quaternion() for x in b}
        self.head = {x.name: x.head_local.copy() for x in b}
        self.parent = {x.name: x.parent.name if x.parent else None for x in b}
        self.order = [x.name for x in b]
        self.blocks = [bpy.data.objects[n].data.shape_keys for n in rig["parts"].to_dict().values()
                       if getattr(bpy.data.objects[n].data, "shape_keys", None)]
        self.pose_keys, self.expr_keys, self.look_keys = [], [], []
        self.moves, self.jolts, self.shake = [], [], []
        self.breath = [(0, 1.0)]
        self.blink = True

    # ---- timeline (seconds)
    def pose(self, t, name, dur=.5, **over):
        p = dict(POSES[name]) if isinstance(name, str) else dict(name)
        p.update(over)
        self.pose_keys.append((t, dur, full(p)))

    def express(self, t, name, dur=.25):
        self.expr_keys.append((t, dur, EXPRESSIONS[name]))

    def look(self, t, yaw, pitch, dur=.18):
        self.look_keys.append((t, dur, np.array([yaw, pitch], float)))

    def walk(self, t0, t1, to, run=False):
        self.moves.append((t0, t1, Vector(to), run))

    def fly(self, t0, t1, to):
        """Thrown through the air: the body keeps its pose and does not step or turn."""
        self.moves.append((t0, t1, Vector(to), "fly"))

    def jolt(self, t, power=1.0):
        self.jolts.append((t, power))

    def _blend(self, keys, t, default):
        cur = default
        for (t0, d, v) in sorted(keys, key=lambda k: k[0]):
            if t < t0:
                break
            f = ease((t - t0) / d) if d > 0 else 1.0
            if isinstance(v, dict):
                ks = set(cur) | set(v)
                cur = {k: cur.get(k, 0) * (1 - f) + v.get(k, 0) * f for k in ks}
            else:
                cur = cur * (1 - f) + v * f
        return cur

    # ---- solving
    def solve(self, P, t):
        H, D, pos = self.H, {}, {}
        rest, head = self.rest, self.head
        amp = np.interp(t, *zip(*self.breath)) if len(self.breath) > 1 else self.breath[0][1]
        s = self.seed
        br = math.sin(t * 1.6 + s) * amp
        hiprot = P["hiprot"] + amp * np.array([.5 * _noise(t, s), .8 * _noise(t, s + 1, .7), .5 * _noise(t, s + 2, .6)])
        spine = P["spine"] + np.array([1.0 * br, 1.2 * amp * _noise(t, s + 3, .8), .6 * amp * _noise(t, s + 4, .7)])
        hd = P["head"] + amp * np.array([1.6 * _noise(t, s + 5, .9), 2.2 * _noise(t, s + 6, .7), 1.2 * _noise(t, s + 7, .8)])
        for jt, pw in self.jolts:
            if t >= jt:
                k = pw * math.exp(-(t - jt) * 7) * math.sin((t - jt) * 26)
                spine = spine + np.array([-9 * k, 0, 0])
                hd = hd + np.array([10 * k, 0, 0])
        for a, b, pw in self.shake:
            if a <= t <= b:
                hd = hd + pw * np.array([1.2 * math.sin(t * 61), 1.0 * math.sin(t * 53), 0])
                spine = spine + pw * np.array([.5 * math.sin(t * 57), .5 * math.sin(t * 49), 0])
        hips = (head["upperleg01.L"] + head["upperleg01.R"]) / 2
        off = Vector(P["hip"]) * H
        R = _eul(hiprot)
        n = 5
        D["root"] = R
        pos["root"] = hips + off + R @ (head["root"] - hips)
        prev, q = "root", R
        for i, b in enumerate(CHAIN[1:]):
            pos[b] = pos[prev] + D[prev] @ (head[b] - head[prev])
            if b.startswith("spine"):
                q = q @ _eul(spine / n)
            elif b.startswith("neck"):
                q = q @ _eul(hd * .2)
            else:
                q = q @ _eul(hd * .4)
            D[b] = q
            prev = b
        chest = D["spine01"]
        raw = {}
        for S, sx in (("L", 1), ("R", -1)):
            # shoulder girdle follows the arm a little
            hand = Vector(P["hand" + S])
            raise_ = max(0, hand.z + .25)
            par = self.parent["clavicle." + S]
            pp = pos[par] + D[par] @ (head["clavicle." + S] - head[par])
            pos["clavicle." + S] = pp
            cq = chest @ Quaternion((0, 1, 0), -sx * (.24 * raise_ + .015 * br * .5)) @ Quaternion((0, 0, 1), -sx * .16 * max(0, -hand.y - .3))
            D["clavicle." + S] = cq
            pos["shoulder01." + S] = pp + cq @ (head["shoulder01." + S] - head["clavicle." + S])
            D["shoulder01." + S] = cq
            sh = pos["shoulder01." + S] + cq @ (head["upperarm01." + S] - head["shoulder01." + S])
            pos["upperarm01." + S] = sh
            s0, e0, w0 = head["upperarm01." + S], head["lowerarm01." + S], head["wrist." + S]
            la, lb = (e0 - s0).length, (w0 - e0).length
            tgt = sh + chest @ (hand * (la + lb))
            e, w = self._ik(sh, tgt, la, lb, chest @ Vector(P["elbow" + S]))
            pos['w' + S] = w
            n0 = (e0 - s0).cross(w0 - e0)
            n1 = (e - sh).cross(w - e)
            if n1.length < 1e-6:
                n1 = (e - sh).cross(chest @ Vector(P["elbow" + S])) * -1
            up = (_frame(e - sh, n1) @ _frame(e0 - s0, n0).transposed()).to_quaternion()
            fo = (_frame(w - e, n1) @ _frame(w0 - e0, n0).transposed()).to_quaternion()
            D["upperarm01." + S] = cq.slerp(up, 1.0)
            D["upperarm02." + S] = up
            D["lowerarm01." + S] = fo
            # wrist from finger direction and palm normal
            f0 = head["finger3-1." + S] - w0
            nrm0 = (head["finger2-1." + S] - w0).cross(head["finger5-1." + S] - w0) * sx * -1
            f1, p1 = chest @ Vector(P["fing" + S]), chest @ Vector(P["palm" + S])
            wr = (_frame(f1, p1) @ _frame(f0, nrm0).transposed()).to_quaternion()
            # limit unnatural wrist bends, share the roll with the forearm
            rel = fo.inverted() @ wr
            if rel.w < 0:
                rel = -rel
            axis0 = (w0 - e0).normalized()
            v = Vector((rel.x, rel.y, rel.z))
            tw = Quaternion((rel.w, *(axis0 * v.dot(axis0))))
            tw.normalize()
            sw = rel @ tw.inverted()
            if sw.angle > 1.15:
                sw = Quaternion(sw.axis, 1.15)
            D["lowerarm02." + S] = fo @ Quaternion().slerp(tw, .6)
            wr = fo @ sw @ tw
            D["wrist." + S] = wr
            lat = (head["finger5-1." + S] - head["finger2-1." + S]).normalized()
            c = float(P["curl" + S])
            for f in "2345":
                k = c * (1 + .06 * (int(f) - 3))
                q = wr
                D[f"metacarpal{int(f) - 1}.{S}"] = wr
                for seg, m in ((1, 1.25), (2, 1.65), (3, 1.05)):
                    q = q @ Quaternion(lat, -sx * k * m * -1)
                    D[f"finger{f}-{seg}.{S}"] = q
            q = wr
            for seg, m in ((1, .3), (2, .65), (3, .8)):
                q = q @ Quaternion((lat + f0.normalized() * .6).normalized(), sx * c * m)
                D[f"finger1-{seg}.{S}"] = q
            # legs
            h0, k0, a0 = head["upperleg01." + S], head["lowerleg01." + S], head["foot." + S]
            hp = pos["root"] + R @ (h0 - head["root"])
            lu, ll = (k0 - h0).length, (a0 - k0).length
            planted = a0 + Vector(P["foot" + S]) * H + Vector((0, 0, 0))
            free = hp + R @ (Vector(P["leg" + S]) * (lu + ll))
            fr = float(P["free"])
            kn, an = self._ik(hp, planted.lerp(free, fr), lu, ll, R @ Vector(P["knee" + S]))
            pos['a' + S] = an
            hinge = lambda d: (d.cross(R @ Vector(P["knee" + S]))) * -1
            D["pelvis." + S] = R
            D["upperleg01." + S] = D["upperleg02." + S] = (_frame(kn - hp, -hinge(kn - hp)) @ _frame(k0 - h0, (k0 - h0).cross(Vector(P["knee" + S]))).transposed()).to_quaternion()
            D["lowerleg01." + S] = D["lowerleg02." + S] = (_frame(an - kn, -hinge(an - kn)) @ _frame(a0 - k0, (a0 - k0).cross(Vector(P["knee" + S]))).transposed()).to_quaternion()
            flat = Quaternion((1, 0, 0), math.radians(-float(P["toe" + S])))
            D["foot." + S] = flat.slerp(D["lowerleg02." + S] @ flat, fr)
        # hip twist helper bones simply follow their parents
        out = {}
        for b in self.order:
            p = self.parent[b]
            if b not in D:
                D[b] = D[p] if p else R
                continue
            Dp = D[p] if p else Quaternion()
            out[b] = rest[b].inverted() @ Dp.inverted() @ D[b] @ rest[b]
        rootoff = pos["root"] - head["root"]
        return out, rest["root"].inverted() @ rootoff, pos, D

    @staticmethod
    def _ik(a, t, la, lb, pole):
        d = t - a
        L = min(max(d.length, abs(la - lb) + 1e-3), (la + lb) * .9985)
        d = d.normalized() if d.length > 1e-6 else Vector((0, 0, -1))
        pole = pole - d * pole.dot(d)
        pole = pole.normalized() if pole.length > 1e-6 else d.orthogonal().normalized()
        x = (L * L + la * la - lb * lb) / (2 * L)
        h = math.sqrt(max(0, la * la - x * x))
        return a + d * x + pole * h, a + d * L

    def _gait(self, t):
        """Returns (location offset, pose override) while walking."""
        loc = Vector(self._home)
        yaw, over = self._yaw, None
        for t0, t1, to, run in sorted(self.moves, key=lambda m: m[0]):
            if t <= t0:
                break
            f = min(1, (t - t0) / (t1 - t0))
            f2 = f + .0 * math.sin(f)
            src = loc.copy()
            loc = src.lerp(to, f2)
            if run == "fly":
                continue
            dv = to - src
            if dv.length > .05:
                yaw = math.atan2(dv.x, -dv.y)
            if t < t1:
                stride = (.95 if not run else 1.5) * self.H / 1.7
                ph = (loc - src).length / stride * math.pi
                fade = min(1, (t - t0) / .25, (t1 - t) / .25)
                A = (.17 if not run else .27) * fade
                lift = (.055 if not run else .13) * fade
                sn, cs = math.sin(ph), math.cos(ph)
                foot = lambda s, c: ((0, -A * s + .0, lift * max(0, c)), -22 * max(0, -s) * fade * 1.0 + 14 * max(0, s) * fade)
                (fl, tl), (fr, tr) = foot(sn, cs), foot(-sn, -cs)
                w = .30 if not run else .42
                z = -.86 if not run else -.50
                over = dict(footL=fl, footR=fr, toeL=tl, toeR=tr, hip=(0, 0, (-.012 - .012 * abs(sn)) * fade), hiprot=(3 if not run else 9, 5 * sn * fade, 0),
                            spine=(2 if not run else 8, -9 * sn * fade, 0),
                            handL=(.16, -.12 + w * sn * fade, z), handR=(-.16, -.12 - w * sn * fade, z))
        return loc, yaw, over

    def bake(self, fps, frames):
        rig = self.rig
        self._home, self._yaw = tuple(rig.location), rig.rotation_euler.z
        for pb in rig.pose.bones:
            pb.rotation_mode = "QUATERNION"
        if not self.pose_keys:
            self.pose(0, "stand", 0)
        rng = np.random.default_rng(self.seed)
        blinks, bt = [], rng.uniform(.6, 1.6)
        while bt < frames / fps + 3:
            blinks.append(bt)
            bt += rng.uniform(1.6, 3.6)
        rot, loc, faces, eyes, objl, objr = {}, [], {}, [], [], []
        self.track = {k: np.zeros((frames + 1, 3)) for k in ('head', 'chest', 'hips', 'hands', 'feet')}
        prev = {}
        for f in range(frames + 1):
            t = f / fps
            P = {}
            keys = sorted(self.pose_keys, key=lambda k: k[0])
            P = dict(keys[0][2])
            for t0, d, v in keys[1:]:
                if t < t0:
                    break
                # limbs trail the body slightly, which reads as weight instead of a uniform morph
                for k in P:
                    lag = .06 * d if k[:4] in ("hand", "fing", "palm", "curl") else (.04 * d if k == "head" else 0)
                    e = ease((t - t0 - lag) / max(d, 1e-3))
                    P[k] = P[k] * (1 - e) + v[k] * e
            L, yaw, over = self._gait(t)
            if over:
                for k, v in over.items():
                    if k.startswith(("hand",)) and any(k_[0] <= t and not np.allclose(k_[2][k], STAND[k]) for k_ in keys):
                        continue
                    P[k] = np.array(v, float)
            q, rl, pos, D = self.solve(P, t)
            W = Matrix.Translation(L) @ Matrix.Rotation(yaw, 4, 'Z')
            pts = dict(head=pos['head'] + D['head'] @ Vector((0, -.05, .065 * self.H)), chest=pos['spine01'], hips=pos['root'],
                       hands=(pos['wL'] + pos['wR']) / 2, feet=(pos['aL'] + pos['aR']) / 2)
            for k, v in pts.items():
                self.track[k][f] = W @ v
            for b, v in q.items():
                if b in prev and prev[b].dot(v) < 0:
                    v = -v
                prev[b] = v
                rot.setdefault(b, []).append(v)
            loc.append(rl)
            objl.append(L)
            objr.append(yaw)
            ex = dict(self._blend(self.expr_keys, t, EXPRESSIONS["neutral"]))
            if self.blink and ex.get("eye-left-closure", 0) < .6:
                for b in blinks:
                    c = max(0, 1 - abs(t - b) / .085)
                    for k in ("eye-left-closure", "eye-right-closure"):
                        ex[k] = max(ex.get(k, 0), ease(c * 1.3))
            for k, v in ex.items():
                faces.setdefault(k, np.zeros(frames + 1))[f] = v
            lk = self._blend(self.look_keys, t, np.zeros(2))
            eyes.append(lk + np.array([1.5 * round(_noise(t * 1.1, self.seed + 9) * 2) / 2, .8 * round(_noise(t * .9, self.seed + 11) * 2) / 2]))
        act = _action(rig, rig.name)
        fr = np.arange(frames + 1, dtype=np.float32)
        for b, qs in rot.items():
            a = np.array([[v.w, v.x, v.y, v.z] for v in qs], np.float32)
            for i in range(4):
                _curve(act, rig, f'pose.bones["{b}"].rotation_quaternion', i, fr, a[:, i], b)
        a = np.array([v[:] for v in loc], np.float32)
        for i in range(3):
            _curve(act, rig, 'pose.bones["root"].location', i, fr, a[:, i], "root")
        a = np.array([v[:] for v in objl], np.float32)
        for i in range(3):
            _curve(act, rig, "location", i, fr, a[:, i])
        yaw = np.unwrap(np.array(objr))
        k = max(1, int(fps * .25))
        yaw = np.convolve(np.pad(yaw, (k, k), "edge"), np.ones(2 * k + 1) / (2 * k + 1), "valid")
        _curve(act, rig, "rotation_euler", 2, fr, yaw.astype(np.float32))
        e = np.radians(np.array(eyes))
        for S in "LR":
            r = self.rest["eye." + S]
            qs = [r.inverted() @ (Quaternion((0, 0, 1), y) @ Quaternion((1, 0, 0), -p)) @ r for y, p in e]
            a = np.array([[v.w, v.x, v.y, v.z] for v in qs], np.float32)
            for i in range(4):
                _curve(act, rig, f'pose.bones["eye.{S}"].rotation_quaternion', i, fr, a[:, i], "eye." + S)
        for sk in self.blocks:
            ac = None
            for k, v in faces.items():
                if k in sk.key_blocks and v.max() > 1e-4:
                    ac = ac or _action(sk, sk.name)
                    _curve(ac, sk, f'key_blocks["{k}"].value', 0, fr, v.astype(np.float32))

    def bone_world(self, bone, t=0.0):
        """World position of a bone's head at time t (before baking)."""
        keys = sorted(self.pose_keys, key=lambda k: k[0])
        return self.rig.matrix_world @ self.head[bone]


def _action(idb, name):
    idb.animation_data_create()
    act = bpy.data.actions.new(name)
    idb.animation_data.action = act
    return act


def _curve(act, idb, path, idx, frames, values, group=""):
    fc = act.fcurve_ensure_for_datablock(idb, path, index=idx, group_name=group)
    pts = fc.keyframe_points
    pts.clear() if hasattr(pts, "clear") else None
    pts.add(len(frames))
    co = np.empty(len(frames) * 2, np.float32)
    co[0::2], co[1::2] = frames, values
    pts.foreach_set("co", co)
    pts.foreach_set("interpolation", np.full(len(frames), 1, np.uint8))
    fc.update()
    return fc
