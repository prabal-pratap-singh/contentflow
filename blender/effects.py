"""
What happens in a scene besides the actions of the characters: a rainbow, a light beam, sparkles, an arrow, a
question mark, an object that grows in the air, a floating picture, the weather (weather.py) and big events such as
an explosion or a tornado (events.py).

    effects = [{"effect": "object", "show": "raindrop", "start": 1.2, "end": 4.0, "on": "center"}, …]

The names must match src/policies/effects.ts. Everything is placed inside the view of the wide shot that is
closest to the actors, so it's seen whatever the camera does, and faces the camera (-Y). The objects themselves
are in objects.py; what everything is made with is in fxkit.py.
"""
import math
import random

import bpy
import numpy as np
from mathutils import Vector

import acting
import events
import giantsun
import giants
import fxkit as kit
import sets
import shots
import weather
from objects import SHAPES  # noqa: F401 (interact.py uses them too)

POP = 0.45  # seconds in which something appears
GROW = 1.1  # seconds in which a beam or a rainbow crosses the picture
OPEN_SKY = ("meadow", "riverbank", "lake", "ocean", "beach", "sky", "desert", "snow", "farm", "park", "alien-planet", "cliff")
OVERHEAD = ("object", "picture", "light-beam", "rainbow", "question-mark", "arrow", "lightning", "shooting-star",
            "explosion", "fireworks", "volcano", "meteor", "tornado", "aurora", "portal", "sun-rays", "giant-sun")  # not in the picture in a near shot
AROUND = ("sparkles", "light-beam", "arrow", "question-mark", "electricity", "smoke-puff", "splash", "sound-waves")  # go with who they belong to, also far away
SLOTS = {"left": -1, "center": 0, "right": 1}
WONDERS = 3.5  # seconds that a question mark stays
YELLOW = ("kitchen", "bedroom", "desert", "beach", "farm")  # behind it: there it has another colour
DEPTH = 1.6  # just behind the actors, who stand at y = 1


def timed(wanted, frames, fps):
    """The effects with the frames they start and end on."""
    out = []
    for e in wanted or []:
        first = min(max(1, round(e.get("start", 0) * fps) + 1), frames)
        if e.get("already"):
            first = -round(4 * fps)  # long enough ago to be complete
        last = frames if e.get("end") is None else min(frames, round(e["end"] * fps))
        out.append({**e, "first": first, "last": max(first, last)})
    for e in out:
        if e["effect"] == "question-mark" and e.get("end") is None:  # it goes when the answer comes, and doesn't hang there for long
            answers = [o["first"] for o in out if o["effect"] in ("object", "picture") and o["first"] > e["first"]]
            last = min([e["first"] + WONDERS * fps, *(max(a, e["first"] + 1.5 * fps) for a in answers)])
            if frames - last > 0.8 * fps:
                e["last"] = round(last)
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


def seen_by_itself(o):
    """Whether it already has its times."""
    data = o.animation_data
    return bool(data and data.action and any(c.data_path == "hide_render" for c in data.action.fcurves))


def place(root, e, frames, fps, spot, size, lift=0.05, swing=0.0, follow=None, bounce=False, flip=False):
    """Lets something appear at a spot and float there, swinging a bit; `follow(f)` moves it along. It can `bounce`
    instead of floating, and `flip` around when it appears."""
    t = np.arange(frames) / fps
    path = np.array([follow(f) for f in range(1, frames + 1)]) if follow else np.zeros((frames, 3))
    shown = presence(e, frames, fps) * size
    since = np.maximum(kit.since(), 0)
    turn = swing * np.sin(since * 1.3)
    if flip:
        turn = turn - 1.5 * math.pi * np.exp(-since * 5) * np.cos(since * 3)
    up = lift * np.sin(t * 2.2)
    flat_, tall = np.ones(frames), np.ones(frames)
    if bounce:  # quick at the bottom and slow at the top, and it gives way when it lands
        wave = np.abs(np.sin(since * 4.2))
        up = lift * (2 * wave - 1)
        press = np.clip(1 - wave / 0.35, 0, 1) ** 2
        flat_, tall = 1 + 0.12 * press, 1 - 0.16 * press
    curves(root, frames, {
        ("location", 0): spot[0] + path[:, 0],
        ("location", 1): spot[1] + path[:, 1],
        ("location", 2): spot[2] + path[:, 2] + up,
        ("rotation_euler", 2): turn,
        **{("scale", k): np.maximum(shown * (tall if k == 2 else flat_), 1e-4) for k in range(3)},
    })
    hide_outside(root, e, frames)


def burst(e, centre, radius, color="#ffe9a0"):
    """What a thing looks like in the moment in which it appears: a ring of light and sparks that fly off."""
    if e.get("already"):
        return
    start = (e["first"] - 1) / kit.fps
    age = np.clip((kit.seconds() - start) / 0.55, 0, 1)
    age[kit.seconds() < start] = 1

    def ring(k):
        u, v = k.uv()
        r, a = (u * u + v * v).sqrt(), k.track(age)
        return color, (k.smooth(0.0, 0.2, 0.2 - abs(r - (0.25 + 0.6 * a))) * (1 - a) * 0.8 + (1 - r).clip() ** 2 * (1 - a) ** 2 * 0.7).clip(), 2.0
    kit.quad("burst", kit.sprite("burst", ring), radius * 1.9, radius * 1.9, centre + Vector((0, 0.45, 0)))
    piece = kit.quad("spark", kit.flare("spark", color, 4.0))

    def fly(k):
        t = ((k.time() - start) / k.dice(0.5, 1.0)).clip()
        way, far = k.dice(0, math.tau), radius * (0.6 + k.dice(0.5, 1.0) * (1 - (1 - t) ** 3))
        return {"at": k.vec(centre.x + way.cos() * far, centre.y - 0.25, centre.z + way.sin() * far - 0.25 * radius * t * t), "size": radius * k.dice(0.1, 0.24) * (1 - t) * (t > 0.0)}
    kit.swarm("sparks", piece, 22, fly)


# ---- the effects ------------------------------------------------------------------
class Stage:
    """Where there is room in the picture."""

    def __init__(self, acts, top_of, distance, spec, frames, fps):
        self.acts, self.top_of, self.spec = acts, top_of, spec
        self.frames, self.fps, self.distance = frames, fps, distance
        self.look = None  # where to look for what was made last, when it isn't one of `taken`
        self.flash = None  # how much lightning there is in every frame
        self.taken = []  # (slot, first, last, centre, radius)

    def half_width(self, y):
        return shots.HALF_CROP * (self.distance + y - shots.AIM.y)

    def top(self, y):
        """The highest point to use at a depth, clear of what the apps show at the top of the screen."""
        return shots.AIM.z + shots.HALF_VIEW * (self.distance + y - shots.AIM.y) * 0.8

    def heads(self, e):
        return max((self.top_of(a, max(1, e["first"]), e["last"]) for a in self.acts.values()), default=0.0)

    def around(self, act, first):
        """(the middle of somebody before all steps, half the width, half the height)."""
        if isinstance(act, giants.OnStage):
            middle, wide, high = act.around(first)
            return middle - act.walked(first), wide, high
        top = self.top_of(act, first, first)
        return Vector((act.home.x, act.home.y, top / 2 + 0.1)), 0.35 * top + 0.15, top / 2 + 0.1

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
    root = kit.grouped(e["show"], SHAPES[e["show"]])
    place(root, e, stage.frames, stage.fps, centre, radius, swing=0.35)
    burst(e, centre, radius)


def picture(e, stage, crowd):
    centre, radius = stage.overhead(e, crowd)
    show, label = e.get("show"), e.get("label")

    def make():
        sets.boxes("card_frame", [((0, 0.06, 0), (1.9, 0.1, 1.9))], kit.paint("frame", "#2f6fed"))
        sets.boxes("card", [((0, 0, 0), (1.7, 0.08, 1.7))], kit.paint("card", "#fffdf5", rough=0.8))
        if show:
            inner = kit.grouped("card_object", SHAPES[show])
            size = 0.52 if label else 0.7
            inner.scale = (size, size * 0.5, size)
            inner.location = (0, -0.3, 0.24 if label else 0)
        if label:
            ink = sets.material("fx_ink", "#1f2937", rough=0.8)
            kit.text("card_label", label, ink, 0.5 if show else 0.9, (0, -0.1, -0.56 if show else 0), 0.02, width=1.45)

    place(kit.grouped("picture", make), e, stage.frames, stage.fps, centre, radius, swing=0.12, flip=True)
    burst(e, centre, radius, "#dfeaff")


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
    color = "#7a3cff" if stage.spec.get("setting") in YELLOW else "#ffcf33"
    root = kit.grouped("question", lambda: kit.text("question", "?", kit.paint("question", color, glow=2), 2.6, thick=0.16))
    e = {**e, "on": e.get("on") if e.get("on") in stage.acts else next(iter(stage.acts), None)}
    found = above(e, stage, 1.35)
    if found:
        spot, follow, size = found
        place(root, e, stage.frames, stage.fps, spot, size * 1.15, swing=0.5, follow=follow, flip=True)
    else:
        centre, radius = stage.overhead(e, crowd)
        place(root, e, stage.frames, stage.fps, centre, radius, swing=0.5, flip=True)


def arrow(e, stage, crowd):
    down = [(0, -1), (0.72, -0.15), (0.28, -0.15), (0.28, 1), (-0.28, 1), (-0.28, -0.15), (-0.72, -0.15)]
    root = kit.grouped("arrow", lambda: kit.flat("arrow", down, kit.paint("arrow", "#ff4d3d", glow=1.5), 0.3))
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
    place(root, e, stage.frames, stage.fps, spot, size, lift=0.26 * size, follow=follow, bounce=True)


def sparkles(e, stage, crowd):
    """Points of light that flash and rise around somebody, around the object that is there, or around everybody."""
    act, target = stage.acts.get(e.get("on")), stage.latest(e)
    follow = lambda f: Vector()
    if act:
        centre, wide, high = stage.around(act, max(1, e["first"]))
        follow = act.walked
    elif target:
        centre, wide, high = target[0], target[1] * 1.25, target[1] * 1.2
    else:
        wide, high = stage.half_width(1.0) * 0.8, stage.heads(e) / 2 + 0.3
        centre = Vector((0, 1, high))
    size = 0.1 * stage.half_width(1.0) + 0.05
    low = 0.06 if not isinstance(act, giants.OnStage) else -9.0

    def star(k):
        u, v = k.uv()
        r = (u * u + v * v).sqrt()
        beams = ((1 - abs(u) * 12).clip() * (1 - abs(v)).clip() ** 2).max((1 - abs(v) * 12).clip() * (1 - abs(u)).clip() ** 2)
        light = (1 - r * 3.2).clip() ** 1.5 + beams + (1 - r).clip() ** 3 * 0.4
        return k.mix((1 - r * 2.5).clip(), k.ramp(k.own(), (0.0, "#ffb52e"), (0.5, "#ffe38a"), (1.0, "#fff6dd")), "#ffffff"), light.clip(), 3.5
    spark = kit.quad("sparkle", kit.sprite("sparkle", star))

    def shine(k):
        t = k.time()
        beat = t * k.dice(0.55, 1.1) + k.dice()
        again, age, n = beat.floor(), beat % 1.0, k.number()
        around = k.dice_of(n, again) * math.tau  # every time in another place
        far = k.dice_of(n, again) ** 0.5 * 0.5 + 0.62
        flash = (age * math.pi).sin() ** 2 * (0.75 + 0.25 * (t * 23 + n).sin())
        at = k.vec(around.cos() * far * wide, -0.2 - 0.3 * k.dice(), (around.sin() * far * high + 0.16 * age).max(low - centre.z))
        return {"at": at, "size": (0.25 + 0.75 * k.dice() ** 3) * size * flash * k.track(kit.rising(e, 0.35, 0.4)), "turn": k.vec(0.0, 0.3 * (age - 0.5), 0.0)}
    holder = kit.swarm("sparkles", spark, 46, shine)
    path = np.array([follow(f) for f in range(1, stage.frames + 1)])
    kit.move(holder, at=[centre[k] + path[:, k] for k in range(3)])


def ribbon(name, points, mat):
    """A strip from pairs of points [(one side, other side), …]; on it u runs along (-1…1) and v across."""
    flat_points = [tuple(p) for pair in points for p in pair]
    uvs = [(2 * i / (len(points) - 1) - 1, side) for i in range(len(points)) for side in (-1, 1)]
    faces = [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(len(points) - 1)]
    return kit.solid(name, flat_points, faces, mat, uvs=uvs)


# the colours as white light falls apart: without hard borders
SPECTRUM = ((0.0, "#ff2a2a"), (0.17, "#ff8a1f"), (0.33, "#ffe62e"), (0.5, "#35d455"), (0.68, "#2aa8ff"), (0.84, "#3a55ff"), (1.0, "#9a3cf0"))


def progress(e, delay, seconds):
    """How far something has come in every frame, 0–1 and a bit more, and how much of it is there at the end."""
    f = np.arange(1, kit.frames + 1)
    t = np.clip(((f - e["first"]) / kit.fps - delay) / seconds, 0, 1)
    gone = np.clip((e["last"] - f) / (0.35 * kit.fps), 0, 1) if e["last"] < kit.frames else np.ones(kit.frames)
    return 1.15 * t * t * (3 - 2 * t), gone


def light_beam(e, stage, crowd):
    """From the upper left onto the object that is there, and out of it as a fan of colours; or onto somebody."""
    act = stage.acts.get(e.get("on"))
    if act:
        first = max(1, e["first"])
        if isinstance(act, giants.OnStage):
            centre, radius = act.chest(first)
        else:
            centre, _, radius = stage.around(act, first)
            centre += act.walked(first) + Vector((0, 0, 0.35 * radius))
    else:
        centre, radius = stage.latest(e) or stage.overhead(e, crowd)
    half = stage.half_width(DEPTH)
    y = centre.y + 0.05  # through the middle of the object
    hit = Vector((centre.x, y, centre.z))
    start = Vector((-half * 1.3, y, min(stage.top(DEPTH) * 1.05, centre.z + 0.5 * (centre.x + 1.3 * half))))
    thick = max(0.1, 0.34 * radius)

    def beam(name, a, b, delay, seconds, much, soft=0.0):
        """`soft`: over this part it fades out at its end."""
        come, gone = progress(e, delay, seconds)
        if isinstance(act, giants.OnStage):
            gone = gone * (np.broadcast_to(stage.near, kit.frames) < 2)  # from near it would be right across its face
        across = Vector(((b - a).z, 0, -(b - a).x)).normalized() * thick
        long = (b - a).length

        def draw(k):
            u, v = k.uv()
            along = (u + 1) * 0.5
            side = abs(v)
            # fine dust in the light makes streaks that drift along it
            dust = k.noise(k.vec(along * long * 0.5 - k.clock() * 0.25, v * 3.5, 0.0), 1.6, 3)
            body = (1 - side).clip() ** 1.6 * (0.5 + 0.7 * dust) + (1 - side * 3.4).clip() * 0.7
            return k.mix((1 - side * 2).clip(), "#ffe7a8", "#fffef4"), (body * much * k.smooth(0.0, 0.12, k.track(come) - along) * (k.smooth(0.0, soft, 1 - along) if soft else 1.0) * k.track(gone)).clip(), 2.6
        kit.solid(name, [tuple(p) for p in (a - across, b - across, b + across, a + across)], [(0, 1, 2, 3)], kit.sprite(name, draw), uvs=[(-1, -1), (1, -1), (1, 1), (-1, 1)])
        mote = kit.sphere("mote", 1, kit.sprite("mote", lambda k: ("#fffbe0", 1.0, 5.0)), 6)

        def float_(k):
            t = k.time()
            s, w = (k.dice() + t * k.dice(0.01, 0.05)) % 1.0, k.dice(-0.75, 0.75) + (t * k.dice(0.4, 1.2) + k.dice(0, 6)).sin() * 0.12
            blink = (t * k.dice(1.5, 4) + k.dice(0, 6)).sin().max(0.0)
            return {"at": k.vec(a.x + (b.x - a.x) * s + across.x * w, y - 0.1, a.z + (b.z - a.z) * s + across.z * w), "size": 0.011 * k.dice(0.5, 1.4) * blink * (s < k.track(np.clip(come, 0, 1) * gone))}
        kit.swarm(f"{name}_motes", mote, 46, float_)

    if act or not e.get("split"):
        beam("beam", start, hit + (hit - start) * (0.0 if act else 0.9), 0, GROW * 0.8, 0.8, 0.12 if act else 0.4)
        if act:  # a glow behind them
            come, gone = progress(e, GROW * 0.5, GROW * 0.5)
            kit.halo("beam_hit", "#fff3c4", radius * 1.5, 1.4, 0.6, at=hit + Vector((0, 0.4 + 0.3 * radius, 0)), pulse=np.clip(come, 0, 1) * gone)
        return
    beam("beam", start, hit, 0, GROW * 0.5, 0.85)
    come, gone = progress(e, GROW * 0.45, GROW * 0.8)
    first_angle, last_angle = math.radians(7), math.radians(-44)

    def colours(k):
        u, v = k.uv()  # u turns from red to violet, v goes outwards
        across, out = (u + 1) * 0.5, (v + 1) * 0.5
        edge = k.smooth(0.0, 0.08, across) * k.smooth(0.0, 0.08, 1 - across)
        dust = k.noise(k.vec(across * 7, out * 1.5 - k.clock() * 0.2, 3.0), 1.5, 3)
        return k.ramp(across, *((0.06 + 0.88 * p, c) for p, c in SPECTRUM)), (edge * (0.85 + 0.2 * dust) * (1 - 0.35 * out) * k.smooth(0.0, 0.15, k.track(come) - out) * k.track(gone)).clip(), 1.7
    points = []
    for i in range(41):
        angle = first_angle + (last_angle - first_angle) * i / 40
        way = Vector((math.cos(angle), 0, math.sin(angle)))
        points.append((hit + way * 0.02, hit + way * ((half * 1.5 - centre.x) / way.x)))
    ribbon("fan", points, kit.sprite("fan", colours))
    kit.halo("beam_hit", "#fffbe0", radius * 0.9, 3.0, 0.9, at=hit + Vector((0, -0.75 * radius, 0)), pulse=np.clip(come * 1.4, 0, 1) * gone * (0.85 + 0.15 * np.sin(kit.seconds() * 9)))


def rainbow(e, stage, crowd):
    for o in [o for o in bpy.data.objects if o.name.split(".")[0] == "rainbow"]:
        bpy.data.objects.remove(o)  # the sky has one of its own, which would be there before its word
    sky = stage.spec.get("setting") in OPEN_SKY
    if sky:
        y = 60.0
        half = stage.half_width(y)
        apex = shots.AIM.z + shots.HALF_VIEW * (stage.distance + y) * 0.74
        radius, centre, much = half * 1.12, Vector((0, y, 0)), 0.78
        centre.z = apex - radius
        band = radius * 0.25
    else:
        centre, size = stage.overhead(e, crowd)
        radius, much, band = size * 1.1, 0.95, size * 0.5
        centre = centre - Vector((0, 0, 0.5 * radius))
    come, gone = progress(e, 0, GROW * 1.5)
    light = 1.25 if not sky else 0.35 + 0.95 * weather.daylight(stage)

    def bow(name, outer, wide, cover, turned=False):
        def draw(k):
            u, v = k.uv()
            out = (1 - v) * 0.5 if not turned else (v + 1) * 0.5  # 0 where it's red
            edge = k.smooth(0.0, 0.2, out) * k.smooth(0.0, 0.3, 1 - out)
            air = 0.8 + 0.4 * k.noise(k.vec(u * 3, v * 0.3, 0.0), 1.2, 2, k.clock() * 0.15)
            feet = k.smooth(0.0, 0.14, 1 - abs(u)) if sky else 1.0
            return k.ramp(out, *((0.1 + 0.78 * p, c) for p, c in SPECTRUM)), (edge * air * cover * feet * k.smooth(0.0, 0.12, k.track(come) - (u + 1) * 0.5) * k.track(gone)).clip(), light
        points = []
        for i in range(97):
            a = math.pi * i / 96
            way = Vector((-math.cos(a), 0, math.sin(a)))
            points.append((centre + way * (outer - wide), centre + way * outer))
        ribbon(name, points, kit.sprite(name, draw))
    bow("rainbow_arc", radius, band, much)
    if sky:  # a real one has a fainter one around it, with the colours the other way round
        bow("rainbow_second", radius * 1.36, band * 1.2, much * 0.22, turned=True)
        return


MAKERS = {
    "rainbow": rainbow, "light-beam": light_beam, "sparkles": sparkles, "arrow": arrow, "question-mark": question_mark,
    "object": grow_object, "picture": picture, **weather.MAKERS, **events.MAKERS,
    "giant-sun": giantsun.notice,
}
NOT_IN = {**weather.NOT_IN, **events.NOT_IN, "giant-sun": giantsun.NOT_IN}


def build(happenings, acts, top_of, distance, spec, frames, fps, scene, near=0.0):
    """Makes them all. `near`: 1 in the frames of near shots, 2 in those of a giant. Returns where to look for the ones that are worth a
    look: {id(effect): place}."""
    stage = Stage(acts, top_of, distance, spec, frames, fps)
    stage.near = near
    small, spots = spec.get("setting") not in OPEN_SKY, {}
    big = [e for e in happenings if e["effect"] in ("object", "picture") or (e["effect"] == "rainbow" and small)]
    if big:  # the lamp of a room hangs where they are
        for o in scene.objects:
            if o.name.startswith("Home_CeilingLamp"):
                o.hide_render = True
    for e in happenings:
        if e["effect"] not in MAKERS:
            raise ValueError(f"unknown effect {e['effect']!r}; known: {', '.join(MAKERS)}")
        # how many share the room above the heads while this one is there
        crowd = sum(b["first"] < e["last"] and b["last"] > e["first"] for b in big)
        if stage.spec.get("setting") in NOT_IN.get(e["effect"], ()):
            print(f"no {e['effect']} here")
            continue
        if e["effect"] == "light-beam" and e.get("on") not in acts and not stage.latest(e) and acts:
            e["on"] = next(iter(acts))  # there is nothing else to shine on
        taken, before = len(stage.taken), set(bpy.data.objects)
        kit.first, stage.look = e["first"], None
        MAKERS[e["effect"]](e, stage, max(1, crowd))
        for o in [o for o in bpy.data.objects if o not in before and o.location.z > -50]:
            o.visible_shadow = False
            if o.parent is None and not seen_by_itself(o):
                hide_outside(o, e, frames)
        who = acts.get(e.get("on"))
        if isinstance(who, giants.OnStage) and e["effect"] in AROUND:
            who.far([o for o in bpy.data.objects if o not in before and o.parent is None and o.location.z > -50], max(1, e["first"]), ground=e["effect"] == "splash")
        if len(stage.taken) > taken:
            spots[id(e)] = stage.taken[-1][3]
        elif stage.look:
            spots[id(e)] = stage.look
        elif e["effect"] == "rainbow":
            spots[id(e)] = Vector((0, 2.5, stage.top(2.5)))
        elif e["effect"] in ("light-beam", "arrow") and stage.latest(e) and e.get("on") not in acts:
            spots[id(e)] = stage.latest(e)[0]
        print(f"effect {e['effect']} {e.get('show') or ''} frames {e['first']}-{e['last']}")
    kit.light_up(scene, stage.flash)
    scene.frame_set(1)
    return spots
