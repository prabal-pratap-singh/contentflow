"""Builds the low-poly eagle, assets/models/animal/eagle.glb: blender -b --factory-startup -P blender/build_eagle.py"""
import math
import os
import random
import sys

import bpy
from mathutils import Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from modelkit import Mesh, Poser, armature, face_turn, mat, save, turn  # noqa: E402

bpy.ops.wm.read_factory_settings(use_empty=True)
random.seed(4)
DARK, BROWN, LIGHT = mat("Dark", "#3b2416"), mat("Brown", "#5f3b22"), mat("Light", "#8a5a30")
GOLD, TIP, PALE = mat("Gold", "#c08a3e"), mat("Tip", "#24160e"), mat("Pale", "#d3a055")
YELLOW, HORN = mat("Yellow", "#f0b32a", 0.45), mat("Horn", "#2b2a2c", 0.35)
AMBER, BLACK, SHINE = mat("Eye", "#f2a51d", 0.2), mat("Pupil", "#0c0a0a", 0.15), mat("Shine", "#ffffff", 0.2)

# ---- bones: looks towards -Y, stands on z = 0 ------------------------------
UP = (0, 0, 1)
# (not "Arm": with arms, legs and a head the renderer would move it like a person)
bones = {
    "Root": ((0, 0.02, 0), (0, 0.02, 0.1), None, None),
    "Body": ((0, 0.02, 0.36), (0, -0.01, 0.58), "Root", None),
    "Neck": ((0, -0.015, 0.68), (0, -0.02, 0.77), "Body", None),
    "Head": ((0, -0.02, 0.78), (0, -0.03, 0.9), "Neck", None),
    "Tail": ((0, 0.11, 0.29), (0, 0.18, 0.12), "Body", None),
}
wing_parts = {}  # feather bone → (root, direction, normal, length, width, colours, layer, kind, place along its arm)
for side, s in (("L", 1), ("R", -1)):
    bones[f"Leg.{side}"] = ((0.065 * s, 0.0, 0.36), (0.07 * s, -0.01, 0.13), "Root", None)
    bones[f"Foot.{side}"] = ((0.07 * s, -0.01, 0.13), (0.07 * s, -0.02, 0.02), f"Leg.{side}", None)
    shoulder, elbow = Vector((0.115 * s, 0.01, 0.62)), Vector((0.30 * s, 0.05, 0.635))
    wrist, tip = Vector((0.55 * s, -0.01, 0.635)), Vector((0.75 * s, 0.03, 0.625))
    bones[f"Wing.{side}"] = (shoulder, elbow, "Body", UP)
    bones[f"Forearm.{side}"] = (elbow, wrist, f"Wing.{side}", UP)
    bones[f"Hand.{side}"] = (wrist, tip, f"Forearm.{side}", UP)

    def feather(kind, i, n, a, b, arm, direction, length, width, colours, layer):
        t = (i + 0.5) / n
        root = a.lerp(b, t) + Vector((0, 0.012, 0.007 * layer))
        name = f"{kind}{i + 1}.{side}"
        d = Vector(direction).normalized()
        bones[name] = (root, root + d * length, f"{arm}.{side}", UP)
        wing_parts[name] = (root, d, length, width, colours, layer, kind, t, arm, s)

    for i in range(9):  # the long "fingers" at the end of the wing
        a = math.radians(8 + 72 * (1 - i / 8))
        feather("Primary", i, 9, wrist, tip, "Hand", (math.cos(a) * s, math.sin(a), 0), 0.34 + 0.1 * math.sin(math.pi * (0.25 + 0.6 * i / 8)), 0.072, (DARK, TIP), 0)
    for i in range(9):
        feather("Secondary", i, 9, elbow, wrist, "Forearm", (0.1 * s * i / 8, 1, 0), 0.31, 0.075, (DARK, TIP), 0.3)
    for i in range(5):
        feather("Tertial", i, 5, shoulder, elbow, "Wing", (0.05 * s, 1, 0), 0.24 + 0.012 * i, 0.08, (BROWN, DARK), 0.3)
    for i in range(7):
        a = math.radians(25 + 60 * (1 - i / 6))
        feather("HandCover", i, 7, wrist, tip, "Hand", (math.cos(a) * s, math.sin(a), 0), 0.18, 0.062, (BROWN, BROWN), 1.3)
    for i in range(8):
        feather("Cover", i, 8, elbow, wrist, "Forearm", (0.05 * s, 1, 0), 0.19, 0.07, (BROWN, LIGHT), 1.5)
    for i in range(8):
        feather("Small", i, 8, elbow, wrist, "Forearm", (0.05 * s, 1, 0), 0.105, 0.06, (LIGHT, GOLD), 2.7)
    for i in range(4):
        feather("ArmCover", i, 4, shoulder, elbow, "Wing", (0.02 * s, 1, 0), 0.15, 0.075, (LIGHT, GOLD), 1.8)
rig = armature("Eagle", bones)

# ---- body --------------------------------------------------------------------
m = Mesh()
spine = [  # y, z, half width, half depth
    (0.125, 0.235, 0.040, 0.035), (0.092, 0.295, 0.085, 0.075), (0.05, 0.37, 0.120, 0.112), (0.014, 0.455, 0.145, 0.136),
    (-0.008, 0.54, 0.152, 0.142), (-0.014, 0.62, 0.134, 0.122), (-0.014, 0.685, 0.092, 0.092), (-0.018, 0.74, 0.066, 0.074),
    (-0.03, 0.79, 0.064, 0.076), (-0.036, 0.835, 0.062, 0.074), (-0.034, 0.872, 0.045, 0.055), (-0.03, 0.89, 0.018, 0.022)]
rings = []
for i, (y, z, rx, ry) in enumerate(spine):
    a, b = spine[max(0, i - 1)], spine[min(len(spine) - 1, i + 1)]
    rings.append(((0, y, z), rx, ry, (0, b[0] - a[0], b[1] - a[1])))
on = lambda r: "Body" if r < 6 else {"Body": 0.5, "Neck": 0.5} if r == 6 else {"Neck": 0.6, "Head": 0.4} if r == 7 else "Head"  # noqa: E731
m.loft(rings, 12, lambda r, s: GOLD if r >= 7 else LIGHT if r == 6 else DARK if 1 <= s <= 5 else BROWN, on)


def skin(z, angle):
    """A point on the body and the way out of it. Angle 0 is the front."""
    k = next(i for i in range(len(spine) - 1) if spine[i][1] <= z <= spine[i + 1][1])
    t = (z - spine[k][1]) / (spine[k + 1][1] - spine[k][1])
    y, rx, ry = (spine[k][j] + (spine[k + 1][j] - spine[k][j]) * t for j in (0, 2, 3))
    out = Vector((math.sin(angle) / rx, -math.cos(angle) / ry, 0)).normalized()
    return Vector((math.sin(angle) * rx * 0.97, y - math.cos(angle) * ry * 0.97, z)), out


# rows of small feathers, from the bottom up, so that each row lies over the one below it
for row, (z, n, length, width, colours, bone) in enumerate([
        (0.30, 12, 0.09, 0.055, (BROWN, LIGHT), "Body"), (0.36, 15, 0.10, 0.060, (BROWN, LIGHT), "Body"), (0.42, 17, 0.10, 0.060, (BROWN, LIGHT), "Body"), (0.48, 17, 0.10, 0.060, (BROWN, LIGHT), "Body"),
        (0.54, 17, 0.10, 0.060, (BROWN, LIGHT), "Body"), (0.60, 16, 0.10, 0.056, (BROWN, LIGHT), "Body"), (0.655, 15, 0.10, 0.050, (LIGHT, GOLD), {"Body": 0.7, "Neck": 0.3}),
        (0.705, 14, 0.095, 0.042, (LIGHT, GOLD), {"Body": 0.3, "Neck": 0.7}), (0.75, 13, 0.085, 0.038, (GOLD, PALE), {"Neck": 0.5, "Head": 0.5}),
        (0.795, 12, 0.075, 0.035, (GOLD, PALE), "Head")]):
    for i in range(n):
        a = math.tau * (i + 0.5 * (row % 2)) / n
        if row == 9 and abs(math.remainder(a, math.tau)) < 1.1:
            continue  # the face stays free
        p, out = skin(z, a)
        lift = 0.28 if row < 7 else 0.2
        m.blade(p, out * lift + Vector((0, 0.1, -1)), out, length * random.uniform(0.9, 1.1), width, colours[0], bone, tip=colours[1], thick=0.003, point=0.8)

# ---- head: hooked beak, strict brows, eyes --------------------------------------
beak = [((0, -0.094, 0.822), 0.031, 0.032, (0, -1, 0.05)), ((0, -0.118, 0.823), 0.023, 0.027, (0, -1, -0.1)), ((0, -0.140, 0.817), 0.016, 0.021, (0, -1, -0.5)),
        ((0, -0.155, 0.802), 0.010, 0.014, (0, -0.6, -1)), ((0, -0.158, 0.782), 0.003, 0.005, (0, 0, -1))]
m.loft(beak, 8, lambda r, s: YELLOW if r < 1 else HORN, "Head")
m.loft([((0, -0.088, 0.797), 0.026, 0.012, (0, -1, 0)), ((0, -0.122, 0.794), 0.018, 0.010, (0, -1, 0)), ((0, -0.143, 0.792), 0.006, 0.005, (0, -1, 0))], 6, lambda r, s: YELLOW if r < 1 else HORN, "Head")
for s in (1, -1):
    eye = Vector((0.0475 * s, -0.083, 0.842))
    look = Vector((0.72 * s, -0.69, 0))
    for size, depth, material, ahead in ((0.0175, 0.008, AMBER, 0.0), (0.0095, 0.004, BLACK, 0.0065), (0.003, 0.002, SHINE, 0.0100)):
        c = eye + look * ahead + (Vector((0, 0, 0.005)) if material is SHINE else Vector())
        m.loft([(c - look * depth, size, size, look), (c, size, size, look), (c + look * depth * 0.6, size * 0.6, size * 0.6, look)], 10, material, "Head")
    # the brow: a ridge from above the beak back over the eye
    m.loft([((0.016 * s, -0.116, 0.842), 0.005, 0.005, (s, 0.8, 0.3)), ((0.040 * s, -0.099, 0.856), 0.011, 0.008, (s, 1.0, 0.3)),
            ((0.057 * s, -0.070, 0.862), 0.009, 0.007, (0.5 * s, 1, 0)), ((0.060 * s, -0.035, 0.856), 0.003, 0.003, (0, 1, -0.2))], 6, GOLD, "Head")
for i in range(7):  # the crest at the back of the head
    a = math.radians(-60 + 20 * i)
    m.blade((math.sin(a) * 0.05, 0.0 + math.cos(a) * 0.028, 0.862), (math.sin(a) * 0.5, 0.8, -0.75), (math.sin(a), 0.9, 0.5), 0.085, 0.034, GOLD, "Head", tip=PALE, thick=0.003, point=0.8)

# ---- tail ------------------------------------------------------------------------
for i in range(9):
    a = (i - 4) / 4
    root = Vector((0.032 * a, 0.118 + 0.006 * (1 - abs(a)), 0.285))
    m.blade(root, (0.22 * a, 0.36, -0.9), (0, 1, 0.4), 0.30 - 0.02 * abs(a), 0.06, BROWN, "Tail", tip=TIP, point=0.4)
for i in range(6):
    a = (i - 2.5) / 2.5
    m.blade((0.045 * a, 0.118, 0.325), (0.2 * a, 0.42, -0.9), (0, 1, 0.4), 0.16, 0.05, LIGHT, "Tail", tip=GOLD, point=0.5)

# ---- legs: feathered thighs, yellow feet with claws ----------------------------------
for side, s in (("L", 1), ("R", -1)):
    leg, foot = f"Leg.{side}", f"Foot.{side}"
    m.loft([((0.058 * s, 0.01, 0.40), 0.062, 0.075, UP), ((0.064 * s, 0.0, 0.32), 0.060, 0.070, UP), ((0.068 * s, -0.005, 0.23), 0.044, 0.050, UP), ((0.07 * s, -0.01, 0.135), 0.026, 0.028, UP)],
           8, BROWN, leg)
    for z, n, r in ((0.17, 7, 0.030), (0.22, 8, 0.040), (0.28, 9, 0.054)):
        for i in range(n):
            a = math.tau * (i + (0.5 if z == 0.22 else 0)) / n
            out = Vector((math.cos(a), math.sin(a), 0))
            m.blade(Vector((0.067 * s, -0.004, z)) + out * r, out * 0.2 + Vector((0, 0, -1)), out, 0.085, 0.040, BROWN, leg, tip=LIGHT, thick=0.003, point=0.8)
    m.loft([((0.07 * s, -0.01, 0.15), 0.016, 0.017, UP), ((0.07 * s, -0.012, 0.08), 0.014, 0.015, UP), ((0.07 * s, -0.016, 0.03), 0.021, 0.022, UP), ((0.07 * s, -0.016, 0.012), 0.018, 0.02, UP)], 8, YELLOW, foot)
    for angle, length in ((-32, 0.085), (0, 0.10), (32, 0.085), (180, 0.06)):
        a = math.radians(angle)
        d = Vector((math.sin(a), -math.cos(a), 0))
        o = Vector((0.07 * s, -0.018, 0))
        up = lambda k, z: o + d * k + Vector((0, 0, z))  # noqa: E731
        m.loft([(up(0.005, 0.022), 0.012, 0.013, d), (up(length * 0.55, 0.019), 0.011, 0.012, d), (up(length, 0.015), 0.009, 0.010, d)], 6, YELLOW, foot)
        m.loft([(up(length - 0.004, 0.018), 0.008, 0.009, d), (up(length + 0.022, 0.018), 0.005, 0.006, d - Vector((0, 0, 0.6))), (up(length + 0.036, 0.002), 0.001, 0.001, (0, 0, -1))], 6, HORN, foot)

# ---- wings --------------------------------------------------------------------------
for side, s in (("L", 1), ("R", -1)):
    j = [Vector(bones[f"{n}.{side}"][0]) for n in ("Wing", "Forearm", "Hand")] + [Vector(bones[f"Hand.{side}"][1])]
    for a, b, r0, r1, n in ((j[0], j[1], 0.030, 0.024, "Wing"), (j[1], j[2], 0.024, 0.018, "Forearm"), (j[2], j[3], 0.018, 0.008, "Hand")):
        d = b - a
        m.loft([(a - d * 0.06, r0 * 0.7, r0 * 0.6, d), (a + d * 0.1, r0, r0 * 0.8, d), (a + d * 0.9, r1, r1 * 0.8, d), (b + d * 0.06, r1 * 0.6, r1 * 0.5, d)], 7, BROWN, f"{n}.{side}")
for name, (root, d, length, width, colours, *_rest) in wing_parts.items():
    m.blade(root, d, UP, length, width, colours[0], name, tip=colours[1], point=0.45)
body = m.build("EagleMesh", rig)
print("triangles", sum(len(p.vertices) - 2 for p in body.data.polygons), "bones", len(bones))

# ---- movements --------------------------------------------------------------------------
poser = Poser(rig)
X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)


def folded(body_turn=Quaternion()):
    """The wings closed against the body."""
    aims, shifts = {}, {}
    for side, s in (("L", 1), ("R", -1)):
        out = Vector((s, 0.10, 0.16))
        for n, d in (("Wing", (0.20 * s, 0.62, -0.75)), ("Forearm", (-0.10 * s, -0.74, 0.60)), ("Hand", (0.05 * s, 0.50, -0.86))):
            rest = Vector(bones[f"{n}.{side}"][1]) - Vector(bones[f"{n}.{side}"][0])
            aims[f"{n}.{side}"] = body_turn @ face_turn(d, out, rest, UP)
        for name, (root, d, length, width, colours, layer, kind, t, arm, k) in wing_parts.items():
            if k != s:
                continue
            fan = {"Primary": 0.10 * t, "HandCover": 0.15 * t, "Secondary": 0.42 - 0.30 * t, "Tertial": 0.5, "Cover": 0.42 - 0.3 * t, "Small": 0.42 - 0.3 * t, "ArmCover": 0.45}[kind]
            aims[name] = body_turn @ face_turn((-0.10 * s, 0.34 + fan * 0.5, -0.92), out, d, UP)
    return aims, shifts


def spread(arm, fore, hand, sweep=0.0, tilt=0.0):
    """The wings open: how far each part is raised (degrees), how far they're drawn back, and how
    far the front edge is turned up."""
    aims = {}
    for side, s in (("L", 1), ("R", -1)):
        back = turn(Z, sweep * s)
        for n, up in (("Wing", arm), ("Forearm", arm + fore), ("Hand", arm + fore + hand)):
            aims[f"{n}.{side}"] = turn(Y, -up * s) @ turn(X, -tilt) @ back
        for name, part in wing_parts.items():
            if part[9] == s:
                trail = {"Primary": hand * -0.35, "Secondary": 0}.get(part[6], 0)
                aims[name] = turn(Y, trail * s) @ aims[f"{part[8]}.{side}"]
    return aims


def look(yaw=0, pitch=0, roll=0):
    q = turn(Z, yaw) @ turn(X, pitch) @ turn(Y, roll)
    return {"Neck": Quaternion().slerp(q, 0.4), "Head": Quaternion().slerp(q, 0.6)}


LEAN = 20


def stand(extra=0.0, yaw=0, pitch=0, roll=0):
    """Turns for standing with the body leaning forward; the head stays level."""
    q = turn(Z, yaw) @ turn(X, pitch) @ turn(Y, roll)
    lean = turn(X, LEAN + extra)
    aims, _ = folded(lean)
    return {"Body": lean, "Neck": turn(X, LEAN * 0.35) @ Quaternion().slerp(q, 0.4), "Head": q, **aims}
# standing still: breathing and small, quick turns of the head, as birds do
poser.start("Idle")
for f, breath, yaw, pitch, roll in ((1, 0, 0, 0, 0), (20, 1, 0, 0, 0), (40, 0, 0, 2, 0), (45, 0, 22, 0, 4), (66, 1, 22, 0, 4), (71, 1, -12, 4, -6), (92, 0, -12, 4, -6), (97, 0, 0, 0, 0), (120, 0, 0, 0, 0)):
    poser.key(f, None, {"Body": (0, 0, 0.004 * breath)}, stand(-1.6 * breath, yaw, pitch, roll))
# looking around: far to both sides, then down at somebody
poser.start("Look_Around")
for f, yaw, pitch, roll in ((1, 0, 0, 0), (10, 62, 0, 0), (34, 62, 0, 0), (40, 58, 4, 16), (52, 58, 4, 16), (64, -65, 0, 0), (88, -65, 0, 0), (98, 0, 24, 0), (122, 0, 24, 0), (132, 0, 0, 0), (140, 0, 0, 0)):
    poser.key(f, None, None, stand(6 if pitch > 20 else 0, yaw, pitch, roll))
# opening the wings, three strong beats, and closing them again
poser.start("Flap")
poser.key(1, None, None, stand())
poser.key(8, None, {"Body": (0, 0, -0.03)}, stand(8, 0, 4))
f = 20
for beat in range(3):
    for df, rise, wings in ((0, -0.01, (46, 8, 6, 0, 32)), (5, 0.015, (6, 2, 8, 0, 42)), (10, 0.025, (-30, -6, -4, 0, 50)), (15, 0.01, (10, -12, -18, 12, 20))):
        poser.key(f + df, None, {"Body": (0, 0, rise)}, {**stand(-6), **spread(*wings)})
    f += 20
poser.key(f, None, None, {**stand(-6), **spread(34, 6, 4, 0, 30)})
poser.key(f + 16, None, None, stand(4))
poser.key(f + 26, None, None, stand())
# flying on the spot, body level, legs drawn in
poser.start("Fly")
flat = turn(X, 62)
for k in range(2):
    for df, angles, rise in ((0, (40, 8, 6), -0.03), (6, (6, 2, 10), 0.0), (12, (-30, -8, -4), 0.05), (18, (6, -14, -16, 10), 0.02)):
        poser.key(1 + 24 * k + df, {"Root": Quaternion()}, {"Root": (0, 0, 0.45 + rise)},
                  {"Body": flat, "Neck": turn(X, 38), "Head": turn(X, 8), "Leg.L": turn(X, 70), "Leg.R": turn(X, 70), "Foot.L": turn(X, 100), "Foot.R": turn(X, 100), "Tail": turn(X, 66), **spread(*angles)})
poser.key(49, None, {"Root": (0, 0, 0.42)}, {"Body": flat, "Neck": turn(X, 38), "Head": turn(X, 8), "Leg.L": turn(X, 70), "Leg.R": turn(X, 70), "Foot.L": turn(X, 100), "Foot.R": turn(X, 100), "Tail": turn(X, 66), **spread(40, 8, 6)})
rig.animation_data.action = bpy.data.actions["Idle"]
bpy.context.scene.render.fps = 30
save(os.path.join(os.path.dirname(HERE), "assets", "models", "animal", "eagle.glb"))
