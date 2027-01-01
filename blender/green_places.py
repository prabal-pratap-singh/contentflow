"""
The other green places: forest, riverbank, lake and park. Called by sets.py.

They're made of the meadow's building blocks (meadow.py) on land of their own shape. As
everywhere, the stage around the origin is flat and clear, in all three styles.
"""
import math

import bpy
from mathutils import noise

import meadow as m
import sets as s

FOREST_GREENS = ("#1f6418", "#33801f", "#5a962a")
FOREST_TIPS = ("#3f9026", "#62ac2e", "#8fc43a")
WATER = -0.22  # the level of rivers and lakes; the shore slopes down into them


def begin(tod, height, edge, sun=1.0):
    m.LAND.update(height=height, edge=edge)
    m.load()
    m.sky(tod)
    s.lights(tod, sun_strength=s.LIGHT[tod][2] * sun)


def no_path(x, y):
    return 9.0


def cover(keep, far=(10, 30), greens=m.GREENS, tips=m.TIPS, mown=False):
    """Grass: short on the stage so feet show, longer around it, wide tufts far away."""
    blades = m.grass_material(greens, tips)
    clear = lambda x, y: m.path_edge(x, y) > 0.05 and keep(x, y)
    if mown:
        m.scatter("grass_near", "Grass_Small", clear, 17, (0.35, 0.6), (-7, 10), 0.08, blades)
        m.scatter("grass_far", "Grass_Large", clear, 7, (0.5, 0.8), far, 0.08, blades, cell=0.5)
        return
    m.scatter("grass_stage", "Grass_Small", lambda x, y: m.on_stage(x, y) and clear(x, y), 17, (0.4, 0.75), (-7, 3.5), 0.10, blades)
    m.scatter("grass_near", "Grass_Large", lambda x, y: not m.on_stage(x, y) and clear(x, y), 11, (0.7, 1.15), (-7, 10), 0.13, blades)
    m.scatter("grass_far", "Grass_Large", clear, 5, (1.1, 1.7), far, 0.10, blades, cell=0.5)


def off_stage(x, y):
    return not m.on_stage(x, y) and m.path_edge(x, y) > 0.5


def tile_free(x, y):
    return not m.on_block_path(round(x), round(y))


def tile_around(x, y):
    return tile_free(x, y) and not m.on_stage(x, y)


def daisies(density=0.5, keep=lambda x, y: True):
    m.scatter("daisies", "Flower_Yellow", lambda x, y: m.path_edge(x, y) > 0.3 and keep(x, y), density, (0.6, 0.9), (-5, 24), 0.12)


def log(x, y):
    """A fallen log with mushrooms on it."""
    if s._blocky:
        m.put("Flat_WoodLog", x, y, 0.8, turn=math.pi / 2 if s._style == "minecraft" else 1.1)
        return
    bpy.data.materials["Flat_Wood"].node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = s.srgb("#7a4f2e")
    m.place("Flat_WoodLog", x, y, 0.75, turn=1.1)


def repaint():
    m.repaint(m.BLOCKS if s._style == "minecraft" else m.PLASTIC)


# ---------------------------------------------------------------------------
# forest
# ---------------------------------------------------------------------------

def forest_height(x, y):
    away = m.smooth(5, 30, math.hypot(max(0, abs(x) - 3), max(0, y)))
    return away * (1.2 + 2.6 * (0.5 + 0.5 * noise.noise((x * 0.08, y * 0.08, 5.3))))


def forest(tod):
    begin(tod, forest_height, m.meadow_edge, sun=0.85)
    beside = lambda x, y: (y > 26 or abs(x - m.path_x(y)) > 2.2) and s.away_from_stage(x, y)
    if s._blocky:
        repaint()
        m.block_land(tod, dark=True)
        pines, oaks = ["Flat_PineTree_1", "Flat_PineTree_3"], ["Flat_CommonTree_1", "Flat_CommonTree_2", "Flat_BirchTree_1"]
        trees = [(-5, 6, pines[1], 7.0), (5, 7, pines[0], 7.0), (-7, 10, oaks[0], 6.0), (7, 11, oaks[2], 7.0)]
        for x, y in m.spots(40, (10, 44), 2.6, beside):
            trees.append((x, y, s._rng.choice(pines if s._rng.random() < 0.65 else oaks), s._rng.choice((6.0, 7.0, 8.0))))
        for x, y, model, tall in trees:
            m.put(model, x, y, tall)
        for i, (x, y) in enumerate(m.spots(8, (4, 20), 2.5, beside)):
            m.put(("Flat_Bush_1", "Flat_BushBerries_1", "Flat_Rock_4")[i % 3], x, y, 1.0)
        log(-4, 4)
        m.put("Flat_TreeStump", 4, 5, 0.7)
        m.block_plants([(3, 4), (-3, 6), *m.spots(4, (3, 16), 2.4, tile_around)], tile_around, tile_free, tufts=170, front=-3)
        z = lambda x, y: m.level(round(x), round(y), m.block_step())
    else:
        m.cartoon_land(FOREST_GREENS)
        m.ridges(tod, 0.8)
        m.bright_plants()
        cover(lambda x, y: True, greens=FOREST_GREENS, tips=FOREST_TIPS)
        m.flower_patches([(3.0, 4.6), (-2.7, 5.6), *m.spots(5, (0, 16), 2.5, off_stage)], off_stage)
        pines, round_ones = [f"Pine_{i}" for i in range(1, 6)], ["Tree_1", "Tree_2", "Tree_3", "Birch_1"]
        s.load_props()
        trees = [(-4.8, 6.2, "Pine_1", 8.0), (5.0, 7.4, "Pine_3", 8.6), (-7.2, 9.5, "Tree_2", 7.0), (7.6, 11.5, "Tree_1", 7.4)]
        for x, y in m.spots(42, (10, 44), 2.5, beside):
            trees.append((x, y, s._rng.choice(pines if s._rng.random() < 0.65 else round_ones), s._rng.uniform(6.5, 9.5)))
        m.plant_trees(trees)
        # undergrowth: ferns most of all
        for x, y in [(-3.3, 3.6), (3.6, 3.4), *m.spots(26, (2, 20), 1.1, off_stage)]:
            m.place(s._rng.choice(("Fern", "Fern", "Plant")), x, y, s._rng.uniform(0.45, 0.75), shadow=False)
        for x, y in m.spots(7, (4, 20), 2.5, lambda x, y: off_stage(x, y) and beside(x, y)):
            m.place(s._rng.choice(("Bush", "Rock_1", "Rock_2")), x, y, s._rng.uniform(0.6, 1.1), shadow=False)
        log(-3.9, 4.6)
        m.place("Flat_TreeStump", 3.9, 5.4, 0.6)
        z = m.height
    for x, y in [(-2.9, 3.9), (-3.4, 5.4), (3.2, 5.0), (4.4, 4.7), *m.spots(8, (2, 12), 1.5, off_stage)]:
        s.prop(["Mushroom_Common"], x, y, s._rng.uniform(0.3, 0.5), z=z(x, y))
    m.flying(tod)


# ---------------------------------------------------------------------------
# riverbank and lake
# ---------------------------------------------------------------------------

def shore(x, near):
    """Where the water begins, in a wavy line."""
    return near + 0.35 * noise.noise((x * 0.35, near, 2.1))


def waterside(near, far, rise):
    """Land with water from y = `near` to `far`, climbing behind it at `rise`."""
    def height(x, y):
        into = m.smooth(shore(x, near) - 0.7, shore(x, near) + 0.9, y) * (1 - m.smooth(shore(x, far) - 0.9, shore(x, far) + 0.7, y))
        hills = m.smooth(far, far + 16, y) * rise * (0.6 + 0.8 * (0.5 + 0.5 * noise.noise((x * 0.07, y * 0.07, 4.4))))
        return -1.0 * into + hills

    def edge(x, y):  # a strip of mud along both shores, and a trail from the stage to the near one (it ends in front of the actors)
        banks = min(abs(y - shore(x, near)) - 0.55, abs(y - shore(x, far)) - 0.6)
        water = max(shore(x, near) - y, y - shore(x, far))
        width = 0.6 * m.smooth(-3.5, 0, y) - 0.45 * (1 - m.smooth(-3.5, 0, y))
        trail = abs(x - 0.5 * math.sin(y * 0.5)) - width if y < near else 9
        return min(banks, water, trail)

    return height, edge


def water_material(tod, shallows=None):
    """Blue, with a little of the sky's shine: a full reflection is nearly white from this low.
    `shallows`: (x, y, near, far), turquoise around a point up to `near` away from it, blue from `far`."""
    deep, light = {"day": ("#1f7fb8", "#4fb9dc"), "sunset": ("#7a5a8a", "#e59a80"), "night": ("#0f2a52", "#27508a")}[tod]
    mat = bpy.data.materials.new("water")
    mat.use_nodes = True
    nt = mat.node_tree
    new, link = nt.nodes.new, nt.links.new
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value, bsdf.inputs["Specular IOR Level"].default_value = 0.6, 0.0
    geo, axes, far = new("ShaderNodeNewGeometry"), new("ShaderNodeSeparateXYZ"), new("ShaderNodeMapRange")
    link(geo.outputs["Position"], axes.inputs[0])
    far.inputs["From Min"].default_value, far.inputs["From Max"].default_value = WATER - 0.1, WATER + 0.12  # crests are lighter
    link(axes.outputs["Z"], far.inputs["Value"])
    mix = new("ShaderNodeMix"); mix.data_type = "RGBA"
    mix.inputs[6].default_value, mix.inputs[7].default_value = s.srgb(deep), s.srgb(light)
    link(far.outputs[0], mix.inputs["Factor"])
    if shallows:
        x, y, near, deep_at = shallows
        flat, apart, amount = new("ShaderNodeCombineXYZ"), new("ShaderNodeVectorMath"), new("ShaderNodeMapRange")
        link(axes.outputs["X"], flat.inputs[0])
        link(axes.outputs["Y"], flat.inputs[1])
        apart.operation = "DISTANCE"
        link(flat.outputs[0], apart.inputs[0])
        apart.inputs[1].default_value = (x, y, 0)
        amount.inputs["From Min"].default_value, amount.inputs["From Max"].default_value = near, deep_at
        link(apart.outputs["Value"], amount.inputs["Value"])
        sea, open_sea = mix, new("ShaderNodeMix")
        open_sea.data_type = "RGBA"
        link(amount.outputs[0], open_sea.inputs["Factor"])
        open_sea.inputs[6].default_value = s.srgb({"day": "#5fdcd2", "sunset": "#f0b08a", "night": "#2f6a92"}[tod])
        link(sea.outputs[2], open_sea.inputs[7])
        mix = open_sea
    link(mix.outputs[2], bsdf.inputs["Base Color"])
    shine, both = new("ShaderNodeBsdfGlossy"), new("ShaderNodeMixShader")
    shine.inputs["Roughness"].default_value = 0.12
    both.inputs[0].default_value = 0.12 if shallows else 0.22
    link(bsdf.outputs[0], both.inputs[1])
    link(shine.outputs[0], both.inputs[2])
    link(both.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return mat


def by_the_water(tod, near, far, rise, waves):
    height, edge = waterside(near, far, rise)
    begin(tod, height, edge)
    if s._blocky:
        repaint()
        m.block_land(tod)
    else:
        m.cartoon_land()
        m.ridges(tod, 1.25, back=12 if far > 30 else 0)
        m.bright_plants()
    m.clouds(tod)
    lake_water = s.water("water", (0, (near + far) / 2, WATER), (90, far - near + 2), waves=waves, choppy=0.3, resolution=6)
    lake_water.data.materials[0] = water_material(tod)
    wet = lambda x, y: shore(x, near) < y < shore(x, far)
    dry = lambda x, y: off_stage(x, y) and not wet(x, y)
    banks = [(-2.9, 2.6), (3.1, 2.4), (-3.6, 0.6), (3.8, 0.4)]
    if s._blocky:
        land = lambda x, y: tile_around(x, y) and not wet(x, y)
        m.block_plants([*banks, *m.spots(8, (far + 1, far + 10), 2.4, land)], land, lambda x, y: tile_free(x, y) and not wet(x, y), tufts=110, front=-3)
        for x, y in ((-5, 4), (4, 4), (6, 3)):
            m.put("Flat_Rock_4", x, y, 0.7)
        m.put("Flat_Bush_1", -5, 2, 1.1)
        m.put("Flat_BushBerries_1", 5, 2, 1.1)
    else:
        cover(lambda x, y: not wet(x, y), far=(10, 36))
        m.flower_patches([*banks, *m.spots(8, (far + 1, far + 7), 2.2, dry)], dry)
        daisies(keep=lambda x, y: not wet(x, y))
        # reeds: tall grass standing in the edge of the water, in clumps
        clump = lambda x: noise.noise((x * 0.55, 7.7, 0)) > -0.05 and abs(x) > 1.3
        m.scatter("reeds", "Grass_Large", lambda x, y: clump(x) and -0.1 < y - shore(x, near) < 0.6, 8, (1.7, 2.6), (near - 1, near + 2), 0.16)
        for x, y, tall in ((-3.4, near - 0.3, 0.55), (2.6, near + 0.1, 0.5), (-5.2, near + 0.5, 0.7), (5.0, near - 0.5, 0.8)):
            m.place(f"Rock_{s._rng.randint(1, 3)}", x, y, tall)
        m.place("Bush_Flowers", -5.0, 2.6, 1.1, shadow=False)
        m.place("Bush", 5.3, 2.4, 1.2, shadow=False)
    bpy.data.materials["Flat_Green"].node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = s.srgb("#3f9a30")
    for x, y in m.spots(12, (near + 1.1, near + 4.5), 0.8, lambda x, y: not 0.8 < x < 3.4):
        o = m.place("Flat_Lilypad", x, y, 0.1, z=WATER + 0.04, shadow=False)
        o.scale = [s._rng.uniform(0.3, 0.45) / max(v.co.x for v in bpy.data.meshes["Flat_Lilypad"].vertices)] * 3
    return dry


def far_trees(count, y_range, apart, tall):
    """Trees on the other side of the water."""
    for x, y in m.spots(count, y_range, apart, lambda x, y: True):
        h = s._rng.uniform(*tall)
        if s._blocky:
            m.put(s._rng.choice(("Flat_CommonTree_1", "Flat_CommonTree_2", "Flat_BirchTree_1", "Flat_PineTree_3")), x, y, round(h))
        else:
            m.plant_trees([(x, y, s._rng.choice(("Tree_1", "Tree_2", "Tree_3", "Tree_4", "Birch_3", "Birch_5")), h)])


def riverbank(tod):
    by_the_water(tod, 4.6, 12.5, 3.2, 0.12)
    far_trees(16, (15, 40), 3.2, (5.0, 7.0))
    log(-3, 3)
    m.flying(tod)


def lake(tod):
    by_the_water(tod, 4.8, 33, 6.0, 0.15)
    far_trees(20, (36, 46), 2.6, (5.5, 7.5))
    for x, y, model, flat, tall in ((-5.6, 3.6, "Tree_2", "Flat_CommonTree_1", 6.0), (8.2, 2.8, "Birch_3", "Flat_BirchTree_1", 6.5)):
        if s._blocky:
            m.put(flat, x, y, 5)
        else:
            m.plant_trees([(x, y, model, tall)])
    jetty(2.1, 3.9, 10.5)
    m.flying(tod)


def jetty(x, y0, y1):
    wood, dark = s.material("jetty", "#a9743f", rough=0.85), s.material("jetty_posts", "#6e4828", rough=0.9)
    count = round((y1 - y0) / 0.3)
    s.boxes("jetty", [((x, y0 + (i + 0.5) * 0.3, 0.22), (1.5, 0.26, 0.07)) for i in range(count)], wood)
    posts = [((x + side * 0.72, y, 0.0), (0.16, 0.16, 1.1)) for side in (-1, 1) for y in (y0 + 1.3, (y0 + y1) / 2 + 0.6, y1 - 0.2)]
    beams = [((x + side * 0.55, (y0 + y1) / 2, 0.14), (0.1, y1 - y0, 0.1)) for side in (-1, 1)]
    s.boxes("jetty_posts", posts + beams, dark)


# ---------------------------------------------------------------------------
# park
# ---------------------------------------------------------------------------

PAVING = (4.5, 2.3)  # the middle and half the width of the paved path
FOUNTAIN, GAZEBO = (-0.1, 9.0), (6.2, 16.0)


def park_height(x, y):
    return m.smooth(20, 42, y) * (1.5 + 3.0 * (0.5 + 0.5 * noise.noise((x * 0.07, y * 0.07, 8.8))))


def park_lawn(x, y):
    """Whether a place in the park is grass, and not taken by the things built there."""
    return abs(y - PAVING[0]) > PAVING[1] + 0.05 and math.dist((x, y), FOUNTAIN) > 2.0 and math.dist((x, y), GAZEBO) > 2.6


def park(tod):
    """Lawn, flowers and trees; sets.park adds the paving, fountain and furniture."""
    begin(tod, park_height, no_path)
    free = lambda x, y: park_lawn(x, y) and not m.on_stage(x, y)
    trees = ((-7, 13), (1.2, 17), (3.6, 23), (-3.8, 18), (11.5, 14), (-13, 17), (15, 20), (-9, 24), (8, 26), (-2, 28), (-15, 29), (14, 30), (4, 34), (-8, 35))
    ring = [(FOUNTAIN[0] + 2.7 * math.cos(a), FOUNTAIN[1] + 2.7 * math.sin(a)) for a in [math.tau * i / 12 for i in range(12)]]
    border = PAVING[0] - PAVING[1] - 0.45, PAVING[0] + PAVING[1] + 0.5
    if s._blocky:
        repaint()
        m.block_land(tod)
        m.clouds(tod)
        for i, (x, y) in enumerate(trees):
            m.put(("Flat_CommonTree_1", "Flat_BirchTree_1", "Flat_CommonTree_2")[i % 3], x, y, 6.0)
        for i, (x, y) in enumerate(((-5, 11), (5, 11), (-7, 8), (9, 11))):
            m.put(("Flat_Bush_1", "Flat_BushBerries_1")[i % 2], x, y, 1.1)
        tile = lambda x, y: free(round(x), round(y))
        m.block_plants([(-3, 1), (4, 1), (-4, 8), (4, 8), *ring[::3], *m.spots(5, (-4, 20), 2.5, tile)], tile,
                       lambda x, y: park_lawn(round(x), round(y)), tufts=70, front=-2)
        return
    m.cartoon_land()
    m.ridges(tod)
    m.clouds(tod)
    m.bright_plants()
    cover(park_lawn, mown=True)
    daisies(0.35, park_lawn)
    # flower beds: along the paving and around the fountain
    def bed(name, model, keep, size):
        m.scatter(name, model, keep, 8, (size * 0.8, size * 1.1), (0, 13), 0.10, cell=0.2)
    side = lambda x, y, k: int((x + 40) // 1.6) % 3 == k and abs(x) > 2.9 and min(abs(y - b) for b in border) < 0.35
    for k, (model, size) in enumerate((("Flower_Pink", 1.3), ("Flower_Yellow", 1.3), ("Flower_Purple", 1.3))):
        bed(f"border_{k}", model, lambda x, y: side(x, y, k), size)
    bed("ring", "Tulips", lambda x, y: 2.1 < math.dist((x, y), FOUNTAIN) < 2.8, 0.26)
    m.plant_trees([(x, y, ("Tree_1", "Tree_2", "Birch_3", "Tree_4", "Tree_3")[i % 5], s._rng.uniform(5.8, 7.4)) for i, (x, y) in enumerate(trees)])
    for i, (x, y) in enumerate(((-4.6, 11.5), (4.4, 11.8), (-7.5, 9.5), (9, 10.5), (-1.5, 14.5))):
        m.place("Bush_Flowers" if i % 2 else "Bush", x, y, s._rng.uniform(0.9, 1.3), shadow=False)
