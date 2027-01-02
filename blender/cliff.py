"""
The cliff: a red rock with a ledge high above a misty valley, in all three styles. Called by sets.py.

`build` makes what is far away. The rock comes later (`rock`, from render_scene.py), when it's known where everybody
stands and walks: somebody on their own gets a narrow ledge that juts out, a group or somebody who walks a
wide one that is under their feet all the way. The rock is described in metres with its ledge pointing to -X,
and is K times as big in the set. The top of the ledge is the ground, z = 0.
"""
import math
import random

import bmesh
import bpy
from mathutils import Vector, noise

import meadow as m
import open_places
import sets as s

K = 1.5
STAGE_ONLY = {"fire", "splash", "rain", "fog", "earthquake", "explosion", "shower", "portal", "smoke-puff", "confetti"}  # effects that need ground around the characters
# the hills from far to near: (their top, what they fade into); and the sky
FAR = {
    "day": (("#8fb9dc", "#cfe6f5"), ("#76a6ca", "#c6e0f0"), ("#5f95a8", "#bcdbe6"), ("#4f8a86", "#cfe8ee")),
    "sunset": (("#c9736a", "#f0a078"), ("#a85a6a", "#e08c74"), ("#834865", "#d08078"), ("#643a5e", "#e39a80")),
    "night": (("#22396a", "#2c4a7c"), ("#1c305c", "#284676"), ("#16274e", "#223d6a"), ("#101e40", "#2a4674")),
    "giant": (("#c2413a", "#ff8a48"), ("#9a3040", "#e2643f"), ("#73243f", "#cf5343"), ("#4d1936", "#e8744f")),
}
SKY = ("#d8eefb", "#6cb8f2", "#1f78d8")
CARTOON = ("#4f2c2b", "#7c443b", "#a85c45", "#d08c5e")
CLAY = ("#a5532f", "#8c3a2c", "#5c3327", "#c8713a", "#d9a57a", "#d07c3c")  # the last one is the top
BANDS = (2, 2, 0, 0, 3, 1, 1, 0, 4, 3, 0, 0, 1, 2, 3, 3, 0, 1)
BRICKS = ("#b5482f", "#7d2f2a", "#d96a36", "#ef9346")  # the last one is the top


def build(tod, giant_sun=False):
    m.LAND.update(height=lambda x, y: 0.0, edge=lambda x, y: 9.0)
    open_places.load()
    m.sky(tod, SKY)
    s.lights(tod)
    for k, (y, foot, tall, rough) in enumerate(((84, -2.0, 9.5, 0.075), (64, -5.0, 8.5, 0.10), (48, -9.0, 8.5, 0.13), (36, -12.0, 7.5, 0.17))):
        top, low = FAR["giant" if giant_sun else tod][k]
        hills(k, y, foot, tall, rough, top, low, 1.45 if tod != "night" and not giant_sun else 1 / 2 ** s._scene.view_settings.exposure if giant_sun else 1.0)
    m.clouds(tod)
    open_places.birds(tod, ((-3, 34, 9, 6), (6, 46, 13, 8)), "#3a2f3c", size=1.8)


def hills(k, y, foot, tall, rough, top, low, strength):
    """A row of mountains that fade into the mist of the valley. The nearer ones are deeper down."""
    mat = bpy.data.materials.new(f"valley_{k}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    new, link = nt.nodes.new, nt.links.new
    geo, axes, height, ramp, glow, out = (new("ShaderNode" + n) for n in ("NewGeometry", "SeparateXYZ", "MapRange", "ValToRGB", "Emission", "OutputMaterial"))
    link(geo.outputs["Position"], axes.inputs[0])
    link(axes.outputs["Z"], height.inputs["Value"])
    height.inputs["From Min"].default_value, height.inputs["From Max"].default_value = foot - 0.35 * tall, foot + 0.95 * tall
    link(height.outputs[0], ramp.inputs["Fac"])
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = s.srgb(low), s.srgb(top)
    link(ramp.outputs["Color"], glow.inputs["Color"])
    glow.inputs["Strength"].default_value = strength
    link(glow.outputs[0], out.inputs["Surface"])
    shape = lambda x: foot + tall * (0.3 + 1.25 * abs(noise.noise((x * rough, k * 9.7, 0.3))) + (0 if s._blocky else 0.14 * noise.noise((x * rough * 5, k, 3))))
    verts, faces = [], []
    if s._blocky:
        wide = (3.0, 2.4, 1.9, 1.5)[k] * (1.6 if s._style == "roblox" else 1)
        up = wide * (1 if s._style == "minecraft" else 0.6)
        for i in range(int(160 / wide)):
            x = -80 + i * wide
            z = round(shape(x) / up) * up
            verts += [(x, y, -70), (x + wide, y, -70), (x + wide, y, z), (x, y, z)]
            faces.append(range(4 * i, 4 * i + 4))
    else:
        xs = m.steps(-80, 80, 1.1)
        verts = [(x, y, -70) for x in xs] + [(x, y, shape(x)) for x in xs]
        faces = [(i, i + 1, len(xs) + i + 1, len(xs) + i) for i in range(len(xs) - 1)]
    mesh = bpy.data.meshes.new("valley")
    mesh.from_pydata(verts, [], [tuple(f) for f in faces])
    mesh.materials.append(mat)
    o = bpy.data.objects.new("valley", mesh)
    o.visible_shadow = False
    s._scene.collection.objects.link(o)


def rock(ground, crowd, effects):
    """`ground`: (least x, most x, least y, most y) of where feet touch it. Called once everybody has moved."""
    x0, x1, y0, y1 = ground
    narrow = crowd <= 1 and x1 - x0 < 1.6 and y1 - y0 < 1.1 and not STAGE_ONLY & set(effects)
    make, tip, perch = {"cartoon": (facets, -1.75, (-1.27, 0.0, 3.85)), "minecraft": (cubes, -2.0, (-1.25, 0.0, 4.0)), "roblox": (bricks, -2.15, (-1.2, 0.05, 4.25))}[s._style]
    if narrow:
        place, wide = Vector(((x0 + x1) / 2 - perch[0] * K, (y0 + y1) / 2 - perch[1] * K, -perch[2] * K)), None
    else:  # its tip just beside the one on the left, its edge just in front of everybody
        place = Vector((x0 - 0.65 - tip * K, y0 - 0.45 + 0.8 * K, -perch[2] * K))
        wide = (tip, max(7.0, (x1 + 2 - place.x) / K), -0.8, (y1 + 0.9 - place.y) / K)
    verts, faces, looks, mats = make(perch, wide)
    mesh = bpy.data.meshes.new("cliff")
    mesh.from_pydata([Vector(v) * K for v in verts], [], faces)
    for mat in mats:
        mesh.materials.append(mat)
    mesh.polygons.foreach_set("material_index", looks)
    o = bpy.data.objects.new("cliff", mesh)
    o.location = place
    s._scene.collection.objects.link(o)
    print(f"cliff {'narrow' if narrow else 'wide'} x {x0:.2f} to {x1:.2f} y {y0:.2f} to {y1:.2f}")
    return o


# ---- cartoon: layers of broken rock ---------------------------------------------------------------
class Facets:
    def __init__(self):
        self.verts, self.faces, self.looks = [], [], []

    def slab(self, bottom, top, seed, rough=0.10, flat=None):
        """A block between two outlines (lists of points), broken into facets. `flat`: (least x, most x, z) where
        its top is a floor to stand on."""
        bm = bmesh.new()
        for p in [*bottom, *top]:
            bm.verts.new(p)
        r = bmesh.ops.convex_hull(bm, input=bm.verts)
        junk = list({g for g in r["geom_interior"] + r["geom_unused"] if isinstance(g, bmesh.types.BMVert)})
        if junk:
            bmesh.ops.delete(bm, geom=junk, context="VERTS")
        for _ in range(2):
            bmesh.ops.triangulate(bm, faces=bm.faces)
            long = [e for e in bm.edges if e.calc_length() > 0.42]
            if long:
                bmesh.ops.subdivide_edges(bm, edges=long, cuts=1)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        moved = []
        for v in bm.verts:
            n = noise.noise_vector(v.co * 1.7 + Vector((seed * 3.1, 0, 0))) + 0.5 * noise.noise_vector(v.co * 4.1)
            n.z *= 0.45
            p = v.co + n * rough
            if flat and flat[0] < p.x < flat[1] and v.co.z > flat[2] - 0.16:
                p.z = flat[2]
            moved.append(p)
        for v, p in zip(bm.verts, moved):
            v.co = p
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.verts.index_update()
        base = len(self.verts)
        self.verts += [v.co.copy() for v in bm.verts]
        for f in bm.faces:
            self.faces.append([base + v.index for v in f.verts])
            layer = noise.noise(Vector((0, seed, f.calc_center_median().z * 2.6)))
            self.looks.append(3 if f.normal.z > 0.72 else 0 if f.normal.z < -0.25 else 2 if layer > 0.12 else 1 if layer > -0.22 else 0)
        bm.free()

    def column(self, x, y, tall, r, layers, seed, lean=(0.0, 0.0), sharp=0.52):
        rnd = random.Random(seed)
        z, turn = -0.25, rnd.uniform(0, 3)
        for i in range(layers):
            a, b = i / layers, (i + 1) / layers
            low = r * (1 - sharp * a) * rnd.uniform(0.94, 1.06)
            high, top = low * rnd.uniform(0.80, 0.92), tall * b ** 0.92
            self.slab(outline(x + lean[0] * a, y + lean[1] * a, z, low, 0.8 * low, 7, rnd, turn), outline(x + lean[0] * b, y + lean[1] * b, top, high, 0.8 * high, 7, rnd, turn + 0.2, 0.07), seed + i)
            z = top - 0.06


def outline(cx, cy, z, rx, ry, sides, rnd, turn=0.0, dz=0.0):
    out = []
    for i in range(sides):
        a, k = turn + math.tau * (i + rnd.uniform(-0.25, 0.25)) / sides, rnd.uniform(0.82, 1.12)
        out.append(Vector((cx + math.cos(a) * rx * k, cy + math.sin(a) * ry * k, z + rnd.uniform(-dz, dz))))
    return out


def facets(perch, wide):
    f = Facets()
    for c in ((0.75, 0.15, 3.45, 1.35, 6, 21, (-0.25, 0)), (1.75, 0.45, 2.55, 1.0, 5, 40, (0.1, 0.1)), (-0.35, 0.35, 2.15, 1.0, 4, 60, (0.15, 0)), (2.5, 0.1, 1.35, 0.85, 3, 80),
              (-1.25, 0.1, 1.05, 0.8, 3, 90), (0.5, -0.95, 1.25, 0.85, 3, 100), (1.5, -0.8, 1.7, 0.75, 4, 110)):
        f.column(*c)
    if wide:
        left, right, front, back = wide
        z = perch[2]
        f.column(3.4, 0.5, 3.2, 1.6, 6, 170)
        cuts = [(left, 0.22, 0.28), (left + 0.45, 0.06, 0.5), (left + 1.5, 0.0, 0.85), (left + 2.7, 0.0, 1.15)]
        while cuts[-1][0] < right:
            cuts.append((cuts[-1][0] + 1.5, 0.0, 1.2))

        def cut(x, less, thick):  # across the ledge, from its front edge to the back
            a, b = front + less * (back - front) * 0.5, back - less * (back - front) * 0.5
            return [Vector((x, a, z)), Vector((x, b, z)), Vector((x + 0.1, a - 0.06, z - 0.45 * thick)), Vector((x + 0.1, b, z - 0.45 * thick)), Vector((x + 0.3, a + 0.25, z - thick)), Vector((x + 0.3, b, z - thick))]
        for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
            f.slab(cut(*a), cut(b[0] + 0.05, *b[1:]), 210 + i, 0.07, (-99, 99, z))
    else:
        f.column(1.75, 0.5, 4.0, 0.95, 5, 130, (0.35, 0.05), 0.85)  # two spikes behind the perch
        f.column(2.55, 0.35, 2.75, 0.75, 4, 150, (0.3, 0.05), 0.85)
        tip, root = Vector((-1.75, 0, 3.97)), Vector((1.25, 0.15, 3.3))

        def cut(t, half, thick, seed):
            c, rnd = root.lerp(tip, t), random.Random(seed)
            return [c + Vector((0, half * q, rnd.uniform(-0.03, 0.03))) for q in (-1, 1)] + [c + Vector((0.25, half * 0.75 * q, -thick)) for q in (-1, 1)] + [c + Vector((0.1, half * 1.08 * q, -thick * 0.45)) for q in (-1, 1)]
        floor = (perch[0] - 0.33, perch[0] + 0.36, perch[2])
        f.slab(cut(0, 0.85, 1.25, 1), cut(0.5, 0.68, 0.85, 2), 201, 0.08)
        f.slab(cut(0.46, 0.66, 0.80, 3), cut(0.80, 0.52, 0.48, 4), 202, 0.07, floor)
        f.slab(cut(0.76, 0.50, 0.42, 5), cut(1.0, 0.22, 0.13, 6), 203, 0.04, floor)
    return f.verts, f.faces, f.looks, [s.material(f"cliff_{i}", c, rough=0.95) for i, c in enumerate(CARTOON)]


# ---- minecraft: cubes of a quarter of a metre, in coloured layers like badlands -----------------------
SIDES = {(1, 0, 0): ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)), (-1, 0, 0): ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)),
         (0, 1, 0): ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)), (0, -1, 0): ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)),
         (0, 0, 1): ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)), (0, 0, -1): ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0))}


def cubes(perch, wide):
    c, solid = 0.25, set()
    towers = [(0.95, 0.15, 1.45, 1.1, 3.4, 0.38), (3.0, 0.35, 0.8, 0.8, 2.75, 0.5), (-0.4, 0.3, 0.95, 0.9, 2.1, 0.3), (-1.25, 0.1, 0.7, 0.65, 1.1, 0.2),
              (0.45, -0.95, 0.85, 0.7, 1.25, 0.25), (1.6, -0.85, 0.75, 0.7, 1.75, 0.3), (2.9, -0.45, 0.7, 0.6, 1.1, 0.2),
              (3.4, 0.6, 1.6, 1.2, 3.2, 0.3) if wide else (2.1, 0.5, 1.0, 0.9, 4.25, 0.62)]  # middle, half width, half depth, height, how much narrower at the top
    for x, y, rx, ry, tall, k in towers:
        for h in range(int(tall / c)):
            t = h // 3 * 3 * c / tall  # steps of three cubes
            for a in range(-12, 24):
                for b in range(-12, 14):
                    u, v = ((a + 0.5) * c - x) / (rx * (1 - k * t)), ((b + 0.5) * c - y) / (ry * (1 - k * t))
                    if abs(u) ** 3 + abs(v) ** 3 < 1 + 0.18 * math.sin(a * 2.1 + b * 3.7 + h // 3 * 1.9):
                        solid.add((a, b, h))
    top = round(perch[2] / c)
    if wide:
        left, right, front, back = (round(v / c) for v in wide)
        for a in range(left, right):
            less, thick = (1 if a - left < 2 else 0), min(5, 1 + (a - left + 1) // 2)
            for b in range(front + less, back + 1 - less):
                solid |= {(a, b, h) for h in range(top - thick + ((a * 7 + b * 5) % 11 == 0 and thick > 2), top)}
    else:
        for a in range(-8, 9):
            t, high = (8 - a) / 16, top - sum(a > q for q in (-2, 1, 4, 6))  # flat at the end, to stand on
            thick, half = round(5 - 3 * t) - (a < -6), max(2, round(4.2 - 2.2 * t))
            for b in range(-half, half):
                solid |= {(a, b, h) for h in range(high - thick + (abs(b + 0.5) > half - 1), high)}
    verts, faces, looks, index = [], [], [], {}
    for q in sorted(solid):
        for side, ring in SIDES.items():
            if tuple(i + j for i, j in zip(q, side)) in solid:
                continue
            face = []
            for corner in ring:
                at = tuple(i + j for i, j in zip(q, corner))
                if at not in index:
                    index[at] = len(verts)
                    verts.append([i * c for i in at])
                face.append(index[at])
            faces.append(face)
            looks.append(5 if side[2] == 1 else BANDS[q[2] % len(BANDS)])
    return verts, faces, looks, [s.material(f"cliff_{i}", color, rough=0.95) for i, color in enumerate(CLAY)]


# ---- roblox: smooth bricks with round edges, and studs on what shows of their tops ------------------------
def bricks(perch, wide):
    parts, floor = [], perch[2] - 0.05  # feet stand on the studs

    def brick(x, y, z, w, d, h, look):
        parts.append(((x - w / 2, y - d / 2, z), (x + w / 2, y + d / 2, z + h), look))
    for x, y, w, d, layers in ((0.9, 0.2, 3.0, 2.2, (0, 1, 0, 2, 0, 1)), (3.1, 0.4, 1.5, 1.5, (0, 2, 0, 1, 0)), (-0.5, 0.3, 2.0, 1.8, (1, 0, 2, 0)), (-1.35, 0.1, 1.5, 1.4, (0, 2)),
                               (0.4, -1.0, 1.75, 1.5, (2, 0, 1)), (1.7, -0.9, 1.5, 1.5, (0, 1, 2)), (3.0, -0.5, 1.5, 1.25, (1, 0)),
                               (4.0, 0.5, 3.0, 2.2, (1, 0, 2, 0, 1, 0)) if wide else (2.15, 0.5, 2.0, 1.8, (1, 0, 2, 0, 1, 0, 2, 0))):
        for i, look in enumerate(layers):
            k = 1 - 0.09 * i
            brick(x + 0.06 * math.sin(i * 2.3 + x), y, 0.55 * i, w * k, d * k, 0.55, look)
    if wide:
        left, right, front, back = wide
        for row, (start, less, h) in enumerate(((0.0, 0.0, 0.45), (1.1, 0.12, 0.45), (2.3, 0.2, 0.5))):
            z = floor - sum((0.45, 0.45, 0.5)[:row + 1])
            rows = 1 if row else max(1, round((back - front) / 2.4))
            x, n = left + start, row
            while x < right:
                w = (1.9, 2.3, 1.7)[(n + row) % 3]
                deep = (back - front - less) / rows
                for r in range(rows):
                    brick(x + w / 2, front + less + deep * (r + 0.5), z, w, deep, h, (0, 2, 0, 1)[(n + r + row) % 4])
                x, n = x + w, n + 1
    else:
        for x, top, w, d, h, look in ((1.35, 3.55, 1.6, 1.9, 0.85, 1), (0.35, 3.75, 1.3, 1.6, 0.7, 0), (-0.35, 3.95, 1.5, 1.4, 0.6, 2), (-1.2, 4.2, 1.9, 1.15, 0.45, 0)):
            brick(x, 0.05, top - h, w, d, h, look)
    verts, faces, looks, e = [], [], [], 0.05
    for lo, hi, look in parts:
        n = len(verts)
        for less, z in ((e, lo[2]), (0, lo[2] + e), (0, hi[2] - e), (e, hi[2])):
            verts += [(lo[0] + less, lo[1] + less, z), (hi[0] - less, lo[1] + less, z), (hi[0] - less, hi[1] - less, z), (lo[0] + less, hi[1] - less, z)]
        for r in range(3):
            for q in range(4):
                a, b = n + r * 4 + q, n + r * 4 + (q + 1) % 4
                faces.append((a, b, b + 4, a + 4))
                looks.append(look if r < 2 else 3)
        faces += [(n + 3, n + 2, n + 1, n), (n + 12, n + 13, n + 14, n + 15)]
        looks += [look, 3]
        across, deep = int((hi[0] - lo[0] - 0.1) / 0.4), int((hi[1] - lo[1] - 0.1) / 0.4)
        for i in range(across):
            for j in range(deep):
                x, y, z = (lo[0] + hi[0]) / 2 + (i - (across - 1) / 2) * 0.4, (lo[1] + hi[1]) / 2 + (j - (deep - 1) / 2) * 0.4, hi[2]
                if any(a[0] - 0.1 < x < b[0] + 0.1 and a[1] - 0.1 < y < b[1] + 0.1 and a[2] < z + 0.04 and b[2] > z + 0.01 for a, b, _ in parts):
                    continue
                k, sides = len(verts), 12
                verts += [(x + 0.11 * math.cos(math.tau * q / sides), y + 0.11 * math.sin(math.tau * q / sides), z + up) for up in (0, 0.05) for q in range(sides)]
                faces += [(k + q, k + (q + 1) % sides, k + sides + (q + 1) % sides, k + sides + q) for q in range(sides)] + [tuple(range(k + sides, k + 2 * sides))]
                looks += [3] * (sides + 1)
    mats = [s.material(f"cliff_{i}", color, rough=0.5) for i, color in enumerate(BRICKS)]
    for mat in mats:  # no glaring spots where the sun is low
        mat.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.15
    return verts, faces, looks, mats
