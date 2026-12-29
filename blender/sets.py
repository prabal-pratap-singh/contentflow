"""
Stylised cartoon sets for render_scene.py.

    import sets
    sets.build(setting="riverbank", time_of_day="day", style="animal", frames=240, fps=30, seed="s1")

Every set keeps a flat, clear "stage" around the origin at z = 0, where the actors stand,
and puts props outside the camera's view of the stage. The camera looks from y = -10
towards +y, so the visible ground runs from about y = -6 into the distance.

The names in SETTINGS must match src/policies/sceneSettings.ts (the smoke test renders
every name in that file, so a mismatch fails there).

Trees, rocks, bushes and mushrooms come from assets/props/nature.blend (see build_props.py).
Everything else is primitives, procedural materials and a few geometry-node scatters, so
every frame stays cheap enough for the render budget.
"""
import math
import os
import random

import bpy
from mathutils import Matrix, Vector

# ---------------------------------------------------------------------------
# palette + small helpers
# ---------------------------------------------------------------------------

_scene = None
_frames = 1
_fps = 30
_blocky = False  # minecraft: cube trees, voxel ground
_rng = random.Random(0)


def srgb(hex_color):
    """'#7cc36b' → linear RGBA, so colours look the same as in a colour picker."""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return (r ** 2.2, g ** 2.2, b ** 2.2, 1.0)


def material(name, color, rough=0.7, emission=None, strength=0.0, alpha=1.0, metallic=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = srgb(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    if emission:
        b.inputs["Emission Color"].default_value = srgb(emission)
        b.inputs["Emission Strength"].default_value = strength
    if alpha < 1:
        b.inputs["Alpha"].default_value = alpha
        m.surface_render_method = "BLENDED"
    return m


def emissive(name, color, strength):
    """Pure light-emitting material (stars, moon, crystals, fireflies)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = srgb(color)
    em.inputs["Strength"].default_value = strength
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


def varied(name, color_a, color_b, scale=0.35, rough=0.85):
    """Soft two-colour noise: cartoon ground that isn't flat-looking."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = rough
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 2.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = srgb(color_a)
    ramp.color_ramp.elements[1].color = srgb(color_b)
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[1].position = 0.65
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def random_tint(name, color_a, color_b, rough=0.8):
    """Each instance (grass blade, flower, rock) gets its own shade between two colours."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = rough
    info = nt.nodes.new("ShaderNodeObjectInfo")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = srgb(color_a)
    ramp.color_ramp.elements[1].color = srgb(color_b)
    nt.links.new(info.outputs["Random"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def obj(mesh_op, name, location, scale=(1, 1, 1), mat=None, smooth=True, **kw):
    mesh_op(location=location, **kw)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    if mat:
        o.data.materials.append(mat)
    if smooth and hasattr(o.data, "polygons"):
        for p in o.data.polygons:
            p.use_smooth = True
    return o


def cube(name, loc, scale, mat):
    return obj(bpy.ops.mesh.primitive_cube_add, name, loc, scale, mat, smooth=False, size=1)


def sphere(name, loc, scale, mat, segments=16):
    return obj(bpy.ops.mesh.primitive_uv_sphere_add, name, loc, scale, mat, segments=segments, ring_count=max(6, segments // 2), radius=1)


def ico(name, loc, scale, mat, subdivisions=2):
    return obj(bpy.ops.mesh.primitive_ico_sphere_add, name, loc, scale, mat, subdivisions=subdivisions, radius=1)


def cone(name, loc, scale, mat, verts=12, depth=1):
    return obj(bpy.ops.mesh.primitive_cone_add, name, loc, scale, mat, vertices=verts, radius1=1, radius2=0, depth=depth)


def cylinder(name, loc, scale, mat, verts=12):
    return obj(bpy.ops.mesh.primitive_cylinder_add, name, loc, scale, mat, vertices=verts, radius=1, depth=1)


def plane(name, loc, size, mat, subdivisions=0):
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = (size[0], size[1], 1)
    if subdivisions:
        mod = o.modifiers.new("subdiv", "SUBSURF")
        mod.subdivision_type = "SIMPLE"
        mod.levels = mod.render_levels = subdivisions
    if mat:
        o.data.materials.append(mat)
    return o


def template(o, base_at_zero=True, lift=0.0):
    """
    Turns an object into a scatter template: its scale is baked into the mesh (scatters read
    the raw mesh), its base is moved to z = 0 (+ lift) so copies stand on the ground, and it
    is hidden from the render (only the copies are seen).
    """
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    if base_at_zero:
        bottom = min(v.co.z for v in o.data.vertices)
        o.data.transform(Matrix.Translation((0, 0, -bottom + lift)))
    o.hide_render = True
    o.location = (0, 0, -100)
    return o


def _set(target, path, value, index):
    if index < 0:
        setattr(target, path, value)
    else:
        getattr(target, path)[index] = value


def linear_keys(target, path, start, end, index=-1):
    """Animate a property from `start` (first frame) to `end` (last frame) at constant speed.
    build() switches new keyframes to LINEAR while the set is built."""
    _set(target, path, start, index)
    target.keyframe_insert(path, frame=1, index=index)
    _set(target, path, end, index)
    target.keyframe_insert(path, frame=_frames, index=index)


def away_from_stage(x, y, half_width=3.5, front=-7, back=4.5):
    """True when (x, y) is outside the area the camera needs clear around the actors."""
    return not (abs(x) < half_width and front < y < back)


def scatter_xy(count, x_range, y_range, keep_clear=True):
    out = []
    tries = 0
    while len(out) < count and tries < count * 40:
        tries += 1
        x, y = _rng.uniform(*x_range), _rng.uniform(*y_range)
        if not keep_clear or away_from_stage(x, y):
            out.append((x, y))
    return out


def displace(o, strength, scale, seed_offset=0.0):
    """Soft hills / dunes: a noise texture pushes the surface up and down."""
    tex = bpy.data.textures.new(f"{o.name}_noise", "CLOUDS")
    tex.noise_scale = scale
    tex.noise_depth = 1
    mod = o.modifiers.new("displace", "DISPLACE")
    mod.texture = tex
    mod.strength = strength
    mod.mid_level = 0.5 + seed_offset
    return mod


# ---------------------------------------------------------------------------
# modelled props
# ---------------------------------------------------------------------------

PROPS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "props", "nature.blend")


def load_props():
    """Loads the scenery meshes once per scene."""
    if "Rock_Medium_1" in bpy.data.meshes:
        return
    with bpy.data.libraries.load(PROPS_FILE) as (src, dst):
        dst.meshes = src.meshes
        dst.materials = ["Rocks_Desert"]


def prop(names, x, y, height, z=0.0, mat=None):
    """Places one of `names`, picked and turned at random. Copies share a mesh, so they're cheap."""
    load_props()
    mesh = bpy.data.meshes[_rng.choice(names)]
    o = bpy.data.objects.new(mesh.name, mesh)
    _scene.collection.objects.link(o)
    top = max(v[2] for v in o.bound_box)  # what's below 0 (roots) stays in the ground
    o.scale = [height / top] * 3
    o.location = (x, y, z)
    o.rotation_euler.z = _rng.uniform(0, math.tau)
    # Shadows of cut-out leaves are what makes these expensive: with them the forest takes
    # 60% longer per frame. Trees stand in the background, where they're hardly missed.
    o.visible_shadow = mesh.name.startswith(("Rock", "Mushroom"))
    if mat:
        for slot in o.material_slots:
            slot.link = "OBJECT"
            slot.material = mat(mesh.materials[slot.slot_index]) if callable(mat) else mat
    return o


def snowy(m):
    """A copy of a material with snow lying on everything that faces up."""
    name = m.name + "_snow"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    m = m.copy()
    m.name = name
    nt = m.node_tree
    base = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    axes = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], axes.inputs[0])
    amount = nt.nodes.new("ShaderNodeMapRange")
    amount.inputs["From Min"].default_value, amount.inputs["From Max"].default_value = 0.25, 0.6
    nt.links.new(axes.outputs["Z"], amount.inputs["Value"])
    mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"
    nt.links.new(amount.outputs[0], mix.inputs["Factor"])
    if base.is_linked:
        nt.links.new(base.links[0].from_socket, mix.inputs[6])
    else:
        mix.inputs[6].default_value = base.default_value
    mix.inputs[7].default_value = srgb("#f4f8ff")
    nt.links.new(mix.outputs[2], base)
    return m


# ---------------------------------------------------------------------------
# geometry-node scatters (grass, reeds, seaweed, falling snow, bubbles…)
# ---------------------------------------------------------------------------

def _gn_tree(name):
    tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
    tree.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gin = tree.nodes.new("NodeGroupInput")
    gout = tree.nodes.new("NodeGroupOutput")
    return tree, gin, gout


def scatter_on(surface, instance, density, scale_range=(0.7, 1.3), sway=0.0, sway_speed=1.0, seed=0, mask_stage=False, keep_surface=True):
    """
    Covers `surface` with copies of `instance` (grass blades, flowers, reeds, seaweed).
    `sway` (radians) bends each copy with a noise wind that moves over time.
    `mask_stage` keeps the strip right in front of the camera thinner so feet stay visible.
    `keep_surface=False` renders only the copies: the surface is just a helper area.
    """
    # Bake location/rotation/scale into the surface mesh: the scatter works on raw mesh
    # coordinates, so without this a 36 m patch would count as 1 m² and the stage mask
    # would test the wrong positions.
    bpy.ops.object.select_all(action="DESELECT")
    surface.select_set(True)
    bpy.context.view_layer.objects.active = surface
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    tree, gin, gout = _gn_tree(f"scatter_{instance.name}")
    n = tree.nodes
    L = tree.links.new

    dist = n.new("GeometryNodeDistributePointsOnFaces")
    dist.inputs["Density"].default_value = density
    dist.inputs["Seed"].default_value = seed
    L(gin.outputs[0], dist.inputs["Mesh"])

    points = dist.outputs["Points"]
    if mask_stage:
        # thin out points inside the stage: keep a point when random > 0.75 or it's outside |x|<3, -6<y<3
        pos = n.new("GeometryNodeInputPosition")
        sep = n.new("ShaderNodeSeparateXYZ")
        L(pos.outputs[0], sep.inputs[0])
        absx = n.new("ShaderNodeMath"); absx.operation = "ABSOLUTE"; L(sep.outputs["X"], absx.inputs[0])
        inx = n.new("ShaderNodeMath"); inx.operation = "LESS_THAN"; inx.inputs[1].default_value = 3.0; L(absx.outputs[0], inx.inputs[0])
        iny = n.new("ShaderNodeMath"); iny.operation = "LESS_THAN"; iny.inputs[1].default_value = 3.0; L(sep.outputs["Y"], iny.inputs[0])
        inside = n.new("ShaderNodeMath"); inside.operation = "MULTIPLY"; L(inx.outputs[0], inside.inputs[0]); L(iny.outputs[0], inside.inputs[1])
        rnd = n.new("FunctionNodeRandomValue"); rnd.data_type = "FLOAT"; rnd.inputs["Seed"].default_value = seed + 7
        drop_rnd = n.new("ShaderNodeMath"); drop_rnd.operation = "LESS_THAN"; drop_rnd.inputs[1].default_value = 0.75
        L(rnd.outputs[1], drop_rnd.inputs[0])  # outputs[1] = the float "Value"
        drop = n.new("ShaderNodeMath"); drop.operation = "MULTIPLY"; L(inside.outputs[0], drop.inputs[0]); L(drop_rnd.outputs[0], drop.inputs[1])
        delete = n.new("GeometryNodeDeleteGeometry"); delete.domain = "POINT"
        L(points, delete.inputs["Geometry"]); L(drop.outputs[0], delete.inputs["Selection"])
        points = delete.outputs[0]

    info = n.new("GeometryNodeObjectInfo")
    info.inputs["Object"].default_value = instance
    info.transform_space = "ORIGINAL"

    rot = n.new("FunctionNodeRandomValue")
    rot.data_type = "FLOAT_VECTOR"
    rot.inputs["Min"].default_value = (0, 0, 0)
    rot.inputs["Max"].default_value = (0, 0, math.tau)
    rot.inputs["Seed"].default_value = seed + 1
    size = n.new("FunctionNodeRandomValue")
    size.data_type = "FLOAT"
    size.inputs[2].default_value = scale_range[0]  # Min (float)
    size.inputs[3].default_value = scale_range[1]  # Max (float)
    size.inputs["Seed"].default_value = seed + 2

    inst = n.new("GeometryNodeInstanceOnPoints")
    L(points, inst.inputs["Points"])
    L(info.outputs["Geometry"], inst.inputs["Instance"])
    L(rot.outputs["Value"], inst.inputs["Rotation"])
    L(size.outputs[1], inst.inputs["Scale"])  # float output
    geometry = inst.outputs["Instances"]

    if sway > 0:
        # wind: 4D noise over (position, time) tilts each copy a little around X and Y
        pos = n.new("GeometryNodeInputPosition")
        t = n.new("GeometryNodeInputSceneTime")
        speed = n.new("ShaderNodeMath"); speed.operation = "MULTIPLY"; speed.inputs[1].default_value = sway_speed
        L(t.outputs["Seconds"], speed.inputs[0])
        noise = n.new("ShaderNodeTexNoise"); noise.noise_dimensions = "4D"
        noise.inputs["Scale"].default_value = 0.25
        L(pos.outputs[0], noise.inputs["Vector"]); L(speed.outputs[0], noise.inputs["W"])
        centre = n.new("ShaderNodeVectorMath"); centre.operation = "SUBTRACT"; centre.inputs[1].default_value = (0.5, 0.5, 0.5)
        L(noise.outputs["Color"], centre.inputs[0])
        amount = n.new("ShaderNodeVectorMath"); amount.operation = "MULTIPLY"; amount.inputs[1].default_value = (sway * 2, sway * 2, 0)
        L(centre.outputs[0], amount.inputs[0])
        turn = n.new("GeometryNodeRotateInstances")
        L(geometry, turn.inputs["Instances"]); L(amount.outputs[0], turn.inputs["Rotation"])
        geometry = turn.outputs[0]

    if keep_surface:
        join = n.new("GeometryNodeJoinGeometry")
        L(gin.outputs[0], join.inputs[0])
        L(geometry, join.inputs[0])
        geometry = join.outputs[0]
    L(geometry, gout.inputs[0])

    mod = surface.modifiers.new("scatter", "NODES")
    mod.node_group = tree
    return mod


def drifting(name, instance, count, box_min, box_max, velocity, wobble=0.0, seed=0):
    """
    Particles that move forever and wrap around a box: falling snow (velocity down),
    rising bubbles (up), fireflies / dust (slow drift). Cheap: no simulation, just
    position = wrap(start + velocity * time) inside the box.
    """
    bpy.ops.mesh.primitive_plane_add(size=0.01, location=(0, 0, 0))
    holder = bpy.context.object
    holder.name = name
    tree, gin, gout = _gn_tree(f"drift_{name}")
    n = tree.nodes
    L = tree.links.new

    pts = n.new("GeometryNodePoints")
    pts.inputs["Count"].default_value = count
    start = n.new("FunctionNodeRandomValue"); start.data_type = "FLOAT_VECTOR"
    start.inputs["Min"].default_value = box_min
    start.inputs["Max"].default_value = box_max
    start.inputs["Seed"].default_value = seed
    L(start.outputs["Value"], pts.inputs["Position"])

    t = n.new("GeometryNodeInputSceneTime")
    pos = n.new("GeometryNodeInputPosition")
    move = n.new("ShaderNodeVectorMath"); move.operation = "SCALE"; move.inputs[0].default_value = velocity
    L(t.outputs["Seconds"], move.inputs["Scale"])
    moved = n.new("ShaderNodeVectorMath"); moved.operation = "ADD"
    L(pos.outputs[0], moved.inputs[0]); L(move.outputs[0], moved.inputs[1])
    if wobble > 0:
        noise = n.new("ShaderNodeTexNoise"); noise.noise_dimensions = "4D"; noise.inputs["Scale"].default_value = 0.5
        L(pos.outputs[0], noise.inputs["Vector"]); L(t.outputs["Seconds"], noise.inputs["W"])
        centre = n.new("ShaderNodeVectorMath"); centre.operation = "SUBTRACT"; centre.inputs[1].default_value = (0.5, 0.5, 0.5)
        L(noise.outputs["Color"], centre.inputs[0])
        amt = n.new("ShaderNodeVectorMath"); amt.operation = "SCALE"; amt.inputs["Scale"].default_value = wobble
        L(centre.outputs[0], amt.inputs[0])
        add = n.new("ShaderNodeVectorMath"); add.operation = "ADD"
        L(moved.outputs[0], add.inputs[0]); L(amt.outputs[0], add.inputs[1])
        moved = add
    wrap = n.new("ShaderNodeVectorMath"); wrap.operation = "WRAP"
    L(moved.outputs[0], wrap.inputs[0])
    wrap.inputs[1].default_value = box_max
    wrap.inputs[2].default_value = box_min
    setpos = n.new("GeometryNodeSetPosition")
    L(pts.outputs[0], setpos.inputs["Geometry"]); L(wrap.outputs[0], setpos.inputs["Position"])

    info = n.new("GeometryNodeObjectInfo"); info.inputs["Object"].default_value = instance; info.transform_space = "ORIGINAL"
    inst = n.new("GeometryNodeInstanceOnPoints")
    L(setpos.outputs[0], inst.inputs["Points"]); L(info.outputs["Geometry"], inst.inputs["Instance"])
    L(inst.outputs[0], gout.inputs[0])

    mod = holder.modifiers.new("drift", "NODES")
    mod.node_group = tree
    return holder


# ---------------------------------------------------------------------------
# reusable pieces: sky, light, ground, water, trees, rocks, clouds…
# ---------------------------------------------------------------------------

LIGHT = {
    #          sun elevation°, sun colour, sun strength, sky strength, fill strength
    "day":    (55, "#fff4e0", 4.0, 1.0, 250),
    "sunset": (8, "#ffb070", 3.5, 0.7, 180),
    "night":  (35, "#9db4ff", 0.6, 0.15, 60),
}


def world_sky(time_of_day, tint=None):
    """Physical (Nishita) sky for day/sunset, a dark gradient with stars for night."""
    world = bpy.data.worlds.new("world")
    _scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes["Background"]
    if time_of_day == "night":
        coords = nt.nodes.new("ShaderNodeTexCoord")
        stars = nt.nodes.new("ShaderNodeTexVoronoi")
        stars.inputs["Scale"].default_value = 180
        nt.links.new(coords.outputs["Generated"], stars.inputs["Vector"])
        dots = nt.nodes.new("ShaderNodeMath"); dots.operation = "LESS_THAN"; dots.inputs[1].default_value = 0.04
        nt.links.new(stars.outputs["Distance"], dots.inputs[0])
        mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"
        mix.inputs[6].default_value = srgb(tint or "#0b1838")
        mix.inputs[7].default_value = (3, 3, 3.4, 1)
        nt.links.new(dots.outputs[0], mix.inputs["Factor"])
        nt.links.new(mix.outputs[2], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 1.0
        return world
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "NISHITA"
    elevation, *_ = LIGHT[time_of_day]
    sky.sun_elevation = math.radians(elevation)
    sky.sun_rotation = math.radians(200)
    sky.air_density = 1.4
    sky.dust_density = 0.6 if time_of_day == "day" else 2.5
    sky.sun_disc = False
    nt.links.new(sky.outputs[0], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = LIGHT[time_of_day][3] * 0.35
    return world


def world_flat(color, strength=1.0):
    world = bpy.data.worlds.new("world")
    _scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = srgb(color)
    bg.inputs["Strength"].default_value = strength
    return world


def lights(time_of_day="day", sun_color=None, sun_strength=None, fill=None):
    elevation, color, strength, _, fill_strength = LIGHT[time_of_day]
    bpy.ops.object.light_add(type="SUN", location=(4, -6, 10))
    sun = bpy.context.object
    sun.data.energy = sun_strength if sun_strength is not None else strength
    sun.data.color = srgb(sun_color or color)[:3]
    sun.data.angle = math.radians(8)  # soft cartoon shadows
    sun.rotation_euler = (math.radians(90 - max(elevation, 12)), 0, math.radians(30))
    bpy.ops.object.light_add(type="AREA", location=(-4, -7, 5))
    area = bpy.context.object
    area.data.energy = fill if fill is not None else fill_strength
    area.data.size = 8
    area.rotation_euler = (math.radians(55), 0, math.radians(-30))
    return sun


def ground(color_a, color_b, size=80, hills=0.0):
    """Big ground plane; optional gentle hills far behind the stage only."""
    g = plane("ground", (0, 0, 0), (size, size), varied("ground", color_a, color_b), subdivisions=6 if hills else 0)
    if hills:
        # hills only in the distance: a second, displaced plane behind the stage
        back = plane("hills", (0, 45, -0.5), (120, 50), varied("hills", color_a, color_b, scale=0.15), subdivisions=6)
        displace(back, hills, 6.0)
    return g


def voxel_ground(top, side, extent=(-12, 12, -6, 22)):
    """Minecraft-style terrain: one cube per tile, a few raised blocks away from the stage."""
    top_m = material("voxel_top", top, rough=0.9)
    side_m = material("voxel_side", side, rough=0.9)
    x0, x1, y0, y1 = extent
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            raised = away_from_stage(x, y) and _rng.random() < 0.18
            cube("voxel", (x, y, -0.5 + (1 if raised else 0)), (1, 1, 1), top_m if not raised or _rng.random() > 0.4 else side_m)
    # big plane under the tiles so the horizon isn't empty
    plane("far_ground", (0, 0, -0.51), (200, 200), top_m)


# Grass only covers the part of the ground the camera sees (about 36 m wide, from just
# in front of the camera to 26 m back). Covering the whole 80 m ground would be ~5x the
# blades for no visible gain, and blade count is the main render cost of grassy sets.
GRASS_PATCH = ((0, 9, 0.005), (36, 34))


def grass_patch(name, patch=None):
    """A helper area above the ground: only the copies scattered on it render."""
    loc, size = patch or GRASS_PATCH
    return plane(name, loc, size, None)


def grass(density=55, height=0.35, colors=("#4f9d3a", "#9ed36a"), sway=0.12, patch=None):
    """Cartoon grass: thin 3-sided blades, scattered and swaying in the wind.
    `patch` = ((x, y, z), (width, depth)) to limit it, e.g. so it stops at a river."""
    blade = template(cone("blade", (0, 0, 0), (0.035, 0.035, height), random_tint("grass", *colors), verts=3, depth=1))
    return scatter_on(grass_patch("grass_patch", patch), blade, density, (0.6, 1.4), sway=sway, sway_speed=0.6,
                      seed=_rng.randint(0, 999), mask_stage=True, keep_surface=False)


def flowers(density=1.0, colors=("#ff6fa8", "#ffd23f")):
    head = template(ico("flower", (0, 0, 0), (0.08, 0.08, 0.06), random_tint("flower", *colors), subdivisions=1), lift=0.22)
    return scatter_on(grass_patch("flower_patch"), head, density, (0.8, 1.3), sway=0.05,
                      seed=_rng.randint(0, 999), mask_stage=True, keep_surface=False)


def tree(x, y, kind="round", scale=1.0, snow=False):
    """`round` and `pine` are modelled props, `palm` = bent trunk + fronds."""
    s = scale * _rng.uniform(0.8, 1.25)
    trunk_m = material("trunk", "#7a4e2d", rough=0.9)
    if _blocky:
        cube("trunk", (x, y, 1.0 * s), (0.5 * s, 0.5 * s, 2.0 * s), trunk_m)
        leaf_m = material("leaves", _rng.choice(["#3f8f3a", "#4aa34a"]), rough=0.9)
        cube("canopy", (x, y, 2.6 * s), (2.0 * s, 2.0 * s, 1.6 * s), leaf_m)
        return
    if kind == "palm":
        trunk = cylinder("palm_trunk", (x, y, 1.6 * s), (0.16 * s, 0.16 * s, 3.2 * s), material("palm_trunk", "#a0743f"))
        trunk.rotation_euler = (math.radians(_rng.uniform(-10, 10)), math.radians(_rng.uniform(5, 14)), 0)
        frond_m = material("frond", "#3fa34d", rough=0.8)
        top = Vector((x + 0.4 * s, y, 3.2 * s))
        for i in range(7):
            a = i / 7 * math.tau
            f = cone("frond", top + Vector((math.cos(a) * 0.9 * s, math.sin(a) * 0.9 * s, -0.2 * s)), (0.25 * s, 1.2 * s, 0.06 * s), frond_m, verts=4)
            f.rotation_euler = (math.radians(15), 0, a + math.pi / 2)
        return
    # CommonTree_4 is nearly bare and looks out of place
    names = [f"Pine_{i}" for i in range(1, 6)] if kind == "pine" else [f"CommonTree_{i}" for i in (1, 2, 3, 5)]
    prop(names, x, y, 5.5 * s, mat=snowy if snow else None)


def bush(x, y, scale=1.0):
    prop(["Bush_Common_Flowers"], x, y, 1.1 * scale * _rng.uniform(0.7, 1.3))


def rock(x, y, scale=1.0, color="#8d8f96", sandy=False):
    s = scale * _rng.uniform(0.6, 1.4)
    if _blocky:
        cube("rock", (x, y, 0.4 * s), (0.9 * s, 0.8 * s, 0.8 * s), material("rock", color, rough=0.9))
        return
    if sandy:
        load_props()
    prop([f"Rock_Medium_{i}" for i in range(1, 4)], x, y, 0.8 * s, mat=bpy.data.materials["Rocks_Desert"] if sandy else None)


def cloud(x, y, z, scale=1.0, mat=None):
    mat = mat or material("cloud", "#ffffff", rough=1.0)
    if _blocky:
        for i in range(3):
            cube("cloud", (x + (i - 1) * 1.2 * scale, y, z + (0.3 if i == 1 else 0) * scale), (1.4 * scale, 1.0 * scale, 0.6 * scale), mat)
        return
    for dx, dz, r in ((0, 0.2, 1.0), (1.0, 0, 0.75), (-1.0, 0, 0.8), (0.5, 0.5, 0.6), (-0.4, 0.45, 0.65)):
        sphere("cloud", (x + dx * scale, y, z + dz * scale), (r * scale, r * 0.8 * scale, r * 0.7 * scale), mat, segments=14)


def drifting_clouds(count, z_range, y_range, speed):
    for i in range(count):
        x, y, z = _rng.uniform(-30, 30), _rng.uniform(*y_range), _rng.uniform(*z_range)
        c_objs_before = set(bpy.data.objects)
        cloud(x, y, z, _rng.uniform(1.2, 2.4))
        for o in set(bpy.data.objects) - c_objs_before:
            linear_keys(o, "location", o.location.x, o.location.x + speed * _frames / _fps, index=0)


def water(name, loc, size, color="#2bb3c0", deep="#11607a", waves=0.25, choppy=0.6, resolution=6):
    """
    Cartoon water: Blender's Ocean modifier for real moving waves, a glossy teal material
    that reflects the sky. `waves` = wave height scale.
    """
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    mod = o.modifiers.new("ocean", "OCEAN")
    mod.geometry_mode = "GENERATE"
    tile = min(size)
    mod.size = 1.0
    mod.spatial_size = max(1, int(tile))
    mod.resolution = resolution
    mod.wave_scale = waves
    mod.choppiness = choppy
    mod.wind_velocity = 6
    mod.random_seed = _rng.randint(0, 999)
    mod.repeat_x = max(1, round(size[0] / tile))
    mod.repeat_y = max(1, round(size[1] / tile))
    linear_keys(mod, "time", 1.0, 1.0 + _frames / _fps)
    m = bpy.data.materials.new(name + "_mat")
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = 0.08
    b.inputs["Specular IOR Level"].default_value = 0.8
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"
    mix.inputs[6].default_value = srgb(deep)
    mix.inputs[7].default_value = srgb(color)
    nt.links.new(lw.outputs["Facing"], mix.inputs["Factor"])
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    o.data.materials.append(m)
    return o


def stage_disc(color_a, color_b, radius=4.0, height=0.0):
    """A flat island/raft/cloud top for sets without solid ground (ocean, sky)."""
    d = cylinder("stage", (0, 0.5, height - 0.4), (radius, radius * 0.75, 0.8), varied("stage", color_a, color_b), verts=32)
    return d


# ---------------------------------------------------------------------------
# the sets
# ---------------------------------------------------------------------------

def meadow(tod):
    world_sky(tod)
    lights(tod)
    if _blocky:
        voxel_ground("#5fae3b", "#7a5230")
    else:
        g = ground("#5aa83f", "#86c95a", hills=2.5)
        grass(density=55)
        flowers(density=1.0)
    for x, y in scatter_xy(9, (-22, 22), (8, 30)):
        tree(x, y)
    for x, y in scatter_xy(6, (-12, 12), (-3, 12)):
        rock(x, y, 0.6)
    if not _blocky:
        for x, y in scatter_xy(7, (-14, 14), (3, 16)):
            bush(x, y)
    if tod != "night":
        drifting_clouds(5, (12, 18), (40, 60), 0.4)
    else:
        fireflies()


def forest(tod):
    world_sky(tod)
    lights(tod, sun_strength=LIGHT[tod][2] * 0.8)
    if _blocky:
        voxel_ground("#4f8f34", "#6b4a2b")
    else:
        g = ground("#3f7d2f", "#6a9f43", hills=1.5)
        grass(density=40, colors=("#3d7d2c", "#6fae4a"))
    for x, y in scatter_xy(26, (-20, 20), (3, 30)):
        tree(x, y, kind=_rng.choice(["round", "pine", "pine"]))
    for x, y in scatter_xy(8, (-8, 8), (-2, 8)):
        prop(["Mushroom_Common"], x, y, _rng.uniform(0.35, 0.6))
    if not _blocky:
        for x, y in scatter_xy(7, (-12, 12), (3, 14)):
            bush(x, y)
    log = cylinder("log", (-5.5, 3.5, 0.3), (0.3, 0.3, 2.6), material("log", "#6b4226"))
    log.rotation_euler = (0, math.radians(90), math.radians(20))
    if tod == "night":
        fireflies()


def riverbank(tod):
    world_sky(tod)
    lights(tod)
    if _blocky:
        voxel_ground("#5fae3b", "#7a5230", extent=(-12, 12, -6, 3))
    else:
        g = ground("#5aa83f", "#86c95a")
        grass(density=45, patch=((0, -1, 0.005), (36, 10)))
    # the river runs left-right just behind the actors
    water("river", (0, 9.5, 0.05), (80, 10), waves=0.12, choppy=0.3, resolution=6)
    plane("far_bank", (0, 34, 0.06), (120, 30), varied("far_bank", "#5aa83f", "#86c95a"))
    reed = template(cone("reed", (0, 0, 0), (0.03, 0.03, 1.0), random_tint("reed", "#5d8b3a", "#a3b85a"), verts=3))
    bank = plane("reed_bank", (0, 4.4, 0.01), (40, 0.8), material("bank_mud", "#6e5a3a"))
    scatter_on(bank, reed, 6, (0.7, 1.5), sway=0.18, seed=3)
    log = cylinder("log", (4.2, 3.6, 0.25), (0.28, 0.28, 2.2), material("log", "#6b4226"))
    log.rotation_euler = (0, math.radians(90), math.radians(-15))
    for x, y in scatter_xy(8, (-14, 14), (2.5, 5)):
        rock(x, y, 0.5)
    if not _blocky:
        for x, y in ((-5.5, 3.2), (6.8, 2.6)):
            bush(x, y)
    for x, y in scatter_xy(7, (-25, 25), (16, 34)):
        tree(x, y)


def lake(tod):
    world_sky(tod)
    lights(tod)
    if _blocky:
        voxel_ground("#5fae3b", "#7a5230", extent=(-12, 12, -6, 3))
    else:
        g = ground("#5aa83f", "#86c95a")
        grass(density=45, patch=((0, -0.5, 0.005), (36, 11)))
    water("lake", (0, 22, 0.05), (90, 36), waves=0.18, choppy=0.4, resolution=7)
    hills = plane("far_hills", (0, 55, -1.0), (160, 30), varied("far_hills", "#3f7d2f", "#6a9f43", scale=0.1), subdivisions=6)
    displace(hills, 9.0, 8.0)
    for x, y in scatter_xy(6, (-16, 16), (2, 4)):
        rock(x, y, 0.5)
    for x in (-9, 8.5):
        tree(x, 1.5)
    if not _blocky:
        for x, y in ((-5.5, 2.8), (5.8, 3.2)):
            bush(x, y)
    if tod != "night":
        drifting_clouds(4, (14, 20), (60, 80), 0.3)


def ocean(tod):
    world_sky(tod)
    lights(tod)
    water("sea", (0, 0, -0.25), (120, 120), waves=0.5, choppy=0.9, resolution=7)
    stage_disc("#e8d28b", "#f5e6b3", radius=4.5)  # small sand island
    tree(-3.2, 2.2, kind="palm", scale=0.9)
    for i in range(5):
        a = _rng.uniform(0, math.tau)
        rock(math.cos(a) * 4.2, 0.5 + math.sin(a) * 3.2, 0.35, color="#a88f6a", sandy=True)
    if tod != "night":
        drifting_clouds(6, (12, 20), (40, 80), 0.5)


def beach(tod):
    world_sky(tod)
    lights(tod)
    sand = plane("sand", (0, -2, 0), (80, 22), varied("sand", "#ecd9a0", "#f8ecc6", scale=0.6))
    water("sea", (0, 30, -0.05), (120, 50), waves=0.35, choppy=0.8, resolution=7)
    foam = plane("foam", (0, 8.6, 0.01), (80, 0.8), material("foam", "#ffffff", rough=0.4, alpha=0.7))
    linear_keys(foam, "location", 8.6, 9.2, index=1)
    for x, y in ((-6.5, 5), (7, 7), (-11, 9), (12, 11)):
        tree(x, y, kind="palm")
    shell_m = random_tint("shell", "#ffb4a2", "#ffe5d9")
    for x, y in scatter_xy(14, (-10, 10), (-5, 6)):
        ico("shell", (x, y, 0.04), (0.12, 0.09, 0.05), shell_m, subdivisions=1)
    if tod != "night":
        drifting_clouds(5, (12, 20), (50, 80), 0.4)


def underwater(tod):
    world_flat("#2a9fd0", 1.0)
    # Blue fog that gets thicker with distance. It's a box around the scene, not a world
    # volume: in EEVEE Next a world volume also absorbs the sun, which turns everything black.
    fog = cube("water_fog", (0, 15, 9), (80, 70, 18), None)
    fog_m = bpy.data.materials.new("water_fog")
    fog_m.use_nodes = True
    fnt = fog_m.node_tree
    fnt.nodes.remove(fnt.nodes["Principled BSDF"])
    vol = fnt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = srgb("#3fb6e0")
    vol.inputs["Density"].default_value = 0.025
    fnt.links.new(vol.outputs[0], fnt.nodes["Material Output"].inputs["Volume"])
    fog.data.materials.append(fog_m)
    # Volumes are the main render cost here: coarser, shorter-range fog keeps the set inside
    # the time budget, and soft fog doesn't need the detail.
    ev = _scene.eevee
    ev.volumetric_tile_size = "16"
    ev.volumetric_samples = 24
    ev.volumetric_end = 45.0
    lights("day", sun_color="#c8f4ff", sun_strength=3.0, fill=350)
    # sea floor with moving light patterns (fake caustics)
    floor = plane("seabed", (0, 0, 0), (80, 80), None)
    m = bpy.data.materials.new("seabed")
    m.use_nodes = True
    mnt = m.node_tree
    b = mnt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = 0.9
    base = mnt.nodes.new("ShaderNodeTexNoise"); base.inputs["Scale"].default_value = 0.4
    ramp = mnt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = srgb("#c9b27a"); ramp.color_ramp.elements[1].color = srgb("#e6d7a8")
    mnt.links.new(base.outputs["Fac"], ramp.inputs["Fac"])
    # 3D Voronoi whose input slides over time: looks like moving caustics at about a third
    # of the cost of an animated 4D Voronoi (measured: 4D made this set ~2x over budget).
    caustic = mnt.nodes.new("ShaderNodeTexVoronoi"); caustic.voronoi_dimensions = "3D"; caustic.feature = "DISTANCE_TO_EDGE"
    caustic.inputs["Scale"].default_value = 1.6
    coords = mnt.nodes.new("ShaderNodeTexCoord")
    drift = mnt.nodes.new("ShaderNodeMapping")
    mnt.links.new(coords.outputs["Object"], drift.inputs["Vector"])
    mnt.links.new(drift.outputs["Vector"], caustic.inputs["Vector"])
    linear_keys(drift.inputs["Location"], "default_value", (0.0, 0.0, 0.0), (0.15 * _frames / _fps, 0.1 * _frames / _fps, 0.4 * _frames / _fps))
    edge = mnt.nodes.new("ShaderNodeMath"); edge.operation = "LESS_THAN"; edge.inputs[1].default_value = 0.05
    mnt.links.new(caustic.outputs["Distance"], edge.inputs[0])
    glow = mnt.nodes.new("ShaderNodeMix"); glow.data_type = "RGBA"; glow.blend_type = "ADD"
    glow.inputs[7].default_value = (0.35, 0.45, 0.4, 1)
    mnt.links.new(edge.outputs[0], glow.inputs["Factor"])
    mnt.links.new(ramp.outputs["Color"], glow.inputs[6])
    mnt.links.new(glow.outputs[2], b.inputs["Base Color"])
    floor.data.materials.append(m)
    # swaying seaweed and coral
    weed = template(cone("seaweed", (0, 0, 0), (0.07, 0.04, 1.6), random_tint("seaweed", "#2f8f5b", "#6cc47a"), verts=4))
    # seaweed starts behind the actors (y > 2.5) so it frames them instead of hiding them
    weed_bed = plane("weed_bed", (0, 14, 0.01), (50, 23), None)
    scatter_on(weed_bed, weed, 0.35, (0.5, 1.4), sway=0.35, sway_speed=0.4, seed=11, keep_surface=False)
    side_beds = [plane(f"weed_side_{i}", (x, 0, 0.01), (14, 10), None) for i, x in enumerate((-12, 12))]
    for bed in side_beds:
        scatter_on(bed, weed, 0.3, (0.5, 1.2), sway=0.35, sway_speed=0.4, seed=12, keep_surface=False)
    coral_m = random_tint("coral", "#ff6f91", "#ffc75f")
    for x, y in scatter_xy(14, (-14, 14), (1, 16)):
        for k in range(3):
            c = cone("coral", (x + _rng.uniform(-0.3, 0.3), y + _rng.uniform(-0.3, 0.3), 0.35), (0.12, 0.12, 0.8), coral_m)
            c.rotation_euler = (_rng.uniform(-0.4, 0.4), _rng.uniform(-0.4, 0.4), 0)
    for x, y in scatter_xy(6, (-12, 12), (0, 10)):
        rock(x, y, 0.7, color="#6b7f8c")
    # rising bubbles
    # opaque, glossy bubbles: see-through ones cost ~20% of the frame time for little visible gain
    bubble = template(sphere("bubble", (0, 0, 0), (0.06, 0.06, 0.06), material("bubble", "#e8f9ff", rough=0.05, emission="#bfefff", strength=0.4), segments=8), base_at_zero=False)
    drifting("bubbles", bubble, 120, (-8, -1.5, 0), (8, 14, 8), (0, 0, 0.8), wobble=0.4, seed=5)
    # light shafts from the surface
    for x in (-4, 1.5, 6):
        bpy.ops.object.light_add(type="SPOT", location=(x, 4, 12))
        spot = bpy.context.object
        spot.data.energy = 900
        spot.data.spot_size = math.radians(18)
        spot.data.color = srgb("#c8f4ff")[:3]
        spot.rotation_euler = (math.radians(8), math.radians(-x * 1.5), 0)


def sky(tod):
    world_sky(tod)
    lights(tod)
    cloud_m = material("cloud", "#ffffff", rough=1.0)
    # the actors stand on a big flat-topped cloud
    stage = stage_disc("#ffffff", "#eef3ff", radius=4.5)
    stage.data.materials.clear()
    stage.data.materials.append(cloud_m)
    for a in range(10):
        ang = a / 10 * math.tau
        sphere("stage_puff", (math.cos(ang) * 4.2, 0.5 + math.sin(ang) * 3.2, -0.35), (1.1, 1.0, 0.7), cloud_m, segments=14)
    # a sea of clouds far below, so nothing under the stage is empty
    cloud_sea = plane("cloud_sea", (0, 30, -9), (300, 200), varied("cloud_sea", "#e9f0ff", "#ffffff", scale=0.08, rough=1.0), subdivisions=6)
    displace(cloud_sea, 3.0, 4.0)
    for x, y in scatter_xy(18, (-40, 40), (5, 90), keep_clear=False):
        cloud(x, y, -7.5, _rng.uniform(2.5, 4.5), cloud_m)
    drifting_clouds(10, (-4, 8), (8, 70), 0.8)
    # wind streaks rushing past
    streak = template(cube("streak", (0, 0, 0), (1.6, 0.02, 0.02), emissive("streak", "#ffffff", 1.2)), base_at_zero=False)
    drifting("wind", streak, 40, (-20, 2, -2), (20, 20, 10), (6, 0, 0), seed=9)


def desert(tod):
    world_sky(tod)
    lights(tod, sun_color="#ffe2b0" if tod == "day" else None, sun_strength=LIGHT[tod][2] * 1.15)
    if _blocky:
        voxel_ground("#e8c77d", "#c9a35a")
    else:
        g = plane("sand", (0, 0, 0), (80, 80), varied("sand", "#e3bf74", "#f2d79b", scale=0.25))
        dunes = plane("dunes", (0, 40, -0.4), (160, 50), varied("dunes", "#d8ad5c", "#f0cf8a", scale=0.12), subdivisions=6)
        displace(dunes, 6.0, 7.0)
    cactus_m = material("cactus", "#4f9d5a", rough=0.6)
    for x, y in scatter_xy(8, (-18, 18), (3, 22)):
        h = _rng.uniform(1.4, 2.6)
        cylinder("cactus", (x, y, h / 2), (0.28, 0.28, h), cactus_m)
        sphere("cactus_top", (x, y, h), (0.28, 0.28, 0.28), cactus_m)
        for side in (-1, 1):
            if _rng.random() < 0.7:
                arm_h = h * _rng.uniform(0.4, 0.6)
                cylinder("cactus_arm", (x + side * 0.45, y, arm_h + 0.3), (0.17, 0.17, 0.7), cactus_m)
    for x, y in scatter_xy(10, (-14, 14), (-3, 14)):
        rock(x, y, 0.6, color="#b5835a", sandy=True)


def snow(tod):
    world_sky(tod)
    lights(tod, sun_color="#eef6ff" if tod == "day" else None)
    if _blocky:
        voxel_ground("#f4f8ff", "#cfd9e6")
    else:
        g = plane("snow", (0, 0, 0), (80, 80), varied("snow", "#e6eef8", "#ffffff", scale=0.3, rough=0.6))
        hills = plane("snow_hills", (0, 45, -0.5), (160, 50), varied("snow_hills", "#dde7f3", "#ffffff", scale=0.12), subdivisions=6)
        displace(hills, 7.0, 7.0)
    for x, y in scatter_xy(14, (-20, 20), (4, 28)):
        tree(x, y, kind="pine", snow=True)
    flake = template(ico("flake", (0, 0, 0), (0.035, 0.035, 0.035), emissive("flake", "#ffffff", 1.5), subdivisions=1), base_at_zero=False)
    drifting("snowfall", flake, 900, (-10, -1.5, 0), (10, 16, 9), (0.2, 0, -1.0), wobble=0.6, seed=4)


def cave(tod):
    world_flat("#05070c", 0.2)
    shell = ico("cave_shell", (0, 6, 0), (22, 26, 11), varied("cave_rock", "#3a3340", "#5a4f63", scale=0.8), subdivisions=3)
    displace(shell, 1.8, 1.5)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.flip_normals()
    bpy.ops.object.mode_set(mode="OBJECT")
    plane("cave_floor", (0, 0, 0), (60, 60), varied("cave_floor", "#4a4250", "#635a6b", scale=0.5))
    stone_m = random_tint("stalagmite", "#5a4f63", "#7a6e85")
    for x, y in scatter_xy(14, (-14, 14), (2, 22)):
        h = _rng.uniform(1.0, 3.2)
        cone("stalagmite", (x, y, h / 2), (0.4, 0.4, h), stone_m)
    for x, y in scatter_xy(14, (-14, 14), (-2, 22), keep_clear=False):
        h = _rng.uniform(1.0, 2.5)
        s = cone("stalactite", (x, y, 9 - h / 2), (0.35, 0.35, h), stone_m)
        s.rotation_euler = (math.pi, 0, 0)
    crystal_m = emissive("crystal", "#5ef0ff", 4.0)
    for x, y in scatter_xy(7, (-9, 9), (1, 10)):
        for k in range(3):
            c = cone("crystal", (x + _rng.uniform(-0.3, 0.3), y, 0.35), (0.12, 0.12, 0.8), crystal_m, verts=6)
            c.rotation_euler = (_rng.uniform(-0.5, 0.5), _rng.uniform(-0.5, 0.5), 0)
        bpy.ops.object.light_add(type="POINT", location=(x, y, 1.0))
        p = bpy.context.object
        p.data.energy = 220
        p.data.color = srgb("#5ef0ff")[:3]
    bpy.ops.object.light_add(type="AREA", location=(0, -6, 4))
    key = bpy.context.object
    key.data.energy = 600
    key.data.size = 6
    key.data.color = srgb("#ffd6a0")[:3]
    key.rotation_euler = (math.radians(65), 0, 0)
    dust = template(ico("dust", (0, 0, 0), (0.02, 0.02, 0.02), emissive("dust", "#ffe9c4", 0.8), subdivisions=1), base_at_zero=False)
    drifting("dust", dust, 60, (-8, -1.5, 0.3), (8, 12, 5), (0.05, 0, 0.05), wobble=1.0, seed=8)


def indoor_room(tod):
    world_flat("#4a4a58", 0.6)
    floor_m = varied("floor", "#a8744a", "#c48b5a", scale=2.5, rough=0.5)
    wall_m = material("wall", "#f2e6d0", rough=0.9)
    plane("floor", (0, 2, 0), (20, 16), floor_m)
    back = plane("back_wall", (0, 9, 4), (20, 8), wall_m)
    back.rotation_euler = (math.radians(90), 0, 0)
    for side in (-1, 1):
        w = plane("side_wall", (side * 9, 2, 4), (16, 8), wall_m)
        w.rotation_euler = (math.radians(90), 0, math.radians(90))
    window_light = "#bfe3ff" if tod != "night" else "#1b2d5a"
    win = plane("window", (-4.5, 8.95, 4.2), (3.0, 2.2), emissive("window", window_light, 3.0 if tod != "night" else 0.6))
    win.rotation_euler = (math.radians(90), 0, 0)
    frame_m = material("frame", "#ffffff", rough=0.5)
    for dz in (-1.15, 1.15):
        cube("frame", (-4.5, 8.9, 4.2 + dz), (3.2, 0.1, 0.12), frame_m)
    cube("frame", (-4.5, 8.9, 4.2), (0.12, 0.1, 2.3), frame_m)
    # table, lamp, bookshelf, rug
    wood = material("wood", "#8b5a3c", rough=0.6)
    cube("table_top", (5, 5.5, 1.5), (2.6, 1.4, 0.12), wood)
    for dx in (-1.1, 1.1):
        for dy in (-0.5, 0.5):
            cube("table_leg", (5 + dx, 5.5 + dy, 0.72), (0.12, 0.12, 1.45), wood)
    cylinder("lamp_base", (5.6, 5.5, 1.7), (0.15, 0.15, 0.3), material("lamp_base", "#333344"))
    lamp = cone("lamp_shade", (5.6, 5.5, 2.2), (0.4, 0.4, 0.5), emissive("lamp", "#ffd9a0", 3.0), verts=16)
    shelf = cube("shelf", (-6.5, 8.4, 2.5), (2.8, 0.6, 5.0), wood)
    book_m = random_tint("books", "#e63946", "#457b9d")
    for row in range(3):
        for i in range(7):
            cube("book", (-7.6 + i * 0.32, 8.2, 1.2 + row * 1.5), (0.26, 0.5, _rng.uniform(0.7, 1.0)), book_m)
    plane("rug", (0, 0.8, 0.01), (6, 4), varied("rug", "#7b2cbf", "#c77dff", scale=4.0))
    bpy.ops.object.light_add(type="AREA", location=(-4.5, 8, 4.2))
    sun_in = bpy.context.object
    sun_in.data.energy = 900 if tod != "night" else 120
    sun_in.data.size = 3
    sun_in.data.color = srgb(window_light if tod != "night" else "#7aa2ff")[:3]
    sun_in.rotation_euler = (math.radians(-80), 0, 0)
    bpy.ops.object.light_add(type="POINT", location=(5.6, 5.5, 2.4))
    bulb = bpy.context.object
    bulb.data.energy = 300
    bulb.data.color = srgb("#ffd9a0")[:3]
    bpy.ops.object.light_add(type="AREA", location=(0, -6, 5))
    fill = bpy.context.object
    fill.data.energy = 250
    fill.data.size = 8
    fill.rotation_euler = (math.radians(60), 0, 0)
    bpy.ops.object.light_add(type="AREA", location=(0, 2, 7.8))
    ceiling = bpy.context.object
    ceiling.data.energy = 700 if tod != "night" else 450
    ceiling.data.size = 10
    ceiling.data.color = srgb("#fff1dc")[:3]


def space(tod):
    world_sky("night", tint="#030414")
    bpy.ops.object.light_add(type="SUN", location=(4, -6, 10))
    sun = bpy.context.object
    sun.data.energy = 3.0
    sun.data.angle = math.radians(2)
    sun.rotation_euler = (math.radians(50), 0, math.radians(40))
    moon = plane("moon_ground", (0, 0, 0), (80, 80), varied("moon", "#8a8d96", "#b9bcc4", scale=0.8, rough=0.95), subdivisions=5)
    crater_m = material("crater", "#6f727b", rough=0.95)
    for x, y in scatter_xy(12, (-14, 14), (-4, 20)):
        r = _rng.uniform(0.6, 1.8)
        c = cylinder("crater", (x, y, 0.0), (r, r, 0.08), crater_m, verts=24)
    planet = sphere("planet", (-16, 80, 20), (7, 7, 7), varied("planet", "#3a7bd5", "#7fd3ff", scale=1.2), segments=48)
    ring = cylinder("ring", (-16, 80, 20), (12, 12, 0.05), material("ring", "#e9c46a", rough=0.5, alpha=0.6), verts=64)
    ring.rotation_euler = (math.radians(70), math.radians(15), 0)
    bpy.ops.object.light_add(type="AREA", location=(-4, -7, 5))
    fill = bpy.context.object
    fill.data.energy = 200
    fill.data.size = 8
    fill.data.color = srgb("#9db4ff")[:3]
    fill.rotation_euler = (math.radians(55), 0, math.radians(-30))


def fireflies():
    fly = template(ico("firefly", (0, 0, 0), (0.04, 0.04, 0.04), emissive("firefly", "#fff3a0", 8.0), subdivisions=1), base_at_zero=False)
    drifting("fireflies", fly, 60, (-9, -3, 0.3), (9, 14, 3), (0.15, 0.1, 0.05), wobble=1.2, seed=6)


SETTINGS = {
    "meadow": meadow,
    "forest": forest,
    "riverbank": riverbank,
    "lake": lake,
    "ocean": ocean,
    "beach": beach,
    "underwater": underwater,
    "sky": sky,
    "desert": desert,
    "snow": snow,
    "cave": cave,
    "indoor-room": indoor_room,
    "space": space,
}

# sets that ignore time of day (they have their own lighting)
INDOOR_LIKE = {"underwater", "cave", "indoor-room", "space"}

# what old scene specs (no `setting`) get, so earlier jobs still render
DEFAULT_BY_STYLE = {"minecraft": "meadow", "roblox": "meadow", "animal": "meadow", "human": "meadow"}


def build(setting, time_of_day, style, frames, fps, seed):
    """Builds the whole set into the current scene. Raises on an unknown setting."""
    global _scene, _frames, _fps, _blocky, _rng
    _scene = bpy.context.scene
    _frames, _fps = max(1, frames), fps
    _blocky = style == "minecraft"
    _rng = random.Random(f"{seed}:{setting}")
    setting = setting or DEFAULT_BY_STYLE.get(style, "meadow")
    if setting not in SETTINGS:
        raise ValueError(f"unknown setting {setting!r}; known: {', '.join(SETTINGS)}")
    tod = time_of_day if time_of_day in LIGHT else "day"
    if setting in INDOOR_LIKE:
        tod = "night" if (setting == "indoor-room" and time_of_day == "night") else "day"
    edit = bpy.context.preferences.edit
    previous = edit.keyframe_new_interpolation_type
    edit.keyframe_new_interpolation_type = "LINEAR"  # set motion (waves, clouds) runs at constant speed
    try:
        SETTINGS[setting](tod)
    finally:
        edit.keyframe_new_interpolation_type = previous
    return setting
