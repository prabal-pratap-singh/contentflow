"""
Food and what belongs to a kitchen: objects for the air, a card or a hand (FOOD, used by objects.py), and the same
things lying flat, for a table or a pan (`plate`, `pan`, `lying`; used by tables.py).

Everything is about 2 high around the origin, like the other objects. What lies flat has its middle at z = 0 and its
top upwards; in the air it is tipped towards the camera, so that you see what's on it.
"""
import math
import random

import bpy
import numpy as np
from mathutils import Vector

import fxkit as kit

TIPPED = math.radians(48)  # how far a plate in the air shows what's on it

# what each one looks like on the table, and how it's eaten: in the hand, with a fork, or drunk
IN_HAND = ("apple", "carrot", "bread", "cheese", "chicken-leg", "egg", "milk")
NAMES = ("steak", "chicken-leg", "cheese", "milk", "bread", "apple", "carrot", "broccoli", "beans", "frying-pan", "meal")


def tasty(name, low, high, rough=0.45, spots=None, much=0.5, scale=5.0, glow=0.14):
    """A colour that goes from `low` to `high` in patches, with `spots` of a third colour."""
    def draw(k):
        at = k.here()
        color = k.mix(k.smooth(0.3, 0.7, k.noise(at, scale, 4)), low, high)
        if spots:
            color = k.mix(k.smooth(0.56, 0.66, k.noise(at, scale * 1.9, 3)) * much, color, spots)
        return {"Base Color": color, "Emission Color": color, "Emission Strength": glow * kit.bright}
    return kit.surface(name, draw, roughness=rough)


def plain(name, color, rough=0.35, glow=0.14, **more):
    return kit.surface(name, lambda k: {"Base Color": color, "Emission Color": color, "Emission Strength": glow * kit.bright}, roughness=rough, **more)


def smooth_ring(points, steps=6):
    """A closed outline through some points, without corners (Catmull-Rom)."""
    out, n = [], len(points)
    for i in range(n):
        a, b, c, d = (np.array(points[(i + j) % n], float) for j in (-1, 0, 1, 2))
        for s in range(steps):
            t = s / steps
            out.append(tuple(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3)))
    return out


def curved(points, steps=5):
    """The same for a line that is open at its ends."""
    first, last = (tuple(2 * np.array(points[i]) - np.array(points[j])) for i, j in ((0, 1), (-1, -2)))
    way = [first, *points, last]
    return [p if p[0] >= 0 else (0.0, p[1]) for p in smooth_ring(way, steps)[steps:-2 * steps + 1]]


def slab(name, outline, mat, thick, round_=0.08, z=0.0):
    """A flat thing that lies on its back: an outline in x and y, with rounded edges."""
    points, faces, n = [], [], len(outline)
    middle = np.mean(outline, axis=0)
    levels = [(1 - round_ * (1 - math.cos(math.radians(d))), thick / 2 * math.sin(math.radians(d))) for d in range(-90, 91, 15)]
    for size, up in levels:
        points += [(middle[0] + (x - middle[0]) * size, middle[1] + (y - middle[1]) * size, z + up) for x, y in outline]
    for r in range(len(levels) - 1):
        for i in range(n):
            j = (i + 1) % n
            faces.append((r * n + i, r * n + j, (r + 1) * n + j, (r + 1) * n + i))
    faces += [tuple(reversed(range(n))), tuple(range((len(levels) - 1) * n, len(levels) * n))]
    return kit.solid(name, points, faces, mat)


def upright(make, lean=math.pi / 2):
    """Something that is made lying down, tipped towards the camera: a quarter turn shows its top."""
    def made():
        root = kit.grouped("lying", make)
        root.rotation_euler.x = lean
    return made


# ---- the food itself -------------------------------------------------------------------------
STEAK = smooth_ring([(-0.95, 0.1), (-0.72, 0.52), (-0.2, 0.62), (0.3, 0.72), (0.8, 0.5), (0.98, 0.02), (0.72, -0.46), (0.22, -0.6), (-0.15, -0.42), (-0.6, -0.5)])


def steak():
    """A T-bone steak, straight from the grill."""
    slab("steak_fat", STEAK, tasty("steak_fat", "#e8b98a", "#f6dcb8", 0.4), 0.34, 0.06)

    def meat(k):
        x, y, _ = k.xyz(k.here())
        color = k.mix(k.smooth(0.3, 0.7, k.noise(k.here(), 3.0, 4)), "#93321f", "#c4573a")
        color = k.mix(k.smooth(0.6, 0.68, k.noise(k.here() * k.vec(2.2, 1.0, 1.0), 4.0, 4)) * 0.35, color, "#f0c3a0")  # marbled with fat
        bar = ((x * 0.8 + y * 0.6) * 15).sin()
        color = k.mix(k.smooth(0.72, 0.9, bar) * 0.85, color, "#3d150c")  # from the grill
        return {"Base Color": color, "Emission Color": color, "Emission Strength": 0.16 * kit.bright}
    middle = np.mean(STEAK, axis=0)
    slab("steak", [tuple(middle + (np.array(p) - middle) * 0.9) for p in STEAK], kit.surface("steak", meat, roughness=0.32), 0.4, 0.05)
    bone = plain("bone", "#fbf1dc", 0.4, 0.2)
    kit.lines("steak_bone", [[((-0.62, 0.3, 0.17), 1.0), ((-0.3, 0.22, 0.19), 0.8), ((0.05, 0.3, 0.19), 1.0)], [((-0.28, 0.24, 0.19), 0.9), ((-0.22, -0.08, 0.19), 0.7), ((-0.2, -0.28, 0.17), 0.9)]], bone, 0.07, 4)


def chicken_leg():
    """A roast drumstick, with its bone up."""
    skin = tasty("chicken", "#a9541a", "#dc8f35", 0.25, "#7c3510", 0.6, 3.0)
    profile = [(0.0, -0.92), (0.22, -0.9), (0.42, -0.76), (0.54, -0.52), (0.55, -0.28), (0.46, 0.0), (0.31, 0.24), (0.2, 0.42), (0.16, 0.5), (0.1, 0.53)]
    kit.lathe("chicken", curved(profile), skin, 48, bumps=lambda a, n: 1 + 0.03 * math.sin(3 * a + n / 5) + 0.02 * math.sin(5 * a - n / 7))
    bone = plain("bone", "#fbf1dc", 0.4, 0.2)
    kit.lathe("chicken_bone", [(0.0, 0.4), (0.09, 0.42), (0.085, 0.8), (0.1, 0.88), (0.0, 0.9)], bone, 24)
    for side in (-1, 1):
        kit.sphere("chicken_knob", 0.13, bone, 20).location = (side * 0.085, 0, 0.9)


def cheese():
    """A wedge with holes."""
    yellow = tasty("cheese", "#f2b125", "#ffd050", 0.4, scale=2.0)
    corners = [(-0.95, -0.3), (0.95, -0.5), (0.95, 0.5)]
    points = [(x, y, z) for z in (-0.55, 0.45) for x, y in corners]
    kit.solid("cheese", points, [(0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)], yellow, smooth=False)
    hole = plain("cheese_hole", "#cf8a12", 0.5, 0.1)
    for x, z, r in ((0.55, 0.1, 0.17), (0.1, -0.22, 0.13), (0.72, -0.32, 0.1), (-0.25, 0.14, 0.1), (0.25, 0.27, 0.07), (-0.55, -0.15, 0.07)):
        o = kit.sphere("cheese_hole", r, hole, 24)
        o.location, o.scale, o.rotation_euler.z = (x, -0.3 - 0.2 * (x + 0.95) / 1.9, z), (1, 0.16, 1), -0.105


def milk():
    """A glass of milk, or a carton made of blocks."""
    if kit.blocky():
        for name, color, wide, low, high in (("carton", "#fdfdfd", 0.5, -0.95, 0.5), ("carton_band", "#3f8fd6", 0.52, -0.45, 0.05), ("carton_top", "#3f8fd6", 0.36, 0.5, 0.78), ("carton_edge", "#fdfdfd", 0.18, 0.78, 0.95)):
            kit.lathe(name, [(wide * 1.414, low), (wide * 1.414, high)], plain(name, color, 0.5, 0.2), 4, smooth=False).rotation_euler.z = math.pi / 4
        return
    kit.lathe("milk", [(0.0, -0.82), (0.43, -0.82), (0.47, -0.74), (0.55, 0.5), (0.0, 0.5)], plain("milk", "#ffffff", 0.25, 0.3), 40)
    kit.lathe("glass_milk", [(0.0, -0.95), (0.46, -0.95), (0.5, -0.9), (0.63, 0.92), (0.6, 0.93), (0.58, 0.9), (0.47, -0.84), (0.0, -0.84)], kit.glass("milk_glass", "#d7ecff", 0.12, 0.7, 0.2), 40)


def bread():
    """A slice of bread, standing up."""
    shape = smooth_ring([(-0.62, -0.72), (0.0, -0.76), (0.62, -0.72), (0.66, 0.0), (0.82, 0.38), (0.62, 0.72), (0.0, 0.82), (-0.62, 0.72), (-0.82, 0.38), (-0.66, 0.0)])

    def make():
        slab("bread_crust", shape, tasty("crust", "#a65f22", "#c98238", 0.7), 0.3, 0.05)
        slab("bread", [(x * 0.87, y * 0.87) for x, y in shape], tasty("crumb", "#f2d9a4", "#fbe9c3", 0.8, "#dfbd80", 0.7, 9.0), 0.34, 0.02)
    upright(make)()


def apple():
    def skin(k):
        side, _, up = k.xyz(k.here())
        streak = k.noise(k.vec((side * 7), up * 1.2, 0.0), 2.0, 3)
        color = k.mix(k.smooth(0.45, 0.8, streak) * 0.5, k.mix(k.smooth(-0.9, 0.7, up), "#b3121c", "#e32b2b"), "#ffb347")
        return {"Base Color": color, "Emission Color": color, "Emission Strength": 0.16 * kit.bright}
    profile = [(0.0, -0.68), (0.14, -0.74), (0.34, -0.78), (0.58, -0.62), (0.76, -0.28), (0.83, 0.1), (0.76, 0.42), (0.56, 0.6), (0.34, 0.63), (0.14, 0.54), (0.0, 0.44)]
    kit.lathe("apple", curved(profile), kit.surface("apple", skin, roughness=0.2, coat_weight=0.6), 48, bumps=lambda a, n: 1 + 0.035 * math.cos(5 * a) * max(0.0, 1 - n / 15))
    kit.lines("apple_stem", [[((0, 0, 0.46), 1.0), ((0.03, 0, 0.72), 0.8), ((0.12, 0, 0.95), 1.1)]], plain("stem", "#5a3517", 0.8), 0.045, 3)
    o = slab("apple_leaf", [(0.5 * (1 - math.cos(a)) * 0.9, 0.2 * math.sin(a)) for a in (math.tau * i / 24 for i in range(24))], plain("apple_leaf", "#57ab3a", 0.4), 0.05)
    o.location, o.rotation_euler = (0.07, 0, 0.78), (math.radians(65), math.radians(-25), 0)


def carrot():
    orange = tasty("carrot", "#e8660f", "#ff8b2e", 0.45, "#c9500a", 0.5, 4.0)
    profile = [(0.0, -1.0)] + [(0.05 + 0.25 * ((z + 1.0) / 1.35) ** 0.75 * (1 - 0.06 * (i % 3 == 0)), z) for i, z in enumerate(np.linspace(-0.97, 0.35, 25))] + [(0.22, 0.43), (0.0, 0.45)]
    kit.lathe("carrot", profile, orange, 32)
    green = plain("carrot_green", "#4caf3a", 0.5)
    kit.lines("carrot_green", [[((0, 0, 0.4), 1.2), ((0.5 * x, y, 0.72), 1.0), ((x, y * 2, 1.0), 0.3)] for x, y in ((-0.34, 0.05), (-0.16, -0.08), (0.02, 0.1), (0.18, -0.08), (0.36, 0.05))], green, 0.055, 3)


def broccoli():
    stalk, head = tasty("stalk", "#8fbf55", "#b6da7c", 0.6), tasty("broccoli", "#2f7d2c", "#5bb04a", 0.8, "#1f5e22", 0.8, 9.0)
    kit.lathe("stalk", [(0.0, -0.95), (0.2, -0.94), (0.22, -0.5), (0.34, -0.1), (0.0, 0.1)], stalk, 20)
    kit.lines("stalk_arm", [[(0, 0, -0.45), (side * 0.3, 0, -0.15), (side * 0.5, 0, 0.1)] for side in (-1, 1)], stalk, 0.1, 3)
    rng = random.Random(5)
    for x, y, z, r in ((0, 0, 0.5, 0.42), (-0.46, 0, 0.26, 0.34), (0.46, 0, 0.26, 0.34), (-0.24, -0.26, 0.4, 0.32), (0.26, -0.26, 0.38, 0.32), (0, 0.3, 0.35, 0.36)):
        kit.lathe("broccoli", [(r * math.sin(math.pi * i / 12), -r * math.cos(math.pi * i / 12)) for i in range(13)], head, 26, bumps=lambda a, n, s=rng.random() * 6: 1 + 0.07 * math.sin(8 * a + s + 2.4 * n)).location = (x, y, z)


def beans():
    """A bowl of beans: protein from plants."""
    kit.lathe("bowl", [(0.0, -0.62), (0.34, -0.62), (0.4, -0.55), (0.72, -0.3), (0.92, 0.1), (0.95, 0.16), (0.89, 0.15), (0.68, -0.22), (0.0, -0.4)], plain("bowl", "#3f8fd1", 0.2, 0.16, coat_weight=0.7), 48)
    colors = [tasty(f"bean{i}", a, b, 0.25, scale=3.0) for i, (a, b) in enumerate((("#6f1a1a", "#9c2f2a"), ("#b4703a", "#d79a5c"), ("#2f6d3a", "#57a04d")))]
    rng = random.Random(3)
    meshes = []
    for i in range(75):
        far, a = 0.82 * math.sqrt((i + 0.5) / 75), i * 2.399963
        if i < 3:
            o = kit.sphere("bean", 0.13, colors[i], 14)
            meshes.append(o.data)
        else:
            o = kit.link("fx_bean", meshes[(i * 7 + i // 3) % 3], None)
        o.location, o.scale = (far * math.cos(a), far * math.sin(a), 0.12 + 0.26 * (1 - (far / 0.82) ** 2) + rng.uniform(-0.03, 0.03)), (1.25, 0.75, 0.75)
        o.rotation_euler = (rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5), rng.uniform(0, 6))


# ---- what it lies on -------------------------------------------------------------------------
def potato_bits(at, mat, count, size, seed):
    rng = random.Random(seed)
    for _ in range(count):
        o = kit.sphere("potato", size, mat, 14)
        o.location = Vector(at) + Vector((rng.uniform(-1, 1) * size * 1.6, rng.uniform(-1, 1) * size * 1.6, rng.uniform(0, 1) * size))
        o.scale = (1.2, 0.9, 0.85)
        o.rotation_euler = (rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), rng.uniform(0, 6))


def lying(show, size, at=(0, 0, 0), turn=0.0):
    """A piece of food lying down: about 2 × `size` long, around `at`."""
    make = {"steak": steak, "broccoli": broccoli, "chicken-leg": chicken_leg, "carrot": carrot, "bread": bread, "cheese": cheese, "apple": apple}[show]
    root = kit.grouped(show, make)
    flat = show in ("chicken-leg", "carrot", "bread")  # these stand up
    if flat:
        root.rotation_euler.x = math.radians(-90)
    holder = bpy.data.objects.new("fx_lying", None)
    bpy.context.scene.collection.objects.link(holder)
    root.parent = holder
    holder.scale, holder.location, holder.rotation_euler.z = (size,) * 3, at, turn
    return holder


def plate(show="meal", wide=1.0):
    """A plate that lies flat, `wide` to each side, with its food."""
    white = plain("plate", "#fdfbf6", 0.18, 0.2, coat_weight=0.6)
    w = wide
    kit.lathe("plate", [(0.0, -0.04 * w), (0.55 * w, -0.04 * w), (0.97 * w, 0.1 * w), (1.0 * w, 0.13 * w), (0.97 * w, 0.14 * w), (0.66 * w, 0.03 * w), (0.0, 0.02 * w)], white, 56)
    kit.lathe("plate_rim", [(0.9 * w, 0.112 * w), (0.94 * w, 0.14 * w), (0.95 * w, 0.127 * w)], plain("plate_rim", "#4f8fd6", 0.25, 0.16), 56, ends=False)
    if show == "meal":
        lying("steak", 0.44 * w, (-0.2 * w, -0.2 * w, 0.14 * w), 0.25)
        for x, y, turn in ((0.36, 0.34, 0.4), (0.06, 0.45, 2.0), (0.5, 0.06, 4.0)):
            lying("broccoli", 0.24 * w, (x * w, y * w, 0.26 * w), turn)
        potato_bits((-0.42 * w, 0.36 * w, 0.1 * w), tasty("potato", "#e0a63c", "#f6cf72", 0.5, "#b9772a", 0.5, 4.0), 7, 0.105 * w, 2)
        orange = tasty("carrot", "#e8660f", "#ff8b2e", 0.45)
        for i in range(5):
            kit.lathe("carrot_disc", [(0.0, -0.03 * w), (0.085 * w, -0.03 * w), (0.085 * w, 0.03 * w), (0.0, 0.03 * w)], orange, 18).location = ((0.28 + 0.11 * i) * w, (-0.52 + 0.1 * i + 0.05 * (i % 2)) * w, (0.08 + 0.02 * (i % 2)) * w)
    elif show == "beans":
        bowl = kit.grouped("bowl", beans)
        bowl.scale, bowl.location.z = (0.62 * w,) * 3, 0.42 * w
    elif show in ("steak", "chicken-leg", "carrot", "bread", "cheese", "apple", "broccoli"):
        lying(show, {"steak": 0.66, "apple": 0.34, "broccoli": 0.45, "cheese": 0.45}.get(show, 0.55) * w, (0, 0, {"steak": 0.17, "apple": 0.3, "broccoli": 0.4, "cheese": 0.28}.get(show, 0.18) * w), 0.3)


def pan(wide=1.0, handle=math.radians(-35)):
    """An empty frying pan, `wide` to each side without its handle."""
    w = wide
    iron = plain("pan", "#3b4048", 0.35, 0.1, metallic=0.5)
    kit.lathe("pan", [(0.0, -0.06 * w), (0.74 * w, -0.06 * w), (0.8 * w, -0.03 * w), (1.0 * w, 0.26 * w), (0.96 * w, 0.28 * w), (0.76 * w, 0.03 * w), (0.0, 0.03 * w)], iron, 56)
    a, b = (Vector((math.cos(handle) * r * w, math.sin(handle) * r * w, z * w)) for r, z in ((0.94, 0.2), (1.9, 0.38)))
    kit.lines("pan_handle", [[(tuple(a), 0.7), (tuple(a.lerp(b, 0.25)), 0.8), (tuple(a.lerp(b, 0.4)), 1.15), (tuple(b), 1.25)]], plain("pan_handle", "#c8452e", 0.4, 0.14), 0.085 * w, 4)
    return a.lerp(b, 0.72)


def steam(at, size, count=12, high=1.5):
    """Steam that rises and thins out."""
    def puff(k):
        u, v = k.uv()
        r = (u * u + v * v).sqrt()
        return "#ffffff", ((1 - r).clip() ** 2 * k.told("much") * (0.6 + 0.8 * k.noise(k.vec(u * 1.5, v * 1.5 - k.clock() * 0.6, k.told("own")), 1.3, 3))).clip(), 0.9
    piece = kit.quad("steam", kit.sprite("steam", puff))

    def rise(k):
        t = k.time() * k.dice(0.35, 0.55) + k.dice()
        age = t % 1.0
        x = k.dice(-0.45, 0.45) * size + (age * 5 + k.dice(0, 6)).sin() * 0.18 * size * age
        return {"at": k.vec(x, k.dice(-0.25, 0.25) * size, age * high * size), "size": (0.28 + 0.5 * age) * size, "tell": {"much": (age * math.pi).sin() * 0.5, "own": k.dice(0, 9)}}
    holder = kit.swarm("steam_halo", piece, count, rise)
    holder.location = at
    return holder


def frying_pan():
    """A steak in a pan, tipped so that you look into it."""
    def make():
        pan(0.78, math.radians(-20))
        lying("steak", 0.5, (0, 0, 0.14), 0.3)
    root = kit.grouped("lying", make)
    root.rotation_euler.x, root.location = TIPPED, (-0.28, 0, 0)
    if not kit.blocky():
        steam((-0.28, -0.25, 0.1), 0.85)


def meal():
    root = kit.grouped("lying", lambda: plate("meal"))
    root.rotation_euler.x = TIPPED * 1.15


def tipped(make, lean):
    def made():
        kit.grouped("lying", make).rotation_euler.x = lean
    return made


FOOD = {
    "steak": tipped(steak, math.radians(78)), "chicken-leg": chicken_leg, "cheese": tipped(cheese, math.radians(14)), "milk": milk, "bread": bread, "apple": apple,
    "carrot": carrot, "broccoli": broccoli, "beans": tipped(beans, math.radians(28)), "frying-pan": frying_pan, "meal": meal,
}
CELLS = {"steak": 0.11, "cheese": 0.13, "milk": 0.14, "bread": 0.13, "apple": 0.14, "carrot": 0.11, "broccoli": 0.13, "beans": 0.11, "frying-pan": 0.085, "meal": 0.085, "chicken-leg": 0.12}
