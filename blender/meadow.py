"""
The meadow: a winding path through grass and flowers, between trees, with hills behind.

Called by sets.py. Everything that grows comes from assets/props/meadow.blend (build_meadow.py).
Cartoon uses the textured models on rolling ground; roblox uses the flat-coloured ones in bright
plastic on a stepped, studded plate; minecraft turns those into voxels on stepped dirt blocks.

The building blocks (land, sky, grass, flowers, trees) also make the forest, riverbank, lake and
park: see green_places.py. Those set LAND to a shape of their own first.

The stage (around the origin, where the actors stand) is flat, with only short grass and no props.
"""
import math
import os

import bpy
from mathutils import Matrix, Vector, noise

import sets as s

FILE = os.path.join(os.path.dirname(s.PROPS_FILE), "meadow.blend")

# time of day: sky colours from the horizon up, hills far away (near, far)
LOOK = {
    "day": (("#c4ecff", "#55b4fb", "#1273e0"), ("#5fae48", "#7fbf9c")),
    "sunset": (("#ffc98a", "#f08a7a", "#6a5aa0"), ("#a08a58", "#b98478")),
    "night": (("#2c4a7c", "#16294f", "#0a1430"), ("#1d3a44", "#223f5c")),
}


def build(tod):
    LAND.update(height=meadow_height, edge=meadow_edge)
    load()
    sky(tod)
    s.lights(tod)
    (blocky if s._blocky else cartoon)(tod)
    flying(tod)


def flying(tod):
    if tod == "night":
        glow = s.emissive("firefly", "#ffc23d", 4.0)
        fly = s.template(s.ico("firefly", (0, 0, 0), (0.022, 0.022, 0.022), glow, subdivisions=1), base_at_zero=False)
        s.drifting("fireflies", fly, 70, (-9, -3, 0.3), (9, 16, 3.2), (0.1, 0.05, 0.04), wobble=1.5, seed=s._rng.randint(0, 999))
    else:
        butterflies()


def load():
    if "Grass_Large" not in bpy.data.meshes:
        with bpy.data.libraries.load(FILE) as (src, dst):
            dst.meshes = src.meshes


# ---------------------------------------------------------------------------
# the lie of the land
# ---------------------------------------------------------------------------

def smooth(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def path_x(y):
    """Where the middle of the path is at depth y: it passes the stage and winds into the hills."""
    return 1.1 * math.sin((y - 1) * 0.24) * smooth(1, 9, y) - 0.25 * min(0, y)


LAND = {}  # the place being built: its `height` and path `edge`, both functions of (x, y)


def height(x, y):
    return LAND["height"](x, y)


def path_edge(x, y):
    """Distance to the edge of bare ground (a path, a shore), negative on it."""
    return LAND["edge"](x, y)


def meadow_edge(x, y):
    return abs(x - path_x(y)) - (0.62 + 0.2 * noise.noise((0, y * 0.5, 3)))


def meadow_height(x, y):
    """Flat on the stage, then rolling and rising into hills."""
    away = smooth(5, 34, math.hypot(max(0, abs(x) - 3) * 1.1, max(0, y)))
    roll = 0.5 + 0.5 * noise.noise((x * 0.07, y * 0.07, 1.7))
    valley = 1 - 0.45 * math.exp(-((x - path_x(y)) / 7) ** 2)  # keeps the path's way open
    return away * (2.2 + 4.2 * roll) * valley


def in_view(x, y, margin=1.0):
    """Whether the camera can see this spot, also from the sides it may turn to."""
    return -7 < y and abs(x) < 0.27 * (y + 10) + 0.36 * max(0, y - 1) + margin


def on_stage(x, y):
    return abs(x) < 2.8 and y < 3.2


def spots(count, y_range, apart, keep):
    """Random places in view, at least `apart` from each other."""
    out = []
    for _ in range(count * 60):
        y = s._rng.uniform(*y_range)
        x = s._rng.uniform(-1, 1) * (0.27 * (y + 10) + 0.36 * max(0, y - 1) + 1)
        if keep(x, y) and all(math.hypot(x - a, y - b) > apart for a, b in out):
            out.append((x, y))
            if len(out) == count:
                break
    return out


def land(name, xs, ys, z, keep=None, edges=False):
    """A surface over a grid of coordinates, without the squares `keep` turns down."""
    index, verts, faces = {}, [], []

    def at(i, j):
        if (i, j) not in index:
            index[i, j] = len(verts)
            verts.append((xs[i], ys[j], z(xs[i], ys[j])))
        return index[i, j]

    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            if not keep or keep((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2):
                faces.append((at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
    if edges:
        mesh.attributes.new("path_edge", "FLOAT", "POINT").data.foreach_set("value", [path_edge(x, y) for x, y, _ in verts])
    o = bpy.data.objects.new(name, mesh)
    s._scene.collection.objects.link(o)
    return o


def steps(a, b, size):
    n = round((b - a) / size)
    return [a + (b - a) * i / n for i in range(n + 1)]


def place(name, x, y, tall, z=None, turn=None, shadow=True, blocks=18):
    """One model, `tall` high. Copies share their mesh. In minecraft it's about `blocks` voxels high."""
    mesh = bpy.data.meshes[name]
    k = tall / max(v.co.z for v in mesh.vertices)
    if s._style == "minecraft":
        mesh = s.voxel_mesh(mesh, max(tall / blocks, 0.055) / k)
    o = bpy.data.objects.new(name, mesh)
    s._scene.collection.objects.link(o)
    o.location = (x, y, height(x, y) if z is None else z)
    o.scale = (k, k, k)
    o.rotation_euler.z = s._rng.uniform(0, math.tau) if turn is None else turn
    o.visible_shadow = shadow
    return o


# ---------------------------------------------------------------------------
# sky, clouds, butterflies
# ---------------------------------------------------------------------------

def sky(tod, colors=None):
    """The light comes from the same sky as elsewhere, but the camera sees a clear gradient.
    `colors`: for a place with a day of its own."""
    world = s.world_sky(tod)
    nt = world.node_tree
    new, link = nt.nodes.new, nt.links.new
    light = nt.nodes["Background"]
    axes, coords, ramp = new("ShaderNodeSeparateXYZ"), new("ShaderNodeTexCoord"), new("ShaderNodeValToRGB")
    link(coords.outputs["Generated"], axes.inputs[0])
    link(axes.outputs["Z"], ramp.inputs["Fac"])
    low, middle, high = colors if colors and tod == "day" else LOOK[tod][0]
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = 0.04, s.srgb(low)
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = 0.55, s.srgb(high)
    ramp.color_ramp.elements.new(0.22).color = s.srgb(middle)
    seen = new("ShaderNodeBackground")
    seen.inputs["Strength"].default_value = 1.0 if tod == "night" else 1.7
    link(ramp.outputs["Color"], seen.inputs["Color"])
    if tod == "night":  # the stars of world_sky over the gradient
        stars = new("ShaderNodeMix"); stars.data_type = "RGBA"
        dots = next(n for n in nt.nodes if n.type == "MATH")
        link(dots.outputs[0], stars.inputs["Factor"])
        link(ramp.outputs["Color"], stars.inputs[6])
        stars.inputs[7].default_value = (3, 3, 3.4, 1)
        link(stars.outputs[2], seen.inputs["Color"])
    path, mix = new("ShaderNodeLightPath"), new("ShaderNodeMixShader")
    link(path.outputs["Is Camera Ray"], mix.inputs[0])
    link(light.outputs[0], mix.inputs[1])
    link(seen.outputs[0], mix.inputs[2])
    link(mix.outputs[0], next(n for n in nt.nodes if n.type == "OUTPUT_WORLD").inputs["Surface"])


def clouds(tod):
    if tod == "night":
        return
    mat = s.material("cloud", "#ffffff" if tod == "day" else "#ffd9c4", rough=1.0, emission="#dfefff" if tod == "day" else "#ff9f86", strength=1.6)
    for i, (x, z) in enumerate(((-17, 21), (13, 27), (2, 34), (30, 19), (-38, 29))):
        size, y = s._rng.uniform(1.5, 2.3), s._rng.uniform(68, 80)
        before = set(bpy.data.objects)
        if s._blocky:
            s.boxes("cloud", [((0, 0, 0), (9, 4, 1.4)), ((1, 0, 1.3), (5.5, 4, 1.4)), ((-3, 0, -0.9), (4, 4, 1))], mat, (x, y, z)).scale = [size * 0.6] * 3
        else:  # a flat-bottomed heap of puffs, biggest in the middle
            for k in range(11):
                u = (k - 5) / 5
                r = (1.5 * (1 - u * u) + 0.55) * s._rng.uniform(0.8, 1.15)
                s.sphere("cloud", (x + u * 4.2 * size, y + s._rng.uniform(-1, 1), z + r * 0.45 * size), (r * size, r * size, r * 0.72 * size), mat, segments=20)
        for o in set(bpy.data.objects) - before:
            o.visible_shadow = False
            s.linear_keys(o, "location", o.location.x, o.location.x + 0.35 * s._frames / s._fps, index=0)


def drive(o, path, index, expression):
    o.driver_add(path, index).driver.expression = expression


def butterflies():
    """Wander around flowers at the sides of the stage, wings beating."""
    size = 0.17
    for i, (x, y, z) in enumerate(((-1.9, 1.9, 1.7), (2.1, 2.6, 2.3), (-2.9, 4.5, 1.1), (3.4, 5.5, 1.5), (0.9, 5.0, 3.0))):
        wing = s.material("wing", ("#ff9a2e", "#4fb4ff", "#ff7fb5", "#ffe14a", "#b58cff")[i], rough=0.6)
        body = s.material("butterfly", "#3a2a24", rough=0.7)
        root = bpy.data.objects.new("butterfly", None)
        s._scene.collection.objects.link(root)
        root.scale = [size] * 3
        p, q = s._rng.uniform(0, 6), s._rng.uniform(0.8, 1.2)
        seconds = f"frame/{s._fps}"
        drive(root, "location", 0, f"{x}+0.45*sin({seconds}*{0.7 * q:.3f}+{p:.2f})")
        drive(root, "location", 1, f"{y}+0.4*cos({seconds}*{0.5 * q:.3f}+{p:.2f})")
        drive(root, "location", 2, f"{z}+0.18*sin({seconds}*{1.9 * q:.3f}+{p:.2f})")
        drive(root, "rotation_euler", 2, f"{p:.2f}+0.9*sin({seconds}*{0.6 * q:.3f})")
        root.rotation_euler.x = 0.45
        for part, sign in (("Body", 0), ("WingL", 1), ("WingR", -1)):
            if s._blocky:
                shape = [((0, 0, 0), (0.1, 0.8, 0.1))] if not sign else [((sign * 0.32, 0.2, 0), (0.55, 0.5, 0.05)), ((sign * 0.25, -0.27, 0), (0.4, 0.4, 0.05))]
                mesh = s.boxes_mesh("butterfly_" + part, shape)
                rest = 0.6
            else:
                mesh = bpy.data.meshes["Butterfly_" + part].copy()
                rest = 0.0
            o = bpy.data.objects.new("butterfly_" + part, mesh)
            s._scene.collection.objects.link(o)
            mesh.materials.clear()
            mesh.materials.append(wing if sign else body)
            o.parent = root
            o.visible_shadow = False
            if sign:
                drive(o, "rotation_euler", 1, f"{sign}*({0.45 - rest:.2f}+0.65*sin({seconds}*{27 * q:.2f}+{p:.2f}))")


# ---------------------------------------------------------------------------
# cartoon
# ---------------------------------------------------------------------------

def meadow_green(nt, dark, light, yellow):
    """The green of a place: shared by the ground and the grass on it, so they blend."""
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    out = None
    for scale, a, b in ((0.16, dark, light), (0.07, None, yellow)):
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.noise_dimensions = "2D"
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = scale, 1.0
        nt.links.new(geo.outputs["Position"], n.inputs["Vector"])
        sharp = nt.nodes.new("ShaderNodeMapRange")
        sharp.interpolation_type = "SMOOTHSTEP"
        sharp.inputs["From Min"].default_value, sharp.inputs["From Max"].default_value = 0.38, 0.68
        nt.links.new(n.outputs[0], sharp.inputs["Value"])
        mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"
        nt.links.new(sharp.outputs[0], mix.inputs["Factor"])
        if a:
            mix.inputs[6].default_value = s.srgb(a)
        else:
            nt.links.new(out, mix.inputs[6])
        mix.inputs[7].default_value = s.srgb(b)
        out = mix.outputs[2]
    return out


GREENS = ("#2f8420", "#4fa226", "#78b32a")
TIPS = ("#5cb52e", "#86cc34", "#b4dc3e")


def grass_material(greens=GREENS, tips=TIPS):
    """From the ground's green at the foot to a light tip, lit as if it were the ground: that keeps
    a field of blades soft instead of noisy."""
    m = bpy.data.materials.new("meadow_grass")
    m.use_nodes = True
    nt = m.node_tree
    new, link = nt.nodes.new, nt.links.new
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.9
    bsdf.inputs["Specular IOR Level"].default_value = 0.1
    up = new("ShaderNodeCombineXYZ")
    up.inputs[2].default_value = 1
    link(up.outputs[0], bsdf.inputs["Normal"])
    tip = new("ShaderNodeAttribute")
    tip.attribute_name = "tip"
    curve = new("ShaderNodeMath"); curve.operation = "POWER"; curve.inputs[1].default_value = 1.3
    link(tip.outputs["Fac"], curve.inputs[0])
    mix = new("ShaderNodeMix"); mix.data_type = "RGBA"
    link(curve.outputs[0], mix.inputs["Factor"])
    link(meadow_green(nt, *greens), mix.inputs[6])
    link(meadow_green(nt, *tips), mix.inputs[7])
    info, shade = new("ShaderNodeObjectInfo"), new("ShaderNodeMapRange")
    shade.inputs["To Min"].default_value, shade.inputs["To Max"].default_value = 0.82, 1.1
    link(info.outputs["Random"], shade.inputs["Value"])
    each = new("ShaderNodeVectorMath"); each.operation = "SCALE"
    link(mix.outputs[2], each.inputs[0])
    link(shade.outputs[0], each.inputs["Scale"])
    link(each.outputs[0], bsdf.inputs["Base Color"])
    return m


def bright_plants():
    light_evenly("S_Flowers", "S_Bush_Leaves", "Flowers", "Leaves")
    brighten("S_Flowers", 1.35, 2.2)  # painted rather dull


def brighten(name, saturation, value):
    nt = bpy.data.materials[name].node_tree
    base = nt.nodes["Principled BSDF"].inputs["Base Color"]
    hsv = nt.nodes.new("ShaderNodeHueSaturation")
    hsv.inputs["Saturation"].default_value, hsv.inputs["Value"].default_value = saturation, value
    nt.links.new(base.links[0].from_socket, hsv.inputs["Color"])
    nt.links.new(hsv.outputs[0], base)


def light_evenly(*names):
    """Lights thin petals and leaves like the grass around them: facing away from the sun they'd go
    nearly black."""
    for name in names:
        nt = bpy.data.materials[name].node_tree
        up = nt.nodes.new("ShaderNodeCombineXYZ")
        up.inputs[1].default_value, up.inputs[2].default_value = -0.5, 0.86
        nt.links.new(up.outputs[0], nt.nodes["Principled BSDF"].inputs["Normal"])


def ground_material(greens=GREENS):
    m = bpy.data.materials.new("meadow_ground")
    m.use_nodes = True
    nt = m.node_tree
    new, link = nt.nodes.new, nt.links.new
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.95
    bsdf.inputs["Specular IOR Level"].default_value = 0.1
    edge = new("ShaderNodeAttribute")
    edge.attribute_name = "path_edge"
    geo, rough = new("ShaderNodeNewGeometry"), new("ShaderNodeTexNoise")
    rough.inputs["Scale"].default_value = 1.6
    link(geo.outputs["Position"], rough.inputs["Vector"])
    wobble = new("ShaderNodeMath"); wobble.operation = "MULTIPLY_ADD"
    wobble.inputs[1].default_value, wobble.inputs[2].default_value = 0.7, -0.35
    link(rough.outputs[0], wobble.inputs[0])
    total = new("ShaderNodeMath"); total.operation = "ADD"
    link(edge.outputs["Fac"], total.inputs[0])
    link(wobble.outputs[0], total.inputs[1])
    grassy = new("ShaderNodeMapRange")
    grassy.inputs["From Min"].default_value, grassy.inputs["From Max"].default_value = -0.12, 0.1
    link(total.outputs[0], grassy.inputs["Value"])
    earth = new("ShaderNodeMix"); earth.data_type = "RGBA"
    link(rough.outputs[0], earth.inputs["Factor"])
    earth.inputs[6].default_value, earth.inputs[7].default_value = s.srgb("#9c6c3c"), s.srgb("#c99a62")
    mix = new("ShaderNodeMix"); mix.data_type = "RGBA"
    link(grassy.outputs[0], mix.inputs["Factor"])
    link(earth.outputs[2], mix.inputs[6])
    link(meadow_green(nt, *greens), mix.inputs[7])
    link(mix.outputs[2], bsdf.inputs["Base Color"])
    return m


def scatter(name, model, keep, density, scales, y_range, sway=0.0, mat=None, cell=0.3, shadow=False):
    """Covers the part of the ground that `keep` allows with copies of a model."""
    half = 0.27 * (y_range[1] + 10) + 0.36 * max(0, y_range[1] - 1) + 1
    area = land(name, steps(-half, half, cell), steps(*y_range, cell), height, lambda x, y: in_view(x, y) and keep(x, y))
    if not area.data.polygons:
        bpy.data.objects.remove(area)
        return
    mesh = bpy.data.meshes[model]
    if mat and mesh.materials[:] != [mat]:
        mesh.materials.clear()
        mesh.materials.append(mat)
    copy = bpy.data.objects.new(name + "_model", mesh)
    s._scene.collection.objects.link(copy)
    copy.hide_render = True
    copy.location.z = -100
    s.scatter_on(area, copy, density, scales, sway=sway, sway_speed=0.7, seed=s._rng.randint(0, 999), keep_surface=False)
    area.visible_shadow = shadow


KINDS = (("Flower_Pink", 1.35), ("Flower_Yellow", 1.35), ("Flower_Blue_Tall", 1.1), ("Tulips", 0.33), ("Flower_Purple", 1.35), ("Bells", 0.28))


def flower_patches(patches, keep):
    """One kind of flower in each patch (x, y)."""
    for k, (model, size) in enumerate(KINDS):
        mine = [(x, y, s._rng.uniform(0.7, 1.3)) for x, y in patches[k::len(KINDS)]]
        scatter("flowers_" + model, model, lambda x, y: keep(x, y) and any(math.hypot(x - a, y - b) < r for a, b, r in mine),
                5.5, (size * 0.8, size * 1.2), (-3, 22), 0.12)


def shade_under(x, y, tall, wide):
    """A tree's shadow, cast by a plain shape the camera can't see: cut-out leaves cost far more."""
    o = s.sphere("shade", (x, y, height(x, y) + tall * 0.66), (wide, wide, tall * 0.26), None)
    o.visible_camera = False


def cartoon_land(greens=None, mat=None):
    fine = steps(-14, 14, 0.25)
    xs = [-90, -60, -42, *steps(-32, -15, 1), *fine, *steps(15, 32, 1), 42, 60, 90]
    land("ground", xs, [-40, -20, *steps(-8, 16, 0.25), *steps(17, 48, 1)], height, edges=True).data.materials.append(mat or ground_material(greens or GREENS))


def ridges(tod, size=1.0, back=0):
    """Two rows of hills on the horizon, `back` further away than in the meadow."""
    near, far = LOOK[tod][1]
    for name, y, tall, color in (("hills", 52 + back, 8.5 * size, near), ("far_hills", 75 + back, 13 * size, far)):
        ridge = land(name, steps(-110, 110, 2), steps(y - 14, y + 14, 2),
                     lambda a, b: tall * (0.72 + 0.5 * noise.noise((a * 0.045, y, 0))) * math.cos((b - y) / 14 * math.pi / 2) ** 0.7 if abs(b - y) < 14 else -2)
        ridge.data.materials.append(s.material(name, color, rough=1.0))
        ridge.visible_shadow = False


def cartoon(tod):
    cartoon_land()
    ridges(tod)
    clouds(tod)

    # grass: short on the stage so feet show, longer around it, wide tufts in the distance
    blades = grass_material()
    clear = lambda x, y: path_edge(x, y) > 0.05
    scatter("grass_stage", "Grass_Small", lambda x, y: on_stage(x, y) and clear(x, y), 17, (0.4, 0.75), (-7, 3.5), 0.10, blades)
    scatter("grass_near", "Grass_Large", lambda x, y: not on_stage(x, y) and clear(x, y), 11, (0.7, 1.15), (-7, 10), 0.13, blades)
    scatter("grass_far", "Grass_Large", clear, 5, (1.1, 1.7), (10, 30), 0.10, blades, cell=0.5)

    bright_plants()

    # flowers: one kind per patch, most of them close enough to be seen well
    open_ground = lambda x, y: not on_stage(x, y) and path_edge(x, y) > 0.5
    patches = [(-2.6, 3.9), (2.9, 3.9), (-3.5, 1.2), (3.5, 1.4), (-2.3, 6.4), (2.7, 6.6), *spots(20, (-2, 20), 2.2, open_ground)]
    flower_patches(patches, open_ground)
    scatter("daisies", "Flower_Yellow", lambda x, y: path_edge(x, y) > 0.3, 0.5, (0.6, 0.9), (-5, 24), 0.12)
    scatter("clover", "Clover", open_ground, 0.25, (0.28, 0.4), (-2, 14), 0.08)

    # stepping stones along the path
    y = -5.0
    while y < 15:
        side = s._rng.uniform(-0.3, 0.3)
        o = place(f"Path_{s._rng.randint(1, 3)}", path_x(y) + side, y, 0.07, z=height(path_x(y), y) - 0.015)
        o.scale = (0.62, 0.62, 0.5)
        y += s._rng.uniform(0.85, 1.05)

    # two trees frame the view, the rest stand further back
    trees = [(-5.0, 6.8, "Tree_2", 6.6), (5.6, 9.2, "Tree_1", 7.4), (-7.6, 13, "Birch_3", 6.8), (7.4, 15.5, "Tree_4", 6.0), (-4.6, 19, "Tree_3", 6.2)]
    for x, y in spots(11, (19, 42), 3.6, lambda x, y: abs(x - path_x(y)) > 2.6 and math.hypot(x + 4.6, y - 19) > 3):
        trees.append((x, y, s._rng.choice(("Tree_1", "Tree_2", "Tree_3", "Tree_4", "Tree_5", "Birch_1", "Birch_5")), s._rng.uniform(4.6, 6.6)))
    plant_trees(trees)

    bushes = [(-3.9, 7.6), (-6.2, 6.2), (4.5, 8.2), (6.5, 8.6), *spots(9, (6, 26), 2.5, lambda x, y: path_edge(x, y) > 1.2)]
    for i, (x, y) in enumerate(bushes):
        place("Bush_Flowers" if i % 2 else "Bush", x, y, s._rng.uniform(0.9, 1.4), shadow=False)
    for x, y in ((-4.3, 5.6), (4.7, 6.9), *spots(5, (5, 18), 3, lambda x, y: path_edge(x, y) > 1)):
        place(f"Rock_{s._rng.randint(1, 3)}", x, y, s._rng.uniform(0.45, 0.85))
    for x, y in spots(8, (4, 14), 1.5, lambda x, y: path_edge(x, y) > 0.9):
        place(s._rng.choice(("Fern", "Plant")), x, y, s._rng.uniform(0.4, 0.6), shadow=False)
    fence(1.15)


def plant_trees(trees):
    for x, y, model, tall in trees:
        place(model, x, y, tall, shadow=False)
        shade_under(x, y, tall, tall * 0.24)


def fence(tall):
    """A fence across the meadow, open where the path goes through."""
    for side in (-1, 1):
        x = path_x(11.5) + side * 2.3
        for k in range(6):
            y = 11.5 + 0.25 * k
            wide = 2.05 * tall / 0.81
            z = height(x, y)
            o = place(("Fence_Single", "Fence_Extension1", "Fence_Extension2")[k % 3] if k else "Fence_Single", x, y, tall, z=z, turn=0.12 * side if s._style != "minecraft" else 0)
            if not s._blocky:  # follows the slope
                o.rotation_euler.y = -math.atan2(height(x + 1, y) - height(x - 1, y), 2)
            x += side * wide * 0.97


# ---------------------------------------------------------------------------
# roblox and minecraft
# ---------------------------------------------------------------------------

PLASTIC = {
    "Flat_Green": "#46b92c", "Flat_DarkGreen": "#23913a", "Flat_Wood": "#8a5a34", "Flat_LightWood": "#d9a86c", "Flat_White": "#f4f1e8",
    "Flat_Black": "#3a3a3e", "Flat_Berry": "#ff4f6e", "Flat_Cyan": "#57b7ff", "Flat_Yellow": "#ffd23f", "Flat_Rock": "#a2a7b0",
    "Flat_Mushroom_Top": "#e8523f", "Flat_Mushroom_Bottom": "#f3e3c8", "MI_WoodTrim": "#a8713f",
}
BLOCKS = {**PLASTIC, "Flat_Green": "#4a9226", "Flat_DarkGreen": "#33731f", "Flat_Wood": "#6e4b2b", "Flat_Rock": "#8b8d90", "MI_WoodTrim": "#a5804a"}


def repaint(colors):
    """Gives the flat-coloured models the colours and surface of the style."""
    for name, color in colors.items():
        bpy.data.materials[name].user_remap(s.material(name + "_block", color, rough=0.8))


def level(x, y, step):
    return round(height(x, y) * 1.25 / step) * step


def coloured(name, suffix, color):
    """A copy of the flower model with petals in another colour."""
    mesh = bpy.data.meshes[name].copy()
    mesh.name = name + suffix
    for i, m in enumerate(mesh.materials):
        if m.name.startswith("Flat_Cyan"):
            mesh.materials[i] = s.material("petal" + suffix, color, rough=0.7)
    return mesh.name


def block_step():
    return 1.0 if s._style == "minecraft" else 0.5


def on_block_path(x, y):
    return path_edge(x, y) < 0.15


def put(model, x, y, tall, turn=None, shadow=True):
    """One model standing in the middle of a tile."""
    x, y = round(x), round(y)
    quarter = s._rng.randint(0, 3) * math.pi / 2
    return place(model, x, y, tall, z=level(x, y, block_step()) - 0.01, turn=quarter if s._style == "minecraft" and turn is None else turn, shadow=shadow)


def block_land(tod, dark=False, colors=None):
    """The tiles, and hills on the horizon. `dark`: the deeper greens of a forest. `colors`: for land
    that isn't green, its two tops and its side; the hills are then left out."""
    mine = s._style == "minecraft"
    step = block_step()
    repaint(BLOCKS if mine else PLASTIC)
    greens = (("#3a7a24", "#468a2a") if mine else ("#2f8f2c", "#3da336")) if dark else (("#4f9a28", "#5ca830") if mine else ("#43ad2a", "#58c034"))
    greens = colors[:2] if colors else greens
    grass_m = s.material("block_grass", greens[0], rough=0.9)
    light_m = s.material("block_grass_light", greens[1], rough=0.9)
    side_m = s.material("block_dirt", colors[2] if colors else "#80583a" if mine else "#a9714a", rough=0.9)
    path2_m = s.material("block_path_dark", "#94703a" if mine else "#c9964d", rough=0.9)
    path_m = s.material("block_path", "#a07c40" if mine else "#d9a960", rough=0.9)

    tops, lights_, sides, paths, paths2, studs = [], [], [], [], [], []
    for x in range(-34, 35):
        for y in range(-9, 46):
            z = level(x, y, step)
            cap = 0.25 if mine else 0.3
            way = on_block_path(x, y) and y < 34
            pale = noise.noise((x * 0.13, y * 0.13, 9)) > 0.12
            ((paths2 if s._rng.random() < 0.3 else paths) if way else lights_ if pale else tops).append(((x, y, z - cap / 2), (1, 1, cap)))
            sides.append(((x, y, z - cap - 1.25), (1, 1, 2.5)))
            if not mine and not way and in_view(x, y, 0) and y < 18:  # the path is smooth
                studs.append((pale, (x, y, z)))
    for name, parts, mat in (("ground", tops, grass_m), ("ground_light", lights_, light_m), ("dirt", sides, side_m), ("path", paths, path_m), ("path_dark", paths2, path2_m)):
        s.boxes(name, parts, mat)
    for mat, tiles in ((light_m, [p for l, p in studs if l]), (grass_m, [p for l, p in studs if not l])):
        if tiles:
            s.place_studs(tiles, mat)
    if colors:
        return
    near, far = LOOK[tod][1]
    for k, (y, tall, color) in enumerate(((56, 9, near), (76, 14, far))):
        parts = []
        for x in range(-100, 101, 5):
            h = max(2, round(tall * (0.75 + 0.55 * noise.noise((x * 0.05, y, 0)))))
            parts += [((x, y + i * 1.5, i + 0.5), (5, 12, 1)) for i in range(h)]
        s.boxes("hills", parts, s.material(f"hills_{k}", color, rough=1.0)).visible_shadow = False


def blocky(tod):
    mine = s._style == "minecraft"
    block_land(tod)
    clouds(tod)

    off_path = lambda x, y: not on_block_path(round(x), round(y))
    around = lambda x, y: off_path(x, y) and not on_stage(x, y)
    oaks, birches = ["Flat_CommonTree_1", "Flat_CommonTree_2", "Flat_CommonTree_4"], ["Flat_BirchTree_1", "Flat_BirchTree_2"]
    trees = [(-7, 9, oaks[0], 5.0), (6, 9, oaks[1], 7.0), (-8, 13, birches[0], 7.0), (8, 16, oaks[2], 6.0), (-5, 19, "Flat_PineTree_3", 7.0)]
    for x, y in spots(13, (19, 42), 3.6, lambda x, y: abs(x - path_x(y)) > 2.6 and math.hypot(x + 5, y - 19) > 3):
        trees.append((x, y, s._rng.choice([*oaks, *birches, "Flat_PineTree_1", "Flat_PineTree_3"]), s._rng.choice((5.0, 6.0))))
    for x, y, model, tall in trees:
        put(model, x, y, tall)
    for i, (x, y) in enumerate([(-4, 6), (5, 8), *spots(9, (5, 24), 2.5, lambda x, y: path_edge(x, y) > 1.2)]):
        put(("Flat_Bush_1", "Flat_BushBerries_1", "Flat_Bush_2", "Flat_BushBerries_2")[i % 4], x, y, 1.2)
    for x, y in spots(7, (4, 20), 3, lambda x, y: path_edge(x, y) > 1):
        put(s._rng.choice(("Flat_Rock_3", "Flat_Rock_4", "Flat_Rock_6")), x, y, 0.8)
    put("Flat_TreeStump", 4, 5, 0.7)
    put("Flat_WoodLog", -5, 4, 0.8, turn=math.pi / 2 if mine else 1.1)

    beds = [(-3, 4), (3, 4), (-3.6, 1.5), (3.6, 1.5), (-3, 7), (3, 7), *spots(14, (-2, 20), 2.4, around)]
    block_plants(beds, around, off_path)
    blocky_fence(block_step())


def block_plants(beds, around, off_path, tufts=150, front=-5):
    """Flowers in beds (x, y) where `around` allows, and tufts of grass where `off_path` does."""
    flowers = ["Flat_Flowers", *(coloured("Flat_Flowers", f"_{i}", c) for i, c in enumerate(("#ff5d8f", "#ffffff", "#ff8a3c", "#b57bff")))]
    used = set()
    for i, (x, y) in enumerate(beds):
        for _ in range(7):
            a, b = round(x + s._rng.gauss(0, 0.9)), round(y + s._rng.gauss(0, 0.9))
            if (a, b) not in used and around(a, b):
                used.add((a, b))
                put(flowers[i % len(flowers)], a, b, 0.65, shadow=False)
    for x, y in spots(tufts, (front, 24), 0.9, off_path):
        if (round(x), round(y)) not in used:
            used.add((round(x), round(y)))
            put("Flat_Grass_Short", x, y, 0.28 if on_stage(x, y) else 0.45, shadow=False)


def blocky_fence(step):
    wood = s.material("fence", PLASTIC["MI_WoodTrim"], rough=0.8)
    parts = []
    for side in (-1, 1):
        for k in range(12):
            x, y = round(path_x(12)) + side * (2 + k), 12
            z = level(x, y, step)
            parts.append(((x, y, z + 0.55), (0.24, 0.24, 1.1)))
            if k and level(x - side, y, step) == z:
                parts += [((x - side / 2, y, z + h), (1, 0.12, 0.16)) for h in (0.45, 0.85)]
    s.boxes("fence", parts, wood)
