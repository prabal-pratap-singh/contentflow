"""
Stylised cartoon sets for render_scene.py.

    import sets
    sets.build(setting="riverbank", time_of_day="day", style="cartoon", frames=240, fps=30, seed="s1")

Every set keeps a flat, clear "stage" around the origin at z = 0, where the actors stand,
and puts props outside the camera's view of the stage. The camera looks from y = -10
towards +y, so the visible ground runs from about y = -6 into the distance.

The names in SETTINGS must match src/policies/sceneSettings.ts (the smoke test renders
every name in that file, so a mismatch fails there).

Trees, palms, cacti, rocks, bushes and mushrooms come from assets/props/nature.blend, buildings
and cars from city.blend, furniture and park pieces from furniture.blend (see build_props.py).
Everything else is primitives, procedural materials and a few geometry-node scatters, so
every frame stays cheap enough for the render budget.

The video's style changes every set: cartoon is as above; roblox builds the world from smooth
plastic blocks on a studded plate; minecraft builds everything from pixelated cubes (the basic
shape helpers below return cubes, and ready-made pieces are turned into voxels).
"""
import math
import os
import random

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

# ---------------------------------------------------------------------------
# palette + small helpers
# ---------------------------------------------------------------------------

_scene = None
_frames = 1
_fps = 30
_style = "cartoon"
_blocky = False  # roblox and minecraft: block trees, buildings and ground
_rng = random.Random(0)


def srgb(hex_color):
    """'#7cc36b' → linear RGBA, so colours look the same as in a colour picker."""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return (r ** 2.2, g ** 2.2, b ** 2.2, 1.0)


def styled(m):
    """Gives a material the surface of the video's style: pixels (minecraft) or plastic (roblox)."""
    if _style == "cartoon":
        return m
    nt = m.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if not bsdf:
        return m
    if _style == "roblox":
        rough = bsdf.inputs["Roughness"]
        rough.default_value = min(rough.default_value, 0.38)
        return m
    # every 1/8 m pixel gets its own shade; measured from the object, so they move along with it
    base = bsdf.inputs["Base Color"]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    info = nt.nodes.new("ShaderNodeObjectInfo")
    place = nt.nodes.new("ShaderNodeVectorMath"); place.operation = "SUBTRACT"
    nt.links.new(geo.outputs["Position"], place.inputs[0])
    nt.links.new(info.outputs["Location"], place.inputs[1])
    shift = nt.nodes.new("ShaderNodeVectorMath"); shift.operation = "ADD"
    shift.inputs[1].default_value = (0.0137, 0.0137, 0.0137)  # keeps faces off the pixels' borders
    nt.links.new(place.outputs[0], shift.inputs[0])
    snap = nt.nodes.new("ShaderNodeVectorMath"); snap.operation = "SNAP"
    snap.inputs[1].default_value = (0.125, 0.125, 0.125)
    nt.links.new(shift.outputs[0], snap.inputs[0])
    dice = nt.nodes.new("ShaderNodeTexWhiteNoise")
    nt.links.new(snap.outputs[0], dice.inputs["Vector"])
    level = nt.nodes.new("ShaderNodeMapRange")
    level.inputs["To Min"].default_value, level.inputs["To Max"].default_value = 0.8, 1.08
    nt.links.new(dice.outputs["Value"], level.inputs["Value"])
    mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    if base.is_linked:
        nt.links.new(base.links[0].from_socket, mix.inputs[6])
    else:
        mix.inputs[6].default_value = base.default_value
    nt.links.new(level.outputs[0], mix.inputs[7])
    nt.links.new(mix.outputs[2], base)
    return m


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
    return styled(m)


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
    return styled(m)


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


def doubled(scale):
    """Round shapes have radius 1, cubes are 1 wide."""
    return tuple(2 * s for s in scale)


def sphere(name, loc, scale, mat, segments=16):
    if _style == "minecraft":
        return cube(name, loc, doubled(scale), mat)
    return obj(bpy.ops.mesh.primitive_uv_sphere_add, name, loc, scale, mat, segments=segments, ring_count=max(6, segments // 2), radius=1)


def ico(name, loc, scale, mat, subdivisions=2):
    if _style == "minecraft":
        return cube(name, loc, doubled(scale), mat)
    return obj(bpy.ops.mesh.primitive_ico_sphere_add, name, loc, scale, mat, subdivisions=subdivisions, radius=1)


def boxes_mesh(name, boxes):
    """One mesh made of boxes, each (centre, size)."""
    verts, faces = [], []
    for (cx, cy, cz), (sx, sy, sz) in boxes:
        k = len(verts)
        verts += [(cx + sx * dx / 2, cy + sy * dy / 2, cz + sz * dz / 2) for dx in (-1, 1) for dy in (-1, 1) for dz in (-1, 1)]
        faces += [tuple(k + i for i in f) for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    return mesh


def boxes(name, parts, mat, loc=(0, 0, 0)):
    """Several boxes as one object, which is much cheaper than one object each."""
    mesh = boxes_mesh(name, parts)
    o = bpy.data.objects.new(name, mesh)
    _scene.collection.objects.link(o)
    o.location = loc
    if mat:
        mesh.materials.append(mat)
    bpy.context.view_layer.objects.active = o
    return o


def cone(name, loc, scale, mat, verts=12, depth=1):
    if _style == "minecraft":  # three steps
        o = boxes(name, [((0, 0, (i - 1) * depth / 3), (w, w, depth / 3)) for i, w in enumerate((1.7, 1.1, 0.5))], mat, loc)
        o.scale = scale
        return o
    return obj(bpy.ops.mesh.primitive_cone_add, name, loc, scale, mat, vertices=verts, radius1=1, radius2=0, depth=depth)


def cylinder(name, loc, scale, mat, verts=12):
    if _style == "minecraft":
        return cube(name, loc, (2 * scale[0], 2 * scale[1], scale[2]), mat)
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


CITY_FILE = os.path.join(os.path.dirname(PROPS_FILE), "city.blend")
FURNITURE_FILE = os.path.join(os.path.dirname(PROPS_FILE), "furniture.blend")


def load_props():
    """Loads the scenery meshes once per scene."""
    if "Rock_Medium_1" in bpy.data.meshes:
        return
    with bpy.data.libraries.load(PROPS_FILE) as (src, dst):
        dst.meshes = src.meshes
        dst.materials = ["Rocks_Desert"]


def voxel_mesh(mesh, cell):
    """A copy of a mesh built from cubes of about `cell` (in the mesh's own units). Each side of
    a cube takes its material and a single point of its texture from the nearest original face."""
    name = f"px_{mesh.name}_{cell:.3f}"
    if name in bpy.data.meshes:
        return bpy.data.meshes[name]
    co = [v.co for v in mesh.vertices]
    mesh.calc_loop_triangles()
    tris = mesh.loop_triangles
    tree = BVHTree.FromPolygons(co, [t.vertices for t in tris])
    lo, hi = ([f(c[k] for c in co) for k in range(3)] for f in (min, max))
    count = [max(1, round((hi[k] - lo[k]) / cell)) for k in range(3)]
    step = [max((hi[k] - lo[k]) / count[k], cell * 0.2) for k in range(3)]
    reach = max(step) * 0.6
    filled = {}
    for i in range(count[0]):
        for j in range(count[1]):
            for k in range(count[2]):
                centre = Vector((lo[0] + (i + 0.5) * step[0], lo[1] + (j + 0.5) * step[1], lo[2] + (k + 0.5) * step[2]))
                hit = tree.find_nearest(centre, reach * 1.5)
                if hit[0] is not None and all(abs(hit[0][a] - centre[a]) <= step[a] * 0.55 for a in range(3)):
                    filled[i, j, k] = True
    uv_in = mesh.uv_layers.active.data if mesh.uv_layers.active else None
    verts, faces, looks, uvs, index = [], [], [], [], {}
    corners = {  # the corners of each side, outwards
        (1, 0, 0): ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)), (-1, 0, 0): ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)),
        (0, 1, 0): ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)), (0, -1, 0): ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)),
        (0, 0, 1): ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)), (0, 0, -1): ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)),
    }
    for cell_at in filled:
        for side, ring in corners.items():
            if tuple(a + b for a, b in zip(cell_at, side)) in filled:
                continue
            face = []
            for c in ring:
                at = tuple(a + b for a, b in zip(cell_at, c))
                if at not in index:
                    index[at] = len(verts)
                    verts.append([lo[k] + at[k] * step[k] for k in range(3)])
                face.append(index[at])
            middle = Vector([lo[k] + (cell_at[k] + 0.5 + side[k] * 0.5) * step[k] for k in range(3)])
            where, _, tri, _ = tree.find_nearest(middle)
            t = tris[tri]
            faces.append(face)
            looks.append(t.material_index)
            if uv_in:
                a, b, c = (co[v] for v in t.vertices)
                w = barycentric(where, a, b, c)
                uvs.append(sum((uv_in[l].uv * w[n] for n, l in enumerate(t.loops)), Vector((0, 0))))
    new = bpy.data.meshes.new(name)
    new.from_pydata(verts, [], faces)
    for m in mesh.materials:
        new.materials.append(m)
    new.polygons.foreach_set("material_index", looks)
    if uv_in:
        layer = new.uv_layers.new()
        for p, uv in zip(new.polygons, uvs):
            for l in p.loop_indices:
                layer.data[l].uv = uv
    new.update()
    return new


def barycentric(p, a, b, c):
    """How much of each corner of a triangle there is at a point in it."""
    u, v, w = b - a, c - a, p - a
    uu, uv, vv, wu, wv = u.dot(u), u.dot(v), v.dot(v), w.dot(u), w.dot(v)
    d = uu * vv - uv * uv
    if abs(d) < 1e-12:
        return (1.0, 0.0, 0.0)
    s, t = (vv * wu - uv * wv) / d, (uu * wv - uv * wu) / d
    return (1 - s - t, s, t)


def pixelate(o, scale):
    """Turns a placed piece into voxels when the style asks for it. `scale` is its final scale."""
    if _style != "minecraft":
        return
    size = max(hi - lo for lo, hi in ((min(c[k] for c in o.bound_box), max(c[k] for c in o.bound_box)) for k in range(3))) * scale
    cell = min(0.2, max(0.06, size / 16))
    looks = [(s.link, s.material) for s in o.material_slots]
    o.data = voxel_mesh(o.data, cell / scale)
    for slot, (link, mat) in zip(o.material_slots, looks):
        if link == "OBJECT":
            slot.link = "OBJECT"
            slot.material = mat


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
    o.visible_shadow = mesh.name.startswith(("Rock", "Mushroom", "Cactus"))
    if mat:
        for slot in o.material_slots:
            slot.link = "OBJECT"
            slot.material = mat(mesh.materials[slot.slot_index]) if callable(mat) else mat
    if _style == "minecraft":
        o.rotation_euler.z = 0  # cubes stay in line with the world
        pixelate(o, height / top)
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
    area.data.use_shadow = False  # too faint next to the sun's to see, but 14% of the render time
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


def block_ground(top, side, extent=(-12, 12, -6, 22), raised=0.18, hills=True):
    """The ground of the blocky styles: 1 m tiles (minecraft) or a studded plastic plate (roblox),
    with a few raised blocks away from the stage and stepped hills on the horizon. `extent` is
    where it's detailed: x from, x to, y from, y to."""
    top_m = material("ground_top", top, rough=0.9)
    side_m = material("ground_side", side, rough=0.9)
    x0, x1, y0, y1 = extent
    steps, sides, studs = [], [], []
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            up = away_from_stage(x, y) and _rng.random() < raised
            if up:
                (steps if _rng.random() > 0.3 else sides).append(((x, y, 0.5 if _style == "minecraft" else 0.25), (1, 1, 1 if _style == "minecraft" else 0.5)))
            if _style == "roblox":
                studs.append((x, y, 0.5 if up else 0.0))
    for name, parts, mat in (("raised", steps, top_m), ("raised_side", sides, side_m)):
        if parts:
            boxes(name, parts, mat)
    deep = y1 - y0 + 1
    cube("ground", ((x0 + x1) / 2, (y0 + y1) / 2, -0.5), (x1 - x0 + 1, deep, 1), top_m)
    # big plane under the tiles so the horizon isn't empty
    plane("far_ground", (0, 0 if y1 > 20 else y0 - 95, -0.02), (200, 200), top_m)
    if studs:
        place_studs(studs, top_m)
    if hills and y1 > 20:
        block_hills(top)


def place_studs(tiles, mat, radius=0.13, height=0.05):
    """Roblox studs, four on each 1 m tile, all in one mesh."""
    sides = 12
    points = [(x + dx, y + dy, z) for x, y, z in tiles for dx in (-0.25, 0.25) for dy in (-0.25, 0.25)]
    verts, faces = [], []
    ring = [(math.cos(math.tau * i / sides) * radius, math.sin(math.tau * i / sides) * radius) for i in range(sides)]
    for x, y, z in points:
        k = len(verts)
        verts += [(x + a, y + b, z) for a, b in ring] + [(x + a, y + b, z + height) for a, b in ring]
        faces += [(k + i, k + (i + 1) % sides, k + sides + (i + 1) % sides, k + sides + i) for i in range(sides)]
        faces.append(tuple(k + sides + i for i in range(sides)))
    mesh = bpy.data.meshes.new("studs")
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(mat)
    o = bpy.data.objects.new("studs", mesh)
    _scene.collection.objects.link(o)
    return o


def block_hills(color, y=42, height=5, color_b=None):
    """Stepped hills along the horizon."""
    near = []
    for x in range(-48, 49, 4):
        h = round(height * (0.45 + 0.4 * math.sin(x * 0.13 + _rng.random()) + 0.35 * _rng.random()))
        for i in range(max(1, h)):
            near.append(((x, y + i * 2.5, i + 0.5), (4, 14, 1)))
    boxes("hills", near, material("hills", color_b or color, rough=0.9))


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


def block_tree(x, y, kind, s, snow):
    trunk_m = material("trunk", "#7a4e2d", rough=0.9)
    shades = {"round": ("#3f8f3a", "#4aa34a", "#5bb04a"), "pine": ("#2f6f3f", "#357a46"), "palm": ("#4fa83d", "#63b84a")}[kind]
    leaf_m = material("leaves", _rng.choice(shades), rough=0.9)
    trunk_h = {"round": 2.2, "pine": 1.2, "palm": 4.0}[kind] * s
    w = (0.36 if kind == "palm" else 0.5) * s
    (cube if _style == "minecraft" else lambda n, l, c, m: cylinder(n, l, (c[0] / 2, c[1] / 2, c[2]), m))(
        "trunk", (x, y, trunk_h / 2), (w, w, trunk_h), trunk_m)
    if kind == "round":
        tiers = [(0, 2.4, 1.2), (1.2, 1.5, 0.7)]
    elif kind == "pine":
        tiers = [(0, 2.4, 0.8), (0.8, 1.8, 0.8), (1.6, 1.2, 0.8), (2.4, 0.6, 0.7)]
    else:  # palm leaves: a cross that hangs down at the ends
        tiers = []
        leaves = [((0, 0, 0.1 * s), (0.6 * s, 0.6 * s, 0.25 * s))]
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for d, drop, long in ((0.75, 0.1, 1.0), (1.5, -0.12, 0.7)):
                leaves.append(((dx * d * s, dy * d * s, drop * s), ((long if dx else 0.45) * s, (long if dy else 0.45) * s, 0.2 * s)))
        boxes("leaves", leaves, leaf_m, (x, y, trunk_h))
    if tiers:
        o = boxes("leaves", [((0, 0, (z + h / 2) * s), (wide * s, wide * s, h * s)) for z, wide, h in tiers], leaf_m, (x, y, trunk_h))
        if _style == "roblox":
            bevel = o.modifiers.new("bevel", "BEVEL")
            bevel.width, bevel.segments = 0.12 * s, 2
        if snow:  # a white layer on every step
            boxes("leaves_snow", [((0, 0, (z + h + 0.04) * s), ((wide + 0.05) * s, (wide + 0.05) * s, 0.16 * s)) for z, wide, h in tiers],
                  material("leaves_snow", "#f4f8ff", rough=0.9), (x, y, trunk_h))


def block_flowers(count=26, x_range=(-9, 9), y_range=(-4, 12)):
    """Small flowers standing in the tiles of the blocky styles."""
    stem_m = material("stem", "#3f8f3a", rough=0.9)
    spots = [(round(x) + 0.5, round(y) + 0.5) for x, y in scatter_xy(count, x_range, y_range)]
    boxes("stems", [((x, y, 0.14), (0.05, 0.05, 0.28)) for x, y in spots], stem_m)
    for i, color in enumerate(("#ff5d8f", "#ffd23f", "#f4f4ff")):
        heads = [((x, y, 0.33), (0.17, 0.17, 0.14)) for x, y in spots[i::3]]
        if heads:
            boxes("petals", heads, material("petals", color, rough=0.9))


def tree(x, y, kind="round", scale=1.0, snow=False):
    """`kind` is round, pine or palm."""
    s = scale * _rng.uniform(0.8, 1.25)
    if _blocky:
        block_tree(x, y, kind, s, snow)
        return
    if kind == "palm":
        prop([f"Palm_{i}" for i in range(1, 5)], x, y, 4.2 * s)  # Palm_5 is a low bush
        return
    # CommonTree_4 is nearly bare and looks out of place
    names = [f"Pine_{i}" for i in range(1, 6)] if kind == "pine" else [f"CommonTree_{i}" for i in (1, 2, 3, 5)]
    prop(names, x, y, 5.5 * s, mat=snowy if snow else None)


def bush(x, y, scale=1.0):
    prop(["Bush_Common_Flowers"], x, y, 1.1 * scale * _rng.uniform(0.7, 1.3))


def rock(x, y, scale=1.0, color="#8d8f96", sandy=False):
    s = scale * _rng.uniform(0.6, 1.4)
    if _blocky:
        boxes("rock", [((0, 0, 0.35 * s), (1.0 * s, 0.85 * s, 0.7 * s)), ((-0.55 * s, 0.1 * s, 0.2 * s), (0.5 * s, 0.6 * s, 0.4 * s))],
              material("rock", color, rough=0.9), (x, y, 0))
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
    if _blocky:  # almost flat, so it fits the straight edges around it
        waves, choppy = waves * 0.3, 0.0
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
    if _style == "roblox":
        place_studs([(x, y, height) for x in range(-4, 5) for y in range(-2, 4) if (x / radius) ** 2 + ((y - 0.5) / radius / 0.75) ** 2 < 0.8],
                    material("stage_studs", color_b))
    d = cylinder("stage", (0, 0.5, height - 0.4), (radius, radius * 0.75, 0.8), varied("stage", color_a, color_b), verts=32)
    return d


# ---------------------------------------------------------------------------
# the sets
# ---------------------------------------------------------------------------

def meadow(tod):
    world_sky(tod)
    lights(tod)
    if _blocky:
        block_ground("#5fae3b", "#7a5230")
        block_flowers()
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
        block_ground("#4f8f34", "#6b4a2b", hills=False)
        block_flowers(12)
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
        block_ground("#5fae3b", "#7a5230", extent=(-12, 12, -6, 3))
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
        block_ground("#5fae3b", "#7a5230", extent=(-12, 12, -6, 3))
    else:
        g = ground("#5aa83f", "#86c95a")
        grass(density=45, patch=((0, -0.5, 0.005), (36, 11)))
    water("lake", (0, 22, 0.05), (90, 36), waves=0.18, choppy=0.4, resolution=7)
    if _blocky:
        block_hills("#4f8f34", y=46, height=9)
    else:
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
    if _blocky:
        block_ground("#f0dfae", "#dcc68c", extent=(-14, 14, -6, 8), raised=0.03)
    else:
        sand = plane("sand", (0, -2, 0), (80, 22), varied("sand", "#ecd9a0", "#f8ecc6", scale=0.6))
    water("sea", (0, 30, -0.05), (120, 50), waves=0.35, choppy=0.8, resolution=7)
    foam = plane("foam", (0, 8.6, 0.01), (80, 0.8), material("foam", "#ffffff", rough=0.4, alpha=0.7))
    linear_keys(foam, "location", 8.6, 9.2, index=1)
    # the first two stand inside the 9:16 crop, behind the actors
    for x, y in ((-2.7, 7.4), (3.3, 6.4), (-6.5, 5), (7, 7), (-11, 8), (12, 8.5)):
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
    caustic.inputs["Scale"].default_value = 1.1
    coords = mnt.nodes.new("ShaderNodeNewGeometry")  # world units: the floor's own are 80 m long
    drift = mnt.nodes.new("ShaderNodeMapping")
    mnt.links.new(coords.outputs["Position"], drift.inputs["Vector"])
    mnt.links.new(drift.outputs["Vector"], caustic.inputs["Vector"])
    linear_keys(drift.inputs["Location"], "default_value", (0.0, 0.0, 0.0), (0.15 * _frames / _fps, 0.1 * _frames / _fps, 0.4 * _frames / _fps))
    edge = mnt.nodes.new("ShaderNodeMapRange"); edge.interpolation_type = "SMOOTHERSTEP"  # soft-edged light
    for name, value in (("From Min", 0.0), ("From Max", 0.22), ("To Min", 0.55), ("To Max", 0.0)):
        edge.inputs[name].default_value = value
    mnt.links.new(caustic.outputs["Distance"], edge.inputs["Value"])
    glow = mnt.nodes.new("ShaderNodeMix"); glow.data_type = "RGBA"; glow.blend_type = "ADD"
    glow.inputs[7].default_value = (0.35, 0.45, 0.4, 1)
    mnt.links.new(edge.outputs[0], glow.inputs["Factor"])
    mnt.links.new(ramp.outputs["Color"], glow.inputs[6])
    mnt.links.new(glow.outputs[2], b.inputs["Base Color"])
    floor.data.materials.append(m)
    if _blocky:
        sand_m = material("sand_block", "#dcc890", rough=0.9)
        raised = [((round(x), round(y), 0.2), (1, 1, 0.4)) for x, y in scatter_xy(40, (-14, 14), (0, 20))]
        boxes("sand_blocks", raised, sand_m)
        if _style == "roblox":
            place_studs([(x, y, 0.4) for (x, y, _), _ in raised], sand_m)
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
        block_ground("#e8c77d", "#c9a35a", raised=0.08)
    else:
        g = plane("sand", (0, 0, 0), (80, 80), varied("sand", "#e3bf74", "#f2d79b", scale=0.25))
        dunes = plane("dunes", (0, 40, -0.4), (160, 50), varied("dunes", "#d8ad5c", "#f0cf8a", scale=0.12), subdivisions=6)
        displace(dunes, 6.0, 7.0)
    cactus_m = material("cactus", "#4f9d5a", rough=0.6)
    for x, y in scatter_xy(12, (-14, 14), (3, 20)):
        h = _rng.uniform(1.4, 2.6)
        if not _blocky:
            prop([f"Cactus_{i}" for i in range(1, 8)], x, y, h)
            continue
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
        block_ground("#f4f8ff", "#cfd9e6", raised=0.12)
    else:
        g = plane("snow", (0, 0, 0), (80, 80), varied("snow", "#e6eef8", "#ffffff", scale=0.3, rough=0.6))
        hills = plane("snow_hills", (0, 45, -0.5), (160, 50), varied("snow_hills", "#dde7f3", "#ffffff", scale=0.12), subdivisions=6)
        displace(hills, 7.0, 7.0)
    for x, y in scatter_xy(14, (-20, 20), (4, 28)):
        tree(x, y, kind="pine", snow=True)
    flake = template(ico("flake", (0, 0, 0), (0.035, 0.035, 0.035), emissive("flake", "#ffffff", 1.5), subdivisions=1), base_at_zero=False)
    drifting("snowfall", flake, 900, (-10, -1.5, 0), (10, 16, 9), (0.2, 0, -1.0), wobble=0.6, seed=4)


def block_cave(color_a, color_b):
    """Uneven walls and a ceiling of big blocks around the stage."""
    parts = ([], [])
    for z in range(0, 12, 2):
        for x in range(-16, 17, 2):
            parts[_rng.random() < 0.4].append(((x, 22 + _rng.uniform(-1.5, 1.5) - z * 0.3, z + 1), (2, 4, 2)))
        for y in range(-8, 24, 2):
            for side in (-1, 1):
                parts[_rng.random() < 0.4].append(((side * (15 + _rng.uniform(-1, 1) - z * 0.35), y, z + 1), (4, 2, 2)))
    for x in range(-16, 17, 2):
        for y in range(-8, 24, 2):
            parts[_rng.random() < 0.4].append(((x, y, 10 + _rng.uniform(-0.8, 0.8)), (2, 2, 2)))
    for group, color in zip(parts, (color_a, color_b)):
        boxes("cave_wall", group, material("cave_wall", color, rough=0.9))


def cave(tod):
    world_flat("#05070c", 0.2)
    if _blocky:
        block_ground("#5a5162", "#4a4250", raised=0.14, hills=False)
        block_cave("#6b6075", "#82768d")
        for x in (-7, 7):  # the walls are far from the crystals' light
            glow(x, 12, 6, 900, "#7fc4e0", radius=1.0)
    else:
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


WALLS = (  # main wall, lighter bricks in it, trim
    ("#d9785f", "#e8957c", "#f6e3c5"), ("#e9b872", "#f3cd92", "#fff3dc"), ("#7fa8c9", "#9cc0dc", "#f1f5f8"),
    ("#8dbb8a", "#a8cfa3", "#f4efd9"), ("#c98fb0", "#dcaac6", "#fbeef4"), ("#e8dcc3", "#f4ebd8", "#b98a62"),
    ("#b5654a", "#c97f63", "#f0dcc0"),
)


def city_prop(name, x, y, z, scale, turn=0.0, recolour=None, file=CITY_FILE):
    """Places a mesh from city.blend. `recolour` maps material names to replacements."""
    if name not in bpy.data.meshes:
        with bpy.data.libraries.load(file) as (src, dst):
            dst.meshes = src.meshes
    mesh = bpy.data.meshes[name]
    o = bpy.data.objects.new(name, mesh)
    _scene.collection.objects.link(o)
    o.location, o.scale, o.rotation_euler.z = (x, y, z), (scale,) * 3, turn
    for slot in o.material_slots:
        new = (recolour or {}).get(slot.material.name)
        if new:
            slot.link = "OBJECT"
            slot.material = new
    return o


def lit_windows(name, cell=(0.7, 3.0, 1.3)):
    """Window glass at night: about half the rooms have the light on."""
    m = material(name, "#1a2438", rough=0.2, emission="#ffcf7a")
    nt = m.node_tree
    coords = nt.nodes.new("ShaderNodeTexCoord")
    where = nt.nodes.new("ShaderNodeObjectInfo")
    room = nt.nodes.new("ShaderNodeVectorMath"); room.operation = "SNAP"
    room.inputs[1].default_value = cell
    nt.links.new(coords.outputs["Object"], room.inputs[0])
    dice = nt.nodes.new("ShaderNodeTexWhiteNoise"); dice.noise_dimensions = "4D"
    nt.links.new(room.outputs[0], dice.inputs["Vector"])
    nt.links.new(where.outputs["Random"], dice.inputs["W"])
    on = nt.nodes.new("ShaderNodeMath"); on.operation = "GREATER_THAN"; on.inputs[1].default_value = 0.45
    nt.links.new(dice.outputs["Value"], on.inputs[0])
    nt.links.new(on.outputs[0], nt.nodes["Principled BSDF"].inputs["Emission Strength"])
    return m


def blocky_building(x, y, width, floors, wall, trim, glass):
    h = floors * 2.6
    cube("building", (x, y + 2.5, h / 2), (width, 5, h), wall)
    cube("roof", (x, y + 2.5, h + 0.15), (width + 0.2, 5.2, 0.3), trim)
    for floor in range(floors):
        for dx in (-width / 3.4, 0, width / 3.4):
            door = floor == 0 and dx == 0
            cube("door" if door else "window", (x + dx, y, floor * 2.6 + (0.95 if door else 1.4)),
                 (0.9, 0.12, 1.9 if door else 1.0), trim if door else _rng.choice(glass))


def blocky_car(x, y, z, facing, body, glass, dark, lamp):
    parts = [
        cube("car", (x, y, z + 0.75), (4.6, 2.0, 0.8), body),
        cube("car_cabin", (x - 0.3 * facing, y, z + 1.45), (2.4, 1.8, 0.7), glass),
        cube("car_roof", (x - 0.3 * facing, y, z + 1.85), (2.5, 1.9, 0.12), body),
    ]
    for dx in (-1.4, 1.4):
        parts.append(cube("wheel", (x + dx, y, z + 0.35), (0.7, 2.1, 0.7), dark))
    for dy in (-0.65, 0.65):
        parts.append(cube("headlight", (x + 2.3 * facing, y + dy, z + 0.8), (0.1, 0.4, 0.25), lamp))
    return parts


def city_street(tod):
    """Pavement (the stage), a two-lane road with traffic, then a row of buildings."""
    night = tod == "night"
    world_sky(tod)
    lights(tod)
    kerb, far_kerb, road_z = 2.8, 9.2, -0.15
    paving = varied("paving", "#b8a88f", "#cfc0a6", scale=0.5)
    # joints between the slabs, as a texture so they cost nothing
    nt = paving.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    slabs = nt.nodes.new("ShaderNodeTexBrick")
    for name, value in (("Scale", 1.0), ("Mortar Size", 0.012), ("Brick Width", 1.4), ("Row Height", 0.7)):
        slabs.inputs[name].default_value = value
    slabs.inputs["Mortar"].default_value = srgb("#8f8270")
    coords = nt.nodes.new("ShaderNodeNewGeometry")
    nt.links.new(coords.outputs["Position"], slabs.inputs["Vector"])
    stone = bsdf.inputs["Base Color"].links[0].from_socket
    nt.links.new(stone, slabs.inputs["Color1"])
    nt.links.new(stone, slabs.inputs["Color2"])
    nt.links.new(slabs.outputs["Color"], bsdf.inputs["Base Color"])
    plane("pavement", (0, kerb - 15, 0), (100, 30), paving)
    plane("far_pavement", (0, far_kerb + 25, 0), (100, 50), paving)
    plane("road", (0, (kerb + far_kerb) / 2, road_z), (100, far_kerb - kerb), varied("asphalt", "#4a4d55", "#575a63", scale=0.8))
    kerb_m = material("kerb", "#dad6cc", rough=0.9)
    cube("kerb", (0, kerb, -0.06), (100, 0.25, 0.16), kerb_m)
    cube("kerb", (0, far_kerb, -0.06), (100, 0.25, 0.16), kerb_m)
    line_m = material("road_line", "#f4f1e6", rough=0.8)
    for i in range(-12, 13):
        plane("road_line", (i * 2.4, (kerb + far_kerb) / 2, road_z + 0.01), (1.3, 0.14), line_m)

    # buildings: a street front, and a few towers far behind it
    glass = lit_windows("city_glass") if night else None
    front_y = 11.8
    if _blocky:
        window = [material("window", "#1a2438" if night else "#9fd0ea", rough=0.2)]
        if night:
            window.append(emissive("window_lit", "#ffcf7a", 1.0))
        x = -24.0
        while x < 24:
            wall, _, trim = _rng.choice(WALLS)
            width = _rng.choice((5, 6))
            blocky_building(x + width / 2, front_y, width - 0.3, _rng.randint(2, 4), material("wall", wall, rough=0.9), material("trim", trim), window)
            x += width
    else:
        looks = []
        for i, (main, bricks, trim) in enumerate(WALLS):
            look = {
                "City_Main": material(f"wall_{i}", main, rough=0.9),
                "City_Bricks": material(f"wall_bricks_{i}", bricks, rough=0.9),
                "City_Light": material(f"wall_trim_{i}", trim, rough=0.8),
            }
            if glass:
                look["City_Glass"] = glass
            looks.append(look)
        size = 2.3  # a door comes out a bit taller than the characters

        def row(names, x, y, end, scale):
            last_name = last_look = None
            while x < end:
                name = _rng.choice([n for n in names if n != last_name])
                look = _rng.choice([k for k in looks if k is not last_look])
                o = city_prop("City_" + name, 0, y, 0, scale, recolour=look)
                left, right = (min(v[0] for v in o.bound_box) * scale, max(v[0] for v in o.bound_box) * scale)
                o.location.x = x - left
                x += right - left + 0.05
                last_name, last_look = name, look

        row(["2Story", "2Story_Balcony", "2Story_Columns", "2Story_Double", "3Story_Balcony", "3Story_Small"],
            -25 + _rng.uniform(-2, 2), front_y + 1.45 * size, 24, size)
        haze = material("haze", {"day": "#b4c6d4", "sunset": "#c9a48c", "night": "#1b2747"}[tod], rough=1.0)
        far = {f"City_{part}": haze for part in ("Main", "Bricks", "Light", "Dark", "White")}
        for x in range(-28, 29, 8):
            city_prop("City_6Story_Stack", x + _rng.uniform(-2, 2), 46, 0, _rng.uniform(2.5, 3.6), recolour=far)
        for x in (-15.5, -9, -2.6, 4.2, 10.5, 17):
            tree(x + _rng.uniform(-0.6, 0.6), 10.2, scale=0.72)

    # street furniture on the near pavement, beside the actors
    metal = material("lamp_post", "#2f3b45", rough=0.5)
    bulb = emissive("lamp_bulb", "#ffd9a0", 6.0) if night else material("lamp_bulb", "#fff6e0", rough=0.3)
    for x in (-10.4, -3.1, 4.2, 11.5):
        if _blocky:
            cube("lamp_post", (x, 2.3, 2.1), (0.2, 0.2, 4.2), metal)
            cube("lamp_bulb", (x, 2.3, 4.4), (0.5, 0.5, 0.5), bulb)
        else:
            cylinder("lamp_post", (x, 2.3, 2.1), (0.07, 0.07, 4.2), metal)
            cylinder("lamp_foot", (x, 2.3, 0.2), (0.15, 0.15, 0.4), metal)
            sphere("lamp_bulb", (x, 2.3, 4.4), (0.26, 0.26, 0.3), bulb)
            cone("lamp_cap", (x, 2.3, 4.75), (0.3, 0.3, 0.2), metal)
        if night and abs(x) < 6:
            bpy.ops.object.light_add(type="POINT", location=(x, 2.2, 4.0))
            glow = bpy.context.object
            glow.data.energy = 60
            glow.data.color = srgb("#ffd9a0")[:3]
            glow.data.use_shadow = False

    # traffic: each lane is a queue long enough that cars keep coming for the whole scene
    seconds = _frames / _fps
    car_looks = {}
    if night:
        car_looks = {"Car_Headlights": emissive("headlights", "#fff1c9", 4.0), "Car_TailLights": emissive("tail_lights", "#ff3b2f", 2.0)}
    paints = [{f"Car_{part}": m for part in ("White", "Blue", "LightBlue", "Orange", "DarkOrange")}
              for m in (material("paint", c, rough=0.35) for c in ("#d62839", "#2a7fba", "#f28f3b", "#2f9e78", "#f4f1ea", "#6a4c93"))]
    painted = ["NormalCar1", "NormalCar2", "SUV", "SportsCar", "SportsCar2"]
    deck = []  # shuffled, so a police car or taxi turns up now and then rather than twice in a row
    if _blocky:
        bodies = [material("car_body", c, rough=0.4) for c in ("#e63946", "#ffd23f", "#457b9d", "#f1faee")]
        shared = (material("car_glass", "#26323d", rough=0.2), material("tyre", "#1d1d22"),
                  emissive("headlight", "#fff1c9", 4.0) if night else material("headlight", "#fff1c9"))
    for y, facing, speed in ((4.4, 1, 3.6), (7.6, -1, 3.0)):  # traffic keeps to the right
        travel = speed * seconds
        x = -24.0 - (travel if facing > 0 else 0)
        end = 24.0 + (travel if facing < 0 else 0)
        while x < end:
            if _blocky:
                parts = blocky_car(x, y, road_z, facing, _rng.choice(bodies), *shared)
            else:
                if not deck:
                    deck = painted + ["Taxi", "Cop"]
                    _rng.shuffle(deck)
                model = deck.pop()
                look = car_looks | (_rng.choice(paints) if model in painted else {})
                parts = [city_prop("Car_" + model, x, y, road_z, 1.3, turn=math.radians(90 * facing), recolour=look)]
            for o in parts:
                linear_keys(o, "location", o.location.x, o.location.x + facing * travel, index=0)
            x += _rng.uniform(8.5, 14)
    if not night:
        drifting_clouds(4, (16, 22), (50, 80), 0.4)


# ---- rooms: a back wall close behind the actors, so its furniture fills the 9:16 crop. At the
# usual camera distance about x = -3 to 3 of the wall shows, up to 4 when the camera is far.
ROOM_BACK = 5.5
ROOMS = {"indoor-room", "kitchen", "bedroom", "office"}


# These line up with their neighbours or have things drawn on them, so they're never voxels.
FLAT_PIECES = ("Kitchen_Wall", "Home_Window", "Home_Curtains", "Office_Whiteboard")


def build_blocks(name, lo, hi, scale, recolour):
    """A piece of block_furniture.py as one object, filling the space from `lo` to `hi`."""
    from block_furniture import PIECES
    groups, studs = {}, {}
    for look, *at in PIECES[name]:
        top = look.endswith("+")
        look = look.rstrip("+")
        a, b = ([lo[k] + at[2 * k + n] * (hi[k] - lo[k]) for k in range(3)] for n in (0, 1))
        groups.setdefault(look, []).append((a, b))
        if top:
            studs.setdefault(look, []).append((a, b))
    verts, faces, looks, mats = [], [], [], []
    for i, (look, found) in enumerate(groups.items()):
        color = look[look.index("#"):]
        replaced = (recolour or {}).get(look[1:look.index("#")]) if look[0] == "@" else None
        mats.append(replaced or (emissive("block_light", color, 1.5) if look[0] == "*" else material("block", color)))
        solids = [boxes_mesh("part", [([(p + q) / 2 for p, q in zip(a, b)], [q - p for p, q in zip(a, b)]) for a, b in found])]
        for a, b in studs.get(look, ()):  # one row or more, 1/4 m apart
            count = [max(1, int((b[k] - a[k]) * scale / 0.25)) for k in (0, 1)]
            for u in range(count[0]):
                for v in range(count[1]):
                    x, y = (a[k] + (b[k] - a[k]) * (n + 0.5) / count[k] for k, n in ((0, u), (1, v)))
                    r, ring = 0.065 / scale, 10
                    k = len(verts)
                    for z in (b[2], b[2] + 0.03 / scale):
                        verts += [(x + r * math.cos(math.tau * s / ring), y + r * math.sin(math.tau * s / ring), z) for s in range(ring)]
                    sides = [(k + s, k + (s + 1) % ring, k + ring + (s + 1) % ring, k + ring + s) for s in range(ring)]
                    faces += sides + [tuple(k + ring + s for s in range(ring))]
                    looks += [i] * (ring + 1)
        for m in solids:
            k = len(verts)
            verts += [tuple(v.co) for v in m.vertices]
            faces += [tuple(k + n for n in p.vertices) for p in m.polygons]
            looks += [i] * len(m.polygons)
            bpy.data.meshes.remove(m)
    mesh = bpy.data.meshes.new("blocks_" + name)
    mesh.from_pydata(verts, [], faces)
    for m in mats:
        mesh.materials.append(m)
    mesh.polygons.foreach_set("material_index", looks)
    mesh.update()
    o = bpy.data.objects.new(name, mesh)
    _scene.collection.objects.link(o)
    bevel = o.modifiers.new("bevel", "BEVEL")
    bevel.width, bevel.segments = 0.025 / scale, 2
    bevel.limit_method, bevel.angle_limit = "ANGLE", math.radians(60)
    return o


def furnish(name, x, height=None, y=ROOM_BACK, z=0.0, turn=0.0, scale=None, width=None, centre=False, recolour=None):
    """Places a piece from furniture.blend, sized by `height`, `width` or `scale`, with its
    back against `y` (or its middle on it, with `centre`). `turn` is in degrees. `recolour`
    maps the start of material names to replacements."""
    o = city_prop(name, x, y, z, 1.0, turn=math.radians(turn), file=FURNITURE_FILE)
    for slot in o.material_slots:
        for start, new in (recolour or {}).items():
            if slot.material.name.startswith(start):
                slot.link = "OBJECT"
                slot.material = new
                break
    lo, hi = ([f(c[k] for c in o.bound_box) for k in range(3)] for f in (min, max))
    if scale is None:
        scale = height / (hi[2] - lo[2]) if height else width / (hi[0] - lo[0])
    if _style == "roblox" and not name.startswith(("Kitchen_Wall", "Office_Whiteboard")):
        bpy.data.objects.remove(o)
        o = build_blocks(name, lo, hi, scale, recolour)
        o.location, o.rotation_euler.z = (x, y, z), math.radians(turn)
    o.scale = (scale,) * 3
    if not name.startswith(FLAT_PIECES):
        pixelate(o, scale)
    if not centre:
        o.location.y = y - hi[1] * scale - 0.02
    return o


def glow(x, y, z, energy, color="#ffd9a0", radius=0.15):
    """A small warm light without shadows, for lamps."""
    bpy.ops.object.light_add(type="POINT", location=(x, y, z))
    lamp = bpy.context.object
    lamp.data.energy, lamp.data.color, lamp.data.shadow_soft_size = energy, srgb(color)[:3], radius
    lamp.data.use_shadow = False
    return lamp


def room(tod, wall, floor, height=4.6, back_wall=True, ambient="#8d8a92", skirting="#ffffff", evening=0.45):
    """Floor, walls, ceiling and lighting. `evening` is how strong the room's light is at night."""
    night = tod == "night"
    world_flat(ambient if not night else "#2a2d45", 0.6 if not night else 0.4)
    wall_m = material("wall", wall, rough=0.95)
    plane("floor", (0, -5, 0), (13, 30), floor)
    if back_wall:
        back = plane("back_wall", (0, ROOM_BACK, height / 2), (13, height), wall_m)
        back.rotation_euler = (math.radians(90), 0, 0)
        cube("skirting", (0, ROOM_BACK - 0.03, 0.12), (13, 0.08, 0.24), material("skirting", skirting, rough=0.6))
    for side in (-1, 1):
        w = plane("side_wall", (side * 6.4, -5, height / 2), (30, height), wall_m)
        w.rotation_euler = (math.radians(90), 0, math.radians(90))
    plane("ceiling", (0, -5, height), (13, 30), material("ceiling", "#fbf7ef", rough=1.0))
    strength = evening if night else 1.0
    for location, size, energy, tilt, color in (
        ((-2.0, -4.5, height - 0.5), 4, 420, 58, "#fff1dc"),  # key: on the actors, from the camera side
        ((0, 2.2, height - 0.15), 5, 260, 0, "#fff1dc"),      # ceiling: evens out the back of the room
    ):
        bpy.ops.object.light_add(type="AREA", location=location)
        area = bpy.context.object
        area.data.size, area.data.energy = size, energy * strength
        area.data.color = srgb(color)[:3]
        area.rotation_euler = (math.radians(tilt), 0, math.radians(-15 if tilt else 0))


def outdoors_glass(tod):
    """What shows in a window: bright sky, or a dark blue night."""
    return emissive("window_view", "#1b2d5a", 0.5) if tod == "night" else emissive("window_view", "#bfe3ff", 1.6)


def window(x, z, width, tod, curtains=None):
    furnish("Home_Window", x, width=width, z=z, recolour={"Glass": outdoors_glass(tod)})
    if curtains:
        cloth = {"Couch_Blue": material("curtains", curtains, rough=0.9)}
        c = furnish("Home_Curtains", x, scale=1.0, y=ROOM_BACK - 0.12, z=z - 0.35, recolour=cloth)
        # stretched sideways, so the open gap between them is about as wide as the window
        c.scale = (width * 2.35 / c.dimensions.x, 0.45, (width * 0.93 + 0.65) / c.dimensions.z)
        c.location.y = ROOM_BACK - 0.2


def picture(x, z, width, height, colors, frame="#f7f3ea"):
    """A framed abstract print."""
    y = ROOM_BACK - 0.04
    cube("frame", (x, y, z), (width, 0.06, height), material("frame", frame, rough=0.6))
    cube("print", (x, y - 0.03, z), (width * 0.82, 0.03, height * 0.85), material("print", colors[0], rough=0.9))
    sun = cylinder("print_sun", (x + width * 0.12, y - 0.05, z + height * 0.12), (width * 0.2, width * 0.2, 0.02), material("print_sun", colors[1], rough=0.9), verts=32)
    sun.rotation_euler.x = math.radians(90)
    cube("print_hill", (x, y - 0.05, z - height * 0.28), (width * 0.82, 0.02, height * 0.29), material("print_hill", colors[2], rough=0.9))


def planks(name, color_a, color_b, gap):
    """Wooden floorboards running away from the camera."""
    m = varied(name, color_a, color_b, scale=1.2, rough=0.55)
    return tiled(m, gap, brick=(3.0, 0.42), mortar=0.008, turn=90, offset=0.37)


def tiled(m, gap, brick, mortar, turn=0, offset=0.0, second=None):
    """Adds joints (colour `gap`) to a floor material, and a second tile colour if given."""
    nt = m.node_tree
    base = nt.nodes["Principled BSDF"].inputs["Base Color"]
    tiles = nt.nodes.new("ShaderNodeTexBrick")
    tiles.offset = offset
    for name, value in (("Scale", 1.0), ("Mortar Size", mortar), ("Brick Width", brick[0]), ("Row Height", brick[1])):
        tiles.inputs[name].default_value = value
    tiles.inputs["Mortar"].default_value = srgb(gap)
    place = nt.nodes.new("ShaderNodeNewGeometry")
    spin = nt.nodes.new("ShaderNodeMapping")
    spin.inputs["Rotation"].default_value[2] = math.radians(turn)
    nt.links.new(place.outputs["Position"], spin.inputs["Vector"])
    nt.links.new(spin.outputs["Vector"], tiles.inputs["Vector"])
    color = base.links[0].from_socket
    nt.links.new(color, tiles.inputs["Color1"])
    if second:
        tiles.inputs["Color2"].default_value = srgb(second)
    else:
        nt.links.new(color, tiles.inputs["Color2"])
    nt.links.new(tiles.outputs["Color"], base)
    return m


def indoor_room(tod):
    """Living room."""
    night = tod == "night"
    room(tod, "#e9c9a4", planks("floor", "#a8744a", "#b98254", "#7d5230"))
    for i, (size, color) in enumerate(((2.7, "#f6e3c0"), (2.5, "#4f9a94"), (1.7, "#f6e3c0"), (1.58, "#6fb3ab"))):
        rug = cylinder if _style != "roblox" else lambda n, l, s, m, verts: cube(n, l, (2 * s[0], 2 * s[1], s[2]), m)
        rug("rug", (0, 1.2, 0.01 + i * 0.006), (size, size * 0.8, 0.02), material("rug", color, rough=1.0), verts=64)
    window(-1.7, 2.0, 1.9, tod, curtains="#e07a5f")
    furnish("Home_Sofa", -1.7, width=2.9)
    furnish("Home_Fireplace", 1.75, height=1.75)
    fire = emissive("fire", "#ff9a3c", 5.0)
    for dx, h in ((-0.16, 0.3), (0, 0.46), (0.17, 0.34)):
        cone("flame", (1.75 + dx, ROOM_BACK - 0.55, 0.2 + h / 2), (0.1, 0.06, h), fire, verts=8)
    glow(1.75, ROOM_BACK - 1.2, 0.6, 60 if night else 20, "#ff9a3c")
    picture(1.75, 2.75, 1.5, 1.1, ("#f2cc8f", "#e07a5f", "#3d6b6b"))
    furnish("Home_FloorLamp", 0.3, height=2.5)
    glow(0.3, ROOM_BACK - 0.8, 2.2, 70 if night else 15)
    furnish("Home_Monstera", 3.35, height=1.2, y=ROOM_BACK - 0.1)
    furnish("Home_Bookshelf", 4.6, height=2.6, recolour={"Wood": material("shelf", "#a9683f", rough=0.7)})
    furnish("Home_ArmChair", -4.4, height=1.4, turn=35, y=ROOM_BACK - 0.7)
    furnish("Home_CeilingLamp", 0, height=1.0, y=3.2, z=3.6, centre=True)


def kitchen(tod):
    k = 1.05  # this kit's pieces fit together at one shared scale
    wall_height = 4.0 * k
    room(tod, "#fbe3d3", tiled(varied("floor", "#f4ead8", "#f9f1e2", scale=0.6, rough=0.4), "#d9cbb4", (0.9, 0.9), 0.012, second="#8fc3d6"),
         height=wall_height, back_wall=False)
    glass = {"tiny_treats_1_GLASS": outdoors_glass(tod)}
    for i in range(-3, 4):
        furnish("Kitchen_WallWindow" if i == 0 else "Kitchen_Wall", i * 2 * k, scale=k, y=ROOM_BACK + 0.3, recolour=glass)
    wall = ROOM_BACK - 0.24
    furnish("Kitchen_Sink", 0, scale=k, y=wall)
    furnish("Kitchen_Stove", -2 * k, scale=k, y=wall)
    furnish("Kitchen_Hood", -2 * k, scale=k, y=wall, z=2.25)
    furnish("Kitchen_Fridge", 2.05 * k, scale=k, y=wall)
    for side in (-2, 2):
        furnish("Kitchen_Counter", side * 2 * k, scale=k, y=wall)
        furnish("Kitchen_Cabinet", side * 2 * k, scale=k, y=wall, z=2.35)
    top = 1.0 * k
    for name, x, z in (("Kettle", -2.6, 1.17 * k), ("Pot", -1.65, 1.17 * k), ("Utensils", -0.8, top), ("Toaster", 4.0, top),
                       ("JarRed", -3.6, top), ("JarBlue", -4.15, top), ("Plates", -4.9, top)):
        furnish("Kitchen_" + name, x, scale=k, y=wall - 0.55, z=z)
    furnish("Home_CeilingLamp", 0, height=0.9, y=3.0, z=wall_height - 0.9, centre=True)
    glow(0, 3.0, wall_height - 1.1, 90 if tod == "night" else 25)


def bedroom(tod):
    night = tod == "night"
    room(tod, "#a9b8dc", planks("floor", "#c79a6b", "#d6ab7c", "#9c7347"))
    furnish("Home_Rug", 0, width=5.0, y=1.3, centre=True, turn=0, recolour={
        "DarkRed": material("rug", "#f1e4d0", rough=1.0), "LightOrange": material("rug_edge", "#e58f8f", rough=1.0)})
    window(-1.95, 1.75, 1.9, tod, curtains="#f3d27a")
    furnish("Home_Drawers", -1.95, height=1.05)
    furnish("Home_SnakePlant", -2.6, height=0.8, z=1.05, y=ROOM_BACK - 0.2)
    furnish("Home_NightStand", -0.2, height=0.95)
    furnish("Home_BedsideLamp", -0.2, height=0.65, z=0.95, y=ROOM_BACK - 0.25)
    glow(-0.2, ROOM_BACK - 0.7, 1.7, 70 if night else 12)
    furnish("Home_Bed", 1.85, width=2.7, recolour={"Wood": material("bed_wood", "#9a6238", rough=0.7), "Blanked": material("blanket", "#e58f8f", rough=1.0)})
    picture(1.85, 2.85, 1.6, 1.05, ("#f7d6bf", "#f28482", "#5b7db1"))
    pine = {"Wood": material("pine", "#b98550", rough=0.7)}
    furnish("Home_Wardrobe", 4.8, height=3.0, recolour=pine)
    furnish("Home_Guitar", -3.7, height=1.6)
    furnish("Home_Football", -3.3, height=0.45, y=3.6)
    furnish("Home_CeilingLamp", 0, height=1.0, y=3.0, z=3.6, centre=True)


def office(tod):
    room(tod, "#cfdde0", tiled(varied("floor", "#5d7285", "#667d91", scale=2.0, rough=0.95), "#52667a", (1.2, 1.2), 0.01), evening=0.8)
    furnish("Office_Whiteboard", -1.75, width=2.3, z=1.75)
    ink = [material(f"ink_{i}", c, rough=0.8) for i, c in enumerate(("#e4572e", "#2e86ab", "#3a9d5d"))]
    for i, h in enumerate((0.3, 0.52, 0.42, 0.75)):  # a bar chart on the whiteboard
        cube("bar", (-2.5 + i * 0.27, ROOM_BACK - 0.12, 2.12 + h / 2), (0.17, 0.02, h), ink[i % 3])
    for i, w in enumerate((0.75, 0.55, 0.68)):
        cube("line", (-1.4 + w / 2, ROOM_BACK - 0.12, 2.85 - i * 0.25), (w, 0.02, 0.05), ink[i])
    desk_height = 1.1
    furnish("Office_Desk", -1.75, height=desk_height, y=ROOM_BACK - 0.15)
    for name, x, h, back in (("Monitor", -1.75, 0.75, 0.35), ("DeskLamp", -2.55, 0.6, 0.4), ("Books", -0.98, 0.3, 0.4)):
        furnish("Office_" + name, x, height=h, z=desk_height, y=ROOM_BACK - back)
    furnish("Office_Chair", -1.55, height=1.45, y=ROOM_BACK - 1.35, turn=150)
    furnish("Office_FileCabinet", 0.3, height=1.55)
    furnish("Office_Printer", 0.3, height=0.42, z=1.55, y=ROOM_BACK - 0.08)
    furnish("Office_Clock", 0.3, height=0.8, z=2.75)
    window(1.95, 1.75, 1.9, tod)
    furnish("Office_WaterCooler", 1.55, height=1.95)
    furnish("Home_Monstera", 2.75, height=1.35, y=ROOM_BACK - 0.05)
    furnish("Office_Bookshelf", 4.9, height=2.7, recolour={"Wood": material("shelf", "#b98a5e", rough=0.7)})
    furnish("Office_MessageBoard", -4.2, width=1.8, z=1.8)
    light = emissive("panel_light", "#ffffff", 2.0)
    for x in (-1.8, 1.8):
        cube("panel_light", (x, 3.0, 4.58), (1.8, 0.9, 0.05), light)


def park(tod):
    world_sky(tod)
    lights(tod)
    if _blocky:
        block_ground("#5fae3b", "#7a5230", raised=0.0)
        block_flowers(20, y_range=(-5, 1))
    else:
        ground("#5aa83f", "#86c95a", hills=2.0)
        # grass on the lawn in front of the path and behind it
        grass(density=40, patch=((0, -2.6, 0.005), (22, 9)))
        grass(density=26, patch=((0, 15.5, 0.005), (36, 17)))
    path = tiled(varied("path", "#cbb490", "#dcc7a4", scale=0.6), "#a8906c", (0.9, 0.6), 0.015, offset=0.5)
    plane("path", (0, 4.5, 0.055 if _style == "roblox" else 0.012), (90, 4.6), path)  # above the studs
    furnish("Park_Fountain", -0.1, height=3.4, y=9.0, centre=True, recolour={"Fountain1": material("fountain", "#c9c4b8", rough=0.8)})
    pool = material("pool", "#5cc3dc", rough=0.08)
    cylinder("pool_edge", (-0.1, 9.0, 0.16), (1.9, 1.9, 0.36), material("pool_edge", "#b5ae9f", rough=0.9), verts=28)
    cylinder("pool", (-0.1, 9.0, 0.2), (1.7, 1.7, 0.32), pool, verts=28)
    drop = template(ico("drop", (0, 0, 0), (0.035, 0.035, 0.07), material("drop", "#e8f9ff", rough=0.1), subdivisions=1), base_at_zero=False)
    drifting("fountain_drops", drop, 70, (-0.95, 8.2, 0.4), (0.75, 9.8, 2.3), (0, 0, -1.8), seed=12)
    furnish("Park_Gazebo", 6.2, height=5.6, y=16, centre=True)
    wood = {"Bench1": material("bench", "#a8683a", rough=0.8)}
    for x in (2.5, -5.6, 8.0):
        furnish("Park_Bench", x, height=0.65, y=6.3, recolour=wood)
    for i, x in enumerate((-2.3, 3.9, -6.2, 8.8)):
        furnish("Park_Lamp", x, height=2.1, y=6.7, recolour={"GardenLamp1": emissive("park_lamp", "#ffe2a0", 5.0)} if tod == "night" else None)
        if tod == "night" and i < 3:
            glow(x, 6.0, 1.9, 70)
    furnish("Park_BirdHouse", -3.3, height=2.3, y=7.0)
    for x, y in ((3.4, 8.2), (2.6, 9.6), (-3.0, 9.4), (6.4, 8.0), (-7.5, 7.8)):
        furnish("Park_Flowers", x, height=_rng.uniform(0.6, 0.85), y=y, turn=_rng.uniform(0, 360), centre=True)
    for x, y in ((-7, 13), (1.2, 15), (3.6, 21), (-3.8, 18), (11.5, 14), (-13, 17), (15, 20), (-9, 24)):
        tree(x + _rng.uniform(-0.8, 0.8), y, scale=1.15)
    if tod != "night":
        drifting_clouds(5, (12, 18), (40, 60), 0.4)
    else:
        fireflies()


def space(tod):
    world_sky("night", tint="#030414")
    bpy.ops.object.light_add(type="SUN", location=(4, -6, 10))
    sun = bpy.context.object
    sun.data.energy = 3.0
    sun.data.angle = math.radians(2)
    sun.rotation_euler = (math.radians(50), 0, math.radians(40))
    if _blocky:
        block_ground("#a5a8b1", "#83868f", raised=0.07)
    else:
        moon = plane("moon_ground", (0, 0, 0), (80, 80), varied("moon", "#8a8d96", "#b9bcc4", scale=0.8, rough=0.95), subdivisions=5)
    crater_m = material("crater", "#6f727b", rough=0.95)
    for x, y in scatter_xy(12, (-14, 14), (-4, 20)):
        r = _rng.uniform(0.6, 1.8)
        c = cylinder("crater", (x, y, 0.0), (r, r, 0.24 if _style == "roblox" else 0.08), crater_m, verts=24)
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
    "city-street": city_street,
    "park": park,
    "indoor-room": indoor_room,
    "kitchen": kitchen,
    "bedroom": bedroom,
    "office": office,
    "space": space,
}

# sets that ignore time of day (they have their own lighting)
INDOOR_LIKE = {"underwater", "cave", "space"} | ROOMS

def build(setting, time_of_day, style, frames, fps, seed):
    """Builds the whole set into the current scene. Raises on an unknown setting."""
    global _scene, _frames, _fps, _style, _blocky, _rng
    _scene = bpy.context.scene
    _frames, _fps = max(1, frames), fps
    _style = style if style in ("roblox", "minecraft") else "cartoon"  # older specs: animal, human
    _blocky = _style != "cartoon"
    _rng = random.Random(f"{seed}:{setting}")
    setting = setting or "meadow"  # older specs have none
    if setting not in SETTINGS:
        raise ValueError(f"unknown setting {setting!r}; known: {', '.join(SETTINGS)}")
    tod = time_of_day if time_of_day in LIGHT else "day"
    if setting in INDOOR_LIKE:
        tod = "night" if (setting in ROOMS and time_of_day == "night") else "day"
    edit = bpy.context.preferences.edit
    previous = edit.keyframe_new_interpolation_type
    edit.keyframe_new_interpolation_type = "LINEAR"  # set motion (waves, clouds) runs at constant speed
    try:
        SETTINGS[setting](tod)
    finally:
        edit.keyframe_new_interpolation_type = previous
    return setting
