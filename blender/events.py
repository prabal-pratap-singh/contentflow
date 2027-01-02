"""
Effects in which something happens: an explosion, fireworks, a volcano, a tornado, an earthquake, a meteor, northern
lights, rays of the sun, a portal, electricity, a puff of smoke, a splash, sound, a shower of objects. Each is called
by effects.build as maker(effect, stage, crowd), like those in weather.py.

Smoke and fire are many soft pictures with a light and a dark side. What flies is calculated from the moment it
started, with the drag of the air, so it's quick at first and then sinks, as in a film.
"""
import math
import random

import bpy
import numpy as np
from mathutils import Vector

import fxkit as kit
import objects
import sets
import shots
import weather

TAU = math.tau


def start_of(e):
    """When it begins, in seconds; long ago for what was there before the scene."""
    return (e["first"] - 1) / kit.fps


def since(k, e, delay=0.0):
    """In a swarm: seconds since it began, 0 before."""
    return (k.time() - start_of(e) - delay).max(0.0)


def pulse(e, rise, fall, delay=0.0):
    """A flash, frame by frame: how bright it is."""
    t = kit.seconds() - start_of(e) - delay
    return np.where(t < 0, 0, np.where(t < rise, t / max(rise, 1e-6), np.exp(-np.maximum(t - rise, 0) / fall)))


def grounded(e, stage, y, far=0.6):
    """A place on the ground: with whom it is meant, or where there is room."""
    act = stage.acts.get(e.get("on"))
    if act:
        return act.home + act.walked(max(1, e["first"]))
    return Vector((weather.gap(stage, stage.slot(e, 1) * stage.half_width(y) * far, y), y, 0))


def behind_set(stage, x, y, z):
    """How deep one can look from the camera towards a place: the depth of what is in the way, or `y`."""
    scene, graph = bpy.context.scene, bpy.context.evaluated_depsgraph_get()
    at = Vector((shots.AIM.x, shots.AIM.y - stage.distance, shots.AIM.z))
    goal = Vector((x, y, z))
    way = (goal - at).normalized()
    for _ in range(12):  # the actors and other effects don't count
        hit, place, _, _, o, _ = scene.ray_cast(graph, at, way, distance=(goal - at).length)
        if not hit:
            return y
        if place.y > 3.4 and not o.name.startswith("fx_"):
            return place.y
        at = place + way * 0.05
    return y


def open_sky(stage, y, places, low=0.45, high=0.95):
    """Where there is the most sky at a depth: (which of the places, as shares of the half width; how deep). Where
    houses fill the picture it's in front of them."""
    half, top, found = stage.half_width(y), stage.top(y), []
    for x in places:
        deep = sorted(behind_set(stage, (x + d) * half, y, top * (low + (high - low) * i / 4)) for d in (-0.12, 0.12) for i in range(5))
        found.append((sum(d >= y for d in deep), x, deep[len(deep) // 2]))
    _, x, deep = max(found, key=lambda f: f[0])  # the first of the best
    return x, y if deep >= y else max(4.0, deep - 1.2)


def horizon(stage, x, y):
    """How high something at a depth has to be to be seen above the land."""
    top = stage.top(y)
    return next((top * i / 16 for i in range(12) if behind_set(stage, x, y, top * i / 16) >= y), 0.0)


def round_way(k, flat=1.0):
    """A random direction: (x, y, z) of length 1, for swarms."""
    up, around = k.dice(-1, 1), k.dice(0, TAU)
    wide = (1 - up * up).sqrt()
    return wide * around.cos(), wide * around.sin() * flat, up


def billow(k, age, erode=0.55, scale=1.5):
    """The shape and the light of a puff of smoke on a quad: (how much it covers, 0 in the shadow … 1 in the light)."""
    u, v = k.uv()
    r = (u * u + v * v).sqrt()
    own = k.own() * 37
    spots = k.grain(k.vec(u + own, v - own, age * 0.9), scale, 2.6, 0.6)
    cover = k.smooth(0.0, 0.42, 1 - r - (spots - 0.36).max(0.0) * 1.3 - erode * age * spots)
    return cover, k.smooth(-0.75, 0.85, v * 0.75 - u * 0.35 + (spots - 0.5) * 2.0)


def smoke_mat(name, dark, light, much, bright, hot=None):
    """Smoke that thins out with its `age`; `hot` ones glow from within while they're young."""
    def draw(k):
        age = k.told("age")
        cover, lit = billow(k, age)
        color, power = k.mix(lit, dark, light), bright
        if hot:
            heat = ((1 - age * hot) * 1.25 - (1 - lit) * 0.45).clip()
            color = k.mix(k.smooth(0.02, 0.3, heat), color, k.ramp(heat, (0.05, "#7a1204"), (0.35, "#f0500c"), (0.62, "#ffae22"), (0.95, "#fff3c4")))
            power = bright + 2.0 * k.smooth(0.1, 0.8, heat)
        return color, (cover * much * (1 - k.smooth(0.45, 1.0, age))).clip(), power
    return kit.sprite(name, draw)


def ball(name, color, strength):
    """A small thing that glows, or a small cube in the blocky styles."""
    mat = kit.sprite(name, lambda k: (color if isinstance(color, str) else color(k), 1.0, strength if not callable(strength) else strength(k)))
    if not kit.blocky():
        return kit.sphere(name, 1, mat, 6)
    return kit.solid(name, [(x, y, z) for x in (-0.8, 0.8) for y in (-0.8, 0.8) for z in (-0.8, 0.8)], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], mat, smooth=False)


def rocks(name, color_a="#2b2623", color_b="#6b625a", glow=0.0):
    """A stone with edges."""
    rng = random.Random(name)
    o = sets.cube(f"fx_{name}", (0, 0, 0), (2, 2, 2), None) if kit.blocky() else sets.ico(f"fx_{name}", (0, 0, 0), (1, 1, 1), None, subdivisions=1)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    for v in o.data.vertices:
        v.co *= 1 if kit.blocky() else rng.uniform(0.65, 1.15)
    o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))
    o.data.materials.clear()
    o.data.materials.append(kit.surface(name, lambda k: {"Base Color": k.mix(k.own(), color_a, color_b), "Emission Color": "#ff5a14", "Emission Strength": glow * kit.bright}, roughness=0.95))
    return o


def thrown(k, t, way, speed, drag, sink):
    """Where something is that was thrown in a direction (x, y, z), `t` seconds later."""
    slow = (1 - (t * -drag).exp()) / drag
    return way[0] * speed * slow, way[1] * speed * slow, (way[2] * speed + sink / drag) * slow - sink / drag * t


def quake(e, much, rise=0.05, fall=0.5, delay=0.0):
    """Shakes the camera."""
    kit.shake(much * pulse(e, rise, fall, delay))


# ---- bangs --------------------------------------------------------------------------------
def explosion(e, stage, crowd):
    y = 4.2
    size = 0.42 * stage.half_width(y)
    act = stage.acts.get(e.get("on"))
    x = act.home.x * 1.3 if act else stage.slot(e, crowd) * 0.5 * stage.half_width(y)
    at = Vector((x, y, 0.75 * size))
    stage.look = at.copy()
    day = weather.daylight(stage)
    quake(e, 1.0)
    kit.halo("blast", "#ffdf9a", size * 5, 3.0, 1.0, at=at + Vector((0, 0.3, 0)), pulse=pulse(e, 0.03, 0.13))
    kit.lamp("blast_light", "#ffb060", 900 * size * kit.bright * (pulse(e, 0.03, 0.18) + 0.25 * pulse(e, 0.1, 0.7)), at + Vector((0, -1.2, 0.4)), 0.5)

    fire = kit.quad("fireball", smoke_mat("fireball", "#1d1a19", "#77706b", 0.95, 0.25 + 0.5 * day, hot=2.6))

    def boil(k):
        t = since(k, e, 0) - k.dice(0, 0.07)
        life = k.dice(1.6, 3.2)
        age = (t / life).clip()
        wx, wy, wz = round_way(k, 0.5)
        far = size * k.dice(0.55, 1.25) * (1 - (t.max(0.0) * -5.5).exp())
        lift = size * 1.1 * age ** 0.8 * k.dice(0.5, 1.6)
        grow = size * (0.3 + 0.62 * (1 - (t.max(0.0) * -4).exp()) + 0.5 * age) * k.dice(0.7, 1.15)
        return {"at": k.vec(at.x + wx * far, at.y + wy * far, (at.z + abs(wz) * far * 0.95 + lift - 0.25 * size).max(0.25 * size)), "size": grow * (t > 0.0) * (age < 0.995),
                "tell": {"age": age}, "turn": k.vec(0.0, k.dice(0, TAU) + age * k.dice(-1, 1), 0.0)}
    kit.swarm("fireball", fire, 46, boil)

    # sparks that draw a tail: each is a row of dots that follow each other
    tail = 7
    spark = ball("blast_spark", lambda k: k.ramp(k.told("age"), (0.0, "#fff6d0"), (0.35, "#ffb52e"), (1.0, "#e2380a")), lambda k: 5.0 * (1 - 0.7 * k.told("age")))

    def sparks(k):
        n = k.number()
        who, back = (n / tail).floor(), n % float(tail)
        t = (since(k, e) - back * 0.016).max(0.0)
        up, around = 0.12 + 0.95 * k.dice_of(who, 1.0), k.dice_of(who, 2.0) * TAU
        way = (around.cos(), around.sin() * 0.5, up)
        px, py, pz = thrown(k, t, way, size * (3.5 + 6.5 * k.dice_of(who, 3.0)), 1.6, 5.0)
        age = (t / (0.7 + 1.1 * k.dice_of(who, 4.0))).clip()
        return {"at": k.vec(at.x + px, at.y + py, (at.z + pz).max(0.02)), "size": 0.026 * size * (1 - back / (tail + 2)) * (1 - age) ** 0.5 * (t > 0.0), "tell": {"age": age}}
    kit.swarm("blast_sparks", spark, 75 * tail, sparks)

    def chunks(k):
        t = since(k, e)
        around = k.dice(0, TAU)
        px, py, pz = thrown(k, t, (around.cos(), around.sin() * 0.55, k.dice(0.5, 1.4)), size * k.dice(2.2, 5.5), 0.5, 7.0)
        z = at.z + pz
        flying = z > 0.04
        spin = t * k.dice(4, 14) * flying
        return {"at": k.vec(at.x + px, at.y + py, z.max(0.04)), "size": size * k.dice(0.02, 0.075) * (t > 0.0), "turn": k.vec(spin, k.dice(0, 6), spin)}
    kit.swarm("blast_rocks", rocks("blast_rock"), 42, chunks)

    def dust(k):
        t = since(k, e, 0.04)
        age = (t / k.dice(1.0, 1.9)).clip()
        around = k.dice(0, TAU)
        far = size * 3.2 * (1 - (t * -3.2).exp()) * k.dice(0.8, 1.1)
        return {"at": k.vec(at.x + around.cos() * far, at.y + around.sin() * far * 0.5, size * (0.16 + 0.2 * age)), "size": size * (0.2 + 0.5 * age) * (t > 0.0) * (age < 0.995), "tell": {"age": age}}
    kit.swarm("blast_dust", kit.quad("dust", smoke_mat("dust", "#7d6d5c", "#d9c9b2", 0.55, 0.25 + 0.6 * day)), 40, dust)


def fireworks(e, stage, crowd):
    _, y = open_sky(stage, 20.0, (0,))
    half, top = stage.half_width(y), stage.top(y)
    stage.look = Vector((0, 2.5, stage.top(2.5)))
    if stage.spec.get("timeOfDay") != "night":  # colours need a dark sky
        weather.gloom(e, stage, 0.3, 0.35, 0.8)
    rng = random.Random(f"{stage.spec.get('sceneId')}{e['first']}")
    colors = ["#ff3d5a", "#ffc23a", "#4fd8ff", "#8dff5a", "#c07aff", "#ff8a2a", "#ff6fd0"]
    rng.shuffle(colors)
    at, n, last = max(0.0, start_of(e)), 0, e["last"] / kit.fps
    while at < last - 0.9 and n < 9:
        color, second = colors[n % 7], colors[(n + 3) % 7]
        x = half * (0.0 if not n else rng.choice((-1, 1)) * rng.uniform(0.2, 0.7))
        z, size = top * rng.uniform(0.72, 0.98), half * rng.uniform(0.42, 0.68)
        rise, tail, count = 0.55, 7, 74
        up = {**e, "first": round(at * kit.fps) + 1}

        def rocket(k):
            n_ = k.number()
            t = k.time() - at - n_ * 0.02
            p = (t / rise).clip()
            fade = (t > 0.0) * (t < rise) * (1 - n_ / 22.0)
            return {"at": k.vec(x + 0.25 * (1 - p) * half * 0.3 + (n_ * 2.3).sin() * 0.02 * half, y, 0.5 + (z - 0.5) * (1 - (1 - p) ** 1.7)), "size": 0.011 * half * fade, "tell": {"age": n_ / 22.0}}
        kit.swarm("rocket", ball("rocket", lambda k: k.ramp(k.told("age"), (0.0, "#fff7d8"), (1.0, "#ff8a2a")), 4.0), 20, rocket)

        def star(k):
            who, back = (k.number() / tail).floor(), k.number() % float(tail)
            t = (since(k, up, rise) - back * 0.028).max(0.0)
            v = 2 * k.dice_of(who, 1.0) - 1
            around, wide = k.dice_of(who, 2.0) * TAU, (1 - v * v).sqrt()
            speed = size * 2.9 * (0.9 + 0.14 * k.dice_of(who, 3.0))
            px, py, pz = thrown(k, t, (wide * around.cos(), wide * around.sin(), v), speed, 2.6, 0.55 * size)
            age = (t / (1.25 + 0.5 * k.dice_of(who, 4.0))).clip()
            twinkle = 1 - 0.75 * k.smooth(0.5, 0.8, age) * ((t * 42 + who * 2.1).sin() > 0.1)
            return {"at": k.vec(x + px, y + py, z + pz), "size": 0.0125 * half * (1 - back / (tail + 3)) * (1 - age) ** 0.6 * twinkle * (t > 0.0), "tell": {"age": age, "kind": k.dice_of(who, 5.0)}}
        glow = ball("star", lambda k: k.mix(k.smooth(0.0, 0.16, k.told("age")), "#ffffff", k.mix(k.told("kind") > 0.72, color, second)), lambda k: 5.5 * (1 - 0.6 * k.told("age")))
        kit.swarm("stars", glow, count * tail, star)
        shine = pulse(up, 0.03, 0.3, rise)
        kit.halo("firework_glow", color, size * 1.9, 1.3, 0.55, at=(x, y + 0.5, z), pulse=shine)
        kit.lamp("firework_light", color, 60 * kit.bright * shine, (0.4 * x / half * stage.half_width(1), -1.5, 3.2), 1.0)
        at += rng.uniform(0.55, 0.95)
        n += 1


def volcano(e, stage, crowd):
    """A mountain far behind that grows out of the ground and erupts."""
    y = 26.0
    half, top = stage.half_width(y), stage.top(y)
    side = stage.slot(e, crowd)
    share, near = open_sky(stage, y, (0.5 * side,) if side else (0.15, -0.15, 0.4, -0.4))
    if near < y:  # between houses only a small one has room
        y = near
        half, top = stage.half_width(y), stage.top(y)
    x = share * half
    high, wide = horizon(stage, x, y) + 0.38 * top, 1.05 * half
    grow = 1.1
    stage.look = Vector((x * 0.15, 2.5, stage.top(2.5) * 0.9))
    weather.gloom(e, stage, 0.55, 0.45, 1.5)
    quake(e, 0.35, 0.3, 1.2)
    day = weather.daylight(stage)

    def rock(k):
        _, _, up = k.xyz(k.here())
        rough = k.noise(k.here(), 0.9, 6)
        px, _, _ = k.xyz(k.here())
        # lava finds its way down in streaks that move
        streak = k.noise(k.vec(px * 1.3, up * 0.22 + k.clock() * 0.22, 2.0), 1.1, 4)
        lava = k.smooth(0.54, 0.62, streak + 0.13 * (up / high - 0.45)) * k.smooth(0.15 * high, 0.55 * high, up)
        color = k.mix(k.smooth(0.3, 0.7, rough), "#2a2320", "#6a574a")
        return {"Base Color": color, "Emission Color": k.mix(lava, color, k.ramp(streak, (0.5, "#e02a04"), (0.66, "#ff8a1a"), (0.8, "#ffe08a"))), "Emission Strength": (0.06 * day + 3.2 * lava) * kit.bright}
    rng = random.Random(7)
    rim, wobble = 0.15, [(rng.uniform(0, TAU), rng.randint(2, 9)) for _ in range(6)]

    def bumps(a, n):
        return 1 + 0.05 * sum(math.sin(a * f + p + n * 0.35) for p, f in wobble) * (0.5 if n > 20 else 1)
    line = [(wide * (rim + (1 - rim) * (1 - h / 24) ** 2.1), high * h / 24) for h in range(25)] + [(wide * rim * 0.72, high * 0.95)]
    hill = kit.lathe("volcano", line, kit.surface("volcano", rock, roughness=0.95), 72, smooth=not kit.blocky(), bumps=bumps)
    t = kit.seconds() - start_of(e)
    come = np.clip(t / grow, 0, 1) if not e.get("already") else np.ones(kit.frames)
    come = 1 - (1 - come) ** 3
    kit.move(hill, at=(np.full(kit.frames, x), np.full(kit.frames, y), -0.4 - (1 - come) * high * 1.05))
    mouth = Vector((x, y, high - 0.4))
    hot = np.clip((t - grow * 0.8) * 3, 0, 1) * kit.flicker(3, 0.35)
    kit.halo("lava_glow", "#ff6a1c", wide * 0.7, 1.7, 0.8, at=mouth + Vector((0, 1.0, 0.08 * high)), pulse=hot)

    def column(k):
        life = 4.2
        run = since(k, e, grow * 0.85)
        phase = k.dice()
        age = (run / life + phase) % 1.0
        born = run > (age * life)  # not before the eruption
        lean = age ** 1.5 * wide * 0.55
        swirl = k.dice(-1, 1)
        return {"at": k.vec(mouth.x + swirl * wide * (0.07 + 0.34 * age) + lean, mouth.y + k.dice(-0.5, 0.5), mouth.z + age ** 0.75 * high * 1.35), "size": wide * (0.12 + 0.34 * age) * k.dice(0.75, 1.2) * born,
                "tell": {"age": age * 0.8}, "turn": k.vec(0.0, k.dice(0, TAU) + age * swirl, 0.0)}
    kit.swarm("ash", kit.quad("ash", smoke_mat("ash", "#231f20", "#857c78", 0.92, 0.2 + 0.55 * day, hot=5.0)), 80, column)
    tail = 5

    def lava(k):
        who, back = (k.number() / tail).floor(), k.number() % float(tail)
        life = 1.5
        run = since(k, e, grow * 0.85) - back * 0.03
        beat = run / life + k.dice_of(who, 1.0)
        again, age = beat.floor(), beat % 1.0
        around = k.dice_of(who, again) * TAU
        px, py, pz = thrown(k, age * life, (around.cos() * 0.34, -0.1, 1.0), high * (1.1 + 1.0 * k.dice_of(who, again)), 0.35, high * 1.55)
        return {"at": k.vec(mouth.x + px, mouth.y - 0.4 + py, mouth.z + pz), "size": wide * 0.011 * (1.2 - back / tail) * (run > (age * life)), "tell": {"age": age}}
    kit.swarm("lava", ball("lava", lambda k: k.ramp(k.told("age"), (0.0, "#fff0b0"), (0.4, "#ff9a1f"), (1.0, "#d92a05")), 4.0), 95 * tail, lava)


def meteor(e, stage, crowd):
    """Falls burning through the sky and hits the ground behind the horizon."""
    y = 34.0
    half, top = stage.half_width(y), stage.top(y)
    fall, size = 1.5, half * 0.08
    share, near = open_sky(stage, y, (-0.35, 0.0, 0.35), 0.2, 0.7)
    if near < y:
        y = near
        half, top = stage.half_width(y), stage.top(y)
        size = half * 0.08
    land = horizon(stage, share * half, y)
    a, b = Vector(((share + 1.5) * half, y, top * 1.2)), Vector((share * half, y, land + 0.02 * top))
    way, t = (b - a), kit.seconds() - start_of(e)
    stage.look = Vector((0, 2.5, stage.top(2.5)))
    p = np.clip(t / fall, 0, 1)
    there = ((t > 0) & (t < fall)).astype(float)
    spin = math.atan2(-way.normalized().z, way.normalized().x)

    def flame(k):
        u, v = k.uv()
        along = (u + 1) * 0.5  # 1 at the head
        torn = k.noise(k.vec(along * 5 + k.clock() * 7, v * 1.6, 0.0), 1.4, 4) - 0.5
        side = abs(v + torn * (1 - along) * 0.9)
        body = k.smooth(0.0, 0.5, (0.1 + 0.85 * along ** 1.5) - side) * k.smooth(0.0, 0.25, along) * (1 - k.smooth(0.93, 1.0, along))
        heat = body * (0.3 + 0.85 * along)
        return k.ramp(heat, (0.08, "#b81c05"), (0.4, "#ff6a12"), (0.7, "#ffc53a"), (0.95, "#fffbe2")), body * k.track(there), 3.2
    fire = kit.quad("meteor", kit.sprite("meteor", flame), size * 7, size * 1.7)
    back = -way.normalized() * size * 5.2
    kit.move(fire, at=[a[i] + way[i] * p + back[i] for i in range(3)], spin=np.full(kit.frames, spin))
    stone = rocks("meteor_rock", "#1a1513", "#3a2c25", glow=1.2)
    kit.move(stone, at=[a[i] + way[i] * p for i in range(3)], scale=size * there, spin=t * 5, turn=t * 3)

    def trail(k):
        part = k.number() / 60.0
        run = (since(k, e) - part * fall).max(0.0)
        age = (run / 2.6).clip()
        return {"at": k.vec(a.x + way.x * part + k.dice(-1, 1) * size * (0.4 + 2 * age), y + 0.5, a.z + way.z * part + k.dice(-1, 1) * size * (0.4 + 2 * age)), "size": size * (0.7 + 2.6 * age) * (run > 0.0) * (age < 0.995),
                "tell": {"age": age}, "turn": k.vec(0.0, k.dice(0, TAU), 0.0)}
    day = weather.daylight(stage)
    kit.swarm("meteor_trail", kit.quad("meteor_smoke", smoke_mat("meteor_smoke", "#4a4441", "#b9b0a8", 0.6, 0.25 + 0.6 * day, hot=5.0)), 60, trail)
    hit = pulse(e, 0.04, 0.45, fall)
    quake(e, 0.9, 0.04, 0.5, fall)
    kit.halo("impact", "#ffb45a", half * 1.1, 2.6, 1.0, at=(b.x, y - 0.8, b.z), pulse=hit)
    stage.flash = np.maximum(0.55 * hit, 0 if stage.flash is None else stage.flash)

    def dust(k):
        run = since(k, e, fall)
        age = (run / k.dice(1.8, 3.4)).clip()
        side, up = k.dice(-1, 1), k.dice(0.1, 1.0)
        far = 1 - (run * -2.6).exp()
        return {"at": k.vec(b.x + side * half * 0.34 * far * (1.1 - 0.5 * up), y - 0.5, b.z + up * top * 0.34 * far), "size": half * (0.07 + 0.14 * far) * (run > 0.0) * (age < 0.995), "tell": {"age": age}, "turn": k.vec(0.0, k.dice(0, TAU), 0.0)}
    kit.swarm("impact_dust", kit.quad("impact_dust", smoke_mat("impact_dust", "#4b3b30", "#c9a98a", 0.9, 0.25 + 0.6 * day, hot=3.0)), 44, dust)


def earthquake(e, stage, crowd):
    t = kit.seconds() - start_of(e)
    end = e["last"] / kit.fps - start_of(e)
    strong = np.clip(t / 0.3, 0, 1) * np.clip((min(end, 4.0) - t) / 0.8, 0, 1) * (0.75 + 0.25 * np.sin(t * 5))
    kit.shake(0.85 * np.clip(strong, 0, 1))
    day = weather.daylight(stage)
    shaking = np.clip(strong, 0, 1)

    def hop(k):  # stones that jump on the ground
        n = k.number()
        beat = k.time() * k.dice(1.8, 2.9) + k.dice()
        age = beat % 1.0
        up = 4 * age * (1 - age) * (0.05 + 0.4 * k.dice_of(n, beat.floor())) * k.track(shaking)
        spin = k.time() * k.dice(-6, 6) * k.track((shaking > 0.02).astype(float))
        return {"at": k.vec(k.dice(-3.2, 3.2), k.dice(-3.5, 6), 0.03 + up), "size": k.dice(0.015, 0.055) * k.track(np.clip(t * 4, 0, 1)), "turn": k.vec(spin, k.dice(0, 6), spin)}
    kit.swarm("pebbles", rocks("pebble", "#6a5d50", "#a3988a"), 130, hop)

    def dust(k):
        beat = k.time() * k.dice(0.4, 0.7) + k.dice()
        again, age, n = beat.floor(), beat % 1.0, k.number()
        x, y = -4.5 + 9 * k.dice_of(n, again), -1.5 + 11 * k.dice_of(n, again)
        return {"at": k.vec(x, y, 0.15 + 0.75 * age), "size": (0.18 + 0.75 * age) * (k.dice() < k.track(shaking)), "tell": {"age": age}, "turn": k.vec(0.0, k.dice(0, TAU), 0.0)}
    kit.swarm("quake_dust", kit.quad("quake_dust", smoke_mat("quake_dust", "#8d7a66", "#dccbb4", 0.42, 0.25 + 0.6 * day)), 46, dust)


def tornado(e, stage, crowd):
    y = 15.0
    side = stage.slot(e, crowd)
    share, near = open_sky(stage, y, (0.4 * side,) if side else (0.2, -0.2, 0.45, -0.45, 0.0), 0.3, 0.9)
    y = min(y, near)
    half, top = stage.half_width(y), stage.top(y) * 1.35
    there = kit.rising(e, 1.4, 1.2)
    weather.gloom(e, stage, 0.42, 0.75, 1.2)
    stage.look = Vector((share * 2, 2.5, stage.top(2.5) * 0.85))
    day = weather.daylight(stage)
    drift = lambda k: (share + 0.12 - 0.05 * k.time()) * half

    def funnel(k, h, t):
        """Its middle and its radius at a height (0–1): thin below, and bent."""
        bend = (t * 0.9 + h * 2.6).sin() * half * 0.1 * (0.25 + h) + (t * 0.37).sin() * half * 0.05
        return drift(k) + bend, half * (0.045 + 0.42 * h ** 1.9)

    def cloud(k):
        t, h = k.time(), k.dice() ** 0.8
        middle, r = funnel(k, h, t)
        r = r * k.dice(0.78, 1.05)
        a = k.dice(0, TAU) + t * (7.5 - 5.2 * h)
        front = (1 - a.sin()) * 0.5  # nearer to the camera
        return {"at": k.vec(middle + a.cos() * r, y + a.sin() * r * 0.6, 0.1 + h * top), "size": (half * 0.04 + r * 0.72) * (k.dice(0.001, 1) < k.track(there)), "tell": {"age": 0.12 + 0.25 * k.dice(), "front": front},
                "turn": k.vec(0.0, k.dice(0, TAU), 0.0)}

    def look(k):
        cover, lit = billow(k, k.told("age"), 0.3, 1.9)
        return k.mix(lit * 0.55 + 0.45 * k.told("front"), "#2c2e33", "#a7abb0"), cover * 0.5, 0.2 + 0.5 * day
    kit.swarm("tornado", kit.quad("tornado", kit.sprite("tornado", look)), 240, cloud)

    def skirt(k):  # the dust it tears up
        t = k.time()
        a, far = k.dice(0, TAU) + t * 5, half * k.dice(0.05, 0.24)
        middle, _ = funnel(k, 0.0, t)
        return {"at": k.vec(middle + a.cos() * far, y + a.sin() * far * 0.6 - 0.3, 0.2 + half * 0.1 * k.dice() ** 1.5), "size": half * k.dice(0.05, 0.11) * (k.dice(0.001, 1) < k.track(there)), "tell": {"age": 0.25 * k.dice()}, "turn": k.vec(0.0, a, 0.0)}
    kit.swarm("tornado_dust", kit.quad("tornado_dust", smoke_mat("tornado_dust", "#4f453b", "#b3a18b", 0.5, 0.2 + 0.5 * day)), 60, skirt)

    def things(k):
        t, h = k.time(), (k.dice() + k.time() * k.dice(0.06, 0.16)) % 1.0
        middle, r = funnel(k, h, t)
        a = k.dice(0, TAU) + t * (6.5 - 4 * h)
        return {"at": k.vec(middle + a.cos() * r * 1.25, y + a.sin() * r * 0.7, 0.2 + h * top), "size": half * k.dice(0.005, 0.014) * (k.dice(0.001, 1) < k.track(there)), "turn": k.vec(t * k.dice(3, 9), a, t * k.dice(3, 9))}
    kit.swarm("tornado_bits", rocks("tornado_bit", "#2a211a", "#6b4d33"), 90, things)


# ---- light ------------------------------------------------------------------------------------
def aurora(e, stage, crowd):
    """Northern lights: curtains of light that move slowly over the sky."""
    there = kit.rising(e, 1.6, 1.2)
    stage.look = Vector((0, 2.5, stage.top(2.5)))
    night = stage.spec.get("timeOfDay") == "night"
    if not night:
        weather.gloom(e, stage, 0.25, 0.2, 1.5)
    for n, (y, low, high, much) in enumerate(((46.0, 0.52, 0.62, 1.0), (50.0, 0.66, 0.55, 0.75), (54.0, 0.42, 0.45, 0.55))):
        half, top = stage.half_width(y), stage.top(y)

        def curtain(k):
            u, v = k.uv(1 / 40)
            t = k.clock() + n * 31
            fold = k.noise(k.vec(u * 1.1 + t * 0.03, 0.0, n * 4.0), 1.0, 2, t * 0.1) - 0.5
            up = (v + 1) * 0.5 - fold * 0.75 - 0.16  # the lower edge goes up and down
            rays = k.noise(k.vec(u * 9 + fold * 9 + t * 0.12, v * 0.16, 0.0), 1.4, 3, t * 0.16)
            fall = k.smooth(0.0, 0.07, up) * ((1 - up * 1.35).clip() ** 1.8)
            edge = k.smooth(0.0, 0.25, 1 - abs(u))
            color = k.ramp(up, (0.0, "#5dffa8"), (0.18, "#2ff08c"), (0.42, "#28c7c0"), (0.66, "#7a5cff"), (0.9, "#e04fd0"))
            return color, (fall * edge * (0.25 + 1.5 * k.smooth(0.3, 0.72, rays)) * much * 0.8 * k.track(there)).clip(), 1.15
        kit.quad("aurora", kit.sprite("aurora", curtain, shine=True), half * 1.35, top * high, (0, y, top * (low + high * 0.5)))
    kit.lamp("aurora_light", "#4dffb0", 45 * kit.bright * there * (0.85 + 0.15 * np.sin(kit.seconds() * 1.3)), (0, 2.0, 4.0), 2.0)


def sun_rays(e, stage, crowd):
    """Beams of sunlight that fall in from above, with dust that floats in them."""
    there, warm = kit.rising(e, 1.3, 1.2), "#ffe9b0" if stage.spec.get("timeOfDay") != "night" else "#c9d8ff"
    side = -1 if e.get("on") == "left" else 1
    light = 1.5 if stage.spec.get("timeOfDay") != "night" else 0.5
    for y, much in ((3.4, 0.75), (-0.4, 0.28)):
        half, top = stage.half_width(y), stage.top(y) * 1.25

        def rays(k):
            u, v = k.uv(1 / 40)
            x, down = (u * side - 1.15) * half * 1.3, (v - 1.25) * top * 0.62  # from a point outside the picture
            angle = x / (down.min(-0.01))
            far = (x * x + down * down).sqrt() / (top * 1.7)
            beams = k.grain(k.vec(angle * 5.5, k.clock() * 0.1, y), 1.0, 2)
            dust = k.grain(k.vec(u * 2 - k.clock() * 0.07, v * 2, y), 1.3, 2)
            return warm, (k.smooth(0.44, 0.7, beams) * (1 - far).clip() ** 0.8 * (0.75 + 0.5 * dust) * k.smooth(0.0, 0.3, 1 - abs(v)) * much * k.track(there)).clip(), light
        kit.quad("sun_rays", kit.sprite("sun_rays", rays), half * 1.3, top * 0.62, (0, y, top * 0.55))
    mote = ball("ray_mote", warm, 3.0)
    wide = stage.half_width(1.0) * 1.2

    def float_(k):
        t, a = k.time(), k.dice(0, TAU)
        blink = ((t * k.dice(0.6, 1.8) + a).sin()).max(0.0)
        return {"at": k.vec(k.dice(-wide, wide) + (t * 0.35 + a).sin() * 0.25, k.dice(-1.5, 3.2), k.dice(0.2, 3.4) + (t * 0.5 + a).cos() * 0.15), "size": 0.0075 * k.dice(0.5, 1.5) * blink * k.track(there)}
    kit.swarm("ray_dust", mote, 110, float_)


def portal(e, stage, crowd):
    """A round door of swirling light."""
    y = 2.6
    high = min(1.35, max(0.8, 0.62 * stage.heads(e)))
    spot = grounded(e, stage, y)
    spot.y = y
    at = Vector((spot.x, y, high * 1.04))
    stage.look = at.copy()
    there = kit.rising(e, 0.8, 0.6)

    def swirl(k):
        u, v = k.uv()
        r = (u * u + v * v).sqrt()
        t = k.clock()
        angle = k.get("ShaderNodeMath", operation="ARCTAN2")
        kit.plug(k.nt, v, angle.out.node.inputs[0])
        kit.plug(k.nt, u, angle.out.node.inputs[1])
        turn = angle + 3.2 / (r + 0.25) + t * 2.2  # the nearer to the middle, the further it's wound
        arms = k.noise(k.vec(turn.cos() * (r + 0.4), turn.sin() * (r + 0.4), t * 0.25), 2.2, 4)
        wave = k.noise(k.vec(angle.cos() * 2, angle.sin() * 2, 7.0), 1.6, 3, t * 1.1)
        rim = k.smooth(0.0, 0.16, 0.16 - abs(r - (0.8 + 0.07 * (wave - 0.5))))
        inside = 1 - k.smooth(0.74, 0.84, r)
        depth = k.ramp(arms * 0.9 + (1 - r) * 0.28, (0.3, "#12063a"), (0.5, "#3b1fb8"), (0.64, "#2f8fff"), (0.82, "#b9f4ff"))
        return k.mix(rim, depth, "#d8f6ff"), (inside * 0.96 + rim + (1 - r).clip() * 0.0 + (k.smooth(0.0, 0.3, 1 - r) * 0.35 * (1 - inside))).clip(), 0.8 + 2.6 * rim + 1.3 * k.smooth(0.55, 0.75, arms)
    door = kit.quad("portal", kit.sprite("portal", swirl), 1, 1)
    size = np.clip(there, 1e-3, 1)
    kit.move(door, at=(np.full(kit.frames, at.x), np.full(kit.frames, at.y), np.full(kit.frames, at.z)), scale=(size ** 2 * high * 0.92, size, size * high * 1.2))
    kit.halo("portal_halo", "#5a7bff", high * 2.3, 1.5, 0.8, at=at + Vector((0, 0.25, 0)), pulse=there * kit.flicker(2, 0.15))
    kit.lamp("portal_light", "#6f9bff", 90 * kit.bright * there * kit.flicker(4, 0.2), at + Vector((0, -0.8, 0)), 0.6)

    def sparks(k):
        beat = k.time() * k.dice(0.7, 1.4) + k.dice()
        age, n = beat % 1.0, k.number()
        a = k.dice_of(n, beat.floor()) * TAU + age * 1.6
        r = high * (0.95 + 0.45 * age)
        return {"at": k.vec(at.x + a.cos() * r * 0.8, y - 0.1, at.z + a.sin() * r), "size": 0.017 * k.dice(0.5, 1.3) * (1 - age) * k.track(there), "tell": {"age": age}}
    kit.swarm("portal_sparks", ball("portal_spark", lambda k: k.mix(k.told("age"), "#ffffff", "#58a0ff"), 5.0), 90, sparks)


def electricity(e, stage, crowd):
    """Sparks that jump around somebody, or around the object that is there."""
    act, target = stage.acts.get(e.get("on")), stage.latest(e)
    follow = lambda f: Vector()
    if act:
        at, wide, high = stage.around(act, max(1, e["first"]))
        wide, high, follow = 0.86 * wide, 0.96 * high, act.walked
    elif target:
        at, wide, high = target[0].copy(), target[1] * 1.0, target[1] * 1.0
    else:
        at, r = stage.overhead(e, crowd)
        wide = high = r * 0.8
    stage.look = at.copy()
    there, rng, ways = kit.rising(e, 0.15, 0.3), random.Random(11), 5

    def make():
        for n in range(ways):
            paths = []
            for _ in range(4):
                a, b = rng.uniform(0, TAU), rng.uniform(0.7, 1.9) * rng.choice((-1, 1))
                points = [Vector((math.cos(a + b * i / 7) * wide * rng.uniform(0.9, 1.18), -0.25 + 0.25 * math.sin(a + b * i / 7), math.sin(a + b * i / 7) * high * rng.uniform(0.9, 1.12))) for i in range(8)]
                line = [p for i in range(7) for p in objects.jagged(rng, points[i], points[i + 1], 0.22, 2)[:-1]]
                paths.append([(p, 1 - 0.75 * abs(2 * i / len(line) - 1)) for i, p in enumerate(line)])

            def on(k):
                return (abs((k.clock() * 13).floor() % ways - n) < 0.5) * k.track(there)
            kit.lines("arc", paths, kit.sprite("arc", lambda k: ("#f2f6ff", on(k), 6.0)), 0.011 * (1 + high), 2)
            kit.lines("arc_glow", paths, kit.sprite("arc_glow", lambda k: ("#4f86ff", on(k) * (1 - k.rim()).max(0.0) ** 1.6 * 0.6, 2.8)), 0.05 * (1 + high), 2).location.y = 0.1
        kit.halo("arc_halo", "#4f86ff", max(wide, high) * 2.0, 1.2, 0.5, pulse=there * kit.flicker(5, 0.7))
        kit.lamp("arc_light", "#7fa8ff", 45 * kit.bright * there * np.clip(kit.flicker(8, 1.3), 0, 3), (0, -0.7, 0), 0.3)
    root = kit.grouped("electricity", make)
    path = np.array([follow(f) for f in range(1, kit.frames + 1)])
    kit.move(root, at=[at[i] + path[:, i] for i in range(3)])

    def sparks(k):
        beat = k.time() * k.dice(1.2, 2.2) + k.dice()
        n, again, age = k.number(), beat.floor(), beat % 1.0
        a = k.dice_of(n, again) * TAU
        px, py, pz = thrown(k, age * 0.6, (a.cos(), -0.3, a.sin() + 0.4), 1.9, 1.5, 6.0)
        return {"at": k.vec(a.cos() * wide + px, -0.2 + py, (a.sin() * high + pz).max(0.02 - at.z)), "size": 0.011 * (1 - age) * k.track(there), "tell": {"age": age}}
    o = kit.swarm("arc_sparks", ball("arc_spark", lambda k: k.mix(k.told("age"), "#ffffff", "#6fa0ff"), 5.0), 46, sparks)
    kit.move(o, at=[at[i] + path[:, i] for i in range(3)])


# ---- near the actors ---------------------------------------------------------------------------
def smoke_puff(e, stage, crowd):
    """Poof: somebody or something appears, vanishes or lands."""
    act, target = stage.acts.get(e.get("on")), stage.latest(e)
    if act:
        tall = stage.top_of(act, max(1, e["first"]), max(1, e["first"]))
        at, size = act.home + act.walked(max(1, e["first"])), 0.42 * tall if tall < 3 else 1.26 * (tall / 3) ** 0.3  # not the whole picture for a giant
        at.z = 0.45 * tall
        at.y -= 0.6 * tall  # in front of somebody, or the nose sticks out
    elif target:
        at, size = target[0].copy(), target[1]
    else:
        spot = grounded(e, stage, 1.6)
        size = 0.4 * stage.heads(e)
        at = Vector((spot.x, 1.6, size))
    stage.look = at.copy()
    day = weather.daylight(stage)

    def poof(k):
        t = since(k, e)
        age = (t / k.dice(0.8, 1.7)).clip()
        wx, wy, wz = round_way(k, 0.7)
        far = size * k.dice(0.1, 1.35) * (1 - (t * -6).exp())
        return {"at": k.vec(at.x + wx * far, at.y - 0.35 + wy * far * 0.5, (at.z + wz * far + 0.5 * size * age).max(0.08)), "size": size * (0.22 + 0.5 * (1 - (t * -5).exp()) + 0.25 * age) * k.dice(0.7, 1.1) * (t > 0.0) * (age < 0.995),
                "tell": {"age": age}, "turn": k.vec(0.0, k.dice(0, TAU) + age, 0.0)}
    kit.swarm("poof", kit.quad("poof", smoke_mat("poof", "#d3d8e6", "#ffffff", 1.0, 0.45 + 0.85 * day)), 42, poof)

    def stars(k):
        t = since(k, e)
        age = (t / k.dice(0.6, 1.2)).clip()
        a = k.dice(0, TAU)
        far = size * (0.5 + k.dice(0.8, 1.6) * (1 - (t * -3.5).exp()))
        return {"at": k.vec(at.x + a.cos() * far, at.y - 0.8, (at.z + a.sin() * far).max(0.05)), "size": size * k.dice(0.08, 0.2) * (1 - age) * (t > 0.0)}
    kit.swarm("poof_stars", kit.quad("poof_star", kit.flare("poof_star", "#fff0b0", 4.0)), 20, stars)


def splash(e, stage, crowd):
    """Water that is thrown up where somebody stands or something falls in."""
    spot = grounded(e, stage, 1.0)
    act = stage.acts.get(e.get("on"))
    size = 0.5 if not act else 0.32 * stage.top_of(act, max(1, e["first"]), max(1, e["first"])) + 0.1
    stage.look = spot + Vector((0, 0, size))
    shine = 0.4 + 0.6 * weather.daylight(stage)
    tail = 4

    def water(k):
        rim = k.rim()
        return k.mix(k.smooth(0.3, 0.8, rim), "#ffffff", "#9fd6ff"), 0.9 - 0.45 * k.smooth(0.2, 0.9, rim), 1.35 * shine
    drop = kit.sphere("splash_drop", 1, kit.sprite("splash_drop", water), 12)
    for wave, (delay, strong, count) in enumerate(((0.0, 1.0, 170), (0.09, 0.62, 130))):
        def crown(k):
            who, back = (k.number() / tail).floor(), k.number() % float(tail)
            t = (since(k, e, delay) - back * 0.013).max(0.0)
            around = k.dice_of(who, 1.0) * TAU
            out = 0.3 + 0.35 * k.dice_of(who, 2.0)
            up = 1.0 + 0.9 * k.dice_of(who, 3.0) ** 2
            px, py, pz = thrown(k, t, (around.cos() * out, around.sin() * out * 0.7, up), strong * 3.4 * size ** 0.5, 0.5, 8.5)
            big = (0.35 + 0.9 * k.dice_of(who, 4.0) ** 2) * 0.034 * size ** 0.5
            return {"at": k.vec(spot.x + around.cos() * 0.16 + px, spot.y - 0.1 + around.sin() * 0.12 + py, pz), "size": big * (1 - back / (tail + 2)) * (t > 0.0) * (pz > -0.01)}
        kit.swarm("crown", drop if not wave else kit.sphere("splash_drop", 1, kit.sprite("splash_drop", water), 10), count * tail, crown)

    def spray(k):  # the finest drops hang in the air for a moment
        t = since(k, e, 0.02)
        age = (t / k.dice(0.5, 1.0)).clip()
        a = k.dice(0, TAU)
        far = size * 0.9 * (1 - (t * -4).exp()) * k.dice(0.3, 1.0)
        return {"at": k.vec(spot.x + a.cos() * far, spot.y - 0.15, size * 1.5 * (1 - (t * -3.5).exp()) * k.dice(0.2, 1.0)), "size": size * (0.15 + 0.35 * age) * (t > 0.0) * (age < 0.995), "tell": {"age": age}}
    kit.swarm("spray", kit.quad("spray", smoke_mat("spray", "#d5efff", "#ffffff", 0.6, 1.2 * shine)), 26, spray)
    age = np.clip((kit.seconds() - start_of(e)) / 2.6, 0, 1)

    def puddle(k):
        u, v = k.uv()
        r, t = (u * u + v * v).sqrt(), k.track(np.maximum(kit.seconds() - start_of(e), 0))
        edge = 0.82 + 0.25 * (k.noise(k.vec(u * 1.5, v * 1.5, 0.0), 1.2, 2) - 0.5)
        waves = ((r * 34 - t * 15).sin() * 0.5 + 0.5) ** 3 * k.smooth(0.0, 0.3, t * 0.9 - r) * (1 - k.track(age))
        return k.mix((waves + 0.25 * k.smooth(0.1, 0.9, v)).clip(), "#4fa9e6", "#ffffff"), (1 - k.smooth(edge - 0.06, edge, r)) * (0.55 + 0.35 * waves) * k.smooth(0.0, 0.05, t), shine * 1.1
    wide = size * 1.5
    pool = kit.solid("puddle", [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [(0, 1, 2, 3)], kit.sprite("puddle", puddle), uvs=[(-1, -1), (1, -1), (1, 1), (-1, 1)])
    grow = 1 - np.exp(-np.maximum(kit.seconds() - start_of(e), 0) * 4)
    kit.move(pool, at=(np.full(kit.frames, spot.x), np.full(kit.frames, spot.y), np.full(kit.frames, 0.035)), scale=(wide * grow, wide * 0.8 * grow, np.ones(kit.frames)))


def sound_waves(e, stage, crowd):
    """Rings of sound that come out of somebody, or out of the object that is there."""
    act, target = stage.acts.get(e.get("on")) or next(iter(stage.acts.values()), None), stage.latest(e)
    there, follow, aimed = kit.rising(e, 0.3, 0.4), lambda f: Vector(), 0.0
    if target and e.get("on") not in stage.acts:
        at, size = target[0].copy(), target[1] * 2.4
    elif act:
        tall = stage.top_of(act, max(1, e["first"]), max(1, e["first"]))
        at, size, follow = act.home.copy(), 0.62 * stage.half_width(1.0), act.walked
        at.z = 0.84 * tall
        aimed = 1.0 if at.x <= 0 else -1.0  # towards the middle
    else:
        at, size = stage.overhead(e, crowd)
    stage.look = at.copy()

    def rings(k):
        u, v = k.uv()
        r, t = (u * u + v * v).sqrt(), k.clock()
        beat = k.noise(k.vec(0.0, 0.0, 0.0), 1.0, 1, t * 2.2)  # loud and soft, as in speech
        wave = ((r * 21 - t * 11).sin() * 0.5 + 0.5) ** 2.5
        side = k.smooth(0.55, 0.85, u * aimed / (r + 0.001)) if aimed else 1.0
        return k.mix(r, "#ffffff", "#8fe0ff"), (2.2 * wave * side * k.smooth(0.14, 0.24, r) * (1 - r).clip() ** 0.8 * (0.35 + 1.1 * beat) * k.track(there)).clip(), 2.0
    o = kit.quad("sound", kit.sprite("sound", rings), size, size)
    path = np.array([follow(f) for f in range(1, kit.frames + 1)])
    kit.move(o, at=[at[i] + path[:, i] + (-0.3 if i == 1 else 0) for i in range(3)])


RISING = ("heart", "music-note", "star", "light-bulb", "planet")  # the others fall


def shower(e, stage, crowd):
    """Many small ones of an object: coins that rain down, hearts that float up."""
    show = e.get("show") or "coin"
    up, half = show in RISING, stage.half_width(1.0) * 1.15
    high = stage.top(2.0) + 0.6
    before = set(bpy.data.objects)
    objects.part(show)
    group = bpy.data.collections.new(f"fx_shower_{show}")
    for o in [o for o in bpy.data.objects if o not in before]:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        group.objects.link(o)

    def go(k):
        t = k.time() - max(0.0, start_of(e)) if not e.get("already") else k.time() + 10
        speed = k.dice(0.9, 1.5) if up else k.dice(1.7, 2.7) if show in ("coin", "raindrop", "egg", "trophy", "crystal") else k.dice(0.6, 1.1)
        size = k.dice(0.06, 0.13)
        way = speed * t - k.dice(0, high + 0.8)  # one after the other
        place = way % (high + 0.8)
        sway = (t * k.dice(0.9, 1.7) + k.dice(0, TAU)).sin()
        z = place - 0.4 if up else high - place
        near = k.smooth(0.0, 0.25, place) * (1 - k.smooth(high + 0.3, high + 0.8, place)) if up else (z > -0.1) * 1.0
        turn = t * k.dice(1.5, 4.5) * ((k.dice() > 0.5) * 2 - 1)
        return {"at": k.vec(k.dice(-half, half) + sway * (0.14 if up else 0.06), k.dice(-0.9, 3.4), z), "size": size * near * (way > 0.0) * k.track(kit.rising(e, 0.01, 0.5)),
                "turn": k.vec(0.0, sway * 0.3, sway * 0.7) if up else k.vec(turn * 0.35, k.dice(0, TAU), turn)}
    kit.swarm(f"shower_{show}", group, 100, go)


MAKERS = {
    "explosion": explosion, "fireworks": fireworks, "volcano": volcano, "meteor": meteor, "earthquake": earthquake, "tornado": tornado,
    "aurora": aurora, "sun-rays": sun_rays, "portal": portal, "electricity": electricity, "smoke-puff": smoke_puff, "splash": splash,
    "sound-waves": sound_waves, "shower": shower,
}
# where they can't be: there is a roof, or water
NOT_IN = {**{name: weather.ROOFED for name in ("explosion", "fireworks", "aurora")},
          **{name: (*weather.ROOFED, "cliff") for name in ("meteor", "tornado")},
          "volcano": (*weather.ROOFED, "city-street", "cliff"), "earthquake": ("underwater", "space", "spaceship"), "splash": ("underwater", "space"), "sun-rays": ("space",)}
