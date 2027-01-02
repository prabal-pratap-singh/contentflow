"""
Effects that fill the scene instead of floating in it: rain, snow, lightning, blown leaves, fog, a fire, bubbles,
confetti, fireflies, a shooting star. Each is called by effects.build as maker(effect, stage, crowd).

Everything loops by a formula (fxkit.swarm), starts and ends softly, and changes the light of the set when it
would in reality: under rain the sky is grey, and lightning lights up the whole place.
"""
import math
import random

import bpy
import numpy as np
from mathutils import Vector

import fxkit as kit
import objects
import sets

ROOFED = ("underwater", "cave", "indoor-room", "kitchen", "bedroom", "office", "space", "spaceship")
WET = ("underwater",)
TWO_PI = math.tau


def daylight(stage):
    """How bright something white looks there."""
    if stage.spec.get("setting") in ROOFED:
        return 0.7
    return {"day": 0.95, "sunset": 0.65, "night": 0.14}.get(stage.spec.get("timeOfDay"), 0.95)


def gloom(e, stage, dark, grey, seconds=1.2):
    """Makes the set darker and greyer while an effect is there."""
    there = kit.rising(e, seconds, seconds)
    if stage.spec.get("timeOfDay") == "night":  # it can't get much darker
        dark = 1 - (1 - dark) * 0.35
    kit.weather(1 - (1 - dark) * there, grey * there)


def seen(k, e, come=1.0, go=1.0):
    """1 for a part of a swarm that is there: more and more of them come, and go."""
    return k.dice(0.001, 1.0) < k.track(kit.rising(e, come, go))


def veil(name, stage, e, color, much, depths):
    """Thin mist between the actors and what is far away."""
    there = kit.rising(e, 1.5, 1.5)
    light = daylight(stage)
    for n, y in enumerate(depths):
        def draw(k):
            u, v = k.uv()
            spots = k.noise(k.vec(u * 1.6 + n * 3 + k.clock() * 0.05, v * 1.2, 0.0), 1.3, 3)
            return color, k.track(there) * much * (0.6 + 0.8 * spots) * (1 - k.smooth(0.45, 1.0, abs(v))), light * 0.8
        wide = stage.half_width(y) * 1.4
        kit.quad(name, kit.sprite(name, draw), wide, wide * 1.2, (0, y, wide * 0.35))


# ---- what falls ---------------------------------------------------------------------
def rain(e, stage, crowd):
    far, light = stage.distance, daylight(stage)
    near, high = 2.2 - far * 0.55, 9.0
    gloom(e, stage, 0.5, 0.8)
    veil("rain_veil", stage, e, "#b9c4d2", 0.2, (7.0, 15.0))
    shine = 0.45 + 0.55 * light
    if kit.blocky():
        streak = sets.cube("fx_rain_drop", (0, 0, 0), (0.03, 0.03, 0.17), kit.paint("rain", "#9fc9f5", glow=1.5))
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    else:
        def line(k):
            u, v = k.uv()
            return "#dcebfa", (1 - abs(u)) * k.smooth(-1.0, 0.4, -v) * k.smooth(-1.0, -0.8, v) * 0.55, shine
        streak = kit.quad("rain_streak", kit.sprite("rain_streak", line), 0.0085, 0.26)

    def falling(k):
        t = k.time()
        speed = k.dice(9.5, 12.5)
        z = high - (k.dice(0, high) + speed * t) % high
        return {"at": k.vec(k.dice(-7, 7) + 0.07 * z, k.dice(near, 13), z), "size": k.dice(0.7, 1.25) * seen(k, e), "turn": k.vec(0.0, 0.07, 0.0)}
    kit.swarm("rain", streak, 1700, falling)

    # where the drops hit the ground: a ring that gets wider, and a few small drops that jump up
    def cycle(k, count):
        t = k.time()
        beat = t * k.dice(1.9, 2.7) + k.dice(0, 1)
        again = beat.floor()
        x = -4.2 + 8.4 * k.dice_of((k.number() / count).floor(), again)
        y = -4.5 + 11.5 * k.dice_of((k.number() / count).floor() + 0.5, again)
        return x, y, beat % 1.0

    if not kit.blocky():
        def ripple(k):
            u, v = k.uv()
            r, age = (u * u + v * v).sqrt(), k.told("age")
            return "#eef6ff", k.smooth(0.0, 0.22, 0.22 - abs(r - 0.75)) * (1 - age) * 0.55, shine
        ring = kit.solid("ripple", [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [(0, 1, 2, 3)], kit.sprite("ripple", ripple), uvs=[(-1, -1), (1, -1), (1, 1), (-1, 1)])

        def rings(k):
            x, y, age = cycle(k, 1)
            return {"at": k.vec(x, y, 0.025), "size": (0.03 + 0.13 * age) * seen(k, e), "tell": {"age": age}}
        kit.swarm("ripples", ring, 260, rings)
    if not kit.blocky():
        bead = kit.sphere("splash", 1, kit.sprite("splash", lambda k: ("#eef6ff", 0.75, shine)), 6)
    else:
        bead = sets.cube("fx_splash", (0, 0, 0), (1.6, 1.6, 1.6), kit.paint("splash", "#9fc9f5", glow=1.5))
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

    def crowns(k):
        # every drop on its own: a small jump, again and again in another place
        t = k.time()
        beat = t * k.dice(2.2, 3.2) + k.dice(0, 1)
        again, age, n = beat.floor(), beat % 1.0, k.number()
        up = (age * 1.6).min(1.0)
        x = -4.2 + 8.4 * k.dice_of(n, again)
        y = -4.5 + 11.5 * k.dice_of(n, again)
        aside = k.dice_of(n, again) - 0.5
        return {"at": k.vec(x + aside * up * 0.16, y, 0.02 + 0.4 * up * (1 - up) * (0.5 + k.dice())), "size": 0.011 * k.dice(0.6, 1.3) * (up < 0.99) * seen(k, e)}
    kit.swarm("splashes", bead, 420, crowns)


def snow(e, stage, crowd):
    light = daylight(stage)
    gloom(e, stage, 0.82, 0.55)
    veil("snow_veil", stage, e, "#dfe7f2", 0.16, (9.0, 16.0))
    near, high = 2.6 - stage.distance * 0.6, 8.0
    white = 0.35 + 0.75 * light
    if kit.blocky():
        flake = sets.cube("fx_flake", (0, 0, 0), (1.7, 1.7, 1.7), kit.paint("flake", "#ffffff", glow=2))
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    else:
        flake = kit.sphere("flake", 1, kit.sprite("flake", lambda k: ("#f7fbff", (1 - k.rim()).max(0.0) ** 0.7 * 0.95, white)), 8)

    def falling(k):
        t = k.time()
        speed, phase = k.dice(0.7, 1.4), k.dice(0, 6.3)
        z = high - (k.dice(0, high) + speed * t) % high
        sway = (t * k.dice(0.8, 1.8) + phase).sin() * k.dice(0.08, 0.3)
        return {"at": k.vec(k.dice(-7, 7) + sway + 0.25 * z, k.dice(near, 13) + 0.5 * sway, z), "size": k.dice(0.1, 1.0) ** 2 * 0.03 * seen(k, e)}
    kit.swarm("snow", flake, 2600, falling)


def leaves(e, stage, crowd):
    """Wind that carries leaves across the picture."""
    colors = ((0.0, "#4f9a2e"), (0.3, "#9fbf3a"), (0.55, "#f0b429"), (0.78, "#e5701e"), (1.0, "#b8331c"))

    def tint(k):
        color = k.ramp(k.own(), *colors)
        return {"Base Color": color, "Emission Color": color, "Emission Strength": 0.12 * daylight(stage) * kit.bright}
    mat = kit.surface("blown_leaf", tint, roughness=0.5)
    if kit.blocky():
        piece = sets.cube("fx_blown_leaf", (0, 0, 0), (1.3, 0.3, 1.3), mat)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    else:
        rows = [(0.0, -1.0), (0.42, -0.6), (0.56, -0.1), (0.4, 0.45), (0.0, 1.0)]
        points = [(s * w, -0.45 * w + 0.25 * z * z, z) for w, z in rows for s in (-1, 0, 1)]
        faces = [(3 * r + c, 3 * r + c + 1, 3 * r + c + 4, 3 * r + c + 3) for r in range(4) for c in (0, 1)]
        piece = kit.solid("blown_leaf", points, faces, mat)

    def blown(k):
        t = k.time()
        pace, phase = k.dice(1.3, 2.8), k.dice(0, 6.3)
        gust = (t * 1.1).sin() * 0.5
        x = -7 + (k.dice(0, 14) + pace * t + gust) % 14
        wave = (t * k.dice(1.2, 2.4) + phase).sin()
        z = (k.dice(0.0, 1.0) ** 1.4 * 4.6 + 0.35 * wave + 0.15).max(0.05)
        return {"at": k.vec(x, k.dice(-2.5, 8), z), "size": k.dice(0.05, 0.1) * seen(k, e), "turn": k.vec(phase + t * k.dice(2, 5), wave, phase + t * k.dice(1, 4))}
    kit.swarm("leaves", piece, 110, blown)


# ---- in the sky ------------------------------------------------------------------------
DARKENS = 0.3  # seconds before the first strike


def strikes(e, seed):
    """The moments at which it strikes while the effect lasts, and how bright each is in every frame."""
    rng, t, at = random.Random(seed), kit.seconds(), max(0.0, (e["first"] - 1) / kit.fps) + DARKENS
    last, out = e["last"] / kit.fps, []
    while at < last - 0.15 and len(out) < 12:
        x = t - at
        once = lambda d, fall: np.where(x >= d - 1e-6, np.exp(-np.maximum(x - d, 0) / fall), 0)
        out.append(np.clip(np.maximum.reduce([once(0, 0.05), 0.75 * once(0.11, 0.05), once(0.19, 0.13)]), 0, 1))
        at += rng.uniform(1.5, 2.7)
    return out


def lightning(e, stage, crowd):
    gloom(e, stage, 0.34, 0.75, DARKENS)
    y = 26.0 if stage.spec.get("setting") != "city-street" else 20.0
    half, top = stage.half_width(y), stage.top(y) * 1.3
    stage.look = Vector((0, 2.5, stage.top(2.5)))
    rng = random.Random(f"{stage.spec.get('sceneId')}{e['first']}")
    flash = np.zeros(kit.frames)
    for n, glow in enumerate(strikes(e, str(e["first"]))):
        flash = np.maximum(flash, glow)
        side = 1 if (n + (e.get("on") == "left")) % 2 == 0 else -1
        x = side * half * rng.uniform(0.3, 0.7)
        paths = objects.bolt(rng, (x, 0, top), (x - side * rng.uniform(0, 0.3) * half, 0, 1.0), 6)
        size = half * 0.013
        for name, color, cover, strength, thick in (("strike", "#ffffff", 1.0, 7.0, size), ("strike_glow", "#7484ff", 0.7, 3.0, size * 7)):
            def draw(k):
                fall = 1.0 if name == "strike" else (1 - k.rim()).max(0.0) ** 1.5
                return color, k.track(np.clip(glow * 1.3, 0, 1)) * cover * fall, strength
            kit.lines(name, paths, kit.sprite(name, draw), thick, 2).location.y = y + (0 if name == "strike" else 0.6)
        kit.halo("strike_halo", "#a9b6ff", half * 0.9, 1.6, 0.6, at=(x, y + 1, top * 0.85), pulse=glow)
    stage.flash = flash


def shooting_star(e, stage, crowd):
    y = 40.0
    half, top = stage.half_width(y), stage.top(y)
    stage.look = Vector((0, 2.5, stage.top(2.5)))
    start = max(0.0, (e["first"] - 1) / kit.fps)
    t = kit.seconds()
    for n, (delay, size, x, z, slope) in enumerate(((0.0, 1.0, 1.0, 1.05, -0.34), (1.9, 0.5, 0.1, 1.1, -0.45), (3.3, 0.6, 1.1, 0.95, -0.3), (5.6, 0.5, 0.5, 1.1, -0.4))):
        p = np.clip((t - start - delay) / (1.15 - 0.3 * (1 - size)), 0, 1)
        shown = np.where((p > 0) & (p < 1), np.sin(np.pi * p) ** 0.6, 0)
        if not shown.any():
            continue

        def tail(k):
            u, v = k.uv()
            along = (u + 1) * 0.5  # 0 at the end of the tail, 1 at the head
            thin = (1 - abs(v) / (0.06 + 0.94 * along)).clip()
            head = (1 - ((1 - along) * 14)).clip() * (1 - abs(v) * 0.8).clip()
            return k.mix(along, "#7fb2ff", "#fffdf0"), (thin ** 1.5 * along ** 2.2 + head).clip() * k.track(shown), 4.0
        way = Vector((-1, 0, slope)).normalized()
        o = kit.quad("shooting_star", kit.sprite("shooting_star", tail), half * 0.42 * size, half * 0.022 * size)
        far = half * 1.9 * size
        kit.move(o, at=(half * x + way.x * far * p, np.full_like(t, y), top * z + way.z * far * p), spin=np.full_like(t, math.atan2(-way.z, way.x)))


# ---- near the actors ---------------------------------------------------------------------
def fog(e, stage, crowd):
    """Mist that creeps over the ground."""
    there, light = kit.rising(e, 2.0, 2.0), daylight(stage)
    gloom(e, stage, 0.85, 0.5, 2.0)
    for n, y in enumerate((-1.6, -0.4, 0.75, 1.7, 2.6, 3.8, 5.4, 7.6, 10.5, 15.0)):
        wide, high = stage.half_width(y) * 1.5, 0.75 + 0.17 * max(0, y)

        def draw(k):
            u, v = k.uv()
            t = k.clock()
            x = u * wide / high
            swirl = k.noise(k.vec(x * 0.9 - t * (0.16 + 0.03 * (n % 3)) * (1 if n % 2 else -1), v * 0.8, n * 5.0), 0.9, 5, t * 0.12, 0.55)
            up = (v + 1) * 0.5  # 0 on the ground: it has to fade there, or the ground cuts it off in a line
            shape = k.smooth(0.0, 0.34, up) * (1 - k.smooth(0.3, 1.0, up + (swirl - 0.5) * 0.9))
            return "#e6ecf4", (k.smooth(0.25, 0.7, swirl) * shape * (0.3 if y < 1 else 0.55) * k.track(there)).clip(), light * 0.92
        kit.quad("fog", kit.sprite("fog", draw), wide, high, (0, y, high))


def gap(stage, wanted, y):
    """Where there is room between the actors, as near as possible to where it is wanted."""
    half = stage.half_width(y)
    taken = [a.home.x * (half / stage.half_width(a.home.y)) for a in stage.acts.values()]
    places = [half * k / 10 for k in range(-8, 9)]
    return min(places, key=lambda x: abs(x - wanted) + 3 * max(0.0, 0.75 - min((abs(x - t) for t in taken), default=1.0)))


def fire(e, stage, crowd):
    """A camp fire on the ground, behind or beside the actors."""
    slot = stage.slot(e, crowd)
    y = 2.3
    size = min(0.75, max(0.45, 0.42 * stage.heads(e)))
    spot = Vector((gap(stage, slot * stage.half_width(y) * 0.6, y), y, 0))
    there = kit.rising(e, 0.9, 0.9)
    stage.look = spot + Vector((0, 0, 0.8 * size))

    def make():
        bark = kit.surface("bark", lambda k: {"Base Color": k.ramp(k.noise(k.here(), 6.0, 4), (0.35, "#1d120c"), (0.65, "#5a3620")),
                                            "Emission Color": "#ff4a0a", "Emission Strength": 1.4 * k.smooth(0.55, 0.7, k.noise(k.here(), 7.0, 3, k.clock() * 0.6)) * k.track(kit.flicker(2)) * kit.bright}, roughness=0.9)
        stone = kit.surface("stone", lambda k: {"Base Color": k.ramp(k.noise(k.here(), 3.0, 4), (0.3, "#5f6166"), (0.7, "#9b9a95"))}, roughness=0.9)
        rng = random.Random(4)
        for i in range(5):  # logs that lean against each other
            a = TWO_PI * i / 5 + 0.3
            o = sets.cube("fx_log", (0, 0, 0), (0.16, 0.16, 0.95), bark) if kit.blocky() else kit.lathe("log", [(0.085, -0.5), (0.095, -0.46), (0.085, 0.0), (0.09, 0.46), (0.07, 0.5)], bark, 12)
            way = Vector((math.cos(a), math.sin(a), 0))
            o.rotation_euler = Vector((-way.x, -way.y, 0.75)).to_track_quat("Z", "Y").to_euler()
            o.location = way * 0.3 + Vector((0, 0, 0.26))
        for i in range(10):
            a, r = TWO_PI * i / 10, rng.uniform(0.11, 0.16)
            at = (0.72 * math.cos(a), 0.72 * math.sin(a), 0.05)
            o = sets.cube("fx_stone", at, (r * 1.7,) * 3, stone) if kit.blocky() else sets.ico("fx_stone", at, (r * 1.25, r, r * 0.85), stone)
            o.rotation_euler.z = rng.uniform(0, 3)
        for shift, back, wide in ((0.0, 0.1, 1.0), (5.3, 0.0, 0.8), (11.9, -0.1, 0.6)):
            objects.burning("fire", 0.85 * wide, 1.15 * wide, (0, back, 1.02 * wide + 0.02), shift)
        objects.embers("fire_ember", 26, 0.9, 3.4, 0.02, (0, 0, 0.5))
        kit.halo("fire_halo", "#ff7a1c", 2.6, 1.1, 0.6, at=(0, 0.3, 0.7), pulse=kit.flicker(0, 0.25))
    root = kit.grouped("fire", make)
    kit.move(root, at=(spot.x, spot.y, 0), scale=np.maximum(there, 1e-3) * size)
    kit.lamp("fire_light", "#ff8a34", 130 * size * kit.bright * kit.flicker() * there, spot + Vector((0, -0.5, 0.8 * size)), 0.25)

    smoke = kit.sprite("smoke", lambda k: _smoke(k, daylight(stage)))
    puff = kit.quad("smoke", smoke)

    def curl(k):
        t = k.time()
        age = (t * 0.28 + k.dice()) % 1.0
        x = spot.x + (age * 5 + k.dice(0, 6)).sin() * 0.12 + 0.5 * age * age
        return {"at": k.vec(x, y + 0.25 + k.dice(0, 0.2), size * (1.7 + 3.6 * age)), "size": size * (0.25 + 0.75 * age) * k.dice(0.8, 1.2) * seen(k, e), "tell": {"age": age},
                "turn": k.vec(0.0, k.dice(0, 6) + age, 0.0)}
    kit.swarm("smoke", puff, 16, curl)


def _smoke(k, light):
    u, v = k.uv()
    r, age = (u * u + v * v).sqrt(), k.told("age")
    spots = k.noise(k.vec(u, v, k.own() * 9), 1.7, 4, age * 2)
    return "#8b8d92", ((1 - r).clip() * k.smooth(0.3, 0.7, spots) * 0.5 * (1 - age) * (age * 6).min(1.0)).clip(), 0.25 + 0.4 * light


def bubbles(e, stage, crowd):
    wide = stage.half_width(1.0) * 1.25
    water = stage.spec.get("setting") in WET

    def film(k):
        rim = k.rim()
        normal = k.get("ShaderNodeNewGeometry", "Normal")
        flow = k.noise(k.here(), 1.6, 2, k.clock() * 0.5 + k.own() * 20)
        color = k.ramp((rim * 1.1 + flow * 1.3 + k.own()) % 1.0, (0.0, "#ff8fd0"), (0.25, "#9fb4ff"), (0.5, "#7fffe6"), (0.75, "#fff39a"), (1.0, "#ff8fd0"))
        spot = k.smooth(0.94, 0.985, k.dot(normal, (-0.5, -0.66, 0.56))) + 0.6 * k.smooth(0.97, 0.995, k.dot(normal, (0.45, -0.8, -0.4)))
        return k.mix(spot.clip(), k.mix(0.35, color, "#ffffff") if not water else "#dff6ff", "#ffffff"), (0.05 + 0.75 * rim ** 2.5 + spot).clip(), 0.35 + 0.8 * daylight(stage)
    ball = kit.sphere("bubble", 1, kit.sprite("bubble", film), 24)
    ball.data.materials[0].use_transparency_overlap = False

    def rise(k):
        t = k.time()
        size = 0.025 + 0.12 * k.dice() ** 2.2
        age = (t * k.dice(0.1, 0.22) + k.dice()) % 1.0
        phase = k.dice(0, 6.3)
        sway = (t * k.dice(0.7, 1.5) + phase).sin() * 0.16
        pop = k.smooth(0.0, 0.08, age) * (age < k.dice(0.6, 1.0))  # most burst before they reach the top
        squeeze = (t * 6 + phase).sin() * 0.05
        s = size * pop * seen(k, e)
        return {"at": k.vec(k.dice(-wide, wide) + sway, k.dice(-1.2, 3.5), 0.05 + age * 5.2), "size": k.vec(s * (1 + squeeze), s, s * (1 - squeeze))}
    kit.swarm("bubbles", ball, 70, rise)


def confetti(e, stage, crowd):
    """Shot up from both sides, and then it flutters down."""
    start = max(-9.0, (e["first"] - 1) / kit.fps)
    half = stage.half_width(0.5)
    high = max(2.6, stage.top(0.5))
    colors = ("#ff3b5c", "#ffb020", "#ffe23d", "#3ecf6a", "#2f9bff", "#a25bff", "#ff6fc4")

    def tint(k):
        n = (k.own() * len(colors)).floor() / len(colors)
        line = k.node("ShaderNodeValToRGB", {0: n + 0.01})
        line.color_ramp.interpolation = "CONSTANT"
        stops = line.color_ramp.elements
        while len(stops) < len(colors):
            stops.new(1.0)
        for i, color in enumerate(colors):
            stops[i].position, stops[i].color = i / len(colors), sets.srgb(color)
        color = kit.V(k.nt, line.outputs[0])
        return {"Base Color": color, "Emission Color": color, "Emission Strength": 0.3 * daylight(stage) * kit.bright}
    piece = kit.solid("confetti", [(-1, 0, -0.6), (1, 0, -0.6), (1, 0.25, 0.6), (-1, 0.25, 0.6)], [(0, 1, 2, 3)], kit.surface("confetti", tint, roughness=0.35))

    def fly(k):
        t = (k.time() - start - k.dice(0, 0.35)).max(0.0)
        side = (k.dice() < 0.5) * 2 - 1
        drag, sink = 1.7, k.dice(0.5, 0.95)
        slow = (1 - (t * -drag).exp()) / drag
        up = k.dice(0.55, 1.0) * (high + 0.6) * drag * 1.25
        phase = k.dice(0, 6.3)
        flutter = (t * k.dice(2.5, 5) + phase).sin() * 0.12 * (t * 0.8).min(1.0)
        x = side * half * 1.1 - side * k.dice(0.1, 1.9) * half * drag * slow + flutter
        z = 0.2 + (up + sink) * slow - sink * t
        flying = z > 0.02
        front = k.dice() < 0.4  # of the people: in a near shot these would be right in front of the camera, and cover a face
        size = k.dice(0.022, 0.04) * (t > 0.0) * (1 - front * k.track(np.minimum(stage.near, 1))) * k.track(np.less(stage.near, 2))
        deep = front * k.dice(-1.5, 0.4) + (1 - front) * k.dice(1.1, 3.2)
        return {"at": k.vec(x, 0.4 + (deep - 0.4) * (t * 2).min(1.0), z.max(0.015)), "size": size,
                "turn": k.vec((phase + t * k.dice(3, 9)) * flying + 1.57 * (1 - flying), (t * k.dice(-5, 5)) * flying, phase + t * k.dice(-3, 3) * flying)}
    kit.swarm("confetti", piece, 420, fly)


def fireflies(e, stage, crowd):
    wide = stage.half_width(3.0) * 1.3

    def light(k):
        u, v = k.uv()
        r = (u * u + v * v).sqrt()
        on = k.told("on")
        return k.mix((1 - r * 5).clip(), "#b6e83a", "#fbffd0"), ((1 - r).clip() ** 2.5 * 0.55 + (1 - r * 6).clip()).clip() * on, 3.2
    spot = kit.quad("firefly", kit.sprite("firefly", light))

    def wander(k):
        t = k.time()
        a, b, c = k.dice(0, 6.3), k.dice(0, 6.3), k.dice(0, 6.3)
        x = k.dice(-wide, wide) + (t * k.dice(0.3, 0.8) + a).sin() * 0.45 + (t * 1.9 + b).sin() * 0.08
        z = 0.25 + k.dice(0, 1) ** 1.3 * 2.9 + (t * k.dice(0.4, 1.0) + b).sin() * 0.3
        on = (((t * k.dice(0.9, 1.9) + c).sin() + 0.35) / 1.35).max(0.0) ** 1.5
        return {"at": k.vec(x, k.dice(-1.0, 7.0), z), "size": k.dice(0.06, 0.13) * seen(k, e), "tell": {"on": on}}
    kit.swarm("fireflies", spot, 70, wander)


MAKERS = {"rain": rain, "snow": snow, "lightning": lightning, "leaves": leaves, "fog": fog, "fire": fire, "bubbles": bubbles,
          "confetti": confetti, "fireflies": fireflies, "shooting-star": shooting_star}
# where they can't be: there is a roof, or water
NOT_IN = {**{name: ROOFED for name in ("rain", "snow", "lightning", "leaves", "shooting-star")},
          "fire": tuple(s for s in ROOFED if s != "cave"), "fog": ("indoor-room", "kitchen", "bedroom", "office"), "fireflies": WET}
