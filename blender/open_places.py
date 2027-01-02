"""
The open places: ocean (a small island), beach, desert, snow and sky. Called by sets.py.

They use the meadow's building blocks (meadow.py) for land, sky and clouds, and models from
assets/props/open_places.blend (build_meadow.py), nature.blend and meadow.blend. As everywhere,
the stage around the origin is flat and clear, in all three styles.
"""
import math
import os

import bpy
from mathutils import noise

import green_places as g
import meadow as m
import sets as s

FILE = os.path.join(os.path.dirname(s.PROPS_FILE), "open_places.blend")
WATER = g.WATER
SKIES = {  # by day, from the horizon up
    "sea": ("#a4e4ff", "#3fb0f8", "#0f6ae0"),
    "desert": ("#ffd28e", "#74c2f0", "#1c78d8"),
    "snow": ("#c4e6ff", "#74bdf5", "#2a80dc"),
    "sky": ("#b4e2ff", "#48a8f8", "#1060dc"),
}
SAND = {"cartoon": ("#d9a24e", "#f2c976", "#a87a3e"), "roblox": ("#eebc5c", "#f6cf78", "#cf9c4a"), "minecraft": ("#d6bd6a", "#e2cc7e", "#bfa35e")}
COLORS = {"Flat_Snow": "#f6faff", "Flat_Pink": "#ff6fae", "Flat_LightOrange": "#ffd08a", "Flat_Coconuts": "#6b4428",
          "Boat_DarkWood": "#9a5a30", "Boat_Wood": "#c98f55", "Crate_MI_WoodTrim": "#b98548"}


def load():
    m.load()
    if "Parasol" not in bpy.data.meshes:
        with bpy.data.libraries.load(FILE) as (src, dst):
            dst.meshes = src.meshes
        for name in ("Crab", "Parasol", "Ball", "Starfish"):  # stand them on z = 0, in the middle
            mesh = bpy.data.meshes[name]
            low, high = ([f(v.co[k] for v in mesh.vertices) for k in range(3)] for f in (min, max))
            for v in mesh.vertices:
                v.co.x -= (low[0] + high[0]) / 2
                v.co.y -= (low[1] + high[1]) / 2
                v.co.z -= low[2]


def begin(tod, height, look, sun=1.0, sun_color=None):
    m.LAND.update(height=height, edge=g.no_path)
    load()
    m.sky(tod, SKIES[look])
    s.lights(tod, sun_color=sun_color if tod == "day" else None, sun_strength=s.LIGHT[tod][2] * sun)
    if s._blocky:
        colors = {**(m.BLOCKS if s._style == "minecraft" else m.PLASTIC), **COLORS}
        if look != "snow":
            colors["Flat_Rock"] = "#c4935c"  # sandstone
        for old in list(bpy.data.materials):  # both files have some of these, so the names may end in .001
            name = old.name.split(".")[0]
            if name in colors:
                new = bpy.data.materials.get(name + "_block") or s.material(name + "_block", colors[name], rough=0.8)
                old.user_remap(new)
    else:
        for name in ("Boat_DarkWood", "Boat_Wood"):
            bpy.data.materials[name].node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = s.srgb(COLORS[name])


def put(cartoon, block, x, y, tall, z=None, turn=None, shadow=True):
    """The cartoon or the blocky version of something, `tall` high."""
    if not s._blocky:
        return m.place(cartoon, x, y, tall, z=z, turn=turn, shadow=shadow)
    if z is None:
        return m.put(block, x, y, tall, turn=None if turn is None or s._style == "roblox" else round(turn / (math.pi / 2)) * math.pi / 2, shadow=shadow)
    return m.place(block, x, y, tall, z=z, turn=0 if s._style == "minecraft" else turn, shadow=shadow)


def surface(x, y):
    return m.level(round(x), round(y), m.block_step()) if s._blocky else m.height(x, y)


def soft_material(name, low, high, dark=None, ripples=0.0, scale=0.35, rough=0.95, glow=0.0):
    """Sand or snow: two tones, wind ripples, and darker (wet) below the water's reach if `dark`."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    new, link = nt.nodes.new, nt.links.new
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value, bsdf.inputs["Specular IOR Level"].default_value = rough, 0.15
    geo, blotch, mix = new("ShaderNodeNewGeometry"), new("ShaderNodeTexNoise"), new("ShaderNodeMix")
    blotch.inputs["Scale"].default_value, blotch.inputs["Detail"].default_value = scale, 2.0
    link(geo.outputs["Position"], blotch.inputs["Vector"])
    soft = new("ShaderNodeMapRange")
    soft.inputs["From Min"].default_value, soft.inputs["From Max"].default_value = 0.35, 0.65
    link(blotch.outputs[0], soft.inputs["Value"])
    mix.data_type = "RGBA"
    mix.inputs[6].default_value, mix.inputs[7].default_value = s.srgb(low), s.srgb(high)
    link(soft.outputs[0], mix.inputs["Factor"])
    out = mix.outputs[2]
    if dark:
        axes, wet, mix2 = new("ShaderNodeSeparateXYZ"), new("ShaderNodeMapRange"), new("ShaderNodeMix")
        link(geo.outputs["Position"], axes.inputs[0])
        wet.inputs["From Min"].default_value, wet.inputs["From Max"].default_value = WATER + 0.02, WATER + 0.14
        link(axes.outputs["Z"], wet.inputs["Value"])
        mix2.data_type = "RGBA"
        link(wet.outputs[0], mix2.inputs["Factor"])
        mix2.inputs[6].default_value = s.srgb(dark)
        link(out, mix2.inputs[7])
        out = mix2.outputs[2]
    link(out, bsdf.inputs["Base Color"])
    link(out, bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = glow  # snow is bright even in the shade
    if ripples:
        wave, bump = new("ShaderNodeTexWave"), new("ShaderNodeBump")
        wave.inputs["Scale"].default_value, wave.inputs["Distortion"].default_value = 1.1, 5.0
        wave.inputs["Detail"].default_value, wave.inputs["Detail Scale"].default_value = 1.0, 0.6
        wave.bands_direction = "Y"
        link(geo.outputs["Position"], wave.inputs["Vector"])
        bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = ripples, 0.06
        link(wave.outputs["Fac"], bump.inputs["Height"])
        link(bump.outputs[0], bsdf.inputs["Normal"])
    return mat


def mesh_object(name, verts, faces, mats, smooth=True, looks=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    for mat in mats:
        mesh.materials.append(mat)
    if looks:
        mesh.polygons.foreach_set("material_index", looks)
    mesh.polygons.foreach_set("use_smooth", [smooth] * len(faces))
    o = bpy.data.objects.new(name, mesh)
    s._scene.collection.objects.link(o)
    return o


def lathe(name, rings, mats, sides=20, smooth=True, look=None, wobble=0.0):
    """A round shape from (radius, z) rings, bottom to top. `look(ring, side)` picks the material."""
    verts, faces, looks = [], [], []
    for j, (r, z) in enumerate(rings):
        for i in range(sides):
            a = math.tau * i / sides
            k = r * (1 + wobble * noise.noise((math.cos(a) * 1.7, math.sin(a) * 1.7, z * 0.5 + len(name))))
            verts.append((math.cos(a) * k, math.sin(a) * k, z))
    for j in range(len(rings) - 1):
        for i in range(sides):
            n = (i + 1) % sides
            faces.append((j * sides + i, j * sides + n, (j + 1) * sides + n, (j + 1) * sides + i))
            looks.append(look(j, i) if look else 0)
    faces += [tuple(reversed(range(sides))), tuple(range((len(rings) - 1) * sides, len(rings) * sides))]
    looks += [looks[0], looks[-1]]
    return mesh_object(name, verts, faces, mats, smooth, looks)


def birds(tod, circles, color, size=1.4):
    """Birds gliding in circles: (x, y, z, radius) each. None at night."""
    if tod == "night":
        return
    mat = s.material("bird", color, rough=0.7)
    for i, (x, y, z, radius) in enumerate(circles):
        hub, bird = (bpy.data.objects.new("bird", None) for _ in range(2))
        for o in (hub, bird):
            s._scene.collection.objects.link(o)
        hub.location = (x, y, z)
        start, way = s._rng.uniform(0, 6), 1 if i % 2 else -1
        seconds = f"frame/{s._fps}"
        m.drive(hub, "rotation_euler", 2, f"{start:.2f}+{way * 0.35:.2f}*{seconds}")
        bird.parent = hub
        bird.location.x = radius
        bird.rotation_euler = (-0.35 * way, 0, way * math.pi / 2)
        bird.scale = [size] * 3
        for part, sign in (("Body", 0), ("WingL", 1), ("WingR", -1)):
            if s._blocky:
                mesh = s.boxes_mesh("bird", [((0, 0, 0), (0.55, 0.14, 0.12))] if not sign else [((0, sign * 0.28, 0), (0.2, 0.44, 0.04))])
            else:
                mesh = bpy.data.meshes["Bird_" + part]
            mesh.materials.clear()
            mesh.materials.append(mat)
            o = bpy.data.objects.new("bird_" + part, mesh)
            s._scene.collection.objects.link(o)
            o.parent = bird
            o.visible_shadow = False
            if sign:
                m.drive(o, "rotation_euler", 0, f"{sign}*(0.12+0.28*sin({seconds}*5+{start:.2f}))")


# ---------------------------------------------------------------------------
# ocean and beach
# ---------------------------------------------------------------------------

def sea(tod, shallows, waves):
    o = s.water("sea", (0, 20, WATER), (130, 130), waves=waves, choppy=0.6, resolution=7)
    o.data.materials[0] = g.water_material(tod, shallows)
    far = s.plane("far_sea", (0, 130, WATER - 0.25), (500, 130), None)
    far.data.materials.append(o.data.materials[0])


def foam_material(tod):
    return s.material("foam", {"day": "#f4ffff", "sunset": "#ffe3d2", "night": "#7f9cc4"}[tod], rough=0.9)


def block_foam(tod, x_range, y_range):
    """A white line in the water along the blocks of the shore, bobbing."""
    parts = []
    dry = lambda x, y: m.level(x, y, m.block_step()) > WATER
    for x in range(*x_range):
        for y in range(*y_range):
            if not dry(x, y):
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    if dry(x + dx, y + dy):
                        parts.append(((x + dx * 0.38, y + dy * 0.38, WATER), (0.24 if dx else 1, 0.24 if dy else 1, 0.16)))
    o = s.boxes("foam", parts, foam_material(tod))
    m.drive(o, "location", 2, f"0.05+0.03*sin(frame/{s._fps}*1.6)")


def isles(tod, places):
    """Hazy islands on the horizon: (x, y, width, height) each."""
    mat = s.material("isle", {"day": "#7fb9a8", "sunset": "#b07f7c", "night": "#1f3c58"}[tod], rough=1.0)
    for x, y, wide, tall in places:
        if s._blocky:
            s.boxes("isle", [((x + wide * 0.08 * i * (-1) ** i, y, tall * (i + 0.5) / 4 - 0.5), (wide * (1 - i * 0.24), 8, tall / 4)) for i in range(4)], mat)
            continue
        o = m.land("isle", m.steps(x - wide / 2, x + wide / 2, wide / 24), m.steps(y - 6, y + 6, 1.5),
                   lambda a, b: -0.6 + tall * max(0, 1 - ((a - x) / wide * 2) ** 2 - ((b - y) / 6) ** 2) ** 0.8 * (0.75 + 0.6 * noise.noise((a * 0.18, b * 0.1, x))))
        o.data.materials.append(mat)
        o.visible_shadow = False


def palm(x, y, tall, turn=None):
    if s._blocky:
        m.put(s._rng.choice(("Flat_PalmTree_1", "Flat_PalmTree_3")), x, y, tall, turn=None if turn is None or s._style == "minecraft" else turn)
        return
    o = s.prop([f"Palm_{i}" for i in range(1, 5)], x, y, tall, z=m.height(x, y) - 0.05)
    if turn is not None:
        o.rotation_euler.z = turn
    crown = s.sphere("shade", (x, y, m.height(x, y) + tall * 0.85), (tall * 0.3, tall * 0.3, tall * 0.07), None)
    crown.visible_camera = False


def sand_rock(x, y, tall, z=None):
    if s._blocky:
        m.put("Flat_Rock_4", x, y, tall)
        return
    s.load_props()
    s.prop([f"Rock_Medium_{i}" for i in (1, 2, 3)], x, y, tall, z=m.height(x, y) if z is None else z, mat=bpy.data.materials["Rocks_Desert"])


def island_rho(x, y):
    a = math.atan2(y - 1.2, x)
    return math.hypot(x / 4.3, (y - 1.2) / 3.2) * (1 + 0.14 * noise.noise((math.cos(a) * 1.3, math.sin(a) * 1.3, 4.0)))


def island_height(x, y):
    knoll = 0.45 * math.exp(-((x + 2.5) ** 2 + (y - 3.6) ** 2) / 1.6)
    return knoll - 1.9 * m.smooth(0.92, 1.95, island_rho(x, y))


def ocean(tod):
    begin(tod, island_height, "sea")
    low, high, wet = SAND[s._style]
    sea(tod, (0, 1.2, 5.0, 16.0), 0.4)
    m.clouds(tod)
    isles(tod, ((-24, 92, 30, 7), (34, 105, 26, 5), (6, 118, 16, 3)))
    if s._blocky:
        m.block_land(tod, colors=(low, high, wet))
        block_foam(tod, (-9, 10), (-7, 9))
    else:
        m.cartoon_land(mat=soft_material("sand", low, high, dark=wet, ripples=0.25, scale=0.8))
        ring(tod, 1.15, 0.07)
        ring(tod, 1.4, 0.035)
    palm(-2.2, 3.7, 4.8, turn=2.6)
    palm(-3.1, 2.9, 3.7, turn=3.4)
    palm(2.9, 3.4, 4.0, turn=0.3)
    boat = put("Boat", "Boat", 2, 8.5, 0.95, z=WATER - 0.12, turn=1.1)
    if s._style != "minecraft":
        m.drive(boat, "rotation_euler", 1, f"0.05*sin(frame/{s._fps}*1.3)")
    m.drive(boat, "location", 2, f"{WATER - 0.12}+0.05*sin(frame/{s._fps}*1.1)")
    crate = put("Crate", "Crate", -3.6, 7.2, 0.7, z=WATER - 0.3, turn=0.5)
    m.drive(crate, "location", 2, f"{WATER - 0.3}+0.07*sin(frame/{s._fps}*1.4+1)")
    for x, y, tall in ((-3.7, 3.9, 0.8), (4.4, 1.4, 0.6), (-3.4, -1.0, 0.45), (1.9, 4.5, 0.55)):
        sand_rock(x, y, tall)
    shore_life([(-1.7, -0.8), (1.9, -0.9), (3.0, 1.6)], crab=(0.3, 3.2))
    birds(tod, ((-5, 24, 9, 6), (7, 30, 12, 7), (1, 40, 14, 9)), "#f4f6f8")


def ring(tod, rho, wide):
    """Foam around the island, washing in and out."""
    verts, faces, count = [], [], 96
    for i in range(count):
        a = math.tau * i / count
        out = next(r for r in (k * 0.04 for k in range(1, 400)) if island_rho(r * math.cos(a), 1.2 + r * math.sin(a)) > rho)
        w = wide * 4 * (0.6 + 0.9 * abs(noise.noise((math.cos(a) * 4, math.sin(a) * 4, rho))))
        for r in (out - w / 2, out + w / 2):
            verts.append((r * math.cos(a), r * math.sin(a), 0))
    for i in range(count):
        n = (i + 1) % count
        faces.append((2 * i, 2 * i + 1, 2 * n + 1, 2 * n))
    o = mesh_object("foam", verts, faces, [foam_material(tod)])
    o.location = (0, 1.2, WATER + 0.1)
    o.visible_shadow = False
    for axis in (0, 1):
        m.drive(o, "scale", axis, f"1+0.03*sin(frame/{s._fps}*1.3+{rho * 5:.2f})")


def shore_life(starfish, crab):
    for x, y in starfish:
        if s._blocky:
            m.place("Starfish", x, y, 0.04, z=surface(x, y) + (0.05 if s._style == "roblox" else 0), turn=0 if s._style == "minecraft" else None)
        else:
            m.place("Starfish", x, y, 0.03, z=m.height(x, y))
    o = m.place("Crab", *crab, 0.11, z=surface(*crab) + (0.05 if s._style == "roblox" else 0), turn=0)
    m.drive(o, "location", 0, f"{crab[0]}+0.25*sin(frame/{s._fps}*0.9)")  # sideways, as they do


def beach_shore(x):
    """Where the sand meets the water."""
    return 7.9 - 0.9 * noise.noise((x * 0.12, 0, 6.6))


def beach_height(x, y):
    down = -1.9 * m.smooth(-2.6, 8.5, y - beach_shore(x))
    dunes = m.smooth(5, 15, abs(x)) * (1.0 + 1.1 * noise.noise((x * 0.2, y * 0.2, 1.1))) * (1 - m.smooth(3.5, 7.5, y))
    return down + 1.3 * dunes


def beach(tod):
    begin(tod, beach_height, "sea")
    low, high, wet = SAND[s._style]
    sea(tod, (0, -30, 38.5, 50), 0.3)
    m.clouds(tod)
    isles(tod, ((-26, 88, 34, 8), (30, 100, 30, 5)))
    if s._blocky:
        m.block_land(tod, colors=(low, high, wet))
        block_foam(tod, (-16, 17), (4, 14))
    else:
        m.cartoon_land(mat=soft_material("sand", low, high, dark=wet, ripples=0.25, scale=0.6))
        surf(tod, 0.0, 0.8, 0.28, 0)
        surf(tod, 2.1, 0.55, 0.4, 2)
        surf(tod, 5.0, 0.6, 0.4, 4)
        dune_grass = lambda x, y: abs(x) > 3.4 and y < 5.6 and noise.noise((x * 0.4, y * 0.4, 3)) > 0.12
        m.scatter("dune_grass", "Grass_Large", dune_grass, 2.2, (0.9, 1.5), (-3, 6), 0.16, m.grass_material(("#9a9a4a", "#a9b052", "#c2b763"), ("#b9c46a", "#cfd67c", "#e0d88c")))
    for x, y, tall, turn in ((-2.9, 6.0, 5.2, 2.9), (-4.2, 5.0, 4.2, 2.2), (4.3, 6.2, 4.9, 0.2), (-8.5, 5.0, 5.4, None), (8.8, 5.6, 5.0, None), (11, 3.5, 5.6, None)):
        palm(x, y, tall, turn)
    parasol(2.7, 5.6)
    towel = s.material("towel", "#ff8fab", rough=0.9), s.material("towel_stripe", "#fff3e6", rough=0.9)
    z = surface(1.6, 4.8) + (0.07 if s._style == "roblox" else 0.03)
    for k in range(7):
        s.cube("towel", (1.4 + k * 0.14, 4.9, z), (0.14, 1.7, 0.03), towel[k % 2])
    m.place("Ball", -2.1, 3.6, 0.38, z=surface(-2.1, 3.6) + (0.05 if s._style == "roblox" else 0))
    put("Boat", "Boat", -1, 11.5, 0.95, z=WATER - 0.1, turn=1.2)
    for x, y, tall in ((-6.2, 6.2, 0.9), (6.6, 6.6, 0.8), (-3.4, 6.9, 0.45)):
        sand_rock(x, y, tall)
    shore_life([(-1.9, 4.6), (1.5, 5.3), (-3.4, 0.8), (3.2, 0.2)], crab=(0.9, 4.2))
    birds(tod, ((-5, 24, 8, 6), (7, 30, 11, 7), (1, 42, 14, 9)), "#f4f6f8")


def surf(tod, off, wide, reach, phase):
    """A line of foam along the beach, `off` from the edge of the water, rolling in and out."""
    xs, verts = m.steps(-40, 40, 0.5), []
    for x in xs:
        w = wide * (0.5 + 1.1 * abs(noise.noise((x * 0.5, off, 2)))) * (1 if off < 1 else max(0.05, 1.4 * noise.noise((x * 0.16, off * 3, 5)) + 0.3))
        y = beach_shore(x) + off + 0.25 * noise.noise((x * 0.4, off, 8))
        verts += [(x, y - w / 2, 0), (x, y + w / 2, 0)]
    o = mesh_object("foam", verts, [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(len(xs) - 1)], [foam_material(tod)])
    o.location.z = WATER + 0.1
    o.visible_shadow = False
    m.drive(o, "location", 1, f"{reach}*sin(frame/{s._fps}*1.2+{phase})")


def parasol(x, y):
    o = m.place("Parasol", x, y, 2.9, z=surface(x, y) - 0.1, turn=0)
    o.data = o.data.copy()
    o.data.materials.clear()
    for name, color in (("pole", "#f3ead8"), ("parasol_a", "#ff5a5f"), ("parasol_b", "#fff6ea")):
        o.data.materials.append(s.material(name, color, rough=0.8))
    for p in o.data.polygons:
        cx, cy = p.center.x, p.center.y
        top = math.hypot(cx, cy) > 0.25
        p.material_index = 1 + int((math.atan2(cy, cx) + math.pi) / (math.tau / 8) + 0.0) % 2 if top else 0
    if s._style != "minecraft":
        o.rotation_euler = (0.06, -0.1, 0.39)


# ---------------------------------------------------------------------------
# desert
# ---------------------------------------------------------------------------

def desert_height(x, y):
    away = m.smooth(4.5, 24, math.hypot(max(0, abs(x) - 2.5) * 1.1, max(0, y)))
    bend = x * 0.10 + y * 0.17 + 1.5 * noise.noise((x * 0.05, y * 0.05, 2.2))
    crest = (1 - abs(math.sin(bend))) ** 1.4  # dunes have sharp crests and round hollows
    return (0.6 if s._blocky else 1.0) * away * (4.2 * crest + 1.2 * noise.noise((x * 0.09, y * 0.09, 7.0)) + 0.5)


def mesas(tod):
    """Flat-topped red rocks far away, in layers."""
    colors = {"day": ("#c9764a", "#dd9560", "#b5603c"), "sunset": ("#a85a48", "#c47558", "#8a4540"), "night": ("#2c2f4c", "#353a5a", "#252843")}[tod]
    mats = [s.material(f"mesa_{i}", c, rough=1.0) for i, c in enumerate(colors)]
    for i, (x, y, wide, tall) in enumerate(((-21, 72, 9, 15), (-7, 88, 6, 11), (17, 80, 11, 13), (33, 74, 7, 18), (-42, 82, 12, 16))):
        if s._blocky:
            for k in range(5):
                w = wide * (1.5 if k == 0 else 1.15 if k == 1 else 1.0)
                s.boxes("mesa", [((x, y, tall * (k + 0.5) / 5), (w * 1.6, w, tall / 5))], mats[k % 3]).visible_shadow = False
            continue
        layers = [(1.75, 0.0), (1.35, 0.22), (1.06, 0.36), (1.0, 0.5), (1.04, 0.52), (0.97, 0.68), (1.0, 0.7), (0.93, 0.86), (0.97, 0.88), (0.9, 1.0)]
        o = lathe(f"mesa_{i}", [(r * wide, z * tall - 0.5) for r, z in layers], mats, sides=18, smooth=False, look=lambda j, _: (0, 0, 1, 2, 1, 2, 0, 1, 0)[j], wobble=0.35)
        o.location = (x, y, 0)
        o.visible_shadow = False


def desert(tod):
    begin(tod, desert_height, "desert", sun=1.1, sun_color="#ffe6bd")
    low, high, side = {"cartoon": ("#d98c3c", "#eeb462", ""), "roblox": ("#eba63f", "#f5bd58", "#c47d34"), "minecraft": ("#d4a458", "#e0b56a", "#b98a46")}[s._style]
    mesas(tod)
    if s._blocky:
        m.block_land(tod, colors=(low, high, side))
    else:
        m.cartoon_land(mat=soft_material("sand", low, high, ripples=0.45, scale=0.25))
        tufts = lambda x, y: not m.on_stage(x, y) and noise.noise((x * 0.5, y * 0.5, 9)) > 0.25
        m.scatter("dry_grass", "Grass_Large", tufts, 1.5, (0.7, 1.2), (-4, 18), 0.14, m.grass_material(("#a8843c", "#b9924a", "#c7a050"), ("#d6b765", "#e3c878", "#eed68c")))
    flowering = ("Flat_CactusFlowers_2", "Flat_CactusFlowers_3", "Flat_Cactus_3", "Flat_Cactus_1")
    s.load_props()
    near = [(-2.9, 5.4, 2.7), (3.2, 7.0, 2.6), (-5.4, 8.0, 3.4), (5.8, 8.6, 3.2), (-2.5, 3.0, 0.6), (2.6, 3.6, 0.6)]
    for i, (x, y, tall) in enumerate([*near, *((x, y, s._rng.uniform(1.6, 3.2)) for x, y in m.spots(13, (9, 34), 3.2, lambda x, y: abs(x) > 1.5))]):
        if s._blocky:
            m.put(flowering[3 if tall < 1 else i % 3], x, y, tall)
        else:
            s.prop([f"Cactus_{k}" for k in range(1, 8)], x, y, tall, z=m.height(x, y) - 0.05).visible_shadow = True
    for x, y, tall in ((-4.8, 5.8, 0.9), (4.9, 4.2, 0.7), (-2.9, 7.6, 0.5), *((x, y, s._rng.uniform(0.5, 1.5)) for x, y in m.spots(9, (7, 30), 3, lambda x, y: True))):
        sand_rock(x, y, tall)
    put("DeadTree_2", "Flat_CommonTree_Dead_1", 4.4, 11, 4.4, turn=0.4)
    put("DeadTree_1", "Flat_CommonTree_Dead_1", -8, 17, 4.8, turn=2.0)
    birds(tod, ((-3, 34, 15, 6), (5, 42, 18, 8)), "#3a2f2c", size=1.8)
    dust = s.template(s.ico("dust", (0, 0, 0), (0.014, 0.014, 0.014), s.emissive("dust", "#ffe3ae", 1.0 if tod != "night" else 0.1), subdivisions=1), base_at_zero=False)
    s.drifting("dust", dust, 130, (-9, -2, 0.1), (9, 16, 3.5), (0.9, 0.1, 0.05), wobble=0.9, seed=6)


# ---------------------------------------------------------------------------
# snow
# ---------------------------------------------------------------------------

def snow_height(x, y):
    away = m.smooth(5, 32, math.hypot(max(0, abs(x) - 3), max(0, y)))
    return away * (1.4 + 3.4 * (0.5 + 0.5 * noise.noise((x * 0.08, y * 0.08, 3.9))))


def mountains(tod):
    """Snow-capped peaks on the horizon."""
    rock, cap = {"day": ("#7f9cc0", "#f4f9ff"), "sunset": ("#9a7490", "#ffd9cc"), "night": ("#1c2d4e", "#5a76a8")}[tod]
    rock_m, cap_m = s.material("peak_rock", rock, rough=1.0), s.material("peak_snow", cap, rough=1.0)
    peaks = ((-34, 84, 17, 22), (-13, 92, 15, 28), (6, 82, 12, 17), (24, 90, 17, 26), (46, 86, 15, 20))
    for i, (x, y, wide, tall) in enumerate(peaks):
        if s._blocky:
            count = 9
            for mat, ks in ((rock_m, range(0, 5)), (cap_m, range(5, count))):
                s.boxes("peak", [((x + 0.7 * math.sin(k * 2.1 + i), y, tall * (k + 0.5) / count), (2 * wide * (1 - k / count), 14, tall / count)) for k in ks], mat).visible_shadow = False
            continue
        rings = [(wide * (1 - z) ** 0.9 + 0.05, z * tall - 0.5) for z in (0, 0.15, 0.3, 0.44, 0.56, 0.68, 0.8, 0.91, 1.0)]
        o = lathe(f"peak_{i}", rings, [rock_m, cap_m], sides=14, smooth=False, wobble=0.75,
                  look=lambda j, a: 1 if j > 4 or (j == 4 and noise.noise((a * 0.9, i, 0)) > -0.1) or (j == 3 and noise.noise((a * 0.9, i, 5)) > 0.2) else 0)
        o.location = (x, y, 0)
        o.visible_shadow = False


def snowman(x, y):
    z = surface(x, y)
    white, coal, carrot = s.material("snowman", "#f8fbff", rough=0.9), s.material("coal", "#26262b", rough=0.8), s.material("carrot", "#ff8a2e", rough=0.7)
    scarf, hat, twig = s.material("scarf", "#e5383b", rough=0.9), s.material("hat", "#2b2d42", rough=0.8), s.material("twig", "#6b4428", rough=0.9)
    for dz, r in ((0.42, 0.52), (1.1, 0.38), (1.62, 0.27)):
        s.sphere("snowman", (x, y, z + dz), (r, r, r * 0.94), white, segments=24)
    s.cylinder("scarf", (x, y, z + 1.4), (0.27, 0.27, 0.1), scarf, verts=20)
    s.cube("scarf_end", (x + 0.14, y - 0.3, z + 1.2), (0.11, 0.06, 0.36), scarf)
    s.cylinder("brim", (x, y, z + 1.82), (0.34, 0.34, 0.04), hat, verts=20)
    s.cylinder("hat", (x, y, z + 1.99), (0.21, 0.21, 0.32), hat, verts=20)
    for dx in (-0.1, 0.1):
        s.sphere("eye", (x + dx, y - 0.245, z + 1.69), (0.035, 0.035, 0.035), coal, segments=10)
    for dz in (0.95, 1.1, 1.25):
        s.sphere("button", (x, y - 0.37, z + dz), (0.035, 0.035, 0.035), coal, segments=10)
    nose = s.cone("nose", (x, y - 0.38, z + 1.61), (0.05, 0.05, 0.28), carrot)
    nose.rotation_euler.x = math.radians(90)
    for side in (-1, 1):
        arm = s.cylinder("arm", (x + side * 0.6, y, z + 1.3), (0.025, 0.025, 0.62), twig, verts=6)
        arm.rotation_euler.y = side * math.radians(60)


def snow(tod):
    begin(tod, snow_height, "snow", sun=0.8, sun_color="#fff3e2")
    mountains(tod)
    beside = lambda x, y: abs(x) > 2.4 + max(0, 16 - y) * 0.06 and s.away_from_stage(x, y)
    if s._blocky:
        m.block_land(tod, colors=(("#e9f1fa", "#f8fbff", "#b4c8e0") if s._style == "minecraft" else ("#e3eefb", "#f8fbff", "#a9c4e0")))
        pines = ("Flat_PineTree_Snow_1", "Flat_PineTree_Snow_3", "Flat_CommonTree_Snow_1")
        trees = [(-5, 7, pines[1], 7.0), (5, 8, pines[0], 6.0), (-8, 12, pines[2], 6.0), (8, 13, pines[1], 7.0)]
        for x, y in m.spots(26, (12, 42), 3.0, beside):
            trees.append((x, y, s._rng.choice(pines), s._rng.choice((5.0, 6.0, 7.0))))
        for x, y, model, tall in trees:
            m.put(model, x, y, tall)
    else:
        m.cartoon_land(mat=soft_material("snow", "#dbe8f7", "#fbfdff", ripples=0.15, scale=0.3, rough=0.7, glow={"day": 0.3, "sunset": 0.05, "night": 0.0}[tod]))
        s.load_props()
        trees = [(-4.8, 6.6, 7.2), (5.0, 7.8, 6.6), (-7.4, 10.5, 7.6), (7.6, 12, 7.8)]
        trees += [(x, y, s._rng.uniform(5.0, 8.0)) for x, y in m.spots(30, (12, 44), 2.7, beside)]
        for x, y, tall in trees:
            s.prop([f"Pine_{i}" for i in range(1, 6)], x, y, tall, z=m.height(x, y) - 0.05, mat=s.snowy)
            m.shade_under(x, y, tall, tall * 0.22)
        for name in ("Flat_Snow", "Flat_Green", "Flat_Wood", "Flat_Rock", "Flat_LightWood"):
            for mat in bpy.data.materials:
                if mat.name.split(".")[0] == name:
                    color = {**m.PLASTIC, **COLORS, "Flat_Green": "#3f8a4a", "Flat_Wood": "#7a4f2e", "Flat_Rock": "#8d9bb0"}[name]
                    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = s.srgb(color)
    for name, x, y, tall in (("Flat_Bush_Snow_1", -3.7, 4.6, 1.0), ("Flat_Bush_Snow_1", 6.4, 6.4, 1.2), ("Flat_Rock_Snow_3", 4.3, 4.6, 0.8),
                             ("Flat_Rock_Snow_5", -6.0, 5.0, 0.9), ("Flat_TreeStump_Snow", 3.6, 6.6, 0.6), ("Flat_WoodLog_Snow", -4.2, 3.2, 0.6)):
        put(name, name, x, y, tall)
    for x, y in m.spots(9, (8, 28), 3, beside):
        name = s._rng.choice(("Flat_Bush_Snow_1", "Flat_Rock_Snow_3", "Flat_Rock_Snow_5"))
        put(name, name, x, y, s._rng.uniform(0.7, 1.3))
    snowman(2.1, 5.6)
    if s._blocky:
        m.blocky_fence(m.block_step())
    else:
        m.fence(1.15)
        for mat in [x for x in bpy.data.materials if x.name == "MI_WoodTrim"]:
            white = s.snowy(mat)
            for mesh in bpy.data.meshes:
                if mesh.name.startswith("Fence_"):
                    mesh.materials[0] = white
    m.clouds(tod)
    flake = s.template(s.ico("flake", (0, 0, 0), (0.03, 0.03, 0.03), s.emissive("flake", "#ffffff", 1.6 if tod != "night" else 0.4), subdivisions=1), base_at_zero=False)
    s.drifting("snowfall", flake, 900, (-10, -1.5, 0), (10, 16, 9), (0.2, 0, -1.0), wobble=0.6, seed=4)


# ---------------------------------------------------------------------------
# sky
# ---------------------------------------------------------------------------

def puffs(x, y, size, seed):
    """The top of a layer of round puffs about `size` apart, from 0 to about 0.8 x size."""
    i, j = math.floor(x / size), math.floor(y / size)
    best = 0.0
    for a in (i - 1, i, i + 1):
        for b in (j - 1, j, j + 1):
            dx, dy, dr = noise.noise_vector((a * 7.3 + 0.5, b * 5.1 + 0.5, seed))
            r = size * (0.78 + 0.3 * dr)
            d = ((a + 0.5 + 0.5 * dx) * size - x) ** 2 + ((b + 0.5 + 0.5 * dy) * size - y) ** 2
            best = max(best, math.sqrt(max(0.0, r * r - d)))
    return best


def cloud_height(x, y):
    """A flat-topped cloud to stand on, puffy at its rim, above a sea of clouds."""
    rho = math.hypot(x / 4.9, (y - 1.2) / 3.9)
    floor = -7.5 + 0.9 * puffs(x, y, 6.5, 1)
    rim = m.smooth(0.58, 0.85, rho) * (0.95 * puffs(x, y, 1.9, 5) - 0.5) * (0.4 + 0.6 * m.smooth(0, 3.5, y))
    return rim + (floor - rim) * m.smooth(0.95, 1.25, rho)


def cloud_material(tod):
    """White on top, tinted by the sky below."""
    low, high = {"day": ("#7fb4ee", "#ffffff"), "sunset": ("#c98aa6", "#ffe0c8"), "night": ("#223a66", "#8ea6d4")}[tod]
    mat = soft_material("cloud_land", high, high, rough=1.0)
    nt = mat.node_tree
    new, link = nt.nodes.new, nt.links.new
    bsdf = nt.nodes["Principled BSDF"]
    geo, axes, up, mix = new("ShaderNodeNewGeometry"), new("ShaderNodeSeparateXYZ"), new("ShaderNodeMapRange"), new("ShaderNodeMix")
    link(geo.outputs["Normal"], axes.inputs[0])
    up.inputs["From Min"].default_value, up.inputs["From Max"].default_value = 0.3, 0.97
    link(axes.outputs["Z"], up.inputs["Value"])
    mix.data_type = "RGBA"
    link(up.outputs[0], mix.inputs["Factor"])
    mix.inputs[6].default_value, mix.inputs[7].default_value = s.srgb(low), s.srgb(high)
    link(mix.outputs[2], bsdf.inputs["Base Color"])
    link(mix.outputs[2], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 0.25 if tod != "night" else 0.06
    return mat


def block_clouds(tod):
    mat = s.material("cloud_blocks", {"day": "#f7fbff", "sunset": "#ffdcc8", "night": "#7f97c6"}[tod], rough=0.9, emission="#dfefff", strength=0.25 if tod == "day" else 0.03)
    top, studs = [], []
    for x in range(-8, 9):
        for y in range(-6, 8):
            rho = math.hypot(x / 5.4, (y - 1.2) / 4.0)
            if rho < 1.05 + (0.15 * noise.noise((x * 0.7, y * 0.7, 2)) if y > 0 else 0):
                up = 0.5 * round(2 * max(0, noise.noise((x * 0.6, y * 0.6, 8)) + 0.45)) if rho > 0.66 and y > 2 else 0
                top.append(((x, y, up / 2 - 0.6), (1, 1, 1.2 + up)))
                studs.append((x, y, up))
    s.boxes("stage_cloud", top, mat)
    if s._style == "roblox":
        s.place_studs(studs, mat)
    below = [((x, y, -7.5 + 1.3 * round(1.6 * noise.noise((x * 0.11, y * 0.11, 4)))), (5, 5, 3)) for x in range(-60, 61, 5) for y in range(-15, 111, 5)]
    s.boxes("cloud_sea", below, mat).visible_shadow = False


def rainbow():
    colors = ("#ff5c5c", "#ff9f45", "#ffe14d", "#5fd46a", "#4fa8ff", "#9a6bff")
    for k, color in enumerate(colors):
        r, wide, n = 27 - k * 1.15, 1.17, 25 if s._blocky else 64
        mat = s.material(f"rainbow_{k}", color, rough=1.0, emission=color, strength=0.35, alpha=0.55)
        verts = [(math.cos(math.pi * i / n) * q, 0, math.sin(math.pi * i / n) * q) for i in range(n + 1) for q in (r - wide, r)]
        o = mesh_object("rainbow", verts, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(n)], [mat], smooth=False)
        o.location = (9, 84, -9)
        o.visible_shadow = False


def floating_island(x, y, z, r):
    """A piece of meadow in the air, with a tree, bobbing slowly."""
    rock, grass = s.material("sky_rock", "#9a7656", rough=0.95), s.material("sky_grass", "#5fb534", rough=0.9)
    before = set(bpy.data.objects)
    if s._blocky:
        s.boxes("isle_top", [((0, 0, -0.25), (2 * r, 1.6 * r, 0.5))], grass)
        s.boxes("isle_rock", [((0, 0, -0.5 - 0.35 * r * (k + 0.5)), (2 * r * (1 - 0.24 * k), 1.6 * r * (1 - 0.24 * k), 0.35 * r)) for k in range(4)], rock)
    else:
        lathe("isle", [(0.1 * r, -1.5 * r), (0.35 * r, -1.05 * r), (0.62 * r, -0.6 * r), (0.95 * r, -0.2 * r), (1.04 * r, -0.08 * r), (1.0 * r, 0.06 * r), (0.7 * r, 0.14 * r), (0.1 * r, 0.18 * r)],
              [rock, grass], sides=18, smooth=False, look=lambda j, _: 1 if j >= 3 else 0, wobble=0.35)
    top = 0 if s._blocky else 0.14 * r
    tree = ("Flat_CommonTree_1" if s._blocky else "Tree_5"), ("Flat_Bush_1" if s._blocky else "Bush_Flowers")
    m.place(tree[0], -0.15 * r, 0, 1.9 * r, z=top - 0.05, turn=0, shadow=False)
    m.place(tree[1], 0.5 * r, -0.3 * r, 0.45 * r, z=top - 0.05, turn=0, shadow=False)
    root = bpy.data.objects.new("floating_island", None)
    s._scene.collection.objects.link(root)
    for o in set(bpy.data.objects) - before - {root}:
        o.parent = root
    root.location = (x, y, z)
    m.drive(root, "location", 2, f"{z}+0.25*sin(frame/{s._fps}*0.6+{x})")


def balloon(x, y, z, r, colors):
    """A striped hot-air balloon with a crate for a basket, drifting."""
    a, b = (s.material(f"balloon_{c}", c, rough=0.6) for c in colors)
    rope = s.material("rope", "#6b4c30", rough=0.9)
    before = set(bpy.data.objects)
    if s._blocky:
        for k, (w, h) in enumerate(((0.7, -1.0), (1.3, -0.55), (1.7, 0), (1.7, 0.45), (1.3, 0.9), (0.7, 1.3))):
            s.boxes("balloon", [((0, 0, h * r), (w * r, w * r, 0.46 * r))], (a, b)[k % 2])
    else:
        rings = [(0.22, -1.25), (0.5, -0.95), (0.8, -0.55), (0.98, -0.1), (1.0, 0.25), (0.88, 0.62), (0.62, 0.88), (0.3, 1.02), (0.02, 1.06)]
        lathe("balloon", [(q * r, h * r) for q, h in rings], [a, b], sides=24, look=lambda _, i: (i // 3) % 2)
    m.place("Crate", 0, 0, 0.42 * r, z=-2.05 * r, turn=0, shadow=False)
    s.boxes("ropes", [((dx * 0.17 * r, dy * 0.17 * r, -1.4 * r), (0.03 * r, 0.03 * r, 0.6 * r)) for dx in (-1, 1) for dy in (-1, 1)], rope)
    root = bpy.data.objects.new("balloon", None)
    s._scene.collection.objects.link(root)
    for o in set(bpy.data.objects) - before - {root}:
        o.parent = root
    root.location = (x, y, z)
    m.drive(root, "location", 0, f"{x}+0.25*frame/{s._fps}")
    m.drive(root, "location", 2, f"{z}+0.3*sin(frame/{s._fps}*0.5+{x})")


def sky(tod):
    begin(tod, lambda x, y: 0.0, "sky")
    if s._blocky:
        block_clouds(tod)
    else:
        mat = cloud_material(tod)
        m.land("stage_cloud", m.steps(-9, 9, 0.2), m.steps(-8, 9, 0.2), cloud_height).data.materials.append(mat)
        below = m.land("cloud_sea", m.steps(-80, 80, 1.25), m.steps(-16, 120, 1.25), lambda x, y: -7.7 + 0.9 * puffs(x, y, 6.5, 1))
        below.data.materials.append(mat)
        below.visible_shadow = False
    m.clouds(tod)
    if tod == "day":
        rainbow()
    floating_island(-6.5, 24, 3.2, 2.6)
    floating_island(10.5, 38, 6.5, 3.4)
    balloon(5.0, 22, 6.0, 1.9, ("#ff5a5f", "#fff3e0"))
    balloon(-9, 46, 14, 2.3, ("#4f8dff", "#ffd23f"))
    birds(tod, ((-2, 30, 8, 7), (5, 40, 13, 8)), "#f7f9fb")
    streak = s.template(s.cube("streak", (0, 0, 0), (1.3, 0.012, 0.012), s.emissive("streak", "#ffffff", 1.1 if tod != "night" else 0.15)), base_at_zero=False)
    s.drifting("wind", streak, 16, (-20, 6, -1), (20, 24, 9), (6, 0, 0), seed=9)
