"""
The things that can appear in the air (`object`), on a card (`picture`) or in a hand (`give`): SHAPES[name]() makes
one, about 2 high around the origin, and it moves by itself: a heart beats, a flame burns, the earth turns.

The names must match SHAPES in src/policies/effects.ts. In the cartoon style they look real (REAL), in the blocky
styles they're made of blocks (PLAIN).
"""
import math
import random

import bpy
import numpy as np
from mathutils import Vector

import food
import fxkit as kit
import sets

STAR = [((1.0 if i % 2 == 0 else 0.48) * math.sin(math.tau * i / 10), (1.0 if i % 2 == 0 else 0.48) * math.cos(math.tau * i / 10)) for i in range(10)]
HEART = [(math.sin(t) ** 3, (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t) + 2) / 16)
         for t in (math.tau * i / 48 for i in range(48))]
BOLT = [(0.15, 1.0), (-0.6, -0.12), (-0.08, -0.12), (-0.3, -1.0), (0.6, 0.22), (0.08, 0.22), (0.5, 1.0)]
LEAF = [(0.58 * math.sin(math.pi * t) * (1 if side > 0 else -1), -0.85 + 1.85 * t) for side, ts in ((1, range(0, 16)), (-1, range(16, 0, -1))) for t in (k / 16 for k in ts)]


def drop(tip=1.0, belly=0.68, count=40):
    """A drop: round below, pointed at the top."""
    return [(belly * math.sin(t) * (math.sin(t / 2) ** 1.4 if t <= math.pi else math.sin((math.tau - t) / 2) ** 1.4), tip * math.cos(t)) for t in (math.tau * i / count for i in range(count))]


def raindrop():
    kit.flat("drop", drop(), kit.paint("water", "#3fa9f5", rough=0.12), 0.5)
    sets.sphere("drop_shine", (-0.24, -0.27, -0.42), (0.1, 0.05, 0.2), kit.paint("shine", "#ffffff", glow=2))


def sun():
    sets.sphere("sun", (0, 0, 0), (0.6, 0.6, 0.6), kit.paint("sun", "#ffc928", glow=3), 32)
    ray = kit.paint("ray", "#ffa51f", glow=2.5)
    for i, (x, z) in enumerate(kit.ring(10, 0.86)):
        o = sets.cone("sun_ray", (x, 0, z), (0.13, 0.13, 0.28), ray)
        o.rotation_euler = (0, math.pi / 2 - math.tau * i / 10, 0)


def moon():
    arc = [(0.95 * math.cos(a) - 0.0, 0.95 * math.sin(a)) for a in (math.radians(60 + 240 * i / 30) for i in range(31))]
    hollow = [(0.42 + 0.823 * math.cos(a), 0.823 * math.sin(a)) for a in (math.radians(266 - 172 * i / 24) for i in range(25))]
    kit.flat("moon", arc + hollow, kit.paint("moon", "#ffe9a3", glow=2), 0.35)


def planet():
    sets.sphere("planet", (0, 0, 0), (0.7, 0.7, 0.7), kit.paint("sea", "#2f8fe0"), 32)
    land = kit.paint("land", "#58b84c")
    for x, z, w, h in ((-0.25, 0.28, 0.3, 0.22), (0.24, -0.1, 0.22, 0.3), (-0.2, -0.38, 0.17, 0.14)):
        y = -math.sqrt(max(0.0, 0.49 - x * x - z * z))
        sets.sphere("land", (x, y + 0.03, z), (w, 0.1, h), land)


def star():
    kit.flat("star", STAR, kit.paint("star", "#ffd02e", glow=2), 0.34)


def heart():
    kit.flat("heart", HEART, kit.paint("heart", "#f4465f"), 0.42)


def cloud():
    white = kit.paint("cloud", "#ffffff", rough=0.9)
    for x, z, r in ((0, 0.12, 0.5), (-0.5, -0.1, 0.36), (0.5, -0.08, 0.4), (0, -0.2, 0.36)):
        sets.sphere("cloud", (x, 0, z), (r, r * 0.8, r), white, 24)


def lightning():
    kit.flat("bolt", BOLT, kit.paint("bolt", "#ffd21f", glow=3), 0.3)


def snowflake():
    ice = kit.paint("ice", "#bfe6ff", glow=1.5)
    for k in range(3):
        arms = [((0, 0, 0), (0.13, 0.16, 1.9))]
        arms += [((0, 0, side * 0.62), (0.5, 0.15, 0.11)) for side in (-1, 1)]
        arms += [((0, 0, side * 0.36), (0.34, 0.15, 0.1)) for side in (-1, 1)]
        sets.boxes("snowflake", arms, ice).rotation_euler = (0, math.pi * k / 3, 0)


def leaf():
    kit.flat("leaf", LEAF, kit.paint("leaf", "#58b53c"), 0.16)
    sets.cube("leaf_vein", (0, -0.1, -0.12), (0.06, 0.06, 1.55), kit.paint("vein", "#3c8a2a"))


def egg():
    shell = kit.paint("egg", "#fff1d6")
    o = sets.sphere("egg", (0, 0, 0), (0.68, 0.68, 0.92), shell, 32)
    if not kit.pixels():
        for v in o.data.vertices:  # narrower at the top
            v.co.x *= 1 - 0.18 * v.co.z
            v.co.y *= 1 - 0.18 * v.co.z


def coin():
    gold, dark = kit.paint("gold", "#ffc933", rough=0.25, metallic=0.3), kit.paint("gold_dark", "#dd9a17", rough=0.3, metallic=0.3)
    for name, r, thick, mat in (("coin", 0.9, 0.2, dark), ("coin_face", 0.74, 0.26, gold)):
        kit.flat(name, kit.ring(40, r), mat, thick)
    o = kit.flat("coin_star", STAR, dark, 0.14, y=-0.14)
    o.scale = (0.45, 0.45, 0.45)


def light_bulb():
    sets.sphere("bulb", (0, 0, 0.25), (0.6, 0.6, 0.62), kit.paint("bulb", "#ffe36b", glow=4), 32)
    metal = kit.paint("metal", "#8c939c", rough=0.3)
    for z, r in ((-0.42, 0.34), (-0.56, 0.31), (-0.7, 0.28)):
        sets.cylinder("bulb_base", (0, 0, z), (r, r, 0.13), metal, verts=24)


def crystal():
    for k, (x, h, lean) in enumerate(((0, 1.0, 0), (-0.42, 0.62, 20), (0.42, 0.7, -18))):
        mat = kit.paint(f"crystal{k}", ("#a56bff", "#7d5cf0", "#c48bff")[k], rough=0.12, glow=1.6)
        outline = [(0, h), (0.3 * h + 0.02, 0.55 * h), (0.28 * h, -0.9), (-0.28 * h, -0.9), (-0.3 * h - 0.02, 0.55 * h)]
        o = kit.flat("crystal", outline, mat, 0.34 - 0.05 * k, y=-0.05 * k)
        o.location.x = x
        o.rotation_euler.y = math.radians(-lean)


def magnifying_glass():
    steel, grip = kit.paint("steel", "#4b5563"), kit.paint("grip", "#e2574c")
    outer = [(x - 0.2, z + 0.24) for x, z in kit.ring(36, 0.66)]
    kit.flat("rim", outer, steel, 0.2)
    kit.flat("lens", [(x - 0.2, z + 0.24) for x, z in kit.ring(36, 0.52)], kit.paint("lens", "#bfe9ff", rough=0.08, glow=1.5), 0.27)
    o = sets.cube("grip", (0.56, 0, -0.56), (0.22, 0.22, 0.85), grip)
    o.rotation_euler.y = math.radians(-45)


# ---- the same as they really look ----------------------------------------------------------
def right_half(outline):
    """The line to turn around the middle, from the bottom to the top."""
    return sorted(((max(x, 0.0), z) for x, z in outline if x > -1e-6), key=lambda p: p[1])


def real_raindrop():
    def water(k):
        side, _, up = k.xyz(k.here())
        rim = k.rim()
        # light that falls through a drop gathers at the bottom, on the other side
        gathered = k.smooth(0.15, 0.75, -up + side * 0.5 - 0.1) * (1 - k.smooth(0.35, 0.9, rim))
        return {"Base Color": k.mix(k.smooth(-0.7, 0.8, up), "#0a63cc", "#5bbcff"), "Alpha": 0.68 + 0.3 * k.smooth(0.15, 0.8, rim),
                "Emission Color": k.mix(gathered, "#2f9bf0", "#e4f8ff"), "Emission Strength": (0.25 + 1.1 * gathered) * kit.bright}
    kit.lathe("drop", right_half(drop(count=96)), kit.surface("water", water, see_through=True, roughness=0.03))
    shine = kit.sprite("shine", lambda k: ("#ffffff", k.smooth(0.0, 0.5, 1 - sum_squares(k)) * 0.9, 1.6))
    o = kit.quad("drop_shine", shine, 0.09, 0.2, (-0.27, -0.58, -0.28))
    o.rotation_euler = (0, 0.25, 0)
    kit.quad("drop_shine", shine, 0.045, 0.045, (-0.17, -0.6, -0.6))


def sum_squares(k):
    u, v = k.uv()
    return u * u + v * v


def real_sun():
    def plasma(k):
        at, t = k.here(), k.clock()
        grain = k.noise(at, 5.0, 4, t * 0.5)
        flow = k.noise(at, 1.8, 3, t * 0.25)
        heat = 0.55 * grain + 0.6 * flow + 0.28 * (1 - k.rim())
        color = k.ramp(heat, (0.45, "#d93a05"), (0.62, "#ff7a0a"), (0.78, "#ffae1c"), (0.95, "#ffe27a"))
        return color, 1.0, 0.95 + 0.45 * k.smooth(0.6, 0.95, heat)
    kit.sphere("sun", 0.62, kit.sprite("plasma", plasma))
    kit.halo("sun_halo", "#ffa21e", 1.75, 1.5, 0.85, rays=0.45)


def real_moon():
    def dust(k):
        at = k.here()
        seas = k.smooth(0.44, 0.6, k.noise(at, 1.9, 4))
        fine = k.noise(at, 9.0, 4)
        pits = 0.0
        for scale, deep in ((3.2, 1.0), (6.5, 0.6), (13.0, 0.35)):
            d = k.cells(at, scale)
            pits = pits + (k.smooth(0.12, 0.3, d) - k.smooth(0.3, 0.42, d) * 0.45) * deep
        bump = k.node("ShaderNodeBump", {"Height": pits * 0.05 + fine * 0.02, "Strength": 1.0, "Distance": 1.0})
        lit = k.smooth(-0.12, 0.75, k.dot(kit.V(k.nt, bump.outputs[0]), (-0.72, -0.56, 0.4)))
        ground = k.mix(seas, "#f3ecd8", "#a9a496")
        return k.mix(lit, "#232c47", ground), 1.0, 0.3 + 1.35 * lit
    kit.sphere("moon", 0.82, kit.sprite("moon_dust", dust), 64)
    kit.halo("moon_halo", "#cfdcff", 1.5, 1.0, 0.75)


def real_planet():
    def ground(k):
        at, t = k.here(), k.clock()
        _, _, up = k.xyz(at)
        high = k.noise(at, 1.9, 7, 3.0, 0.55)
        land = k.smooth(0.51, 0.525, high)
        shore = k.smooth(0.42, 0.52, high)
        green = k.ramp(k.noise(at, 3.5, 4, 8.0), (0.38, "#2f7a35"), (0.52, "#6aa244"), (0.66, "#c9ac6a"))
        sea = k.mix(shore, "#0c3f9a", "#2f9fd8")
        ice = k.smooth(0.645, 0.675, abs(up) + 0.14 * (high - 0.5))
        clouds = k.smooth(0.52, 0.68, k.noise(at, 2.6, 6, 20 + t * 0.06, 0.6))
        color = k.mix(clouds * 0.9, k.mix(ice, k.mix(land, sea, green), "#f4f9ff"), "#ffffff")
        rim = k.rim() ** 3
        return {"Base Color": color, "Roughness": 0.25 + 0.6 * land.max(clouds), "Emission Color": k.mix(rim, color, "#6fc0ff"), "Emission Strength": (0.18 + 0.9 * rim) * kit.bright}
    kit.sphere("planet", 0.74, kit.surface("earth", ground), 64)


def real_star():
    def gold(k):
        _, _, up = k.xyz(k.here())
        return {"Base Color": k.mix(k.smooth(-0.8, 0.9, up), "#f59a0c", "#ffe066"), "Emission Color": "#ffc21f", "Emission Strength": 0.45 * kit.bright}
    kit.puffed("star", STAR, kit.surface("star", gold, roughness=0.18, metallic=0.35), 0.36, pointed=True)


def real_heart():
    def red(k):
        side, _, up = k.xyz(k.here())
        return {"Base Color": k.mix(k.smooth(-0.9, 0.7, up), "#b3082c", "#ff2f4f"), "Emission Color": "#ff2440", "Emission Strength": (0.12 + 0.4 * k.rim() ** 2) * kit.bright}
    kit.puffed("heart", HEART, kit.surface("heart", red, roughness=0.12, coat_weight=1.0), 0.44, rings=14, middle=(0, 0.1))


def real_cloud():
    rng = random.Random(5)
    places = [(0, 0.16, 0.44), (-0.42, 0.0, 0.34), (0.44, 0.02, 0.36), (-0.74, -0.12, 0.22), (0.78, -0.1, 0.24), (0, -0.12, 0.34), (-0.2, 0.38, 0.28), (0.24, 0.34, 0.3), (-0.55, 0.2, 0.2), (0.6, 0.24, 0.2)]
    points, faces = [], []
    for x, z, r in places:
        for y in (-0.12, 0.12):
            before = len(points)
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=r, location=(0, 0, 0))
            ball = bpy.context.object
            dx, dz = rng.uniform(-0.05, 0.05), rng.uniform(-0.04, 0.04)
            points += [(v.co.x + x + dx, v.co.y * 0.9 + y, max(v.co.z + z + dz, -0.3)) for v in ball.data.vertices]
            faces += [tuple(before + i for i in p.vertices) for p in ball.data.polygons]
            bpy.data.objects.remove(ball)

    def fluff(k):
        _, _, up = k.xyz(k.here())
        edge = k.rim() + 0.9 * (k.noise(k.here(), 5.0, 4, k.clock() * 0.12) - 0.5)
        return {"Base Color": "#ffffff", "Alpha": 1 - k.smooth(0.55, 1.0, edge), "Emission Color": k.mix(k.smooth(-0.35, 0.5, up), "#a9bbd6", "#ffffff"), "Emission Strength": 0.42 * kit.bright}
    o = kit.solid("cloud", points, faces, kit.surface("fluff", fluff, see_through=True, roughness=1.0))
    remesh = o.modifiers.new("one", "REMESH")
    remesh.mode, remesh.voxel_size, remesh.use_smooth_shade = "VOXEL", 0.035, True
    spots = bpy.data.textures.new("fx_billow", "CLOUDS")
    spots.noise_scale, spots.noise_depth = 0.36, 2
    billow = o.modifiers.new("billow", "DISPLACE")
    billow.texture, billow.strength, billow.mid_level = spots, 0.15, 0.45


def jagged(rng, a, b, rough=0.2, depth=5):
    """A line like lightning takes: again and again the middle is pushed aside."""
    a, b = Vector(a), Vector(b)
    if not depth:
        return [a, b]
    far = (b - a).length
    middle = (a + b) / 2 + Vector((rng.uniform(-1, 1), rng.uniform(-0.3, 0.3), rng.uniform(-0.4, 0.4))) * far * rough
    return jagged(rng, a, middle, rough, depth - 1)[:-1] + jagged(rng, middle, b, rough, depth - 1)


def bolt(rng, a, b, branches=4):
    """One flash: its channel and the branches, as paths for kit.lines; they get thinner towards their ends."""
    trunk = jagged(rng, a, b)
    paths = [[(p, 1 - 0.45 * i / len(trunk)) for i, p in enumerate(trunk)]]
    for _ in range(branches):
        i = rng.randrange(3, max(4, int(0.75 * len(trunk))))
        way = (Vector(b) - Vector(a)) * rng.uniform(0.18, 0.4)
        way.x += rng.choice((-1, 1)) * way.length * rng.uniform(0.5, 1.1)
        twig = jagged(rng, trunk[i], trunk[i] + way, depth=4)
        paths.append([(p, 0.5 * (1 - 0.9 * j / len(twig))) for j, p in enumerate(twig)])
    return paths


def real_lightning():
    rng = random.Random(3)
    ways = 4
    for n in range(ways):
        paths = bolt(rng, (rng.uniform(-0.15, 0.25), 0, 1.0), (rng.uniform(-0.3, 0.15), 0, -1.0))

        def on(k):  # one after the other, for a moment each
            return (abs((k.clock() * 9).floor() % ways - n) < 0.5)
        kit.lines("bolt", paths, kit.sprite("bolt", lambda k: ("#f4f0ff", on(k), 5.0)), 0.05)
        kit.lines("bolt_glow", paths, kit.sprite("bolt_glow", lambda k: ("#7f8dff", on(k) * (1 - k.rim()).max(0.0) ** 2 * 0.6, 2.4)), 0.17).location.y = 0.12
    kit.halo("bolt_halo", "#8f9dff", 1.5, 1.2, 0.6, pulse=kit.flicker(1, 0.5))


def burning(name, wide, high, at=(0, 0, 0), shift=0.0, strength=1.9):
    """A flame: hot gas that rises and is torn apart, from white at the bottom to red at the tips."""
    def fire(k):
        u, v = k.uv()
        t = k.clock() + shift
        h = (v + 1) * 0.5
        torn = k.noise(k.vec(u * 1.1 + shift, v * 0.9 - t * 1.9, 0.0), 1.5, 3, t * 0.5) - 0.5
        fine = k.noise(k.vec(u * 2.4, v * 1.6 - t * 3.2, shift), 2.2, 3, t) - 0.5
        aside = abs(u + (torn * 1.5 + fine * 0.5) * h)
        broad = 0.66 * (h + 0.03).max(0.0) ** 0.42 * (1.02 - h).max(0.0) ** 0.75 * 1.25
        body = k.smooth(0.0, 0.34, broad - aside)
        heat = body * (1.12 - 0.62 * h) + fine * 0.5 * body
        color = k.ramp(heat, (0.06, "#a81505"), (0.3, "#f0480a"), (0.55, "#ff9a14"), (0.8, "#ffdf57"), (1.0, "#fffbe0"))
        return color, k.smooth(0.05, 0.3, heat), strength * (0.55 + 0.6 * body)
    return kit.quad(name, kit.sprite(name, fire), wide, high, at)


def embers(name, count, wide, high, size, at=(0, 0, 0)):
    """Glowing bits that fly up from a fire and go out."""
    spark = kit.sphere(f"{name}_spark", 1, kit.sprite(name, lambda k: (k.mix(k.told("age"), "#ffd45c", "#ff3d08"), 1.0, 5 * (1 - k.told("age")))), 6)

    def draw(k):
        t = k.time()
        age = (t * k.dice(0.45, 0.9) + k.dice()) % 1.0
        drift = (age * k.dice(4, 8) + k.dice(0, 6)).sin() * 0.16 * wide
        return {"at": k.vec(at[0] + k.dice(-0.45, 0.45) * wide * (1 + age) + drift, at[1] + k.dice(-0.2, 0.2) * wide, at[2] + age * high),
                "size": size * k.dice(0.5, 1.3) * (1 - age), "tell": {"age": age}}
    return kit.swarm(name, spark, count, draw)


def real_flame():
    for shift, y, size in ((0.0, 0.0, 1.0), (4.1, -0.1, 0.78), (9.3, -0.2, 0.5)):
        burning("flame", 1.75 * size, 1.2 * size, (0, y, -1 + 1.15 * size), shift)
    embers("ember", 14, 0.9, 2.3, 0.028, (0, -0.1, -0.5))
    kit.halo("fire_halo", "#ff7a1c", 1.9, 1.3, 0.75, pulse=kit.flicker(0, 0.25))
    kit.lamp("fire_light", "#ff8a30", 60 * kit.bright * kit.flicker(), (0, -0.6, 0))


def real_snowflake():
    paths = []
    for arm in range(6):
        a = math.tau * arm / 6
        turn = lambda x, z, a=a: (x * math.cos(a) + z * math.sin(a), 0.0, -x * math.sin(a) + z * math.cos(a))
        paths.append([(turn(0, 0), 1.0), (turn(0, 0.6), 0.9), (turn(0, 0.98), 0.45)])
        for at, long in ((0.26, 0.17), (0.42, 0.3), (0.58, 0.25), (0.73, 0.17), (0.86, 0.09)):
            for side in (-1, 1):
                end = (side * long * math.sin(math.radians(60)), at + long * math.cos(math.radians(60)))
                paths.append([(turn(0, at), 0.75), (turn(*end), 0.35)])
                if long > 0.2:  # twigs on the longest ones
                    half = (end[0] * 0.55, at + (end[1] - at) * 0.55)
                    paths.append([(turn(*half), 0.5), (turn(half[0], half[1] + 0.1), 0.25)])
    for r in (0.13, 0.22):
        corners = [(r * math.sin(math.tau * i / 6), 0.0, r * math.cos(math.tau * i / 6)) for i in range(7)]
        paths.append([(c, 0.8) for c in corners])
    kit.lines("snowflake", paths, kit.glass("ice", "#d3efff", clear=0.6, edge=1.0, glow=0.5), 0.042, 2)
    kit.halo("ice_halo", "#bfe4ff", 1.2, 1.0, 0.35)


def real_leaf():
    long, across = 44, 20
    points, faces, uvs = [], [], []
    for j in range(long + 1):
        v = j / long
        wide = 0.56 * math.sin(math.pi * v ** 0.8) ** 0.85 * (1 + 0.035 * math.sin(v * 92)) if 0 < j < long else 0.0
        for i in range(across + 1):
            u = 2 * i / across - 1
            points.append((u * wide + 0.1 * math.sin(v * 2.6), -0.3 * abs(u) * wide + 0.34 * (v - 0.35) ** 2, -0.82 + 1.78 * v + 0.08 * abs(u) * wide))
            uvs.append((u, 2 * v - 1))
    for j in range(long):
        for i in range(across):
            k = j * (across + 1) + i
            faces.append((k, k + 1, k + across + 2, k + across + 1))

    def green(k):
        u, v = k.uv()
        side = abs(u)
        rib = 1 - k.smooth(0.02, 0.06, side)
        veins = 1 - k.smooth(0.03, 0.09, abs(((v - side * 0.42) * 4.2) % 1.0 - 0.5))
        spots = k.noise(k.here(), 4.0, 4)
        color = k.mix((rib.max(veins * (1 - side * 0.5) * 0.7)).clip(), k.mix(k.smooth(0.35, 0.65, spots), "#2f8a26", "#6cbf3a"), "#c9e88a")
        return {"Base Color": color, "Emission Color": color, "Emission Strength": 0.25 * kit.bright}
    kit.solid("leaf", points, faces, kit.surface("leaf", green, roughness=0.35), uvs=uvs)
    kit.lines("stalk", [[((0.0, 0.04, -0.8), 1.0), ((-0.03, 0.02, -0.95), 0.9), ((-0.1, 0.0, -1.1), 0.8)]], kit.paint("stalk", "#8bb84e"), 0.032)


def real_egg():
    def shell(k):
        at = k.here()
        speckle = (1 - k.smooth(0.1, 0.2, k.cells(at, 7.0) + 0.25 * (k.noise(at, 6.0, 2) - 0.5))) * k.smooth(0.45, 0.6, k.noise(at, 2.2, 2))
        color = k.mix(speckle * 0.8, k.mix(k.smooth(0.35, 0.65, k.noise(at, 1.4, 3)), "#f6e3c4", "#fff6e6"), "#a9764a")
        return {"Base Color": color, "Emission Color": color, "Emission Strength": 0.12 * kit.bright}
    profile = []
    for i in range(33):
        a = math.pi * i / 32
        z = -math.cos(a)
        profile.append((0.7 * math.sin(a) * (1 - 0.17 * z), 0.94 * z))
    kit.lathe("egg", profile, kit.surface("shell", shell, roughness=0.42, subsurface_weight=0.0))


def real_coin():
    gold = kit.surface("gold", lambda k: {"Base Color": "#ffc03a", "Emission Color": "#c97a08", "Emission Strength": 0.3 * kit.bright}, metallic=0.85, roughness=0.2)
    dark = kit.surface("gold_deep", lambda k: {"Base Color": "#d98f12", "Emission Color": "#a85f00", "Emission Strength": 0.25 * kit.bright}, metallic=0.85, roughness=0.34)
    edge = [(0.9, -0.1), (0.94, -0.07), (0.94, 0.07), (0.9, 0.1)]
    face = [(0.0, 0.055), (0.74, 0.055), (0.77, 0.07), (0.79, 0.1)]
    profile = [(r, -z) for r, z in face] + edge + list(reversed(face))
    o = kit.lathe("coin", profile, gold, 120, smooth=False, bumps=lambda a, n: 1 + (0.012 * math.cos(a * 60) if 4 <= n <= 7 else 0))
    o.rotation_euler = (math.pi / 2, 0, 0)
    for side in (-1, 1):
        star = kit.puffed("coin_star", STAR, dark if side < 0 else dark, 0.09, pointed=True)
        star.scale, star.location = (0.5, 1, 0.5), (0, side * 0.05, 0)
    beads = kit.sphere("bead", 0.032, gold, 10)
    for i, (x, z) in enumerate(kit.ring(28, 0.67)):
        for side in (-1, 1):
            bead = beads if not i and side < 0 else bpy.data.objects.new("fx_bead", beads.data)
            if bead is not beads:
                bpy.context.scene.collection.objects.link(bead)
            bead.location = (x, side * 0.055, z)


def real_light_bulb():
    at = (kit.first - 1) / kit.fps + 0.55
    t = kit.seconds() - at
    on = np.where(t < 0, 0.0, np.where(t < 0.28, (np.sin(t * 60) > 0.1) * 0.7, 1.0))  # flickers, then stays on
    glow = kit.surface("bulb_glass", lambda k: {"Base Color": k.mix(k.track(on), "#ffffff", "#ffd24a"), "Alpha": 0.1 + 0.6 * k.smooth(0.3, 1.0, k.rim()) + 0.3 * k.track(on) * (1 - k.rim()),
                                               "Emission Color": "#ffc93a", "Emission Strength": (0.15 + 1.2 * k.track(on)) * kit.bright}, see_through=True, roughness=0.03)
    shape = [(0.24, -0.42), (0.25, -0.34), (0.3, -0.2), (0.42, -0.02), (0.55, 0.16), (0.62, 0.36), (0.61, 0.56), (0.52, 0.75), (0.36, 0.89), (0.18, 0.96), (0.0, 0.98)]
    kit.lathe("bulb", fine(shape), glow)
    steel = kit.surface("bulb_steel", lambda k: {"Base Color": "#c3c8cf", "Emission Color": "#8c939c", "Emission Strength": 0.12 * kit.bright}, metallic=0.9, roughness=0.25)
    thread = [(0.27 + 0.022 * math.cos(i * 0.9), -0.8 + 0.4 * i / 30) for i in range(31)]
    kit.lathe("bulb_base", [(0.1, -0.94), (0.14, -0.9), (0.22, -0.83), *thread, (0.25, -0.38)], steel)
    wire = kit.sprite("wire", lambda k: (k.mix(k.track(on), "#5a4a3a", "#fff1b8"), 1.0, 0.5 + 9 * k.track(on)))
    coil = [(-0.2 + 0.4 * i / 60, 0.035 * math.cos(i * 1.05), 0.34 + 0.05 * math.sin(math.pi * i / 60) + 0.035 * math.sin(i * 1.05)) for i in range(61)]
    kit.lines("wire", [coil], wire, 0.013, 2)
    kit.lines("wire_posts", [[(-0.08, 0, -0.4), (-0.09, 0, 0.0), (-0.2, 0, 0.34)], [(0.08, 0, -0.4), (0.09, 0, 0.0), (0.2, 0, 0.34)]], steel, 0.012, 2)
    kit.halo("bulb_halo", "#ffd45a", 1.9, 1.5, 0.95, rays=0.25, at=(0, 0.3, 0.3), pulse=on)
    kit.lamp("bulb_light", "#ffdf9a", 70 * kit.bright * on, (0, -0.7, 0.3))


def fine(line, steps=5):
    """A smooth line through some points (Catmull-Rom)."""
    out = []
    for i in range(len(line) - 1):
        p = [line[max(0, i - 1)], line[i], line[i + 1], line[min(len(line) - 1, i + 2)]]
        for s in range(steps):
            t = s / steps
            out.append(tuple(max(0.0, v) if axis == 0 else v for axis, v in enumerate(
                0.5 * (2 * p[1][a] + (p[2][a] - p[0][a]) * t + (2 * p[0][a] - 5 * p[1][a] + 4 * p[2][a] - p[3][a]) * t * t + (3 * p[1][a] - p[0][a] - 3 * p[2][a] + p[3][a]) * t ** 3) for a in (0, 1))))
    return out + [line[-1]]


def real_crystal():
    def stone(low, high):
        def draw(k):
            _, _, up = k.xyz(k.here())
            inside = k.smooth(0.45, 0.7, k.noise(k.here(), 3.0, 4))
            rim = k.rim()
            light = k.smooth(-0.9, 0.9, up)
            color = k.mix(light, low, high)
            return {"Base Color": color, "Alpha": 0.9 + 0.1 * k.smooth(0.2, 0.8, rim), "Emission Color": k.mix(inside * 0.35, color, "#ffffff"),
                    "Emission Strength": (0.22 + 0.5 * inside * light + 0.5 * rim ** 2) * kit.bright}
        return draw
    for n, (x, y, tall, lean, thick) in enumerate(((0, 0, 1.0, 0, 0.3), (-0.3, -0.08, 0.62, 24, 0.25), (0.33, -0.1, 0.72, -22, 0.26), (-0.14, -0.3, 0.3, 10, 0.19), (0.2, -0.32, 0.12, -14, 0.17), (-0.5, 0.05, 0.16, 46, 0.19), (0.54, 0.05, 0.2, -44, 0.19))):
        low, high = (("#3a0fa8", "#a25cff"), ("#2a1fc0", "#7f7dff"), ("#5c0fae", "#d070ff"))[n % 3]
        height = tall + 0.9
        o = kit.lathe("crystal", [(thick * 0.8, 0), (thick, 0.25 * height), (thick * 0.94, 0.74 * height), (0.02, height)], kit.surface("crystal", stone(low, high), see_through=True, roughness=0.06), 6, smooth=False)
        o.location, o.rotation_euler = (x * 0.95, y, -0.9), (0, math.radians(-lean), n * 0.5)
    kit.halo("crystal_halo", "#a56bff", 1.6, 1.2, 0.6, pulse=1 + 0.25 * np.sin(kit.seconds() * 2.5))


def real_magnifying_glass():
    steel = kit.surface("steel", lambda k: {"Base Color": "#cfd5dc", "Emission Color": "#7d8894", "Emission Strength": 0.12 * kit.bright}, metallic=0.95, roughness=0.18)
    brass = kit.surface("brass", lambda k: {"Base Color": "#e0a63c", "Emission Color": "#8a5a10", "Emission Strength": 0.15 * kit.bright}, metallic=0.9, roughness=0.22)

    def grain(k):
        side, _, up = k.xyz(k.here())
        rings = k.noise(k.vec(side * 9, 0.0, up * 1.2), 2.0, 4)
        return {"Base Color": k.ramp(rings, (0.35, "#4a2410"), (0.6, "#8a4a22")), "Emission Color": "#5a2c12", "Emission Strength": 0.1 * kit.bright}
    middle = Vector((-0.2, 0, 0.24))
    ring = [tuple(middle + Vector((0.62 * math.cos(math.tau * i / 64), 0, 0.62 * math.sin(math.tau * i / 64)))) for i in range(65)]
    kit.lines("rim", [ring], steel, 0.072, 5)

    def lens(k):
        u, v = k.uv()
        r = (u * u + v * v).sqrt()
        # a streak of light, as on every curved glass
        streak = k.smooth(0.0, 0.1, 0.1 - abs((u * 0.8 - v * 0.6 + 0.32))) * 0.5 + k.smooth(0.0, 0.05, 0.045 - abs(u * 0.8 - v * 0.6 + 0.02)) * 0.4
        edge = k.smooth(0.6, 1.0, r)
        return k.mix(streak, "#cfeeff", "#ffffff"), (1 - k.smooth(0.985, 1.0, r)) * (0.2 + 0.35 * edge + streak).clip(), 0.95
    kit.quad("lens", kit.sprite("lens", lens), 0.6, 0.6, middle)
    handle = [(0.05, 0.0), (0.09, 0.02), (0.105, 0.1), (0.09, 0.3), (0.085, 0.5), (0.075, 0.62)]
    o = kit.lathe("grip", fine(handle), kit.surface("wood", grain, roughness=0.3, coat_weight=0.6))
    collar = kit.lathe("collar", [(0.075, 0.6), (0.095, 0.62), (0.095, 0.7), (0.07, 0.73), (0.055, 0.82)], brass)
    for part in (o, collar):  # from the lower right up to the rim
        part.location, part.rotation_euler = (0.82, 0, -0.78), (0, math.radians(-45), 0)


# ---- more things, in both looks -------------------------------------------------------------
def chrome(name, color="#cfd5dc", rough=0.2):
    return kit.surface(name, lambda k: {"Base Color": color, "Emission Color": color, "Emission Strength": 0.1 * kit.bright}, metallic=0.9, roughness=rough)


def glossy(name, low, high, glow=0.18, rough=0.18):
    """Paint with a coat of varnish, darker towards the bottom."""
    def draw(k):
        _, _, up = k.xyz(k.here())
        color = k.mix(k.smooth(-0.9, 0.9, up), low, high)
        return {"Base Color": color, "Emission Color": color, "Emission Strength": glow * kit.bright}
    return kit.surface(name, draw, roughness=rough, coat_weight=0.8)


def atom():
    """A nucleus, and electrons that race around it."""
    rng = random.Random(4)
    red, blue = glossy("proton", "#b3142a", "#ff5a5a", 0.3), glossy("neutron", "#1c49b8", "#62a8ff", 0.3)
    for i in range(14):  # evenly over a ball
        up = 1 - 2 * (i + 0.5) / 14
        a, wide = i * 2.399963, math.sqrt(1 - up * up)
        o = kit.sphere("core", 0.135, red if i % 2 else blue, 24)
        o.location = Vector((wide * math.cos(a), wide * math.sin(a), up)) * 0.19 * rng.uniform(0.92, 1.08)
    t = kit.seconds()
    way = kit.sprite("orbit", lambda k: ("#8fd0ff", 0.75, 1.1))
    for n in range(3):
        a = math.pi * n / 3 + 0.25
        across, deep = Vector((math.cos(a), 0, math.sin(a))) * 0.95, Vector((-math.sin(a) * 0.34, 0.9, math.cos(a) * 0.34))
        kit.lines("orbit", [[tuple(across * math.cos(math.tau * i / 72) + deep * math.sin(math.tau * i / 72)) for i in range(73)]], way, 0.014, 2)
        turn = t * (3.6 + 0.5 * n) + n * 2.1
        electron = kit.sphere("electron", 0.075, kit.sprite("electron", lambda k: (k.mix(k.rim(), "#ffffff", "#ffe27a"), 1.0, 2.2)), 20)
        glow = kit.quad("electron_halo_", kit.sprite("electron_glow", lambda k: ("#ffd75a", (1 - sum_squares(k).sqrt()).clip() ** 2 * 0.8, 1.6)), 0.24, 0.24)
        for o, y in ((electron, 0.0), (glow, 0.05)):
            kit.move(o, at=[across[i] * np.cos(turn) + deep[i] * np.sin(turn) + (y if i == 1 else 0) for i in range(3)])


def dna():
    """Two strands that wind around each other, with the four kinds of rungs."""
    strand = glossy("strand", "#3a6fe0", "#8fc4ff", 0.25), glossy("strand_", "#d83a6a", "#ff9ab8", 0.25)
    colors = [glossy(f"base{i}", c, c, 0.4) for i, c in enumerate(("#ffc933", "#3fc46a", "#ff7a3a", "#a56bff"))]
    wide, turns = 0.44, 1.35

    def at(z, side):
        a = z * math.pi * turns + (0 if side > 0 else math.pi)
        return Vector((wide * math.cos(a), wide * math.sin(a), z))
    for side, mat in ((1, strand[0]), (-1, strand[1])):
        kit.lines("strand", [[tuple(at(-1 + 2 * i / 80, side)) for i in range(81)]], mat, 0.075, 4)
    for i in range(15):
        z, pair = -0.94 + 1.88 * i / 14, (i * 7) % 4
        a, b = at(z, 1), at(z, -1)
        kit.lines("rung", [[tuple(a), tuple((a + b) / 2)]], colors[pair], 0.038, 3)
        kit.lines("rung", [[tuple((a + b) / 2), tuple(b)]], colors[pair ^ 1], 0.038, 3)


def clock():
    """Its hands run: time passes."""
    face = kit.surface("clock_face", lambda k: {"Base Color": "#fffdf4", "Emission Color": "#fffdf4", "Emission Strength": 0.22 * kit.bright}, roughness=0.5)
    o = kit.lathe("clock_rim", fine([(0.84, -0.12), (0.95, -0.1), (0.99, 0.0), (0.95, 0.1), (0.86, 0.14), (0.83, 0.06)]), chrome("clock_rim", "#c9503f", 0.25), 72, ends=False)
    o.rotation_euler.x = math.pi / 2
    o = kit.lathe("clock_face", [(0.0, -0.05), (0.88, -0.05), (0.88, 0.05), (0.0, 0.05)], face, 72, smooth=False)
    o.rotation_euler.x = math.pi / 2
    ink, red = kit.paint("clock_ink", "#1f2937", rough=0.5, glow=0.2), kit.paint("clock_red", "#e2382e", glow=1.0)
    for i in range(12):
        a, big = math.tau * i / 12, i % 3 == 0
        long = 0.17 if big else 0.09
        o = sets.cube("clock_mark", ((0.76 - long / 2) * math.sin(a), -0.07, (0.76 - long / 2) * math.cos(a)), (0.065 if big else 0.035, 0.03, long), ink)
        o.rotation_euler = (0, a, 0)
    t = np.maximum(kit.since(), 0)
    for name, long, wide, mat, spin, y in (("hour", 0.42, 0.075, ink, -1.05 + t * 0.19, -0.1), ("minute", 0.64, 0.055, ink, 0.9 + t * 2.3, -0.13), ("second", 0.7, 0.022, red, np.floor(t * 8) * math.tau / 60, -0.16)):
        hand = kit.solid(f"clock_{name}", [(x * wide * (1 if z < 0.5 else 0.45), d * 0.012, -0.12 + z * (long + 0.12)) for x in (-0.5, 0.5) for d in (-1, 1) for z in (0, 1)],
                         [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], mat, smooth=False)
        kit.move(hand, at=(0 * t, y - (0.13 if kit.blocky() else 0) + 0 * t, 0 * t), spin=spin)
    o = kit.lathe("clock_pin", [(0.0, 0.0), (0.055, 0.0), (0.055, 0.1), (0.0, 0.12)], red, 24)
    o.rotation_euler.x, o.location.y = math.pi / 2, -0.07


def rocket():
    """Stands on its jet of fire."""
    def skin(k):
        _, _, up = k.xyz(k.here())
        color = k.ramp((up + 1) * 0.5, (0.0, "#d8dee8"), (0.34, "#e2382e"), (0.37, "#f4f6fa"), (0.69, "#f4f6fa"), (0.7, "#e2382e"))
        k.nt.nodes["Color Ramp"].color_ramp.interpolation = "CONSTANT"
        return {"Base Color": color, "Emission Color": color, "Emission Strength": 0.16 * kit.bright}
    hull = fine([(0.2, -0.42), (0.27, -0.3), (0.33, -0.05), (0.34, 0.2), (0.3, 0.48), (0.2, 0.76), (0.09, 0.94), (0.0, 1.02)])
    kit.lathe("rocket", hull, kit.surface("rocket", skin, roughness=0.25, coat_weight=0.7), 48)
    steel, red = chrome("rocket_steel", "#8f99a6"), glossy("rocket_fin", "#a81a1a", "#ff4a3a")
    kit.lathe("nozzle", [(0.13, -0.42), (0.14, -0.46), (0.2, -0.58), (0.17, -0.58), (0.1, -0.46)], steel, 32)
    o = kit.lathe("port_ring", [(0.1, 0.0), (0.15, 0.0), (0.15, 0.06), (0.11, 0.08), (0.1, 0.05)], steel, 32, ends=False)
    o.rotation_euler.x, o.location = math.pi / 2, (0, -0.29, 0.28)
    o = kit.sphere("port", 0.11, kit.surface("port", lambda k: {"Base Color": "#3fb0f0", "Emission Color": "#8fdcff", "Emission Strength": 0.7 * kit.bright}, roughness=0.05), 24)
    o.scale, o.location = (1, 0.35, 1), (0, -0.32, 0.28)
    outline = [(0.0, 0.0), (0.0, 0.42), (0.16, 0.2), (0.27, -0.06), (0.27, -0.26), (0.13, -0.12)]
    for i in range(4):
        fin = kit.solid("fin", [(x, y, z) for y in (-0.03, 0.03) for x, z in outline],
                        [tuple(range(5, -1, -1)), tuple(range(6, 12)), *((j, (j + 1) % 6, (j + 1) % 6 + 6, j + 6) for j in range(6))], red, smooth=False)
        a = math.pi / 2 * i + math.pi / 5
        fin.location, fin.rotation_euler.z = (0.29 * math.cos(a), 0.29 * math.sin(a), -0.3), a


def rocket_flying():
    (blocks if kit.blocky() else lambda _, make: make())("rocket", rocket)
    for shift, y, size in ((0.0, 0.1, 1.0), (5.3, 0.0, 0.62)):
        o = burning("jet", 0.5 * size, 0.55 * size, (0, y, -0.55 - 0.45 * size), shift, 2.4)
        o.rotation_euler.y = math.pi  # downwards
    kit.halo("jet_halo", "#ff8a2a", 0.75, 1.4, 0.7, at=(0, 0.2, -0.8), pulse=kit.flicker(2, 0.3))


def battery():
    """Charges, one bar after the other."""
    kit.lathe("battery", fine([(0.0, -0.95), (0.4, -0.95), (0.46, -0.9), (0.46, -0.72), (0.46, 0.55), (0.46, 0.66), (0.4, 0.72), (0.0, 0.72)], 4), glossy("battery", "#15181f", "#3a4250", 0.1), 48)
    copper = chrome("copper", "#e08a4a", 0.22)
    kit.lathe("battery_top", [(0.0, 0.5), (0.475, 0.5), (0.475, 0.64), (0.41, 0.735), (0.17, 0.74), (0.17, 0.88), (0.13, 0.91), (0.0, 0.91)], copper, 48)
    kit.lathe("battery_foot", [(0.0, -0.97), (0.41, -0.97), (0.475, -0.9), (0.475, -0.82), (0.0, -0.82)], copper, 48)
    t = np.maximum(kit.since() - 0.4, 0) % 3.4
    for i in range(4):
        on = np.clip((t - 0.5 * i) * 6, 0, 1)
        color = ("#ff4a2e", "#ffb52e", "#8fe03a", "#35d455")[i]
        bar = kit.surface("bar", lambda k: {"Base Color": k.mix(k.track(on), "#232a33", color), "Emission Color": color, "Emission Strength": (0.05 + 0.75 * k.track(on)) * kit.bright}, roughness=0.3)
        z = -0.72 + 0.3 * i
        kit.lathe("bar", [(0.44, z), (0.475, z), (0.475, z + 0.22), (0.44, z + 0.22)], bar, 48, smooth=False, ends=False)


def magnet():
    """A horseshoe; its field pulses between the ends."""
    def half(side):
        return [(side * 0.5, 0, 0.62), (side * 0.5, 0, 0.0)] + [(side * 0.5 * math.cos(a), 0, -0.14 - 0.5 * math.sin(a)) for a in (math.pi / 2 * i / 14 for i in range(15))]
    for side, low, high in ((-1, "#a80f1e", "#ff3a3a"), (1, "#1a3fb0", "#4f8fff")):
        kit.lines("magnet", [half(side)], glossy("magnet", low, high, 0.2), 0.2, 6)
        o = kit.lathe("magnet_tip", fine([(0.0, 0.34), (0.19, 0.34), (0.212, 0.36), (0.212, 0.63), (0.19, 0.66), (0.0, 0.66)], 3), chrome("magnet_tip"), 40)
        o.location.x = side * 0.5


def magnet_working():
    (blocks if kit.blocky() else lambda _, make: make())("magnet", magnet)

    def field(k):
        u, v = k.uv()
        up = (v + 1) * 0.5
        r = ((abs(u) - 0.0) ** 2 * 1.0 + (up * 1.15) ** 2).sqrt()
        line = k.smooth(0.55, 0.95, ((r * 24 - k.clock() * 7).sin() * 0.5 + 0.5))
        return k.mix((u + 1) * 0.5, "#ff6a5a", "#6aa8ff"), (line * (1 - r).clip() * k.smooth(0.18, 0.4, r) * k.smooth(0.0, 0.1, up) * 3.0).clip(), 2.0
    kit.quad("field_halo", kit.sprite("field", field), 1.0, 0.42, (0, 0.1, 1.06))


def trophy():
    gold = kit.surface("cup", lambda k: {"Base Color": "#ffc03a", "Emission Color": "#c97a08", "Emission Strength": 0.3 * kit.bright}, metallic=0.85, roughness=0.16)
    kit.lathe("cup", fine([(0.0, -0.58), (0.3, -0.58), (0.27, -0.5), (0.1, -0.42), (0.075, -0.3), (0.12, -0.16), (0.1, -0.1), (0.3, 0.0), (0.47, 0.25), (0.53, 0.6), (0.56, 0.92), (0.6, 0.95), (0.57, 0.98), (0.52, 0.95), (0.48, 0.6), (0.38, 0.25), (0.0, 0.1)]), gold, 64)
    for side in (-1, 1):
        ear = [(side * x, 0, z) for x, z in fine([(0.0, 0.84), (0.53, 0.84), (0.8, 0.82), (0.88, 0.62), (0.76, 0.36), (0.44, 0.18)], 6)[6:]]
        kit.lines("ear", [ear], gold, 0.045, 4)
    wood = glossy("trophy_foot", "#2a140a", "#5c3018", 0.08)
    kit.lathe("trophy_foot", [(0.0, -0.95), (0.42, -0.95), (0.42, -0.72), (0.36, -0.68), (0.36, -0.58), (0.0, -0.58)], wood, 48, smooth=False)
    o = kit.puffed("trophy_star", STAR, kit.surface("trophy_star", lambda k: {"Base Color": "#fff3c0", "Emission Color": "#ffe27a", "Emission Strength": 0.5 * kit.bright}, metallic=0.5, roughness=0.2), 0.12, pointed=True)
    o.scale, o.location = (0.25, 0.6, 0.25), (0, -0.5, 0.55)


def music_note():
    ink = glossy("note", "#5a1fc0", "#ff4fb0", 0.35, 0.12)
    for x, z in ((-0.5, -0.66), (0.42, -0.5)):
        o = kit.sphere("note_head", 0.3, ink, 32)
        o.location, o.scale, o.rotation_euler.y = (x, 0, z), (1.0, 0.62, 0.72), -0.4
        kit.lines("note_stem", [[(x + 0.24, 0, z + 0.05), (x + 0.24, 0, z + 1.32)]], ink, 0.055, 4)
    kit.solid("note_beam", [(x, y, z + up) for x, z in ((-0.315, 0.62), (0.715, 0.8)) for y in (-0.07, 0.07) for up in (0.0, 0.25)], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], ink, smooth=False)


def capsule(x, z, a, b, r0, r1):
    """How far places are outside a line from a to b that gets thinner from r0 to r1; less than 0 inside."""
    dx, dz = b[0] - a[0], b[1] - a[1]
    t = np.clip(((x - a[0]) * dx + (z - a[1]) * dz) / (dx * dx + dz * dz), 0, 1)
    return np.hypot(x - a[0] - t * dx, z - a[1] - t * dz) - (r0 + (r1 - r0) * t)


# the heel and the toes of a dinosaur on two legs, as they're found in stone: (from, to, thick, thin)
TRACK = (((0.0, -0.56), (0.0, -0.3), 0.17, 0.24), ((0.0, -0.25), (0.0, 0.3), 0.19, 0.15), ((0.0, 0.3), (0.02, 0.7), 0.14, 0.02),
         ((-0.08, -0.28), (-0.42, 0.14), 0.18, 0.13), ((-0.42, 0.14), (-0.62, 0.46), 0.12, 0.02), ((0.08, -0.28), (0.42, 0.14), 0.18, 0.13), ((0.42, 0.14), (0.62, 0.46), 0.12, 0.02))


def track_at(x, z):
    return np.min([capsule(x, z, *toe) for toe in TRACK], axis=0)


def footprint():
    """A dinosaur's footprint in a slab of stone."""
    kit.flat("slab", [(0.98 * x, 0.98 * z) for x, z in kit.ring(24, 1.0)], kit.paint("slab", "#d2a56d", rough=0.9), 0.3)
    n = 13
    step = 2 / n
    cells = [(-1 + step * (i + 0.5), -1 + step * (j + 0.5)) for i in range(n) for j in range(n)]
    sets.boxes("track", [((x, 0, z), (step, 0.06, step)) for x, z in cells if track_at(x, z) < 0.01], kit.paint("track", "#5f3d22", rough=0.95, glow=0.5), (0, -0.16, 0))


def real_footprint():
    across, round_ = 64, 160
    rng = random.Random(8)
    waves = [(n, rng.uniform(0, math.tau), 0.035 / n ** 0.5) for n in (2, 3, 5, 8, 13)]
    points, faces = [], []
    for i in range(across + 1):
        for j in range(round_):
            a, r = math.tau * j / round_, i / across
            far = r * 0.96 * (1 + sum(much * math.sin(n * a + shift) for n, shift, much in waves))
            points.append((far * math.cos(a), 0.0, far * math.sin(a)))
    at = np.array(points)
    out = track_at(at[:, 0], at[:, 2])
    inside = np.clip((0.05 - out) / 0.16, 0, 1)
    edge = np.clip((np.repeat(np.arange(across + 1), round_) / across - 0.9) / 0.1, 0, 1)
    # pressed in, with the mud that was pushed up around it, and rounded off at the edge of the slab
    at[:, 1] = -0.16 + 0.17 * inside ** 2 * (3 - 2 * inside) - 0.05 * np.exp(-((out - 0.09) / 0.05) ** 2) + 0.1 * edge ** 2
    at[:, 1] += 0.008 * np.sin(at[:, 0] * 17 + 3 * np.sin(at[:, 2] * 5)) * np.sin(at[:, 2] * 13)
    back = at[-round_:] * (0.97, 0, 0.97) + (0, 0.16, 0)
    for i in range(across + 1):
        for j in range(round_):
            k = (j + 1) % round_
            faces.append((i * round_ + j, i * round_ + k, (i + 1) * round_ + k, (i + 1) * round_ + j))
    faces.append(tuple((across + 1) * round_ + j for j in reversed(range(round_))))

    def stone(k):
        x, y, z = k.xyz(k.here())
        rough = k.noise(k.here(), 5.0, 5)
        fine = k.noise(k.here(), 24.0, 3)
        color = k.mix(k.smooth(0.3, 0.7, rough * 0.7 + fine * 0.3), "#b07c48", "#e2bb84")
        color = k.mix(k.smooth(-0.15, -0.01, y) * (1 - k.smooth(0.84, 0.93, (x * x + z * z).sqrt())), color, "#4a2c17")  # darker where it's deep
        return {"Base Color": color, "Emission Color": color, "Emission Strength": 0.16 * kit.bright}
    kit.solid("footprint", [tuple(p) for p in np.concatenate([at, back])], faces, kit.surface("footprint", stone, roughness=0.9))


def blocks(name, make, cell=0.145):
    """Builds something out of cubes, from what `make` makes. What moves by itself stays apart, and lines stay thin."""
    before = set(bpy.data.objects)
    make()
    made = [o for o in bpy.data.objects if o not in before]
    still = [o for o in made if o.type in ("MESH", "CURVE") and not o.animation_data and "orbit" not in o.name]
    bpy.context.view_layer.update()
    points, faces, looks, mats = [], [], [], []
    graph = bpy.context.evaluated_depsgraph_get()
    for o in still:
        mesh = bpy.data.meshes.new_from_object(o.evaluated_get(graph))
        start, mat = len(points), o.data.materials[0]
        if mat not in mats:
            mats.append(mat)
        points += [tuple(o.matrix_world @ v.co) for v in mesh.vertices]
        faces += [tuple(start + i for i in p.vertices) for p in mesh.polygons]
        looks += [mats.index(mat)] * len(mesh.polygons)
        bpy.data.meshes.remove(mesh)
    for o in still:
        bpy.data.objects.remove(o)
    whole = kit.solid(name, points, faces, None, smooth=False)
    for m in mats:
        whole.data.materials.append(m)
    whole.data.polygons.foreach_set("material_index", looks)
    whole.data = sets.voxel_mesh(whole.data, cell)
    for o in made:
        if o not in still and o.type == "MESH" and not o.name.endswith("_") and len(o.data.polygons) > 20:
            o.data = sets.voxel_mesh(o.data, 0.15)
    return whole


def part(name):
    """Only the thing itself, without its glow, its light and its sparks: one of many in a shower."""
    made = kit.grouped(f"{name}_part", (PLAIN if kit.blocky() else REAL)[name])
    for o in list(made.children):
        if o.type == "LIGHT" or "halo" in o.name or "spark" in o.name or "ember" in o.name:
            bpy.data.objects.remove(o)
    return made


def sway(size=0.3, speed=1.3):
    return lambda t: {"turn": size * np.sin(t * speed)}


def beat(t):
    """Two quick beats and a pause, as a heart does."""
    p = (t * 1.15) % 1.0
    both = np.exp(-((p - 0.12) / 0.055) ** 2) + 0.65 * np.exp(-((p - 0.34) / 0.07) ** 2)
    return {"scale": 1 + 0.11 * both}


def wiggle(t):
    """Still for a while, and then something moves inside."""
    p = t % 1.6
    return {"spin": np.where(p < 0.6, 0.16 * np.sin(p * 31) * np.sin(np.pi * np.clip(p / 0.6, 0, 1)), 0)}


def wobble(t):
    s = 0.045 * np.sin(t * 7.5)
    return {"scale": (1 - s, 1 - s, 1 + s), "turn": 0.25 * np.sin(t * 1.3)}


def search(t):
    return {"at": (0.14 * np.sin(t * 1.7), 0 * t, 0.1 * np.sin(t * 3.4)), "spin": 0.1 * np.sin(t * 1.7 + 0.6)}


def sail(t):
    return {"spin": 0.28 * np.sin(t * 1.9), "turn": 0.45 * np.sin(t * 1.3 + 1), "lean": 0.2 * np.sin(t * 1.6)}


def toss(t):
    """A pan that is shaken over the fire now and then."""
    p = t % 2.4
    return {"spin": np.where(p < 0.7, 0.12 * np.sin(p * 27) * np.sin(np.pi * np.clip(p / 0.7, 0, 1)), 0), "turn": 0.2 * np.sin(t * 1.1)}


# how they move by themselves, from the moment in which they appear
MOVES = {
    "raindrop": wobble, "heart": beat, "egg": wiggle, "magnifying-glass": search, "leaf": sail,
    "planet": lambda t: {"turn": 0.55 * t, "spin": np.full_like(t, 0.35)},
    "coin": lambda t: {"turn": np.where(t < 1.1, 9.0 * t - 4.1 * t ** 2, 4.94 + 0.0 * t) + 0.45 * np.sin(np.maximum(t - 1.1, 0) * 1.4)  - 4.94 + math.tau},
    "star": lambda t: {"turn": 0.55 * np.sin(t * 1.5), "spin": 0.08 * np.sin(t * 2.1), "scale": 1 + 0.035 * np.sin(t * 4)},
    "crystal": lambda t: {"turn": 0.6 * t}, "snowflake": lambda t: {"spin": 0.35 * t, "turn": 0.5 * np.sin(t * 1.2)},
    "cloud": lambda t: {"scale": (1 + 0.025 * np.sin(t * 1.4), np.ones_like(t), 1 + 0.03 * np.sin(t * 1.4 + 1.5))},
    "moon": sway(0.12, 0.8), "sun": sway(0.1, 0.8), "light-bulb": sway(0.25),
    "atom": lambda t: {"turn": 0.35 * np.sin(t * 0.9), "spin": 0.12 * np.sin(t * 1.3)}, "dna": lambda t: {"turn": 1.1 * t}, "clock": sway(0.22, 1.1),
    "rocket": lambda t: {"at": (0.018 * np.sin(t * 41), 0 * t, 0.07 * np.sin(t * 2.3) + 0.012 * np.sin(t * 53)), "spin": 0.14 + 0.09 * np.sin(t * 1.6), "turn": 0.5 * np.sin(t * 0.9)},
    "battery": sway(0.3), "magnet": lambda t: {"turn": 0.25 * np.sin(t * 1.2), "at": (0.01 * np.sin(t * 47), 0 * t, 0.01 * np.sin(t * 39))},
    "trophy": lambda t: {"turn": 0.5 * np.sin(t * 1.1), "scale": 1 + 0.02 * np.sin(t * 3)},
    "dinosaur-footprint": sway(0.4, 1.2), **{name: sway(0.45, 1.1) for name in food.NAMES}, "frying-pan": toss, "meal": sway(0.3, 1.0),
    "music-note": lambda t: {"spin": 0.2 * np.sin(t * 6.3), "at": (0 * t, 0 * t, 0.1 * np.abs(np.sin(t * 6.3)))},
}
# what stays as it is while the object turns: (glows, reflections)
SHINES = {
    "star": [(0.0, -0.45, 0.42, 0.5, 2.1, 0.3), (-0.5, -0.4, 0.2, 0.3, 2.1, 1.3)], "coin": [(-0.42, -0.3, 0.5, 0.5, 2.3, 0.4), (0.5, -0.3, -0.3, 0.3, 2.3, 1.6)],
    "crystal": [(0.02, -0.5, 0.72, 0.5, 1.9, 0.5), (-0.38, -0.5, 0.1, 0.3, 1.9, 1.4), (0.42, -0.5, 0.25, 0.32, 2.5, 0.9)], "snowflake": [(0.3, -0.2, 0.55, 0.35, 1.7, 0.2), (-0.45, -0.2, -0.2, 0.3, 1.7, 1.0)],
    "magnifying-glass": [(-0.62, -0.3, 0.68, 0.45, 2.2, 0.6)], "trophy": [(-0.34, -0.7, 0.8, 0.5, 2.0, 0.3), (0.3, -0.7, 0.1, 0.3, 2.0, 1.2)],
    "clock": [(-0.6, -0.3, 0.68, 0.4, 2.6, 0.8)], "music-note": [(-0.58, -0.4, -0.58, 0.35, 2.1, 0.4)],
    "apple": [(-0.36, -0.8, 0.3, 0.4, 2.4, 0.5)], "milk": [(-0.4, -0.7, 0.5, 0.35, 2.6, 0.7)],
}
GLOWS = {"trophy": ("#ffcf3a", 1.6, 1.1, 0.45), "atom": ("#6ab8ff", 1.5, 1.0, 0.4), "star": ("#ffcf3a", 1.6, 1.3, 0.55), "heart": ("#ff5a74", 1.6, 1.0, 0.4)}
PLAIN_GLOWS = {"sun": ("#ffb02e", 1.7, 1.5, 0.9), "moon": ("#cfdcff", 1.4, 1.0, 0.5), "lightning": ("#ffe14d", 1.4, 1.2, 0.6), "light-bulb": ("#ffd45a", 1.7, 1.4, 0.8), "crystal": ("#a56bff", 1.5, 1.1, 0.5)}


def make(name):
    """An object about 2 high around the origin, that faces the camera and already moves by itself."""
    plain = kit.blocky()
    body = kit.grouped(f"{name}_body", (PLAIN if plain else REAL)[name])
    t = np.maximum(kit.since(), 0)
    how = sway(0.5) if plain and name == "crystal" else MOVES.get(name)  # the block one is flat
    still = [o for o in body.children if "halo" in o.name]
    for o in still:  # a glow doesn't turn with what glows
        o.parent = None
    if how:
        kit.move(body, **how(t))
    glows = {**GLOWS, **PLAIN_GLOWS} if plain else GLOWS
    if name in glows:
        kit.halo(f"{name}_halo", *glows[name], pulse=how(t)["scale"] ** 4 if name == "heart" else None)
    if not plain:
        for x, y, z, size, every, shift in SHINES.get(name, ()):
            kit.glint((x, y, z), size, every, shift)


PLAIN = {
    "raindrop": raindrop, "sun": sun, "moon": moon, "planet": planet, "star": star, "heart": heart, "cloud": cloud,
    "lightning": lightning, "flame": real_flame, "snowflake": snowflake, "leaf": leaf, "egg": egg, "coin": coin,
    "light-bulb": light_bulb, "crystal": crystal, "magnifying-glass": magnifying_glass,
    "atom": lambda: blocks("atom", atom, 0.13), "dna": lambda: blocks("dna", dna, 0.085), "clock": lambda: blocks("clock", clock), "rocket": rocket_flying,
    "battery": lambda: blocks("battery", battery, 0.1), "magnet": magnet_working, "trophy": lambda: blocks("trophy", trophy, 0.105), "music-note": lambda: blocks("music-note", music_note),
    "dinosaur-footprint": footprint,
    **{name: (lambda name=name: blocks(name, food.FOOD[name], food.CELLS[name])) for name in food.NAMES},
}
REAL = {
    "raindrop": real_raindrop, "sun": real_sun, "moon": real_moon, "planet": real_planet, "star": real_star, "heart": real_heart,
    "cloud": real_cloud, "lightning": real_lightning, "flame": real_flame, "snowflake": real_snowflake, "leaf": real_leaf, "egg": real_egg,
    "coin": real_coin, "light-bulb": real_light_bulb, "crystal": real_crystal, "magnifying-glass": real_magnifying_glass,
    "atom": atom, "dna": dna, "clock": clock, "rocket": rocket_flying, "battery": battery, "magnet": magnet_working, "trophy": trophy, "music-note": music_note,
    "dinosaur-footprint": real_footprint, **food.FOOD,
}
SHAPES = {name: (lambda name=name: make(name)) for name in REAL}
