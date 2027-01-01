"""
Places built from the space, farm and cube packs: space (a moon base), alien-planet, spaceship, farm and
cave. Called by sets.py.

They use the meadow's building blocks (meadow.py) for land and sky, and models from space.blend,
farm.blend and cave.blend in assets/props (build_worlds.py). As everywhere, the stage around the origin is
flat and clear, in all three styles.
"""
import math
import os

import bpy
from mathutils import Vector, noise

import meadow as m
import open_places as o
import sets as s

FARM_COLORS = {"DarkRed": "#a32a22", "LightRed": "#c93c2f", "White": "#f6f1e6", "RoofBlack": "#4a4f5c", "Brown": "#9a5f36", "LightBrown": "#c98f55",
               "DarkBrown": "#6e4428", "Grey": "#b4b8c0", "DarkGrey": "#7f8590", "Black": "#2a2c33"}
CROP_COLORS = {"Green": "#5cb531", "DarkGreen": "#4a9a2c", "DarkGreen2": "#2f8a34", "DarkRed": "#c62f38", "Red": "#e23a2e", "Orange": "#ff8a1f", "LightOrange": "#ff9a3a",
               "Yellow": "#f2c53a", "Green_Tree": "#4f9f2c", "DarkGreen_Tree": "#3a8426", "Wood": "#80512f", "DarkBrown": "#6b4428", "White": "#f6f1e6"}
SHIP_COLORS = {"Main": "#c9d2e0", "Accent": "#ff9326", "DarkAccent": "#a8501a", "DarkGrey": "#4b5468", "Black": "#171b26", "Pipes": "#6d7890", "Glass": "#8fd8ff"}


def load(file, first, colors=None, prefix=""):
    """The meshes of one of the packs, with the colours and surface of the style."""
    if first in bpy.data.meshes:
        return
    before = set(bpy.data.materials)
    with bpy.data.libraries.load(os.path.join(os.path.dirname(s.PROPS_FILE), file)) as (src, dst):
        dst.meshes = src.meshes
    for mat in set(bpy.data.materials) - before:
        name = mat.name.split(".")[0]
        if name.startswith(prefix) and colors and name[len(prefix):] in colors:
            mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = s.srgb(colors[name[len(prefix):]])
        if "Principled BSDF" in mat.node_tree.nodes:
            s.styled(mat)


def heavens(colors, cloud, light, strength, stars=1.0):
    """A sky seen from space or another planet: a gradient (`colors` from the horizon up), a band of
    glowing gas and stars. `light` is the colour it gives everything else."""
    world = bpy.data.worlds.new("world")
    s._scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    new, link = nt.nodes.new, nt.links.new
    lit = nt.nodes["Background"]
    lit.inputs["Color"].default_value, lit.inputs["Strength"].default_value = s.srgb(light), strength
    coords, axes, ramp = new("ShaderNodeTexCoord"), new("ShaderNodeSeparateXYZ"), new("ShaderNodeValToRGB")
    link(coords.outputs["Generated"], axes.inputs[0])
    link(axes.outputs["Z"], ramp.inputs["Fac"])
    low, middle, high = colors
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = 0.02, s.srgb(low)
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = 0.5, s.srgb(high)
    ramp.color_ramp.elements.new(0.2).color = s.srgb(middle)
    out = ramp.outputs["Color"]
    gas, soft, glow = new("ShaderNodeTexNoise"), new("ShaderNodeMapRange"), new("ShaderNodeMix")
    gas.inputs["Scale"].default_value, gas.inputs["Detail"].default_value, gas.inputs["Distortion"].default_value = 2.6, 5.0, 0.6
    link(coords.outputs["Generated"], gas.inputs["Vector"])
    soft.inputs["From Min"].default_value, soft.inputs["From Max"].default_value, soft.inputs["To Max"].default_value = 0.46, 0.78, 0.8
    link(gas.outputs[0], soft.inputs["Value"])
    glow.data_type = "RGBA"
    link(soft.outputs[0], glow.inputs["Factor"])
    link(out, glow.inputs[6])
    glow.inputs[7].default_value = s.srgb(cloud)
    out = glow.outputs[2]
    for scale, size, bright in ((150, 0.05, 2.2), (48, 0.03, 5.0)):  # many small ones, some big
        if not stars:
            break
        cells, dot, each, add = new("ShaderNodeTexVoronoi"), new("ShaderNodeMath"), new("ShaderNodeMath"), new("ShaderNodeMix")
        cells.inputs["Scale"].default_value = scale
        link(coords.outputs["Generated"], cells.inputs["Vector"])
        dot.operation, dot.inputs[1].default_value = "LESS_THAN", size
        link(cells.outputs["Distance"], dot.inputs[0])
        each.operation = "MULTIPLY"  # not all equally bright
        link(dot.outputs[0], each.inputs[0])
        link(cells.outputs["Color"], each.inputs[1])
        add.data_type, add.blend_type = "RGBA", "ADD"
        link(each.outputs[0], add.inputs["Factor"])
        link(out, add.inputs[6])
        add.inputs[7].default_value = (bright * stars, bright * stars, bright * 1.15 * stars, 1)
        out = add.outputs[2]
    seen, path, mix = new("ShaderNodeBackground"), new("ShaderNodeLightPath"), new("ShaderNodeMixShader")
    link(out, seen.inputs["Color"])
    link(path.outputs["Is Camera Ray"], mix.inputs[0])
    link(lit.outputs[0], mix.inputs[1])
    link(seen.outputs[0], mix.inputs[2])
    link(mix.outputs[0], next(n for n in nt.nodes if n.type == "OUTPUT_WORLD").inputs["Surface"])


def sunlight(color, energy, tilt=50, side=40, sharp=2):
    bpy.ops.object.light_add(type="SUN", location=(4, -6, 10))
    sun = bpy.context.object
    sun.data.energy, sun.data.color, sun.data.angle = energy, s.srgb(color)[:3], math.radians(sharp)
    sun.rotation_euler = (math.radians(tilt), 0, math.radians(side))


def fill(color, energy, x=-4, y=-7, z=5, size=8, tilt=55, side=-30):
    """A soft light without shadows, from the camera's side."""
    bpy.ops.object.light_add(type="AREA", location=(x, y, z))
    lamp = bpy.context.object
    lamp.data.energy, lamp.data.size, lamp.data.color, lamp.data.use_shadow = energy, size, s.srgb(color)[:3], False
    lamp.rotation_euler = (math.radians(tilt), 0, math.radians(side))


def far_hills(rows, sharp=1.0):
    """Mountains on the horizon: rows of (distance, height, colour)."""
    for k, (y, tall, color) in enumerate(rows):
        mat = s.material(f"far_hills_{k}", color, rough=1.0)
        rough = lambda x: max(0.15, 0.55 + 0.75 * noise.noise((x * 0.05, y, 3)) + 0.3 * sharp * noise.noise((x * 0.16, y, 8)))
        if s._blocky:
            parts = []
            for x in range(-100, 101, 5):
                parts += [((x, y + i * 1.5, i + 0.5), (5, 12, 1)) for i in range(max(1, round(tall * rough(x))))]
            s.boxes("far_hills", parts, mat).visible_shadow = False
            continue
        ridge = m.land("far_hills", m.steps(-110, 110, 3), m.steps(y - 15, y + 15, 3), lambda a, b: tall * rough(a) * max(0, 1 - abs(b - y) / 15) + 0.8 * noise.noise((a * 0.2, b * 0.2, 1)) - 0.5)
        ridge.data.materials.append(mat)
        ridge.data.polygons.foreach_set("use_smooth", [False] * len(ridge.data.polygons))
        ridge.visible_shadow = False


def at(model, x, y, tall, z=None, turn=0.0, shadow=True, blocks=18):
    """One model on the ground, or at height z; `turn` in radians. Blocks keep to quarter turns."""
    if s._style == "minecraft":
        turn = round(turn / (math.pi / 2)) * math.pi / 2
    return m.place(model, x, y, tall, z=o.surface(x, y) - 0.02 if z is None else z, turn=turn, shadow=shadow, blocks=blocks)


def planet(model, x, y, z, tall, spin=0.0):
    """High in the sky; `z` is its middle."""
    ball = at(model, x, y, tall, z=z - tall / 2, shadow=False, blocks=11)
    if spin:
        s.linear_keys(ball, "rotation_euler", ball.rotation_euler.z, ball.rotation_euler.z + spin * s._frames / s._fps, index=2)
    return ball


def fly(model, start, end, tall, turn):
    """Something that crosses the sky during the scene."""
    ship = at(model, *start[:2], tall, z=start[2], turn=turn, shadow=False)
    for k in range(3):
        s.linear_keys(ship, "location", start[k], end[k], index=k)


def rocks(models, count, y_range, sizes, apart=3.0, keep=lambda x, y: True):
    for x, y in m.spots(count, y_range, apart, lambda x, y: s.away_from_stage(x, y) and keep(x, y)):
        at(s._rng.choice(models), x, y, s._rng.uniform(*sizes), turn=s._rng.uniform(0, 6))


def paint_rocks(color):
    """The space pack's rocks are brown; here they're like the ground they lie on."""
    stone = s.material("stone", color, rough=0.95)
    for thing in s._scene.objects:
        if thing.name.startswith("Rock_"):
            for slot in thing.material_slots:
                slot.link, slot.material = "OBJECT", stone


def ground(low, high, side, ripples=0.0, scale=0.35):
    if s._blocky:
        m.block_land("day", colors=(low, high, side))
    else:
        m.cartoon_land(mat=o.soft_material("soil", low, high, ripples=ripples, scale=scale))


# ---------------------------------------------------------------------------
# space: a base on the moon
# ---------------------------------------------------------------------------

CRATERS = ((-4.4, 5.6, 1.3), (1.0, 8.2, 1.5), (-1.9, 11.5, 1.5), (5.4, 5.2, 1.2), (8.5, 11, 2.2), (-10, 9, 2.0), (2.5, 16.5, 2.6), (-7, 22, 3.2), (9, 24, 4),
           (-2.6, -2.6, 0.75), (2.3, -4.2, 0.9), (2.7, 3.9, 0.6))


def moon_height(x, y):
    z = m.smooth(8, 36, math.hypot(max(0, abs(x) - 3), max(0, y))) * (1.0 + 2.6 * (0.5 + 0.5 * noise.noise((x * 0.07, y * 0.07, 4.1))))
    deep = 0.42 if s._blocky else 0.3
    for a, b, r in CRATERS:
        d = math.hypot(x - a, y - b) / r
        if d < 2:
            z += r * ((-deep * (1 - d * d) if d < 1 else 0) + 0.15 * math.exp(-((d - 1.05) / 0.22) ** 2))
    return z


def space(tod):
    m.LAND.update(height=moon_height, edge=lambda x, y: 9.0)
    m.load()
    load("space.blend", "GeodesicDome")
    heavens(("#1b2a5e", "#0b1030", "#04050f"), "#3a2a78", "#7f95d8", 0.22)
    sunlight("#fff3e0", 4.2)
    fill("#a9bcff", 260)
    low, high, side = {"cartoon": ("#7d8194", "#aeb2c2", ""), "roblox": ("#9da3b8", "#b6bccd", "#767c92"), "minecraft": ("#8f94a5", "#a3a8b8", "#6e7385")}[s._style]
    ground(low, high, side, scale=0.6)
    far_hills(((54, 9, "#6d7288"), (78, 15, "#4b5070")), sharp=1.6)

    planet("Planet_1", 9, 76, 24, 12.5, spin=0.05)
    planet("Planet_7", -12, 84, 33, 6)
    fly("Spaceship_Finn", (-16, 46, 13), (-16 + 1.6 * s._frames / s._fps, 46, 14.5), 2.0, math.radians(80))

    at("House_Cylinder" if s._style == "minecraft" else "GeodesicDome", -5.6, 15, 4.6, turn=0.3, blocks=14)  # its thin struts make poor voxels
    at("House_Cylinder", 6.3, 14.5, 4.4, turn=-0.3)
    at("House_Long", 0.6, 21, 3.6, turn=math.pi / 2)
    at("Roof_Radar", 3.4, 10.8, 2.5, turn=0.5)
    at("Roof_Antenna", -2.2, 17, 4.2)
    for x in (2.7, 4.1, 5.5):
        at("SolarPanel_Ground", x, 7.6, 1.15, turn=-0.35)
    at("Rover_1", -3.3, 7.6, 2.5, turn=0.65, blocks=26)
    at("Pickup_Crate", -2.9, 4.4, 0.6, turn=0.4)
    at("Pickup_Crate", -2.3, 4.9, 0.5, turn=1.1)
    flag(2.3, 5.2)
    rocks(("Rock_1", "Rock_3", "Rock_4"), 11, (5, 30), (0.4, 1.3))
    paint_rocks("#80859a")
    if s._style == "roblox":
        return
    dust = s.template(s.ico("dust", (0, 0, 0), (0.012, 0.012, 0.012), s.emissive("dust", "#dfe6ff", 1.0), subdivisions=1), base_at_zero=False)
    s.drifting("dust", dust, 70, (-6, -2, 0.1), (6, 12, 3), (0.05, 0, 0.02), wobble=0.4, seed=5)


def flag(x, y):
    z = o.surface(x, y)
    s.cylinder("flag_pole", (x, y, z + 1.0), (0.035, 0.035, 2.0), s.material("flag_pole", "#dfe4ee", rough=0.4))
    s.cube("flag", (x + 0.5, y, z + 1.65), (0.95, 0.03, 0.62), s.material("flag", "#ff8a2b", rough=0.8))
    s.cube("flag_mark", (x + 0.5, y - 0.02, z + 1.65), (0.95, 0.03, 0.16), s.material("flag_mark", "#ffffff", rough=0.8))


# ---------------------------------------------------------------------------
# alien planet
# ---------------------------------------------------------------------------

def alien_height(x, y):
    away = m.smooth(5, 30, math.hypot(max(0, abs(x) - 3), max(0, y)))
    return away * (1.0 + 3.4 * (0.5 + 0.5 * noise.noise((x * 0.1, y * 0.1, 8.3))))


def alien_planet(tod):
    m.LAND.update(height=alien_height, edge=m.meadow_edge)
    m.load()
    load("space.blend", "GeodesicDome")
    if s._blocky:
        m.repaint(m.BLOCKS if s._style == "minecraft" else m.PLASTIC)
    skies = {"day": (("#ffc59a", "#ef7fa6", "#6a46b8"), "#ff9ec0", 0.25), "sunset": (("#ffb054", "#e0527a", "#3a2472"), "#ff7a8a", 0.6), "night": (("#4a2f86", "#1f1650", "#0a0824"), "#7a3aa8", 1.0)}
    colors, cloud, stars = skies[tod]
    heavens(colors, cloud, {"day": "#c9a6e8", "sunset": "#d98aa8", "night": "#5a4aa8"}[tod], {"day": 0.75, "sunset": 0.5, "night": 0.14}[tod], stars)
    elevation, _, strength, _, soft = s.LIGHT[tod]
    sunlight({"day": "#fff0dc", "sunset": "#ffb27a", "night": "#a9a4ff"}[tod], strength * 0.9, tilt=90 - max(elevation, 14), side=30, sharp=8)
    fill("#ffd9f0", soft)
    low, high, side = {"cartoon": ("#5b3a9c", "#8a55c4", ""), "roblox": ("#7d4fc4", "#955fdb", "#5a3590"), "minecraft": ("#6a4aa6", "#7a57b8", "#4c3478")}[s._style]
    ground(low, high, side, scale=0.3)
    far_hills({"day": ((54, 10, "#a8588f"), (78, 17, "#c9788f")), "sunset": ((54, 10, "#7a3a70"), (78, 17, "#a24f68")), "night": ((54, 10, "#241a50"), (78, 17, "#2f2266"))}[tod], sharp=1.8)
    planet("Planet_10", -12, 80, 30, 15)
    planet("Planet_8", 14, 86, 24, 7, spin=0.06)
    planet("Planet_9", 5, 92, 40, 3.5)

    trees = [("Tree_Swirl_1", -4.4, 6.4, 6.4), ("Tree_Floating_3", 4.7, 7.2, 5.4), ("Tree_Light_1", -2.9, 9.6, 3.6), ("Tree_Lava_1", 2.8, 11, 4.0), ("Tree_Blob_1", -7.2, 12.5, 6.0), ("Tree_Floating_2", 7.4, 13, 6.4)]
    kinds = ("Tree_Swirl_1", "Tree_Swirl_2", "Tree_Floating_2", "Tree_Floating_3", "Tree_Blob_1", "Tree_Blob_2", "Tree_Spikes_1", "Tree_Lava_2", "Tree_Light_1")
    trees += [(s._rng.choice(kinds), x, y, s._rng.uniform(4, 7)) for x, y in m.spots(17, (15, 40), 3.4, lambda x, y: abs(x - m.path_x(y)) > 2)]
    for model, x, y, tall in trees:
        at(model, x, y, tall, turn=s._rng.uniform(-0.5, 0.5))
    small = ("Plant_1", "Plant_2", "Plant_3", "Bush_1", "Bush_3", "Grass_1", "Tree_Light_2")
    spots_ = [(-2.7, 4.3), (2.8, 4.4), (-3.4, 2.4), (3.3, 2.2), (-1.9, 7.2), (2.1, 7.4), *m.spots(20, (3, 24), 1.7, lambda x, y: s.away_from_stage(x, y) and m.path_edge(x, y) > 0.5)]
    for i, (x, y) in enumerate(spots_):
        at(small[i % len(small)], x, y, s._rng.uniform(0.6, 1.25), turn=s._rng.uniform(-0.6, 0.6))
    rocks(("Rock_1", "Rock_2", "Rock_3", "Rock_4"), 8, (5, 26), (0.5, 1.5), keep=lambda x, y: m.path_edge(x, y) > 0.8)
    for x, y, tall in ((-12, 31, 6), (11, 36, 7), (-3, 43, 6)):
        at(f"Rock_Large_{1 + int(tall) % 3}", x, y, tall)
    paint_rocks({"day": "#9a5a9e", "sunset": "#8a4a86", "night": "#5a4a98"}[tod])
    if s._blocky:
        for x, y in m.spots(70, (-4, 22), 1.1, lambda x, y: not m.on_block_path(round(x), round(y))):
            m.put("Flat_Grass_Short", x, y, 0.28 if m.on_stage(x, y) else 0.42, shadow=False)
        bpy.data.materials["Flat_Green_block"].user_remap(s.material("alien_grass", "#2fc7b4", rough=0.8))
        for name, color in (("block_path", "#c9a2e6"), ("block_path_dark", "#b88ad8")):
            bpy.data.materials[name].user_remap(s.material(name + "_alien", color, rough=0.9))
    else:
        blades = m.grass_material(("#4a2f94", "#6a45b4", "#8a58c8"), ("#2fb8c4", "#54d6c0", "#b48cff"))
        clear = lambda x, y: m.path_edge(x, y) > 0.05
        tufts = lambda x, y: clear(x, y) and noise.noise((x * 0.35, y * 0.35, 5)) > -0.12
        m.scatter("grass_stage", "Grass_Small", lambda x, y: m.on_stage(x, y) and clear(x, y), 12, (0.35, 0.65), (-7, 3.5), 0.10, blades)
        m.scatter("grass_near", "Grass_Large", lambda x, y: not m.on_stage(x, y) and tufts(x, y), 9, (0.6, 1.0), (-7, 10), 0.12, blades)
        m.scatter("grass_far", "Grass_Large", tufts, 4, (0.9, 1.5), (10, 28), 0.10, blades, cell=0.5)
    spore = s.template(s.ico("spore", (0, 0, 0), (0.026, 0.026, 0.026), s.emissive("spore", "#ffe98a" if tod != "night" else "#7affe6", 3.0), subdivisions=1), base_at_zero=False)
    s.drifting("spores", spore, 90, (-7, -2, 0.3), (7, 14, 4.5), (0.12, 0.03, 0.08), wobble=1.2, seed=4)
    for x, y in ((-2.9, 9.0), (3.0, 4.2)) if tod != "day" else ():
        s.glow(x, y, 1.6, 90, "#ffd56a")


# ---------------------------------------------------------------------------
# spaceship: the bridge, with a window onto space
# ---------------------------------------------------------------------------

def spaceship(tod):
    load("space.blend", "GeodesicDome", SHIP_COLORS, "Ship_")
    m.LAND.update(height=lambda x, y: 0.0, edge=lambda x, y: 9.0)
    heavens(("#101c4a", "#0a1236", "#05060f"), "#5a2f98", "#8fa6e0", 0.35)
    for name, color, power in (("Ship_Light", "#a8f0ff", 3.0),):
        for mat in [x for x in bpy.data.materials if x.name.startswith(name)]:
            mat.user_remap(s.emissive("ship_light", color, power))
    wall_y, high = 5.6, 4.45
    fixed = lambda model, x, y, z=0.0, turn=0.0: piece(model, x, y, z, turn)
    # the wall behind the actors: a wide window between two panels, and the sides
    fixed("Window_Wall_SideA", 0, wall_y).scale = (1.4, 1, 1.22)
    fixed("Wall_2", -4.8, wall_y)
    fixed("Wall_3", 4.8, wall_y)
    for side in (-1, 1):
        for k in range(4):
            fixed(("Wall_4", "Wall_1")[k % 2], side * 6.6, wall_y - 2 - 4 * k, 0, -side * math.pi / 2)
    for x in range(-7, 8, 2):
        for k in range(9):
            fixed("FloorTile_Basic2" if (x + 5) // 2 % 3 == 1 and k % 2 else "FloorTile_Basic", x, 4.6 - 2 * k, -0.09)
            if k < 4:
                fixed("RoofTile_Vents" if (x + k) % 3 == 0 else "RoofTile_Plate", x, 4.6 - 2 * k, high)
    for x in (-2.8, 2.8):
        fixed("Column_Slim", x, wall_y - 0.35)

    at("Props_ComputerSmall", -1.55, 4.6, 1.5, z=0, turn=0.25)
    at("Props_ComputerSmall", 1.55, 4.6, 1.5, z=0, turn=-0.25)
    at("Props_Computer", -2.75, 4.3, 2.0, z=0, turn=0.5)
    at("Props_Pod", 3.5, 4.2, 3.1, z=0)
    at("Props_Crate", -3.9, 3.9, 0.9, z=0, turn=0.2)
    at("Props_CrateLong", -3.8, 3.9, 0.7, z=0.9, turn=-0.1)
    at("Props_Vessel_Tall", 2.15, 4.9, 1.1, z=0)
    at("Props_Chest", 4.4, 3.2, 0.9, z=0, turn=-0.6)
    screen = s.emissive("screen", "#39d8ff", 2.2)
    for x in (-1.55, 1.55):  # what the computers show, on the wall beside the window
        s.cube("screen", (x * 2.3, wall_y - 0.62, 2.75), (0.72, 0.04, 0.46), screen)
        for i in range(3):
            s.cube("screen_line", (x * 2.3 - 0.08 * i, wall_y - 0.66, 2.87 - 0.12 * i), (0.46 - 0.16 * i, 0.03, 0.045), s.emissive("screen_line", "#eaffff", 3.0))

    for ball in (planet("Planet_2", -4.6, 52, 11.5, 7.5, spin=0.08), planet("Planet_7", 7.0, 60, 15.5, 4.5)):
        shining(ball)  # the ship keeps the lamps' light from them
    fly("Spaceship_Rae", (7, 30, 6.2), (7 - 1.2 * s._frames / s._fps, 30, 7.4), 0.9, -1.4)
    for location, size, energy, tilt, color in (((-2.0, -4.5, high - 0.5), 4, 380, 58, "#eef4ff"), ((0, 2.0, high - 0.2), 5, 230, 0, "#cfe4ff")):
        bpy.ops.object.light_add(type="AREA", location=location)
        area = bpy.context.object
        area.data.size, area.data.energy, area.data.color = size, energy, s.srgb(color)[:3]
        area.rotation_euler = (math.radians(tilt), 0, math.radians(-15 if tilt else 0))
    s.glow(-1.5, 4.0, 1.7, 22, "#39d8ff")
    s.glow(1.5, 4.0, 1.7, 22, "#39d8ff")
    s.glow(3.1, 3.4, 1.6, 30, "#8fe8ff")


def shining(thing):
    """Gives something far outside light of its own, from one side so it stays round."""
    for slot in thing.material_slots:
        mat = slot.material.copy()
        nt = mat.node_tree
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        base = bsdf.inputs["Base Color"]
        new, link = nt.nodes.new, nt.links.new
        side, dot, soft = new("ShaderNodeNewGeometry"), new("ShaderNodeVectorMath"), new("ShaderNodeMapRange")
        dot.operation, dot.inputs[1].default_value = "DOT_PRODUCT", (0.6, -0.6, 0.53)
        link(side.outputs["Normal"], dot.inputs[0])
        link(dot.outputs["Value"], soft.inputs["Value"])
        soft.inputs["From Min"].default_value, soft.inputs["To Min"].default_value, soft.inputs["To Max"].default_value = -0.35, 0.04, 1.3
        if base.is_linked:
            link(base.links[0].from_socket, bsdf.inputs["Emission Color"])
        link(soft.outputs[0], bsdf.inputs["Emission Strength"])
        slot.link, slot.material = "OBJECT", mat


def piece(model, x, y, z, turn):
    """A wall, floor or ceiling part at its own size, so that it meets its neighbours."""
    mesh = bpy.data.meshes[model]
    if any(mat and mat.name.startswith("Ship_Glass") for mat in mesh.materials):
        mesh = open_window(mesh)
    if s._style == "minecraft" and not model.startswith(("Floor", "Roof", "Window")):
        mesh = s.voxel_mesh(mesh, 0.14)
    part = bpy.data.objects.new(model, mesh)
    s._scene.collection.objects.link(part)
    part.location, part.rotation_euler.z = (x, y, z), turn
    return part


def open_window(mesh):
    """Without its glass, which would only blur the view."""
    name = mesh.name + "_open"
    if name in bpy.data.meshes:
        return bpy.data.meshes[name]
    glass = {i for i, mat in enumerate(mesh.materials) if mat.name.startswith("Ship_Glass")}
    faces = [p for p in mesh.polygons if p.material_index not in glass]
    new = bpy.data.meshes.new(name)
    new.from_pydata([v.co[:] for v in mesh.vertices], [], [p.vertices[:] for p in faces])
    for mat in mesh.materials:
        new.materials.append(mat)
    new.polygons.foreach_set("material_index", [p.material_index for p in faces])
    return new


# ---------------------------------------------------------------------------
# farm
# ---------------------------------------------------------------------------

FIELD = (5.1, 8.4, 3.4, 4.5)  # middle x, y and half the width, depth


def farm_edge(x, y):
    a, b, w, d = FIELD
    return min(m.meadow_edge(x, y), max(abs(x - a) - w, abs(y - b) - d))


def farm_height(x, y):
    away = m.smooth(13, 42, math.hypot(max(0, abs(x) - 4), max(0, y)))
    return away * (2.0 + 4.0 * (0.5 + 0.5 * noise.noise((x * 0.07, y * 0.07, 2.9))))


def farm(tod):
    m.LAND.update(height=farm_height, edge=farm_edge)
    m.load()
    load("farm.blend", "BigBarn")
    for prefix, colors in (("Farm_", FARM_COLORS), ("Crop_", CROP_COLORS)):
        for name, color in colors.items():
            if prefix + name in bpy.data.materials:
                bpy.data.materials[prefix + name].user_remap(s.material(prefix + name + "_new", color, rough=0.85))
    m.sky(tod)
    s.lights(tod)
    m.clouds(tod)
    off_field = lambda x, y: farm_edge(x, y) > 0.3
    if s._blocky:
        m.block_land(tod)
        around = lambda x, y: farm_edge(round(x), round(y)) > 0.4 and not m.on_stage(x, y)
        m.block_plants([(-3, 4), (-3.4, 1.5), (3.4, 1.6), *m.spots(7, (2, 20), 2.6, around)], around, lambda x, y: not m.on_block_path(round(x), round(y)), tufts=110)
        oaks = ["Flat_CommonTree_1", "Flat_CommonTree_2", "Flat_BirchTree_1"]
        for x, y in m.spots(12, (26, 42), 4, lambda x, y: abs(x - 5) > 4):
            m.put(s._rng.choice(oaks), x, y, s._rng.choice((5.0, 6.0)))
    else:
        import green_places as g
        m.cartoon_land()
        m.ridges(tod)
        m.bright_plants()
        g.cover(lambda x, y: True)
        m.flower_patches([(-2.7, 4.0), (-3.5, 1.3), (2.2, 2.9), *m.spots(8, (0, 20), 2.5, lambda x, y: not m.on_stage(x, y) and farm_edge(x, y) > 0.5)], lambda x, y: not m.on_stage(x, y) and farm_edge(x, y) > 0.3)
        trees = [(x, y, s._rng.choice(("Tree_1", "Tree_2", "Tree_4")), s._rng.uniform(4.6, 6.4)) for x, y in m.spots(12, (26, 44), 4, lambda x, y: abs(x - 5) > 4)]
        m.plant_trees(trees)

    at("BigBarn", -5.9, 16.5, 7.4, turn=0.25, blocks=40)
    at("Silo", -1.9, 20.5, 8.6, turn=0 if s._style != "minecraft" else math.pi / 2, blocks=26)
    at("ChickenCoop", -4.5, 8.6, 2.1, turn=0.45)
    at("Well", -2.9, 6.4, 2.2, turn=0.3)
    at("WaterTower", 9.8, 21, 8.0, blocks=32)
    windmill("TowerWindmill", 4.6, 23, 10.5)
    at("Crop_Apple_4", -5.3, 5.6, 3.6)
    at("Crop_Orange_4", -7.6, 10.5, 3.6)
    bales((-3.4, 11.2), (-2.5, 11.6), (-3.0, 11.3))
    for x in (2.6, 5.6, 8.6):
        fence = at("Fence", x + 0.3, 13.3, 1.0)
        fence.scale.x *= 0.56
    # the field, in rows: low crops in front
    rows = ((4.4, "Crop_Lettuce_3", 0.42, 0.75), (5.35, "Crop_Pumpkin_4", 0.62, 1.15), (6.4, "Crop_Tomato_4", 1.1, 0.8), (7.3, "Crop_Carrot_4", 0.95, 0.6),
            (8.3, "Crop_Wheat_4", 1.25, 0.28), (8.75, "Crop_Wheat_4", 1.25, 0.28), (9.2, "Crop_Wheat_4", 1.25, 0.28), (10.3, "Crop_Corn_4", 2.0, 0.6), (11.2, "Crop_Corn_4", 2.1, 0.6), (12.1, "Crop_Corn_4", 2.1, 0.6))
    a, _, w, _ = FIELD
    for y, model, tall, gap in rows:
        if s._blocky:
            gap = max(gap, 0.5)
        x = a - w + 0.35
        while x < a + w - 0.2:
            z = o.surface(x, y) - (0.5 if "Carrot" in model else 0.02)  # the carrot itself is in the soil
            plant = at(model, x + s._rng.uniform(-0.06, 0.06), y + s._rng.uniform(-0.08, 0.08), tall * s._rng.uniform(0.88, 1.1), z=z, turn=s._rng.uniform(0, 6), shadow="Wheat" not in model)
            plant.rotation_euler.x = s._rng.uniform(-0.08, 0.08) if not s._blocky else 0
            x += gap * s._rng.uniform(0.9, 1.1)
    at("Crop_Pumpkin_Crop", 1.95, 4.5, 0.42)
    at("Crop_Pumpkin_Crop", -2.2, 5.3, 0.36)
    m.flying(tod)


def windmill(model, x, y, tall):
    tower = at(model, x, y, tall, blocks=42)
    k = tall / max(v.co.z for v in bpy.data.meshes[model].vertices)
    mesh = bpy.data.meshes[model + "_Blades"]
    axle = Vector(mesh["axle"][:]) * k
    if s._style == "minecraft":
        mesh = s.voxel_mesh(mesh, 0.22 / k)
    blades = bpy.data.objects.new("blades", mesh)
    s._scene.collection.objects.link(blades)
    blades.location = tower.location + axle
    blades.scale = (k, k, k)
    blades.visible_shadow = False
    s.linear_keys(blades, "rotation_euler", 0.2, 0.2 + 0.7 * s._frames / s._fps, index=1)


def bales(*places):
    """Rolled hay; the third one lies on top."""
    hay, end = s.material("hay", "#e0b040", rough=0.95), s.material("hay_end", "#c9952e", rough=0.95)
    for i, (x, y) in enumerate(places):
        z = o.surface(x, y) + 0.42 + (0.72 if i == 2 else 0)
        if s._style == "minecraft":
            s.cube("hay", (x, y, z), (0.84, 0.84, 0.84), hay)
            continue
        roll = o.lathe("hay", [(0.3, -0.42), (0.42, -0.4), (0.44, 0.0), (0.42, 0.4), (0.3, 0.42)], [hay, end], sides=18, look=lambda j, _: int(j in (0, 3)))
        roll.location, roll.rotation_euler = (x, y, z), (math.radians(90), 0, 0.2 * i)


# ---------------------------------------------------------------------------
# cave: an old mine with crystals
# ---------------------------------------------------------------------------

CAVE_LENGTH = 21


def cave_width(y):
    return 6.0 - 1.7 * m.smooth(1, 11, y) + 0.6 * math.sin(y * 0.55)


def cave_floor(x, y):
    side = m.smooth(0.55, 1.0, abs(x) / cave_width(y))
    return (1.4 * side * side + 0.25 * noise.noise((x * 0.5, y * 0.5, 4)) * m.smooth(3, 6, math.hypot(max(0, abs(x) - 2), max(0, y)))) * (0.0 if m.on_stage(x, y) else 1.0)


def cave(tod):
    m.LAND.update(height=cave_floor, edge=lambda x, y: 9.0)
    load("cave.blend", "Cube_Cart")
    s.world_flat("#39406e", 0.55)
    wood = s.material("timber", "#9a6435", rough=0.85)
    (block_tunnel if s._blocky else tunnel)()

    # rails to the back, with a cart of crystals
    for k in range(7):
        y = 4.4 + 2 * k * 0.75
        rail = at("Cube_Rail_Straight", 2.15 - 0.05 * k, y, 0.1, z=o.surface(2.15, y) + 0.01, turn=math.pi / 2)
        rail.scale = (0.76, 0.62, 0.8)
    cart_z = o.surface(2.1, 6.8) + 0.16
    at("Cube_Cart", 2.1, 6.8, 0.95, z=cart_z, turn=math.pi / 2)
    for i, (dx, dy) in enumerate(((-0.25, -0.2), (0.25, 0.1), (0.0, 0.35), (-0.15, 0.3))):
        crystal(2.1 + dx, 6.8 + dy, 0.55, i % 2, z=cart_z + 0.55)
    for x in (1.75, 2.45):
        for y in (6.35, 7.25):
            s.cube("wheel", (x, y, cart_z), (0.1, 0.3, 0.3), s.material("wheel", "#3c404c", rough=0.5))
    at("Cube_Chest_Open", -2.5, 5.3, 1.1, turn=0.5)
    at("Cube_Chest_Closed", -3.5, 8.0, 0.9, turn=0.9)

    for y in (4.6, 9.4, 14.2):  # timber frames holding the roof
        w, tall = cave_width(y) - 1.05, 4.9 - 0.06 * y
        for side in (-1, 1):
            s.cube("post", (side * w, y, tall / 2), (0.34, 0.34, tall), wood)
            brace = s.cube("brace", (side * (w - 0.5), y, tall - 0.5), (0.16, 0.18, 1.3), wood)
            brace.rotation_euler.y = side * math.radians(45) if s._style != "minecraft" else 0
        s.cube("beam", (0, y, tall + 0.1), (2 * w + 0.9, 0.38, 0.36), wood)
        lantern(w * 0.45 * (1 if y != 9.4 else -1), y, tall - 0.1)

    for x, y, size, hue in ((-3.3, 6.6, 1.5, 0), (3.5, 5.2, 1.25, 1), (-2.3, 10.6, 1.7, 1), (3.0, 11.4, 1.9, 0), (-0.3, 17.2, 2.6, 0), (-2.9, 3.6, 0.6, 0), (2.9, 3.7, 0.5, 1)):
        crystals(x, y, size, hue)
    for x, y, hue, power in ((-2.8, 6.0, 0, 200), (3.1, 10.4, 0, 260), (-2.0, 9.8, 1, 220), (0.0, 15.4, 0, 500)):
        s.glow(x, y, 1.5, power, ("#4fe6ff", "#d25cff")[hue], radius=0.4)
    for x, y in ((-3.5, 5.0), (3.2, 8.5), (-1.3, 12.4)):
        at("Cube_Mushroom", x, y, 0.5)
    for x, y in m.spots(9, (4, 17), 1.6, lambda x, y: 2.5 < abs(x) < cave_width(y) - 0.6):
        at(s._rng.choice(("Cube_Rock1", "Cube_Rock2")), x, y, s._rng.uniform(0.25, 0.6), turn=s._rng.uniform(0, 6))
    fill("#ffd9ae", 520, x=-1.5, y=-6, z=4, size=6, tilt=62, side=-10)
    dust = s.template(s.ico("dust", (0, 0, 0), (0.016, 0.016, 0.016), s.emissive("dust", "#ffe9c4", 1.0), subdivisions=1), base_at_zero=False)
    s.drifting("dust", dust, 80, (-4, -1.5, 0.3), (4, 14, 4.5), (0.05, 0, 0.05), wobble=1.0, seed=8)


def crystal_look(hue):
    name = f"crystal_{hue}"
    return bpy.data.materials.get(name) or s.material(name, ("#3fd4ff", "#c04dff")[hue], rough=0.15, emission=("#22b8ff", "#a52cff")[hue], strength=1.3)


def crystal(x, y, tall, hue, z=None, lean=(0.0, 0.0)):
    z = o.surface(x, y) if z is None else z
    if s._style == "minecraft":
        return s.cube("crystal", (x, y, z + tall / 2), (tall * 0.28, tall * 0.28, tall), crystal_look(hue))
    r = tall * 0.17
    c = o.lathe("crystal", [(r * 0.75, -0.1), (r, tall * 0.25), (r * 0.95, tall * 0.7), (0.01, tall)], [crystal_look(hue)], sides=6, smooth=False)
    c.location, c.rotation_euler = (x, y, z), (lean[0], lean[1], s._rng.uniform(0, 1))
    return c


def crystals(x, y, size, hue):
    """A cluster: a tall one in the middle, smaller ones leaning away from it."""
    crystal(x, y, size, hue)
    for i in range(5):
        a = math.tau * i / 5 + s._rng.uniform(-0.3, 0.3)
        d = size * 0.2
        crystal(x + d * math.cos(a), y + d * math.sin(a), size * s._rng.uniform(0.4, 0.7), hue, lean=(-0.5 * math.sin(a), 0.5 * math.cos(a)))


def lantern(x, y, z):
    iron = s.material("iron", "#333845", rough=0.5)
    s.cube("lantern_chain", (x, y, z - 0.15), (0.03, 0.03, 0.4), iron)
    s.cube("lantern", (x, y, z - 0.5), (0.2, 0.2, 0.28), s.emissive("flame", "#ffb64a", 6.0))
    for dz in (-0.16, 0.16):
        s.cube("lantern_cap", (x, y, z - 0.5 + dz), (0.27, 0.27, 0.06), iron)
    s.glow(x, y - 0.3, z - 0.6, 130, "#ffb35a", radius=0.25)


def tunnel():
    """Rough, faceted rock all around, closed at the back."""
    ys = m.steps(-12, CAVE_LENGTH, 0.9)
    sides = 22
    verts, faces = [], []
    for y in ys:
        end = math.sqrt(max(0.0, 1 - m.smooth(CAVE_LENGTH - 5, CAVE_LENGTH, y) ** 2))
        for i in range(sides + 1):
            a = math.pi * i / sides
            bump = 1 + 0.22 * noise.noise((math.cos(a) * 2.2, math.sin(a) * 2.2, y * 0.42)) + 0.1 * noise.noise((math.cos(a) * 6, math.sin(a) * 6, y * 1.1))
            verts.append((math.cos(a) * cave_width(y) * bump * end, y, math.sin(a) ** 0.8 * (6.4 - 0.07 * y) * bump * end - 0.05))
    for j in range(len(ys) - 1):
        for i in range(sides):
            k = j * (sides + 1) + i
            faces.append((k, k + sides + 1, k + sides + 2, k + 1))
    rock = s.varied("cave_rock", "#4d4a78", "#7a6f9c", scale=0.5)
    o.mesh_object("cave_wall", verts, faces, [rock], smooth=False)
    floor = m.land("cave_floor", m.steps(-8, 8, 0.4), m.steps(-9, CAVE_LENGTH, 0.4), cave_floor)
    floor.data.materials.append(o.soft_material("cave_ground", "#57507a", "#7b6f92", scale=0.7))
    for x, y in m.spots(13, (4, 18), 1.5, lambda x, y: abs(x) < cave_width(y) - 0.9):
        tall, top = s._rng.uniform(0.7, 1.9), 5.9 - 0.07 * y
        spike = o.lathe("stalactite", [(0.01, -tall), (0.1, -tall * 0.6), (0.26, -tall * 0.15), (0.42, 0.5)], [rock], sides=7, smooth=False, wobble=0.3)
        spike.location = (x, y, top)
    for x, y in m.spots(7, (5, 17), 1.8, lambda x, y: cave_width(y) - 1.6 < abs(x) < cave_width(y) - 0.5):
        tall = s._rng.uniform(0.7, 1.7)
        spike = o.lathe("stalagmite", [(0.4, -0.2), (0.24, tall * 0.25), (0.1, tall * 0.65), (0.01, tall)], [rock], sides=7, smooth=False, wobble=0.3)
        spike.location = (x, y, o.surface(x, y))


def block_tunnel():
    """Walls and a roof of 1 m blocks, with ore in them."""
    mine = s._style == "minecraft"
    a, b = (s.material("cave_stone", c, rough=0.9) for c in (("#6c6a80", "#7d7a92") if mine else ("#6a6792", "#7e7aa8")))
    ores = ("Pixel_Coal", "Pixel_Diamond", "Pixel_Diamond") if mine else ("Cube_Block_Coal", "Cube_Block_Crystal", "Cube_Block_Diamond")
    groups, used = ([], []), set()

    def block(x, y, z, size=1.0):
        if (x, y, z) in used:
            return
        used.add((x, y, z))
        if y > 3 and z < 6 and s._rng.random() < 0.09:
            m.place(s._rng.choice(ores), x, y, 1.0, z=z - 0.5, turn=0)
        else:
            groups[noise.noise((x * 0.4, y * 0.4, z * 0.4)) > 0].append(((x, y, z), (size, size, size)))

    for y in range(-9, CAVE_LENGTH):
        w = round(cave_width(y))
        for z in range(0, 7):
            lean = z // 3 + (s._rng.random() < 0.25)
            for side in (-1, 1):
                for k in range(2):
                    block(side * (w - lean + k), y, z + 0.5)
        roof = 6 - (s._rng.random() < 0.3)
        for x in range(-w + 1, w):
            block(x, y, roof - (s._rng.random() < 0.15) + 0.5)
    for x in range(-7, 8):
        for z in range(0, 7):
            block(x, CAVE_LENGTH - 2 + (s._rng.random() < 0.4), z + 0.5)
    for parts, mat in zip(groups, (a, b)):
        s.boxes("cave_wall", parts, mat)
    floors = ([], [])
    for x in range(-8, 9):
        for y in range(-9, CAVE_LENGTH + 1):
            floors[noise.noise((x * 0.3, y * 0.3, 7)) > 0.05].append(((x, y, -0.5), (1, 1, 1)))
    c, d = (s.material("cave_floor", c, rough=0.9) for c in (("#5d5668", "#6b6378") if mine else ("#5f5887", "#6f6798")))
    for parts, mat in zip(floors, (c, d)):
        s.boxes("cave_floor", parts, mat)
    m.LAND["height"] = lambda x, y: 0.0
    if not mine:
        s.place_studs([(x, y, 0.0) for x in range(-5, 6) for y in range(-7, 14)], c)
