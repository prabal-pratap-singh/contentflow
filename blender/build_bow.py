"""Builds the bow and the arrow that archery.py uses, assets/props/bow.glb and arrow.glb:
blender -b --factory-startup -P blender/build_bow.py"""
import math
import os
import sys

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
PROPS = os.path.join(os.path.dirname(HERE), "assets", "props")
sys.path.insert(0, HERE)
import modelkit as kit  # noqa: E402
from modelkit import Mesh, Poser, armature, mat, save, turn  # noqa: E402

UP = (0, 0, 1)


def fresh():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    kit.MATS.clear()


# ---- bow: 1.3 m, shoots towards -Y, the grip in the origin ----------------------
fresh()
WOOD, DARK, LEATHER = mat("Wood", "#9a5a2b", 0.45), mat("DarkWood", "#5a3018", 0.45), mat("Leather", "#7a2f22", 0.8)
BRASS, STRING = mat("Brass", "#d9a441", 0.3, 0.8), mat("String", "#efe6d0", 0.7)
half = [(0.0, 0.0), (0.0, 0.09), (0.012, 0.19), (0.045, 0.30), (0.095, 0.41), (0.150, 0.51), (0.185, 0.585), (0.180, 0.635), (0.150, 0.67)]  # y, z: a curve that turns forward again at the end
joints = [1, 3, 5, 7]  # where a limb bends
NOCK_Y, NOCK_Z = half[7][0] + 0.004, half[7][1]
bones = {"Grip": ((0, 0, -0.05), (0, 0, 0.05), None, None)}
for side, s in (("Up", 1), ("Low", -1)):
    parent = "Grip"
    for i in range(3):
        a, b = half[joints[i]], half[joints[i + 1]]
        bones[f"{side}{i + 1}"] = ((0, a[0], a[1] * s), (0, b[0], b[1] * s), parent, None)
        parent = f"{side}{i + 1}"
bones["String"] = ((0, NOCK_Y, 0), (0, NOCK_Y + 0.05, 0), "Grip", None)
rig = armature("Bow", bones)
m = Mesh()
for side, s in (("Up", 1), ("Low", -1)):
    rings = []
    for i, (y, z) in enumerate(half):
        a, b = half[max(0, i - 1)], half[min(len(half) - 1, i + 1)]
        k = i / (len(half) - 1)
        rings.append(((0, y, z * s), 0.019 - 0.009 * k, 0.015 - 0.007 * k, (0, b[0] - a[0], (b[1] - a[1]) * s)))

    def on(r):
        if r <= 1:
            return "Grip"
        bone = f"{side}{1 if r <= 3 else 2 if r <= 5 else 3}"
        nxt = {3: f"{side}2", 5: f"{side}3"}.get(r)
        return {bone: 0.5, nxt: 0.5} if nxt else bone

    m.loft(rings, 8, lambda r, q: DARK if r >= 6 or q in (1, 2) else WOOD, on)
    for i, r0 in ((2, 0.0215), (5, 0.0175), (7, 0.015)):  # brass rings
        y, z = half[i]
        a, b = half[i - 1], half[i + 1]
        d = Vector((0, b[0] - a[0], (b[1] - a[1]) * s)).normalized()
        c = Vector((0, y, z * s))
        m.loft([(c - d * 0.008, r0, r0 * 0.85, d), (c + d * 0.008, r0, r0 * 0.85, d)], 8, BRASS, on(i))
    tip = Vector((0, NOCK_Y, NOCK_Z * s))
    m.loft([(Vector((0, NOCK_Y, 0)), 0.0028, 0.0028, UP), (tip, 0.0028, 0.0028, UP)], 5, STRING,
           lambda r: "String" if r == 0 else f"{side}3")
for i in range(7):  # the leather around the grip
    z = -0.066 + 0.022 * i
    m.loft([((0, 0, z - 0.011), 0.023, 0.020, (0, 0.12, 1)), ((0, 0, z), 0.0255, 0.0225, (0, 0.12, 1)), ((0, 0, z + 0.011), 0.023, 0.020, (0, 0.12, 1))], 8, LEATHER, "Grip")
m.build("BowMesh", rig)
poser = Poser(rig)
X = (1, 0, 0)


def drawn(k):
    bend = {f"{side}{i}": turn(X, -s * a * k) for side, s in (("Up", 1), ("Low", -1)) for i, a in ((1, 9), (2, 9), (3, 8))}
    return bend, {"String": (0, 0.40 * k, 0)}


poser.start("Idle")
for f in (1, 30):
    poser.key(f, *drawn(0))
poser.start("Draw")  # pulled back, held, let go: the string swings a little
for f, k in ((1, 0), (8, 0.08), (28, 0.95), (34, 1), (52, 1), (54, -0.06), (56, 0.05), (58, -0.03), (60, 0.01), (64, 0), (80, 0)):
    poser.key(f, *drawn(k))
rig.animation_data.action = bpy.data.actions["Idle"]
bpy.context.scene.render.fps = 30
save(os.path.join(PROPS, "bow.glb"))

# ---- arrow: 0.8 m, points towards -Y, its nock in the origin --------------------------
fresh()
WOOD, IRON, RED, CREAM, DARK = mat("Shaft", "#c08a4a", 0.5), mat("Iron", "#8d939b", 0.3, 0.7), mat("Feather", "#b8322a", 0.7), mat("FeatherLight", "#efe2c4", 0.7), mat("Binding", "#4a2a18", 0.7)
m = Mesh()
F = (0, -1, 0)
ring = lambda y, r: ((0, y, 0), r, r, F)  # noqa: E731
m.loft([ring(0.0, 0.0065), ring(-0.02, 0.0065), ring(-0.72, 0.0065)], 7, WOOD, "x")
m.loft([ring(0.004, 0.0085), ring(-0.018, 0.0085)], 7, DARK, "x")
m.loft([ring(-0.195, 0.0080), ring(-0.215, 0.0080)], 7, DARK, "x")
m.loft([ring(-0.695, 0.0085), ring(-0.725, 0.0085)], 7, DARK, "x")
m.loft([((0, -0.722, 0), 0.007, 0.005, F), ((0, -0.738, 0), 0.021, 0.0055, F), ((0, -0.765, 0), 0.014, 0.0045, F), ((0, -0.805, 0), 0.0006, 0.0006, F)], 4, IRON, "x")
for k in range(3):
    a = math.tau * k / 3 + math.pi / 2
    out, n = Vector((math.cos(a), 0, math.sin(a))), Vector((-math.sin(a), 0, math.cos(a))) * 0.0012
    shape = [(-0.190, 0.005), (-0.155, 0.022), (-0.055, 0.034), (-0.028, 0.030), (-0.040, 0.005)]
    for lo, hi, colour in ((0, 5, RED if k else CREAM),):
        pts = [Vector((0, y, 0)) + out * r + q * n for q in (1, -1) for y, r in shape[lo:hi]]
        c = len(pts) // 2
        m.add(pts, [tuple(range(c)), tuple(range(2 * c - 1, c - 1, -1))] + [(i, c + i, c + (i + 1) % c, (i + 1) % c) for i in range(c)], colour, "x")
m.build("Arrow")
save(os.path.join(PROPS, "arrow.glb"))
