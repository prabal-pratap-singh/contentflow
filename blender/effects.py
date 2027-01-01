"""
What happens in a scene besides the actions of the characters: rain, a rainbow, a light beam, sparkles, an
arrow, a question mark, an object that grows in the air, a floating picture.

    effects = [{"effect": "object", "show": "raindrop", "start": 1.2, "end": 4.0, "on": "center"}, …]

The names must match src/policies/effects.ts. Everything is placed inside the view of the wide shot that is
closest to the actors, so it's seen whatever the camera does, and faces the camera (-Y).
"""
import math
import random

import bpy
import numpy as np
from mathutils import Vector

import acting
import sets
import shots

POP = 0.45  # seconds in which something appears
GROW = 1.1  # seconds in which a beam or a rainbow crosses the picture
RAINBOW = ("#ff5c5c", "#ff9f45", "#ffe14d", "#5fd46a", "#4fa8ff", "#9a6bff")
OPEN_SKY = ("meadow", "riverbank", "lake", "ocean", "beach", "sky", "desert", "snow", "farm", "park", "alien-planet")
ROOFED = ("underwater", "cave", "indoor-room", "kitchen", "bedroom", "office", "space", "spaceship")
OVERHEAD = ("object", "picture", "light-beam", "rainbow", "question-mark", "arrow")  # not in the picture in a near shot
SLOTS = {"left": -1, "center": 0, "right": 1}
DEPTH = 1.6  # just behind the actors, who stand at y = 1

_glow = 0.3  # how much things shine by themselves; less where the camera's exposure is high


def timed(wanted, frames, fps):
    """The effects with the frames they start and end on."""
    out = []
    for e in wanted or []:
        first = min(max(1, round(e.get("start", 0) * fps) + 1), frames)
        if e.get("already"):
            first = -round(4 * fps)  # long enough ago to be complete
        last = frames if e.get("end") is None else min(frames, round(e["end"] * fps))
        out.append({**e, "first": first, "last": max(first, last)})
    return sorted(out, key=lambda e: e["first"])


def needs_room(happenings):
    return any(e["effect"] in OVERHEAD for e in happenings)


def in_view(planned, happenings, near, fps):
    """An effect that appears above the actors can't be seen in a near shot: the camera goes to a wide one
    when it appears, or from the start of the shot when that is almost at once."""
    out = []

    def add(shot, first, last):
        wide = shot.get("view", "wide") not in near
        if wide and out and out[-1][0].get("view", "wide") not in near and shot.get("added"):
            out[-1] = (out[-1][0], out[-1][1], last)  # a cut to the same view would look like a jump
        elif wide and out and out[-1][0].get("added"):
            out[-1] = (shot, out[-1][1], last)
        else:
            out.append((shot, first, last))

    for shot, first, last in planned:
        appear = [e["first"] for e in happenings if e["effect"] in OVERHEAD and any(first <= e["first"] + s * fps <= last for s in (0.2, 1.1))]
        if not appear or shot.get("view", "wide") not in near:
            add(shot, first, last)
            continue
        cut = min(appear)
        if cut - first >= shots.SHORTEST * fps:
            add(shot, first, cut - 1)
            first = cut
        add({"view": "wide", "move": "static", "added": True}, first, last)
    return out


# ---- materials and shapes ----------------------------------------------------
def paint(name, color, rough=0.35, alpha=1.0, glow=1.0, metallic=0.0):
    return sets.material(f"fx_{name}", color, rough=rough, emission=color, strength=_glow * glow, alpha=alpha, metallic=metallic)


def flat(name, outline, mat, thick=0.3, y=0.0):
    """A plate in the shape of an outline [(x, z), …], facing the camera; made of blocks in the blocky styles."""
    if sets._style != "cartoon":
        n = 13
        step = 2.0 / n
        cells = [(-1 + step * (i + 0.5), -1 + step * (j + 0.5)) for i in range(n) for j in range(n)]
        return sets.boxes(name, [((x, 0, z), (step, thick, step)) for x, z in cells if inside(x, z, outline)], mat, (0, y, 0))
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.fill_mode = "2D", "BOTH"
    curve.extrude, curve.bevel_depth, curve.bevel_resolution = thick / 2 - 0.05, 0.05, 2
    line = curve.splines.new("POLY")
    line.points.add(len(outline) - 1)
    for point, (x, z) in zip(line.points, outline):
        point.co = (x * 0.95, z * 0.95, 0, 1)
    line.use_cyclic_u = True
    return link(name, curve, mat, (0, y, 0), (math.radians(90), 0, 0))


def link(name, data, mat, location=(0, 0, 0), rotation=(0, 0, 0)):
    o = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(o)
    o.location, o.rotation_euler = location, rotation
    if mat:
        data.materials.append(mat)
    return o


def inside(x, z, outline):
    """Whether a point lies within an outline (even-odd rule)."""
    hit = False
    for (x0, z0), (x1, z1) in zip(outline, outline[1:] + outline[:1]):
        if (z0 > z) != (z1 > z) and x < (x1 - x0) * (z - z0) / (z1 - z0) + x0:
            hit = not hit
    return hit


def ring(count, radius, phase=0.0):
    """Points on a circle; `radius` may be a function of the point's number."""
    at = radius if callable(radius) else lambda _: radius
    return [(at(i) * math.cos(math.tau * i / count + phase), at(i) * math.sin(math.tau * i / count + phase)) for i in range(count)]


def text(name, body, mat, size, location=(0, 0, 0), thick=0.06, width=None):
    """Letters that face the camera, centred on `location`, no wider than `width`."""
    curve = bpy.data.curves.new(name, "FONT")
    curve.body, curve.size = body, size
    curve.align_x, curve.align_y = "CENTER", "CENTER"
    curve.extrude, curve.bevel_depth, curve.offset = thick, thick * 0.3, 0.012 * size
    o = link(name, curve, mat, location, (math.radians(90), 0, 0))
    bpy.context.view_layer.update()
    if width and o.dimensions.x > width:
        o.scale = [width / o.dimensions.x] * 3
    return o


def tube(name, points, mat, radius):
    """A round line through points; its visible length can be animated (`drawn`)."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.bevel_depth = "3D", radius
    curve.bevel_resolution = 0 if sets._style != "cartoon" else 4
    curve.use_fill_caps = True
    line = curve.splines.new("POLY")
    line.points.add(len(points) - 1)
    for point, p in zip(line.points, points):
        point.co = (*p, 1)
    return link(name, curve, mat)


STAR = [((1.0 if i % 2 == 0 else 0.48) * math.sin(math.tau * i / 10), (1.0 if i % 2 == 0 else 0.48) * math.cos(math.tau * i / 10)) for i in range(10)]
HEART = [(math.sin(t) ** 3, (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t) + 2) / 16)
         for t in (math.tau * i / 48 for i in range(48))]
BOLT = [(0.15, 1.0), (-0.6, -0.12), (-0.08, -0.12), (-0.3, -1.0), (0.6, 0.22), (0.08, 0.22), (0.5, 1.0)]
LEAF = [(0.58 * math.sin(math.pi * t) * (1 if side > 0 else -1), -0.85 + 1.85 * t) for side, ts in ((1, range(0, 16)), (-1, range(16, 0, -1))) for t in (k / 16 for k in ts)]


def drop(tip=1.0, belly=0.68, count=40):
    """A drop: round below, pointed at the top."""
    return [(belly * math.sin(t) * (math.sin(t / 2) ** 1.4 if t <= math.pi else math.sin((math.tau - t) / 2) ** 1.4), tip * math.cos(t)) for t in (math.tau * i / count for i in range(count))]


def raindrop():
    flat("drop", drop(), paint("water", "#3fa9f5", rough=0.12), 0.5)
    sets.sphere("drop_shine", (-0.24, -0.27, -0.42), (0.1, 0.05, 0.2), paint("shine", "#ffffff", glow=2))


def sun():
    sets.sphere("sun", (0, 0, 0), (0.6, 0.6, 0.6), paint("sun", "#ffc928", glow=3), 32)
    ray = paint("ray", "#ffa51f", glow=2.5)
    for i, (x, z) in enumerate(ring(10, 0.86)):
        o = sets.cone("sun_ray", (x, 0, z), (0.13, 0.13, 0.28), ray)
        o.rotation_euler = (0, math.pi / 2 - math.tau * i / 10, 0)


def moon():
    arc = [(0.95 * math.cos(a) - 0.0, 0.95 * math.sin(a)) for a in (math.radians(60 + 240 * i / 30) for i in range(31))]
    hollow = [(0.42 + 0.823 * math.cos(a), 0.823 * math.sin(a)) for a in (math.radians(266 - 172 * i / 24) for i in range(25))]
    flat("moon", arc + hollow, paint("moon", "#ffe9a3", glow=2), 0.35)


def planet():
    sets.sphere("planet", (0, 0, 0), (0.7, 0.7, 0.7), paint("sea", "#2f8fe0"), 32)
    land = paint("land", "#58b84c")
    for x, z, w, h in ((-0.25, 0.28, 0.3, 0.22), (0.24, -0.1, 0.22, 0.3), (-0.2, -0.38, 0.17, 0.14)):
        y = -math.sqrt(max(0.0, 0.49 - x * x - z * z))
        sets.sphere("land", (x, y + 0.03, z), (w, 0.1, h), land)


def star():
    flat("star", STAR, paint("star", "#ffd02e", glow=2), 0.34)


def heart():
    flat("heart", HEART, paint("heart", "#f4465f"), 0.42)


def cloud():
    white = paint("cloud", "#ffffff", rough=0.9)
    for x, z, r in ((0, 0.12, 0.5), (-0.5, -0.1, 0.36), (0.5, -0.08, 0.4), (0, -0.2, 0.36)):
        sets.sphere("cloud", (x, 0, z), (r, r * 0.8, r), white, 24)


def lightning():
    flat("bolt", BOLT, paint("bolt", "#ffd21f", glow=3), 0.3)


def flame():
    for k, (color, size) in enumerate((("#ff5a1f", 1.0), ("#ff9d1f", 0.68), ("#ffe45c", 0.4))):
        o = flat("flame", drop(belly=0.72), paint(f"flame{k}", color, glow=2.5), 0.3, y=-0.13 * k)
        o.scale = (size, size, size)
        o.location.z = -0.9 * (1 - size)


def snowflake():
    ice = paint("ice", "#bfe6ff", glow=1.5)
    for k in range(3):
        arms = [((0, 0, 0), (0.13, 0.16, 1.9))]
        arms += [((0, 0, side * 0.62), (0.5, 0.15, 0.11)) for side in (-1, 1)]
        arms += [((0, 0, side * 0.36), (0.34, 0.15, 0.1)) for side in (-1, 1)]
        sets.boxes("snowflake", arms, ice).rotation_euler = (0, math.pi * k / 3, 0)


def leaf():
    flat("leaf", LEAF, paint("leaf", "#58b53c"), 0.16)
    sets.cube("leaf_vein", (0, -0.1, -0.12), (0.06, 0.06, 1.55), paint("vein", "#3c8a2a"))


def egg():
    shell = paint("egg", "#fff1d6")
    o = sets.sphere("egg", (0, 0, 0), (0.68, 0.68, 0.92), shell, 32)
    if sets._style != "minecraft":
        for v in o.data.vertices:  # narrower at the top
            v.co.x *= 1 - 0.18 * v.co.z
            v.co.y *= 1 - 0.18 * v.co.z


def coin():
    gold, dark = paint("gold", "#ffc933", rough=0.25, metallic=0.3), paint("gold_dark", "#dd9a17", rough=0.3, metallic=0.3)
    for name, r, thick, mat in (("coin", 0.9, 0.2, dark), ("coin_face", 0.74, 0.26, gold)):
        flat(name, ring(40, r), mat, thick)
    o = flat("coin_star", STAR, dark, 0.14, y=-0.14)
    o.scale = (0.45, 0.45, 0.45)


def light_bulb():
    sets.sphere("bulb", (0, 0, 0.25), (0.6, 0.6, 0.62), paint("bulb", "#ffe36b", glow=4), 32)
    metal = paint("metal", "#8c939c", rough=0.3)
    for z, r in ((-0.42, 0.34), (-0.56, 0.31), (-0.7, 0.28)):
        sets.cylinder("bulb_base", (0, 0, z), (r, r, 0.13), metal, verts=24)


def crystal():
    for k, (x, h, lean) in enumerate(((0, 1.0, 0), (-0.42, 0.62, 20), (0.42, 0.7, -18))):
        mat = paint(f"crystal{k}", ("#a56bff", "#7d5cf0", "#c48bff")[k], rough=0.12, glow=1.6)
        outline = [(0, h), (0.3 * h + 0.02, 0.55 * h), (0.28 * h, -0.9), (-0.28 * h, -0.9), (-0.3 * h - 0.02, 0.55 * h)]
        o = flat("crystal", outline, mat, 0.34 - 0.05 * k, y=-0.05 * k)
        o.location.x = x
        o.rotation_euler.y = math.radians(-lean)


def magnifying_glass():
    steel, grip = paint("steel", "#4b5563"), paint("grip", "#e2574c")
    outer = [(x - 0.2, z + 0.24) for x, z in ring(36, 0.66)]
    flat("rim", outer, steel, 0.2)
    flat("lens", [(x - 0.2, z + 0.24) for x, z in ring(36, 0.52)], paint("lens", "#bfe9ff", rough=0.08, glow=1.5), 0.27)
    o = sets.cube("grip", (0.56, 0, -0.56), (0.22, 0.22, 0.85), grip)
    o.rotation_euler.y = math.radians(-45)


SHAPES = {
    "raindrop": raindrop, "sun": sun, "moon": moon, "planet": planet, "star": star, "heart": heart, "cloud": cloud,
    "lightning": lightning, "flame": flame, "snowflake": snowflake, "leaf": leaf, "egg": egg, "coin": coin,
    "light-bulb": light_bulb, "crystal": crystal, "magnifying-glass": magnifying_glass,
}


def grouped(name, make):
    """Runs `make` and hangs everything it creates on one empty object."""
    before = set(bpy.data.objects)
    make()
    new = [o for o in bpy.data.objects if o not in before]
    root = bpy.data.objects.new(f"fx_{name}", None)
    bpy.context.scene.collection.objects.link(root)
    for o in new:
        if o.parent is None:
            o.parent = root
        o.visible_shadow = False
    return root


# ---- movement ------------------------------------------------------------------
def presence(e, frames, fps):
    """0 before and after the effect, 1 during it; it appears with a small bounce."""
    f = np.arange(1, frames + 1)
    t = np.clip((f - e["first"]) / (POP * fps), 0, 1)
    size = 1 + 2.7 * (t - 1) ** 3 + 1.7 * (t - 1) ** 2  # goes a bit past its size and comes back
    if e["last"] < frames:
        size = size * np.clip((e["last"] - f) / (0.25 * fps), 0, 1)
    return np.clip(size, 0, None)


def curves(target, frames, channels):
    """Gives something a value for every frame: {(path, index): values}."""
    action = bpy.data.actions.new(f"{target.name}_fx")
    for (path, index), values in channels.items():
        acting.write(action, path, index, np.broadcast_to(values, frames).astype(float))
    target.animation_data_create().action = action


def hide_outside(root, e, frames):
    """Not rendered while it isn't there: even a tiny one can show as a dot."""
    for o in (root, *root.children_recursive):
        own = o.animation_data.action if o.animation_data else None
        action = own or bpy.data.actions.new(f"{o.name}_seen")
        curve = action.fcurves.new("hide_render")
        for frame, hidden in ((1, e["first"] > 1), (e["first"], False), *(((e["last"] + 1, True),) if e["last"] < frames else ())):
            curve.keyframe_points.insert(frame, float(hidden)).interpolation = "CONSTANT"
        if not own:  # only now: an action without curves isn't played
            o.animation_data_create().action = action


def place(root, e, frames, fps, spot, size, lift=0.05, swing=0.0, follow=None):
    """Lets something appear at a spot and float there, swinging a bit; `follow(f)` moves it along."""
    t = np.arange(frames) / fps
    path = np.array([follow(f) for f in range(1, frames + 1)]) if follow else np.zeros((frames, 3))
    shown = presence(e, frames, fps) * size
    curves(root, frames, {
        ("location", 0): spot[0] + path[:, 0],
        ("location", 1): spot[1] + path[:, 1],
        ("location", 2): spot[2] + path[:, 2] + lift * np.sin(t * 2.2),
        ("rotation_euler", 2): swing * np.sin(t * 1.3),
        **{("scale", k): np.maximum(shown, 1e-4) for k in range(3)},
    })
    hide_outside(root, e, frames)


def drawn(o, e, frames, fps, delay=0.0, seconds=GROW):
    """Lets a tube grow from its beginning to its end."""
    f = np.arange(1, frames + 1)
    t = np.clip(((f - e["first"]) / fps - delay) / seconds, 0, 1)
    gone = np.clip((e["last"] - f) / (0.25 * fps), 0, 1) if e["last"] < frames else 1.0
    curves(o.data, frames, {("bevel_factor_end", -1): np.maximum(t * t * (3 - 2 * t) * gone, 0.0)})


# ---- the effects ------------------------------------------------------------------
class Stage:
    """Where there is room in the picture."""

    def __init__(self, acts, top_of, distance, spec, frames, fps):
        self.acts, self.top_of, self.spec = acts, top_of, spec
        self.frames, self.fps, self.distance = frames, fps, distance
        self.taken = []  # (slot, first, last, centre, radius)

    def half_width(self, y):
        return shots.HALF_CROP * (self.distance + y - shots.AIM.y)

    def top(self, y):
        """The highest point to use at a depth, clear of what the apps show at the top of the screen."""
        return shots.AIM.z + shots.HALF_VIEW * (self.distance + y - shots.AIM.y) * 0.8

    def heads(self, e):
        return max((self.top_of(a, max(1, e["first"]), e["last"]) for a in self.acts.values()), default=0.0)

    def slot(self, e, others):
        """left, center or right: the wanted one, or the next that is free at that time."""
        on = e.get("on")
        if on in self.acts:
            x = self.acts[on].home.x
            wanted = -1 if x < -0.3 else 1 if x > 0.3 else 0
        else:
            wanted = SLOTS.get(on, 0)
        busy = {s for s, first, last, *_ in self.taken if first < e["last"] and last > e["first"]}
        free = [s for s in (wanted, 0, 1, -1) if s not in busy]
        return free[0] if free else wanted

    def overhead(self, e, crowd):
        """A place above the heads: (centre, radius)."""
        slot = self.slot(e, crowd)
        half = self.half_width(DEPTH)
        low, high = self.heads(e) + 0.1, self.top(DEPTH)
        radius = min((high - low) / 2, half * (0.5 if crowd == 1 else 0.36))
        radius = max(radius, 0.26 * half)  # when there's hardly any room it goes behind the heads
        x = 0.0 if crowd == 1 and not slot else slot * (half * 0.94 - radius)
        centre = Vector((x, DEPTH, min(high - radius, low + radius * 1.25)))
        self.taken.append((slot, e["first"], e["last"], centre, radius))
        return centre, radius

    def latest(self, e):
        """The object that was put there before this effect starts and is still there."""
        there = [(c, r) for _, first, last, c, r in self.taken if first <= e["first"] <= last]
        return there[-1] if there else None


def grow_object(e, stage, crowd):
    centre, radius = stage.overhead(e, crowd)
    root = grouped(e["show"], SHAPES[e["show"]])
    place(root, e, stage.frames, stage.fps, centre, radius, swing=0.35)


def picture(e, stage, crowd):
    centre, radius = stage.overhead(e, crowd)
    show, label = e.get("show"), e.get("label")

    def make():
        sets.boxes("card_frame", [((0, 0.06, 0), (1.9, 0.1, 1.9))], paint("frame", "#2f6fed"))
        sets.boxes("card", [((0, 0, 0), (1.7, 0.08, 1.7))], paint("card", "#fffdf5", rough=0.8))
        if show:
            inner = grouped("card_object", SHAPES[show])
            size = 0.52 if label else 0.7
            inner.scale = (size, size * 0.5, size)
            inner.location = (0, -0.16, 0.24 if label else 0)
        if label:
            ink = sets.material("fx_ink", "#1f2937", rough=0.8)
            text("card_label", label, ink, 0.5 if show else 0.9, (0, -0.1, -0.56 if show else 0), 0.02, width=1.45)

    place(grouped("picture", make), e, stage.frames, stage.fps, centre, radius, swing=0.12)


def above(e, stage, height):
    """Above a character's head: (position, how it moves along, size), or None when nobody is meant."""
    act = stage.acts.get(e.get("on"))
    if not act:
        return None
    first = e["first"]
    at = act.home + act.walked(first)
    top = stage.top_of(act, first, min(stage.frames, first + 2))
    size = 0.17 * stage.half_width(1.0) + 0.06
    z = min(top + size * height, stage.top(1.0) - size)
    return Vector((at.x, at.y, z)), lambda f: act.walked(f) - act.walked(first), size


def question_mark(e, stage, crowd):
    root = grouped("question", lambda: text("question", "?", paint("question", "#ffcf33", glow=2), 2.6, thick=0.16))
    e = {**e, "on": e.get("on") if e.get("on") in stage.acts else next(iter(stage.acts), None)}
    found = above(e, stage, 1.35)
    if found:
        spot, follow, size = found
        place(root, e, stage.frames, stage.fps, spot, size * 1.15, swing=0.5, follow=follow)
    else:
        centre, radius = stage.overhead(e, crowd)
        place(root, e, stage.frames, stage.fps, centre, radius, swing=0.5)


def arrow(e, stage, crowd):
    down = [(0, -1), (0.72, -0.15), (0.28, -0.15), (0.28, 1), (-0.28, 1), (-0.28, -0.15), (-0.72, -0.15)]
    root = grouped("arrow", lambda: flat("arrow", down, paint("arrow", "#ff4d3d", glow=1.5), 0.3))
    found = above(e, stage, 1.5)
    if not found:
        target = stage.latest(e)
        if target:  # the object: from above, or from below when there's no room
            centre, radius = target
            size = radius * 0.4
            room = stage.top(DEPTH) - centre.z - radius
            up = room > 2.2 * size
            if not up:
                root.children[0].rotation_euler.y += math.pi
            spot = centre + Vector((0, -0.3, (radius + 1.3 * size) * (1 if up else -1)))
        else:
            spot, size = stage.overhead(e, crowd)
            size *= 0.7
        found = spot, None, size
    spot, follow, size = found
    place(root, e, stage.frames, stage.fps, spot, size, lift=0.22 * size, follow=follow)


def sparkles(e, stage, crowd):
    """Small stars that twinkle around somebody, around the object that is there, or around everybody."""
    act, target = stage.acts.get(e.get("on")), stage.latest(e)
    follow = lambda f: Vector()
    if act:
        top = stage.top_of(act, e["first"], e["first"])
        centre, wide, high = act.home.copy(), 0.35 * top + 0.15, top / 2 + 0.1
        centre.z = top / 2 + 0.1
        follow = act.walked
    elif target:
        centre, wide, high = target[0], target[1] * 1.25, target[1] * 1.2
    else:
        wide, high = stage.half_width(1.0) * 0.8, stage.heads(e) / 2 + 0.3
        centre = Vector((0, 1, high))
    rng = random.Random(str(e))
    four = [((1.0 if i % 2 == 0 else 0.24) * math.sin(math.tau * i / 8), (1.0 if i % 2 == 0 else 0.24) * math.cos(math.tau * i / 8)) for i in range(8)]
    mat = paint("sparkle", "#fff3a8", glow=8)
    t = np.arange(stage.frames) / stage.fps
    path = np.array([follow(f) for f in range(1, stage.frames + 1)])
    there = np.clip(presence(e, stage.frames, stage.fps), 0, 1)
    size = 0.05 * stage.half_width(1.0) + 0.03
    for i in range(16):
        a = math.tau * (i + rng.uniform(-0.3, 0.3)) / 16
        reach = rng.uniform(0.75, 1.1)
        spot = centre + Vector((math.cos(a) * wide * reach, rng.uniform(-0.45, -0.2), math.sin(a) * high * reach))
        spot.z = max(0.12, spot.z)
        root = grouped("sparkle", lambda: flat("sparkle", four, mat, 0.16))
        twinkle = np.maximum(0, np.sin(t * rng.uniform(3, 5) + rng.uniform(0, 6))) * there * size * rng.uniform(0.8, 1.7)
        curves(root, stage.frames, {
            **{("location", k): spot[k] + path[:, k] + (0.12 * ((t * 0.5 + i / 16) % 1) if k == 2 else 0) for k in range(3)},
            **{("scale", k): np.maximum(twinkle, 1e-4) for k in range(3)},
        })
        hide_outside(root, e, stage.frames)


def light_beam(e, stage, crowd):
    """From the upper left onto the object that is there, and out of it as a fan of colours."""
    centre, radius = stage.latest(e) or stage.overhead(e, crowd)
    half = stage.half_width(DEPTH)
    y = centre.y + 0.05  # through the middle of the object
    hit = Vector((centre.x, y, centre.z))
    start = Vector((-half * 1.3, y, min(stage.top(DEPTH) * 1.05, centre.z + 0.5 * (centre.x + 1.3 * half))))
    thick = max(0.035, 0.1 * radius)

    def line(name, a, b, mat, r, delay, seconds):
        root = grouped(name, lambda: tube(name, [a, b], mat, r))
        drawn(root.children[0], e, stage.frames, stage.fps, delay, seconds)
        hide_outside(root, e, stage.frames)

    white = paint("beam", "#fffbe6", glow=9)
    if not e.get("split"):
        line("beam", start, hit + (hit - start) * 0.9, white, thick, 0, GROW * 0.7)
        return
    line("beam", start, hit, white, thick, 0, GROW * 0.5)
    for k, color in enumerate(RAINBOW):
        angle = math.radians(2 - 8.5 * k)
        reach = (half * 1.3 - centre.x) / math.cos(angle)
        end = hit + Vector((math.cos(angle) * reach, 0, math.sin(angle) * reach))
        line(f"ray_{k}", hit + Vector((0, 0.01 * k, 0)), end, paint(f"ray{k}", color, glow=5), thick * 0.75, GROW * 0.5 + 0.04 * k, GROW * 0.6)


def rainbow(e, stage, crowd):
    for o in [o for o in bpy.data.objects if o.name.split(".")[0] == "rainbow"]:
        bpy.data.objects.remove(o)  # the sky has one of its own, which would be there before its word
    if stage.spec.get("setting") in OPEN_SKY:
        y = 60.0
        half = stage.half_width(y)
        apex = shots.AIM.z + shots.HALF_VIEW * (stage.distance + y) * 0.74
        radius, centre, alpha = half * 1.12, Vector((0, y, 0)), 0.6
        centre.z = apex - radius
        band = radius * 0.06
    else:
        centre, size = stage.overhead(e, crowd)
        radius, alpha, band = size * 1.1, 1.0, size * 0.11
        centre = centre - Vector((0, 0, 0.5 * radius))
    for k, color in enumerate(RAINBOW):
        r = radius - k * band
        points = [centre + Vector((-math.cos(math.pi * i / 64) * r, 0, math.sin(math.pi * i / 64) * r)) for i in range(65)]
        mat = paint(f"rainbow{k}", color, rough=1.0, alpha=alpha, glow=2.5)
        root = grouped("rainbow_arc", lambda: tube("rainbow_arc", points, mat, band * 0.52))
        drawn(root.children[0], e, stage.frames, stage.fps, 0.03 * k, GROW * 1.2)
        hide_outside(root, e, stage.frames)


def rain(e, stage, crowd):
    if stage.spec.get("setting") in ROOFED:
        print("no rain here: it has a roof")
        return
    blocky = sets._style != "cartoon"
    streak = sets.template(sets.cube("fx_rain_drop", (0, 0, 0), (0.035, 0.035, 0.16) if blocky else (0.012, 0.012, 0.3), paint("rain", "#cfe8ff", glow=1.5)), base_at_zero=False)
    far = stage.distance
    holder = sets.drifting("fx_rain", streak, 1500, (-7, 2.2 - far * 0.55, 0), (7, 14, 9), (-0.5, 0, -11), seed=3)
    holder.visible_shadow = False
    hide_outside(holder, e, stage.frames)


MAKERS = {
    "rain": rain, "rainbow": rainbow, "light-beam": light_beam, "sparkles": sparkles, "arrow": arrow,
    "question-mark": question_mark, "object": grow_object, "picture": picture,
}


def build(happenings, acts, top_of, distance, spec, frames, fps, scene):
    """Makes them all. Returns where to look for the ones that are worth a look: {id(effect): place}."""
    global _glow
    _glow = 0.3 / 2 ** scene.view_settings.exposure
    stage = Stage(acts, top_of, distance, spec, frames, fps)
    small, spots = spec.get("setting") not in OPEN_SKY, {}
    big = [e for e in happenings if e["effect"] in ("object", "picture") or (e["effect"] == "rainbow" and small)]
    for e in happenings:
        if e["effect"] not in MAKERS:
            raise ValueError(f"unknown effect {e['effect']!r}; known: {', '.join(MAKERS)}")
        # how many share the room above the heads while this one is there
        crowd = sum(b["first"] < e["last"] and b["last"] > e["first"] for b in big)
        taken = len(stage.taken)
        MAKERS[e["effect"]](e, stage, max(1, crowd))
        if len(stage.taken) > taken:
            spots[id(e)] = stage.taken[-1][3]
        elif e["effect"] == "rainbow":
            spots[id(e)] = Vector((0, 2.5, stage.top(2.5)))
        elif e["effect"] in ("light-beam", "arrow") and stage.latest(e) and e.get("on") not in acts:
            spots[id(e)] = stage.latest(e)[0]
        print(f"effect {e['effect']} {e.get('show') or ''} frames {e['first']}-{e['last']}")
    scene.frame_set(1)
    return spots
