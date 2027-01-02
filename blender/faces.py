"""
Blinking and talking. The ready-made models have no movable faces, so both are added to them:

    faces.build(act, head, words, frames, fps, seed)  → the new objects
    faces.look(acts, stage, scene, frames, fps)       once the cameras are there: what the pupils look at

Lids: the eyes of a model are separate pieces of its surface (a mirrored pair, dark or named "eye"). A copy
of them in the colour of the skin around them closes from the top for a few frames.
Mouth: a shape laid onto the face below the eyes. It is a thin line until the actor talks, and then it opens
with the syllables of the narration. A model that has a mouth of its own keeps it, and that one opens.
Moods: the brows go up, and tilt inwards or outwards, and the corners of an added mouth go up or down with the
mood that the script gives an actor (MOODS), and with what they do. Without one they look friendly: the brows
of the ready-made people are made slanted, as if they're angry.
Eyes: some animals come without any, so they get a pair of balls (EYES says where).
Pupils: they turn to whom or what the actor looks at in the story, and otherwise to the camera. That goes for
the added eyes and for models with a pupil on a white eye, which get a new surface with a pupil that can move.
Many others have plain dark eyes: there, only the head turns.
Models whose eyes can't be found, and mouths full of teeth, stay as they are.
"""
import math
import random
import re
from collections import defaultdict

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

import acting
import motions
import tables

TALKING = ("talk", "sit-talk", "phone")
BLINK = (2.0, 4.8)  # seconds between two blinks
CLOSED, HALF = 0.1, 0.5  # how much of the eye still shows
COLUMNS, ROWS = 15, 7
NOT_SKIN = re.compile(r"hair|brow(?!n)|lash|beard|hat|earring|horn", re.I)
COVERED = re.compile(r"swat|scifi|visor|helmet", re.I)  # no face to be seen
NO_MOUTH = re.compile(r"teeth|tooth|tongue|mouth|beak|FernandoTheFlamingo|BarbaraTheBee|Trex", re.I)  # materials and meshes: a beak, and a face that ends in a collar


# Animals without eyes, by the name of their mesh: where the eyes go, as seen from the side. How far back and how
# far up on the head (0–1), from which side they are seen (0 the front, 90 the side), and how big they are (part of the head).
EYES = {
    "Cylinder": (0.38, 0.70, 75, 0.060),  # apatosaurus
    "Horse": (0.62, 0.66, 82, 0.085),
    "Cow": (0.56, 0.62, 80, 0.085),
    "Dolphin": (0.72, 0.33, 75, 0.075),
    "Llama": (0.55, 0.60, 65, 0.090),
    "MantaRay": (0.30, 0.50, 75, 0.070),
    "Parasaurolophus": (0.37, 0.67, 75, 0.050),
    "Pig": (0.42, 0.50, 64, 0.080),
    "Pug": (0.62, 0.68, 52, 0.115),
    "Sheep": (0.50, 0.62, 65, 0.090),
    "Stegosaurus": (0.55, 0.68, 75, 0.060),
    "Triceratops": (0.90, 0.47, 75, 0.050),
    "Velociraptor": (0.65, 0.72, 75, 0.070),
    "Whale": (0.70, 0.60, 75, 0.070),
    "Zebra": (0.62, 0.60, 82, 0.085),
    "Trex": (0.58, 0.80, 75, 0.055),
}
REPTILES = ("Cylinder", "Parasaurolophus", "Stegosaurus", "Triceratops", "Velociraptor", "Trex")


# ---- the pieces of a face ------------------------------------------------------
def base_colour(material, uv, images):
    """The colour of a material at a place in its picture."""
    nodes = material.node_tree.nodes if material and material.use_nodes else ()
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if not bsdf:
        return (0.5, 0.5, 0.5)
    socket = bsdf.inputs["Base Color"]
    todo, picture = [link.from_node for link in socket.links], None
    while todo and not picture:
        node = todo.pop()
        picture = node.image if node.type == "TEX_IMAGE" else None
        todo += [link.from_node for s in node.inputs for link in s.links]
    if not picture or uv is None or not picture.size[0]:
        return tuple(socket.default_value[:3])
    if picture.name not in images:
        pixels = np.empty(len(picture.pixels), dtype=np.float32)
        picture.pixels.foreach_get(pixels)
        pixels = pixels.reshape(picture.size[1], picture.size[0], -1)
        if picture.size[0] <= 64:  # one colour with a slightly different shade per pixel (make_character.py)
            mean = pixels.mean(axis=(0, 1), keepdims=True)
            if np.ptp(pixels[..., :3], axis=(0, 1)).max() < 0.35 * max(float(mean[..., :3].max()), 0.1):
                pixels = mean
        images[picture.name] = pixels
    pixels = images[picture.name]
    h, w = pixels.shape[:2]
    return tuple(float(c) for c in pixels[int(uv[1] % 1 * h) % h, int(uv[0] % 1 * w) % w, :3])


class Piece:
    """Faces of one colour that hang together."""

    def __init__(self, mesh, name, colour, polygons, points):
        self.mesh, self.name, self.colour, self.polygons = mesh, name, colour, polygons
        at = np.array([points[v] for p in polygons for v in p.vertices])
        self.low, self.high = at.min(axis=0), at.max(axis=0)
        self.middle, self.size = (self.low + self.high) / 2, self.high - self.low
        self.light = 0.3 * colour[0] + 0.6 * colour[1] + 0.1 * colour[2]

    def inside(self, other):
        return bool(np.all(np.abs(self.middle - other.middle)[[0, 2]] < 0.5 * other.size[[0, 2]] + 1e-6)) and abs(self.middle[1] - other.middle[1]) < max(other.size)


class Face:
    """The head of a model in its rest pose, in the actor's own directions (it looks along -Y)."""

    def __init__(self, act, head):
        self.places, self.pieces, polygons, corners = {}, [], [], []
        self.owner = []  # of every polygon: (mesh, polygon)
        images, inward = {}, act.holder.matrix_world.inverted()
        meshes = [o for o in act.objects if o.type == "MESH"]
        has_head = head and any(head in o.vertex_groups for o in meshes)
        for o in meshes:
            matrix = inward @ o.matrix_world
            points = [matrix @ v.co for v in o.data.vertices]
            self.places[o.name] = (matrix, points)
            group = o.vertex_groups.get(head) if has_head else None
            if has_head and not group:
                continue
            on = [group is None or any(g.group == group.index and g.weight > 0.5 for g in v.groups) for v in o.data.vertices]
            mine = [p for p in o.data.polygons if all(on[v] for v in p.vertices)]
            self.pieces += self.split(o, mine, points, images)
            first = len(corners)
            corners += points
            polygons += [[first + v for v in p.vertices] for p in mine]
            self.owner += [(o, p) for p in mine]
        self.found = bool(polygons)
        if not self.found:
            return
        self.tree = BVHTree.FromPolygons(corners, polygons)
        used = np.array([corners[v] for p in polygons for v in p])
        self.low, self.high = used.min(axis=0), used.max(axis=0)
        self.scale = float(max(self.high - self.low))

    def split(self, o, polygons, points, images):
        uv = o.data.uv_layers.active
        slots = o.material_slots
        size = max((max(p) for p in points), default=1.0) - min((min(p) for p in points), default=0.0) or 1.0
        key = [tuple(round(c / size * 20000) for c in p) for p in points]  # corners are doubled where the shading has an edge
        above, look = {}, {}

        def top(a):
            above.setdefault(a, a)
            while above[a] != a:
                above[a] = above[above[a]]
                a = above[a]
            return a

        for p in polygons:
            m = slots[p.material_index].material if p.material_index < len(slots) else None
            colour = base_colour(m, uv.data[p.loop_start].uv if uv else None, images)
            look[p.index] = (m.name if m else "", tuple(round(c, 2) for c in colour))
            corners = [(look[p.index], key[v]) for v in p.vertices]
            for c in corners[1:]:
                above[top(corners[0])] = top(c)
        together = defaultdict(list)
        for p in polygons:
            together[top((look[p.index], key[p.vertices[0]]))].append(p)
        return [Piece(o, *look[ps[0].index], ps, points) for ps in together.values()]

    def pairs(self):
        """Pieces that are each other's mirror image."""
        s, out = self.scale, []
        centre = (self.low[0] + self.high[0]) / 2
        small = [p for p in self.pieces if max(p.size) < 0.4 * s]
        for i, a in enumerate(small):
            for b in small[i + 1:]:
                if a.name != b.name or a.colour != b.colour or not 0.5 < len(a.polygons) / len(b.polygons) < 2:
                    continue
                middle = (a.middle[0] + b.middle[0]) / 2
                if min(abs(middle), abs(middle - centre)) > 0.05 * s or abs(a.middle[0] - b.middle[0]) < 0.08 * s:
                    continue
                if np.abs(a.size - b.size).max() < 0.06 * s and np.abs(a.middle - b.middle)[1:].max() < 0.12 * s:
                    out.append((a, b) if a.middle[0] < b.middle[0] else (b, a))
        return out

    def eyes(self):
        """The pairs of pieces that are the eyes, with the white around a pupil, or []."""
        if any(COVERED.search(p.name) for p in self.pieces):
            return []
        pairs = self.pairs()
        named = [p for p in pairs if re.search(r"eye", p[0].name, re.I) and not re.search(r"brow|lash", p[0].name, re.I)]
        if named:
            return named

        def around(pair):  # the white (or yellow) of these pupils
            a = pair[0]
            return [q for q in pairs if q is not pair and q[0].light > 0.5 and a.inside(q[0]) and 1 <= max(q[0].size) / max(a.size) < 4]

        found = []
        for pair in pairs:
            a = pair[0]
            dark = max(a.colour) < 0.3 or (len(a.polygons) <= 2 and a.light < 0.45)
            tall = a.size[2] / max(a.size[0], a.size[1] if a.size[0] < 0.5 * a.size[1] else 0, 1e-6)
            deep = (a.middle[1] - self.low[1]) / max(self.high[1] - self.low[1], 1e-6)
            high = (a.middle[2] - self.low[2]) / max(self.high[2] - self.low[2], 1e-6)
            glint = any(q[0].light > 0.5 and q[0].inside(a) and max(q[0].size) < 0.8 * max(a.size) for q in pairs)
            if not dark or (deep > 0.6 and not glint) or high < 0.15 or NOT_SKIN.search(a.name) or max(a.size) < 0.03 * self.scale:
                continue
            white = around(pair)
            if white or 0.6 < tall < 4:
                found.append((bool(white) or glint, a.middle[2], [pair, *white]))
        if not found:
            return []
        best = max(found, key=lambda f: f[:2])[2]
        biggest = max((p[0] for p in best), key=lambda p: max(p.size))
        return best + [q for q in pairs if all(q is not p for p in best) and q[0].inside(biggest) and max(q[0].size) < 0.6 * max(biggest.size)]

    def front(self, x, z):
        """(where the face is at x, z as seen from the front, the polygon there), or None."""
        at, _, index, _ = self.tree.ray_cast(Vector((x, self.low[1] - self.scale, z)), Vector((0, 1, 0)))
        return (at, index) if at else None

    def skin(self, eyes, taken):
        """The polygon with the colour that is seen most beside and below the eyes (above them are the brows)."""
        pieces = {(piece.mesh.name, p.index): piece for piece in self.pieces for p in piece.polygons}
        votes, example = defaultdict(float), {}
        for eye in eyes:
            turn = self.places[eye.mesh.name][0].to_3x3()
            out = sum(((turn @ p.normal).normalized() * p.area for p in eye.polygons), Vector())
            ahead = Vector((0, -1, 0))
            if out.length > 1e-9 and eye.size[1] > 1.3 * eye.size[0]:  # on the side of the head
                ahead = Vector((math.copysign(1, eye.middle[0] - (self.low[0] + self.high[0]) / 2), -0.3, 0)).normalized()
            beside, tall = ahead.cross(Vector((0, 0, 1))), eye.size[2] / 2
            wide = max(eye.size[0], eye.size[1] if ahead.x else 0) / 2
            for far in (1.25, 1.6, 2.0):
                for angle in range(-200, 21, 20):
                    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
                    start = Vector(eye.middle) + ahead * self.scale + beside * c * far * wide + Vector((0, 0, s * far * tall))
                    _, _, index, _ = self.tree.ray_cast(start, -ahead)
                    if index is None:
                        continue
                    mesh, polygon = self.owner[index]
                    piece = pieces[(mesh.name, polygon.index)]
                    if any(piece is q for q in taken) or NOT_SKIN.search(piece.name):
                        continue
                    look = (piece.name, piece.colour)
                    votes[look] += 1 / far
                    example.setdefault(look, (mesh, polygon))
        return example[max(votes, key=votes.get)] if votes else None


# ---- objects that move along with the head ----------------------------------------
def attached(name, source, points, polygons, weights, materials):
    """A mesh that moves along with `source`: `weights` has the groups of each of its points."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], polygons)
    for m in materials:
        mesh.materials.append(m)
    o = bpy.data.objects.new(name, mesh)
    for c in source.users_collection:
        c.objects.link(o)
    o.parent = source
    for g in source.vertex_groups:
        o.vertex_groups.new(name=g.name)
    for i, groups in enumerate(weights):
        for group, weight in groups:
            o.vertex_groups[group].add([i], weight, "REPLACE")
    for m in source.modifiers:
        if m.type == "ARMATURE":
            o.modifiers.new("Armature", "ARMATURE").object = m.object
    return o


def surface(face, pieces, further, wanted=lambda p: True):
    """A copy of pieces of one mesh, a bit further out: (the mesh, points, the groups of each, polygons)."""
    source, size = pieces[0].mesh, float(max(pieces[0].size))
    matrix, points = face.places[source.name]
    index, places, normals, weights, polygons = {}, [], [], [], []
    for p in (p for piece in pieces for p in piece.polygons if wanted(p)):
        corners = []
        n = (matrix.to_3x3() @ p.normal).normalized()
        for v in p.vertices:
            k = tuple(round(c / size * 1000) for c in points[v])
            if k not in index:
                index[k] = len(places)
                places.append(points[v])
                normals.append(Vector())
                weights.append(groups_of(source.data.vertices[v]))
            normals[index[k]] += n * p.area
            corners.append(index[k])
        if len(set(corners)) == len(corners):
            polygons.append(corners)
    return source, [p + n.normalized() * further for p, n in zip(places, normals)], weights, polygons


def groups_of(vertex):
    return [(g.group, g.weight) for g in vertex.groups]


def shape(o, name, points):
    if not o.data.shape_keys:
        o.shape_key_add(name="Basis", from_mix=False)
    key = o.shape_key_add(name=name, from_mix=False)
    key.data.foreach_set("co", np.array([tuple(p) for p in points], dtype=np.float32).ravel())


def animate(block, path, values, steps=False):
    """One value per frame."""
    data = block.animation_data_create()
    action = data.action or bpy.data.actions.new(block.name)
    curve = action.fcurves.new(path)
    curve.keyframe_points.add(len(values))
    curve.keyframe_points.foreach_set("co", np.column_stack([np.arange(1, len(values) + 1), np.asarray(values, dtype=float)]).ravel())
    curve.keyframe_points.foreach_set("interpolation", [0 if steps else 1] * len(values))
    curve.update()
    data.action = action  # only now: an action without curves isn't played


# ---- eyes for who has none ---------------------------------------------------------
RINGS = (0, 14, 28, 40, 55, 70, 85, 100)  # degrees from the middle of the eye
PUPIL, AROUND = 40, 20
IN_SIGHT = 0.5  # the cosine of how far from the camera's side of the eye a pupil may go
SIDEWAYS, UPWARDS = 48, 28  # how far a pupil can turn, in degrees


def painted(name, white, dark=(0.006, 0.005, 0.005), ball=True, wide=PUPIL, tall=None, light=True):
    """A material for one eye: the pupil and the light in it are drawn where two directions point, and these
    can move. On a ball `wide` is in degrees, and a slit is no higher than `tall`; on a flat eye (-1 to 1 from
    side to side) the pupil is a rectangle of `wide` by `tall`."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.35
    new, link = nt.nodes.new, nt.links.new

    def math_(kind, a, b):
        n = new("ShaderNodeMath")
        n.operation = kind
        link(a, n.inputs[0])
        if isinstance(b, (int, float)):
            n.inputs[1].default_value = b
        elif b:
            link(b, n.inputs[1])
        return n.outputs[0]

    def vector(kind, a, b=None):
        n = new("ShaderNodeVectorMath")
        n.operation = kind
        link(a, n.inputs[0])
        if b:
            link(b, n.inputs[1])
        return n.outputs["Value" if kind == "DOT_PRODUCT" else "Vector"]

    place = new("ShaderNodeAttribute")
    place.attribute_name = "eye_direction"
    here = vector("NORMALIZE", place.outputs["Vector"]) if ball else place.outputs["Vector"]
    last = None
    for label, size, rgb in (("pupil", wide, dark), ("light", 10, (1, 1, 1)))[:2 if light else 1]:
        way, mix = new("ShaderNodeCombineXYZ"), new("ShaderNodeMix")
        way.name, mix.data_type = label, "RGBA"
        inside = math_("GREATER_THAN", vector("DOT_PRODUCT", here, way.outputs[0]), math.cos(math.radians(size))) if ball else None
        if not ball or tall and label == "pupil":
            apart = new("ShaderNodeSeparateXYZ")
            link(vector("ABSOLUTE", vector("SUBTRACT", here, way.outputs[0])), apart.inputs[0])
            low = math_("LESS_THAN", apart.outputs[1], tall)
            inside = math_("MULTIPLY", inside or math_("LESS_THAN", apart.outputs[0], wide), low)
        link(inside, mix.inputs[0])
        mix.inputs[6].default_value, mix.inputs[7].default_value = (*white, 1), (*rgb, 1)
        if last:
            link(last, mix.inputs[6])
        last = mix.outputs[2]
    link(last, bsdf.inputs["Base Color"])
    return m


def new_eyes(face, name):
    """(the object, [(left, right)], what look() needs) for an animal of EYES, or (None, [], [])."""
    source = next((p.mesh for p in face.pieces if p.mesh.name.split(".")[0] in EYES and not p.name.startswith("Atlas")), None)
    if not source:  # the blocky models have the same names, but they have eyes
        return None, [], []
    kind = source.name.split(".")[0]
    back, up, side, size = EYES[kind]
    low, high, radius = Vector(face.low), Vector(face.high), size * face.scale / 2
    aim = Vector((0, low.y + back * (high.y - low.y), low.z + up * (high.z - low.z)))
    matrix = face.places[source.name][0]
    points, polygons, weights, ways, halves, gazes = [], [], [], [], [], []
    white = (0.62, 0.42, 0.10) if kind in REPTILES else (0.75, 0.73, 0.68)
    for s in (-1, 1):
        ahead = Vector((s * math.sin(math.radians(side)), -math.cos(math.radians(side)), 0))
        at, normal, index, _ = face.tree.ray_cast(aim + ahead * 2 * face.scale, -ahead)
        if at is None:
            return None, [], []
        normal = normal if normal.dot(ahead) > 0 else -normal
        out = (ahead + normal).normalized()
        beside = out.cross(Vector((0, 0, 1))).normalized()
        above = beside.cross(out)
        mesh, polygon = face.owner[index]
        moves = groups_of(mesh.data.vertices[polygon.vertices[0]]) if mesh is source else []
        start, first = len(points), len(polygons)

        for d in RINGS:
            a = math.radians(d)
            for b in ([0.0] if d == 0 else [math.tau * k / AROUND for k in range(AROUND)]):
                ways.append((math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), math.cos(a)))
        points += [at + radius * (x * beside + y * above + 0.6 * z * out) for x, y, z in ways[start:]]
        for i, d in enumerate(RINGS[1:]):
            for k in range(AROUND):
                n = (k + 1) % AROUND
                a, b = start + 1 + i * AROUND + k, start + 1 + i * AROUND + n
                polygons.append([start, b, a] if i == 0 else [a - AROUND, b - AROUND, b, a])
        weights += [moves] * (len(points) - start)
        halves.append((first, len(polygons)))
        gazes.append(dict(at=at, limit=(SIDEWAYS, UPWARDS), depth=0.6, axes=(beside, above, out), material=painted(f"eye_{name}_{len(gazes)}", white)))
    inverse = matrix.inverted()
    o = attached(f"eyes_{name}", source, [inverse @ p for p in points], polygons, weights, [g["material"] for g in gazes])
    o.data.attributes.new("eye_direction", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", np.array(ways, dtype=np.float32).ravel())
    for i, p in enumerate(o.data.polygons):
        p.material_index, p.use_smooth = int(i >= halves[1][0]), True
    face.places[o.name] = (matrix, points)
    for g in gazes:
        g["bone"] = bone_of(o, 0)
        turn_pupil(g, np.zeros(1), np.zeros(1))
    return o, [tuple(Piece(o, "eye", white, o.data.polygons[a:b], points) for a, b in halves)], gazes


def bone_of(o, vertex):
    """The bone that a place on a mesh moves with: (armature, its name), or None."""
    rig = o.find_armature() or next((m.object for m in o.modifiers if m.type == "ARMATURE"), None)
    groups = sorted(groups_of(o.data.vertices[vertex]), key=lambda g: -g[1])
    name = next((o.vertex_groups[g].name for g, _ in groups if rig and o.vertex_groups[g].name in rig.data.bones), None)
    return (rig, name) if name else None


def from_rest(holder, bone, rig_from_actor):
    """From an actor's own directions in the rest pose to the world, for what moves along with a bone."""
    if not bone:
        return holder.matrix_world.copy()
    rig, name = bone
    return rig.matrix_world @ rig.pose.bones[name].matrix @ rig.data.bones[name].matrix_local.inverted() @ rig_from_actor


def extent_of(face, eyes, mouths, holder):
    """Where the eyes and the mouth are, for the camera: corners(), in the world in the current frame."""
    a, b = eyes[0]
    gap = float(b.middle[0] - a.middle[0])
    points = [Vector((p.low[0] if i & 1 else p.high[0], p.low[1] if i & 2 else p.high[1], p.low[2] if i & 4 else p.high[2])) for p in (a, b) for i in range(8)]
    if mouths:
        matrix = face.places[mouths[0].parent.name][0]
        points += [matrix @ p.co for p in mouths[0].data.shape_keys.key_blocks["wide"].data]
    else:  # about where it would be
        points.append(Vector(((a.middle[0] + b.middle[0]) / 2, face.low[1], max(face.low[2], a.middle[2] - 0.5 * gap))))
    bone = bone_of(a.mesh, a.polygons[0].vertices[0])
    rig_from_actor = bone and bone[0].matrix_world.inverted() @ holder.matrix_world

    def corners():
        world = from_rest(holder, bone, rig_from_actor)
        return [world @ p for p in points]

    return corners


def place_to_eat(face, eyes, holder):
    """→ where the mouth is, in the world in the current frame."""
    a, b = eyes[0]
    found = place_of_mouth(face, eyes)
    x, z = found[:2] if found else ((a.middle[0] + b.middle[0]) / 2, a.middle[2] - 0.8 * (b.middle[0] - a.middle[0]))
    hit = face.front(x, z)
    spot = Vector((x, hit[0].y if hit else face.low[1], z))
    bone = bone_of(a.mesh, a.polygons[0].vertices[0])
    rig_from_actor = bone and bone[0].matrix_world.inverted() @ holder.matrix_world
    return lambda: from_rest(holder, bone, rig_from_actor) @ spot


def turn_pupil(gaze, side, up):
    """One angle sideways and one upwards for every frame, in degrees."""
    nodes = gaze["material"].node_tree
    if "flat" in gaze:
        (x, room_x), (y, room_y) = gaze["flat"]
        way = np.array([x + room_x * np.clip(side / 40, -1, 1), y + room_y * np.clip(up / 25, -1, 1), np.zeros(len(side))])
    else:
        a, b = np.radians(side), np.radians(up)
        way = np.array([np.sin(a) * np.cos(b), np.sin(b), np.cos(a) * np.cos(b)])
    light = way + 0.42 * np.array([[0.7], [0.7], [0.0]])
    for label, values in (("pupil", way), ("light", light / np.linalg.norm(light, axis=0))):
        if label not in nodes.nodes:
            continue
        for k in range(3):
            if len(side) == 1:
                nodes.nodes[label].inputs[k].default_value = values[k][0]
            else:
                animate(nodes, f'nodes["{label}"].inputs[{k}].default_value', values[k])


def shown_colour(piece):
    """The colour of a piece as a material wants it."""
    slots = piece.mesh.material_slots
    m = slots[piece.polygons[0].material_index].material if slots else None
    picture = m and m.use_nodes and any(n.type == "TEX_IMAGE" for n in m.node_tree.nodes)
    return tuple(c ** 2.2 for c in piece.colour) if picture else piece.colour


def repaint(face, eyes, name):
    """New surfaces, just in front of the old ones, for eyes whose pupil can't move. → (objects, gazes)"""
    pieces = [p for pair in eyes for p in pair]
    whole, made, gazes = eye_around(pieces), [], []
    for eye in (p for p in pieces if whole[id(p)] is p):
        ball = len(eye.polygons) > 200
        on_it = [p for p in pieces if p is not eye and whole[id(p)] is eye and p.mesh is eye.mesh]
        # a light spot on a small dark eye is only a reflection
        pupils = [p for p in on_it if eye.light > 0.4 > p.light or ball and abs(eye.light - p.light) > 0.3]
        if not pupils:
            continue
        pupil = max(pupils, key=lambda p: max(p.size))
        _, points = face.places[eye.mesh.name]
        rim = [points[v] for p in eye.polygons for v in p.vertices]
        mine = [points[v] for p in pupil.polygons for v in p.vertices]
        centre, size = Vector(eye.middle), float(max(eye.size))
        if ball:
            out = Vector(pupil.middle) - centre
        else:
            turn = face.places[pupil.mesh.name][0].to_3x3()
            out = sum(((turn @ p.normal).normalized() * p.area for p in pupil.polygons), Vector())
        if out.length < 0.02 * size * (1 if ball else size):
            out = Vector((0, -1, 0))
        out.z = 0
        out.normalize()
        beside = out.cross(Vector((0, 0, 1))).normalized()
        axes = (beside, beside.cross(out), out)
        on_top_of_it = [found for p in on_it if (found := on_top(face, p, eye))]
        filling = [p for p in on_it if not on_top(face, p, eye)]
        further = 0.015 * size + max(on_top_of_it, default=0.0)
        if ball:
            source, places, weights, polygons = surface(face, [eye, *filling], further)
        else:  # only the front of a box, straight ahead
            turn = face.places[eye.mesh.name][0].to_3x3()
            source, places, weights, polygons = surface(face, [eye, *filling], 0.0, lambda p: (turn @ p.normal).normalized().dot(out) > 0.8)
            places = [p + out * further for p in places]
            if not polygons:
                continue
        half = [max(abs((p - centre).dot(axis)) for p in rim) or 1.0 for axis in axes]
        reach = [max(p.dot(axis) for p in mine) / 2 - min(p.dot(axis) for p in mine) / 2 for axis in axes]
        white, dark = shown_colour(eye), shown_colour(pupil)
        if ball:
            wide = math.degrees(math.asin(min(0.7, reach[0] / half[0])))
            slit = reach[1] < 0.7 * reach[0]
            m = painted(f"eye_{name}_{len(gazes)}", white, dark, True, wide, reach[1] / half[1] if slit else None, not slit and pupil.light < 0.3)
            gaze = dict(limit=(34, 20), depth=1.0)
        else:
            wide, tall = (min(0.9, reach[k] / half[k]) for k in (0, 1))
            m = painted(f"eye_{name}_{len(gazes)}", white, dark, False, wide, tall, False)
            gaze = dict(limit=(40, 25), flat=((0.0, max(0.0, 0.85 - wide)), (0.0, max(0.0, 0.85 - tall))))
        inverse = face.places[source.name][0].inverted()
        o = attached(f"eye_{name}", source, [inverse @ p for p in places], polygons, weights, [m])
        ways = [[(p - centre).dot(axis) / h for axis, h in zip(axes, half)] for p in places]
        o.data.attributes.new("eye_direction", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", np.array(ways, dtype=np.float32).ravel())
        for p in o.data.polygons:
            p.use_smooth = ball
        gaze.update(at=centre, axes=axes, material=m, bone=bone_of(o, 0))
        turn_pupil(gaze, np.zeros(1), np.zeros(1))
        made.append(o)
        gazes.append(gaze)
    return made, gazes


# ---- where they look ---------------------------------------------------------------
def pupil_angles(gaze, way):
    """How far a pupil turns sideways and upwards to look along a direction."""
    x, y, z = (way.dot(axis) for axis in gaze["axes"])
    turn, (most, upmost) = math.degrees(math.atan2(x, z)), gaze["limit"]
    if abs(turn) > 130:  # behind the head: as far to the front as it can
        turn = math.copysign(most, Vector((0, -1, 0)).dot(gaze["axes"][0]))
    lift = math.degrees(math.atan2(y, math.hypot(x, z)))
    return max(-most, min(most, turn)), max(-upmost, min(upmost, lift))


def in_sight(gaze, angles, to_camera):
    """An eye that shows only its white looks blind. So a pupil that would go round to the side that the
    camera can't see stays at the edge of what it can see."""
    if "depth" not in gaze:
        return angles
    seen = Vector([to_camera.dot(axis) for axis in gaze["axes"]]).normalized()
    towards = pupil_angles(gaze, to_camera)
    for part in range(11):
        side, up = (a + (b - a) * part / 10 for a, b in zip(angles, towards))
        a, b = math.radians(side), math.radians(up)
        surface_faces = Vector((math.sin(a) * math.cos(b), math.sin(b), math.cos(a) * math.cos(b) / gaze["depth"])).normalized()
        if surface_faces.dot(seen) > IN_SIGHT:
            break
    return side, up


def look(acts, stage, scene, frames, fps):
    """Turns all pupils to what their actor looks at: a part of the story, or the camera of the shot."""
    acts = [a for a in acts if getattr(a, "gazes", None)]
    if not acts:
        return
    cuts = sorted((m.frame, m.camera) for m in scene.timeline_markers if m.camera) if any(m.camera for m in scene.timeline_markers) else [(1, scene.camera)]
    bends = [m for o in bpy.data.objects if o.type == "MESH" for m in o.modifiers if m.type == "ARMATURE" and m.show_viewport]
    for m in bends:
        m.show_viewport = False  # only the bones are needed, which is much quicker
    angles = {(a.name, k): np.zeros((2, frames)) for a in acts for k in range(len(a.gazes))}
    for f in range(1, frames + 1):
        scene.frame_set(f)
        camera = next(c for first, c in reversed(cuts) if first <= f or first == cuts[0][0]).matrix_world.translation
        for act in acts:
            spot = stage.gaze(act, f)
            for k, g in enumerate(act.gazes):
                world = from_rest(act.holder, g["bone"], g.get("rig_from_actor"))
                # seen from the head, as it is in its rest pose
                way = Vector((0, -1, 0)) if spot == "ahead" else world.inverted() @ (camera if spot is None else spot) - g["at"]
                to_camera = world.inverted() @ camera - g["at"]
                angles[act.name, k][:, f - 1] = in_sight(g, pupil_angles(g, way), to_camera)
    for m in bends:
        m.show_viewport = True
    starts = sorted({1, *(first for first, _ in cuts if 1 <= first <= frames)})
    for act in acts:
        for k, g in enumerate(act.gazes):
            for row in angles[act.name, k]:  # quick, but not at once; only a cut is a jump
                for a, b in zip(starts, [*starts[1:], frames + 1]):
                    row[a - 1:b - 1] = acting.smooth(row[a - 1:b - 1], fps, 0.15)
            turn_pupil(g, *angles[act.name, k])


# ---- blinking --------------------------------------------------------------------
def blinks(frames, fps, rng, changes):
    """For every frame: 0 open, 1 half closed, 2 closed. People also blink when they start something new."""
    out = np.zeros(frames, dtype=int)
    closed = max(1, round(0.07 * fps))
    beat = [1] * max(1, round(0.035 * fps)) + [2] * closed + [1] * max(1, round(0.06 * fps))
    at = rng.uniform(0.5, 2.5)
    times = [c / fps + rng.uniform(0, 0.15) for c in changes if rng.random() < 0.6]
    while at < frames / fps:
        times.append(at)
        if rng.random() < 0.15:
            times.append(at + 0.28)  # twice in a row
        at += rng.uniform(*BLINK)
    last = -1.0
    for t in sorted(times):
        if t - last < 0.25:
            continue
        last, first = t, int(t * fps)
        for k, state in enumerate(beat):
            if 0 < first + k < frames - 1:
                out[first + k] = state
    return out


def eye_around(pieces):
    """{pupil, glint or white: the biggest piece around it, or itself}"""
    return {id(p): max([q for q in pieces if p.inside(q)] + [p], key=lambda q: max(q.size)) for p in pieces}


def on_top(face, piece, eye):
    """How far a pupil or glint sticks out of the eye it lies on, or None when it fills a hole in the white."""
    below = BVHTree.FromPolygons(face.places[eye.mesh.name][1], [list(p.vertices) for p in eye.polygons])
    turn, size = face.places[piece.mesh.name][0].to_3x3(), float(max(eye.size))
    way = sum(((turn @ p.normal).normalized() * p.area for p in piece.polygons), Vector())
    if way.length < 1e-3 * sum(p.area for p in piece.polygons) or max(eye.size) > 3 * min(eye.size) + 1e-9 or len(piece.polygons) > 30:
        way = Vector(piece.middle) - Vector(eye.middle)  # a whole ball has no front of its own
        way = way if way.length > 0.05 * size else Vector((0, -1, 0))
    way.normalize()
    points = face.places[piece.mesh.name][1]
    tops = [points[v] for p in piece.polygons for v in p.vertices]
    centre = Vector(piece.middle)
    hit = below.ray_cast(centre + way * 2 * size, -way)[0]
    if hit is None or (centre - hit).dot(way) > 0.25 * size:  # nothing there, or only the back of the eye
        return None
    far = max(((p - at).length for p in tops for at, *_ in [below.find_nearest(p)] if at and (p - at).dot(way) > 0), default=0.0)
    return max(1e-9, min(0.35 * size, far))


def lids(face, eyes, state, name):
    pieces = [p for pair in eyes for p in pair]
    # a pupil closes together with the eye around it
    whole = eye_around(pieces)
    made, found = [], face.skin([p for p in pieces if whole[id(p)] is p], pieces)
    if not found:
        return []
    skin_mesh, skin = found
    # those that fill a hole in the white around them are part of its lid, and it goes over the others
    ahead = {id(p): found for p in pieces if whole[id(p)] is not p and (found := on_top(face, p, whole[id(p)]))}
    for piece in pieces:
        eye = whole[id(piece)]
        if eye is not piece and (id(piece) in ahead or piece.mesh is eye.mesh):
            continue
        filling = [p for p in pieces if p is not piece and whole[id(p)] is piece and id(p) not in ahead and p.mesh is piece.mesh]
        size = float(max(eye.size))
        source, out, weights, polygons = surface(face, [piece, *filling], 0.06 * size + max((far for k, far in ahead.items() if whole[k] is eye), default=0.0))
        matrix = face.places[source.name][0]
        low, tall = eye.low[2], eye.size[2]

        def closed_to(level):
            edge = low + level * tall
            return [matrix.inverted() @ Vector((p.x, p.y, max(p.z, edge))) for p in out]

        material = skin_mesh.material_slots[skin.material_index].material if skin_mesh.material_slots else None
        o = attached(f"lid_{name}", source, closed_to(CLOSED), polygons, weights, [material])
        uv = skin_mesh.data.uv_layers.active
        if uv:  # the one place in the picture that has the colour of the skin
            layer = o.data.uv_layers.new(name=uv.name)
            layer.data.foreach_set("uv", list(uv.data[skin.loop_start].uv) * len(layer.data))
        for shade in skin_mesh.data.color_attributes:  # some materials multiply the picture with these
            k = skin.loop_start if shade.domain == "CORNER" else skin.vertices[0]
            layer = o.data.color_attributes.new(shade.name, "FLOAT_COLOR", "POINT")
            layer.data.foreach_set("color", list(shade.data[k].color) * len(layer.data))
        shape(o, "half", closed_to(HALF))
        animate(o, "hide_render", state == 0, steps=True)
        animate(o.data.shape_keys, 'key_blocks["half"].value', state == 1, steps=True)
        made.append(o)
    return made


# ---- talking ---------------------------------------------------------------------
def syllables(word):
    """The vowels that a word is spoken with: "rainbow" → ["ai", "ow"]."""
    text = re.sub(r"[^a-z]", "", word.lower())
    found = re.findall(r"[aeiouy]+w?", text)
    if len(found) > 1 and text.endswith("e") and found[-1] == "e" and not text.endswith("le"):
        found.pop()
    return found or ["e"]


def speech(words, frames, fps):
    """(how far the mouth is open, how round it is) for every frame of the narration."""
    t = (np.arange(frames) + 0.5) / fps
    wide, narrow = np.zeros(frames), np.zeros(frames)
    for w in words:
        sounds = syllables(w["text"])
        length = max(0.08, w["end"] - w["start"]) / len(sounds)
        for i, sound in enumerate(sounds):
            middle = w["start"] + (i + 0.5) * length
            # one syllable is a quick opening and closing; lips don't close fully inside a word
            bump = np.clip(1 - np.abs(t - middle) / (0.62 * length), 0, 1)
            bump = bump * bump * (3 - 2 * bump)
            size = {"a": 1.0, "o": 0.9, "e": 0.65, "u": 0.6}.get(sound[0], 0.5)
            target = narrow if sound[0] in "ou" else wide
            np.maximum(target, size * bump, out=target)
    return wide, narrow


def babble(frames, fps, rng):
    """Words for a scene whose narration isn't known."""
    out, at = [], 0.1
    while at < frames / fps - 0.3:
        length = rng.uniform(0.18, 0.45)
        out.append({"text": rng.choice(("a", "o", "e", "ana", "ino")), "start": at, "end": at + length})
        at += length + (0.35 if rng.random() < 0.15 else 0.04)
    return out


# ---- moods ------------------------------------------------------------------------
# how high the brows are (part of the distance between the eyes), how far their inner ends are up (degrees), and the
# corners of the mouth: 1 a broad smile, -1 the opposite
MOODS = {"friendly": (0.02, 7, 0.45), "happy": (0.06, 11, 1.0), "surprised": (0.15, 8, 0.1), "worried": (0.05, 17, -0.5), "sad": (0.0, 20, -1.0),
         "angry": (-0.03, -17, -0.7), "serious": (0.0, -3, 0.0)}
WITH = {"dance": "happy", "jump": "happy", "stagger": "worried", "crouch": "worried"}  # what somebody does shows as well
SHOCKS = ("explosion", "meteor", "tornado", "volcano", "earthquake", "lightning")
HIGH, TILT = 0.15, 20  # what 1 is in the shapes of the brows


def mood_track(act, mood, happenings, words, frames, fps, rng):
    """(how high the brows are, their tilt, the smile) for every frame."""
    base = MOODS.get(mood) or MOODS["friendly"]
    out = np.tile(np.array(base, float)[:, None], frames)
    for action, first, last, _ in act.parts:
        name = WITH.get(motions.named(action)) or ("happy" if "wav" in str(action).lower() else None)
        if name and mood in (None, "friendly"):
            out[:, first - 1:last] = np.array(MOODS[name])[:, None]
    for e in happenings:
        if e["effect"] in SHOCKS and not e.get("already") and mood in (None, "friendly", "happy"):
            out[:, max(0, e["first"] - 1):e["first"] + round(1.6 * fps)] = np.array(MOODS["surprised"])[:, None]
    for row in out:
        row[:] = acting.smooth(row, fps, 0.3)
    # brows are never still while somebody talks: up on some of the words
    for action, first, last, _ in act.parts:
        if motions.named(action) in TALKING:
            t, at = np.arange(frames) / fps, (first - 1) / fps + 0.3
            said = [w["start"] for w in words if len(w["text"]) > 4] if words else []
            while at < last / fps - 0.3:
                start = min((s for s in said if s >= at), default=at)
                out[0] += 0.05 * np.clip(1 - np.abs(t - start - 0.15) / 0.22, 0, 1) * rng.uniform(0.6, 1.2)
                at = max(at, start) + rng.uniform(0.9, 1.9)
    return out


def brows_of(face, eyes):
    """The pair of pieces above the eyes that are the brows, or None."""
    a, b = eyes[0]
    gap = float(b.middle[0] - a.middle[0])
    found = []
    for pair in face.pairs():
        p = pair[0]
        x, z, w, h = ((p.middle[0] - a.middle[0]) / gap, (p.middle[2] - a.middle[2]) / gap, p.size[0] / gap, p.size[2] / gap)
        if any(p is q or pair[1] is q for eye in eyes for q in eye) or not (abs(x) < 0.13 and 0.07 < z < 0.42 and 0.3 < w < 0.76 and h < 0.4 and w > 1.25 * h):
            continue
        found.append((abs(x) + abs(z - 0.2), id(pair), pair))
    return min(found)[2] if found else None


def brows(face, eyes, high, tilt):
    """Lets the brows of the model move. Returns whether it has any."""
    pair = brows_of(face, eyes)
    if not pair:
        return False
    a, b = eyes[0]
    gap, centre = float(b.middle[0] - a.middle[0]), float(a.middle[0] + b.middle[0]) / 2
    moved = {}  # mesh → {vertex: (where it is when the brows are up, and when they're tilted)}
    slopes = []
    # the face without its brows: they stay as far in front of it when they go up
    own = {(p.mesh.name, q.index) for p in pair for q in p.polygons}
    for p in pair:
        for up in (0, 0.45):
            seen = [face.front(p.middle[0] + s * p.size[0], p.middle[2] + up * p.size[2]) for s in (-0.25, 0, 0.25)]
            others = [hit for hit in seen if hit and (face.owner[hit[1]][0].name, face.owner[hit[1]][1].index) not in own]
            if len(others if not up else [hit for hit in others if hit[0].y < p.low[1]]) > 1:
                return False  # under the hair, or their upper edge is (with hair in front of it, not skin beside it): they'd come through
    corners, polygons = [], []
    for o, q in face.owner:
        if (o.name, q.index) not in own:
            polygons.append(list(range(len(corners), len(corners) + len(q.vertices))))
            corners += [face.places[o.name][1][v] for v in q.vertices]
    bare = BVHTree.FromPolygons(corners, polygons)

    def skin_at(x, z):
        hit = bare.ray_cast(Vector((x, face.low[1] - face.scale, z)), Vector((0, 1, 0)))[0]
        return hit.y if hit else None

    def along(x, z, x2, z2):
        """How much further back the face is at one place than at another; brows never go back further than it."""
        here, there = skin_at(x, z), skin_at(x2, z2)
        return max(-0.08 * gap, min(0.2 * gap, there - here)) if here is not None and there is not None else 0.0

    for p in pair:
        _, points = face.places[p.mesh.name]
        mine = sorted({v for polygon in p.polygons for v in polygon.vertices})
        at = np.array([points[v] for v in mine])
        inner = -1.0 if p.middle[0] > centre else 1.0  # the way to the nose
        ends = [at[np.argsort(at[:, 0] * inner)[part]][:, 2].mean() for part in (slice(0, max(2, len(at) // 4)), slice(-max(2, len(at) // 4), None))]
        slopes.append(math.degrees(math.atan2(ends[1] - ends[0], 0.75 * p.size[0])))
        turn = math.radians(TILT) * inner
        c, s = math.cos(turn), math.sin(turn)
        for v in mine:
            x, y, z = points[v]
            dx, dz = x - p.middle[0], z - p.middle[2]
            up = Vector((x, y + along(x, z, x, z + HIGH * gap) - 0.01 * gap, z + HIGH * gap))
            x2, z2 = p.middle[0] + dx * c - dz * s, p.middle[2] + dx * s + dz * c
            tilted = Vector((x2, y + along(x, z, x2, z2) - 0.01 * gap, z2))
            moved.setdefault(p.mesh, {})[v] = (up, tilted)
    slope = sum(slopes) / 2  # as the model has them; what we want is how they look
    for o, places in moved.items():
        if o.data.users > 1:
            o.data = o.data.copy()
        inverse = face.places[o.name][0].inverted()
        for k, name, values in ((0, "brows_up", high / HIGH), (1, "brows_in", (tilt - slope) / TILT)):
            shape(o, name, [inverse @ places[v.index][k] if v.index in places else v.co for v in o.data.vertices])
            key = o.data.shape_keys.key_blocks[name]
            key.slider_min, key.slider_max = -3, 3
            animate(o.data.shape_keys, f'key_blocks["{name}"].value', values)
    return True


def colour(name, rgb):
    m = bpy.data.materials.get(name)
    if not m:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        bsdf = m.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (*rgb, 1)
        bsdf.inputs["Roughness"].default_value = 0.6
    return m


def own_mouth(face, x, level, gap):
    """The mouth that the model already has, as place_of_mouth gives it, or None."""
    for p in face.pieces:
        if max(p.colour) >= 0.16 or abs(p.middle[0] - x) > 0.03 * face.scale or p.middle[2] > level or not 0.15 * gap < p.size[0] < 0.6 * gap:
            continue
        # a nose with a smile below it, in one piece: wide at the bottom, narrow at the top
        points = np.array([face.places[p.mesh.name][1][v] for polygon in p.polygons for v in polygon.vertices])
        lower, upper = (np.ptp(points[part, 0]) for part in (points[:, 2] < p.low[2] + 0.35 * p.size[2], points[:, 2] > p.high[2] - 0.35 * p.size[2]))
        if p.low[1] < face.low[1] + 0.1 * gap and lower > 1.5 * upper:
            z = start = float(p.low[2])
            ahead = face.front(x, z - 0.02 * gap)
            while ahead and (hit := face.front(x, z - 0.02 * gap)) and hit[0].y < ahead[0].y + 0.15 * gap:
                z -= 0.02 * gap
            return x, start, 0.42 * float(p.size[0]), max(start - z, 0.1 * gap), "smile"
        # a dark hole
        inside = face.front(x, p.middle[2])
        if p.size[0] > 1.5 * p.size[2] and inside and inside[0].y > p.low[1] + 0.1 * gap and any(face.owner[inside[1]] == (p.mesh, q) for q in p.polygons):
            return x, float(p.middle[2]), 0.6 * float(p.size[0]), 0.9 * float(p.size[2]), "hole"
    # a round hole in the face itself: its edge above, the inside, and its edge below
    column = [(z, hit[0].y) for z in np.arange(level + 0.3 * gap, level - 0.8 * gap, -0.02 * gap) if (hit := face.front(x, z))]
    steps = [((z + below) / 2, after - y) for (z, y), (below, after) in zip(column, column[1:])]
    top = next((z for z, step in steps if step > 0.1 * gap), None)
    bottom = next((z for z, step in steps if top and z < top and step < -0.1 * gap), None)
    if bottom and 0.08 * gap < (radius := (top - bottom) / 2) < 0.3 * gap:
        z = (top + bottom) / 2
        inside, *edges = (face.front(x + s * radius, z) for s in (0, -1.15, 1.15))
        if all(e and e[0].y < inside[0].y - 0.05 * gap for e in edges):
            return x, float(z), 0.85 * float(radius), 0.85 * float(radius), "round hole"
    return None


def place_of_mouth(face, eyes):
    """(middle x, height, half its width, how far it can open downwards, what is there), or None.
    There can be nothing yet ("new"), or a mouth of the model's own: a "bar", a "smile", a "hole", a "round hole",
    or a lower "jaw" under the snout."""
    a, b = eyes[0]
    gap, x = float(b.middle[0] - a.middle[0]), float(a.middle[0] + b.middle[0]) / 2
    level, bottom_of_eyes = float(a.middle[2]), float(min(a.low[2], b.low[2]))
    # one that's there already: a dark, wide piece in the middle, below the eyes
    for p in face.pieces:
        if max(p.colour) < 0.13 and abs(p.middle[0] - x) < 0.02 * face.scale and p.high[2] < bottom_of_eyes and p.size[0] > 2.5 * p.size[2] and p.size[0] < gap:
            return x, float(p.middle[2]), float(p.size[0]) * 0.55, float(p.middle[2] - face.low[2]) * 0.6, "bar"
    own = own_mouth(face, x, level, gap)
    if own:
        return own
    # the outline of the face from the eyes down, in the middle
    step, column = 0.02 * gap, []
    z, nearest, back = level, math.inf, -math.inf
    while z > face.low[2] - step:
        hit = face.front(x, z)
        if hit:
            y = hit[0].y
            if y < nearest:
                nearest, back = y, y
            back = max(back, y)
            if back - nearest > 0.15 * gap and back - y > 0.2 * gap:
                break  # below the chin something comes forward again: a collar, or the chest
            column.append((z, y))
        elif column:
            break
        z -= step
    if len(column) < 8:
        return None
    # a snout with a lower jaw: its lower edge, a small step back, and soon after it a big one
    back = [(z, below, after - y) for (z, y), (below, after) in zip(column, column[1:]) if after - y > 0.1 * gap]
    if len(back) > 1 and back[0][2] < 0.2 * gap and 0.04 * gap < back[0][1] - back[1][0] < 0.2 * gap and back[1][2] > 0.25 * gap:
        return x, back[0][1], 0.28 * gap, 0.24 * gap, "jaw"
    eye_front = float(min(a.low[1], b.low[1]))
    tip = min(y for _, y in column)
    if eye_front - tip < 0.75 * gap:  # a flat face: down to where the chin goes back to the neck
        chin = next((z for z, y in column if y > eye_front + 0.45 * gap), column[-1][0])
        chin = max(chin, level - 1.7 * gap)
        return x, level - 0.63 * (level - chin), 0.21 * gap, 0.24 * (level - chin), "new"
    # a snout: the front of it, low
    near = [z for z, y in column if y < tip + 0.3 * (eye_front - tip)]
    top, bottom = max(near), min(near)
    z = bottom + 0.3 * (top - bottom)
    sides = [s for s in np.linspace(0, 1.2 * gap, 25) if (hit := face.front(x + s, z)) and hit[0].y < tip + 0.5 * (eye_front - tip)]
    return x, z, 0.5 * max(sides, default=0.3 * gap), 1.0 * (z - bottom), "new"


def jaw(face, eyes, opening):
    """Moves the lower jaw of a model that shows a row of teeth above it (the blocky zombie)."""
    a, b = eyes[0]
    gap, x = float(b.middle[0] - a.middle[0]), float(a.middle[0] + b.middle[0]) / 2
    rows = defaultdict(int)
    for p in face.pieces:
        if min(p.colour) > 0.4 and p.high[2] < a.low[2] and max(p.size) < 0.4 * gap and abs(p.middle[0] - x) < 0.6 * gap and p.low[1] < a.high[1] + 0.2 * gap:
            rows[p.name, p.colour] += 1
    if max(rows.values(), default=0) < 3:
        return []
    below = [p for p in face.pieces if p.middle[2] < a.low[2] and p.size[0] > 0.8 * gap and p.low[1] < a.high[1] and abs(p.middle[0] - x) < 0.1 * gap]
    if not below:
        return []
    lowest = min(below, key=lambda p: p.middle[2])
    o = lowest.mesh
    if o.data.users > 1:
        o.data = o.data.copy()
    matrix, points = face.places[o.name]
    moved, down = {v for p in lowest.polygons for v in p.vertices}, matrix.inverted().to_3x3() @ Vector((0, 0, -0.14 * gap))
    shape(o, "jaw", [v.co + down if v.index in moved else v.co for v in o.data.vertices])
    animate(o.data.shape_keys, 'key_blocks["jaw"].value', opening)
    return [o]


def sink(face, piece):
    """Puts a drawn mouth, a separate piece on the face, just below the skin, so that one that can smile takes its place.
    Returns False, and leaves it, when there is no skin behind it or it's part of the face."""
    o = piece.mesh
    own, used = {p.index for p in piece.polygons}, {v for p in piece.polygons for v in p.vertices}
    if any(p.index not in own and used.intersection(p.vertices) for p in o.data.polygons):
        return False
    deepest = []
    for across in (-0.45, -0.2, 0, 0.2, 0.45):
        for up in (-0.35, 0, 0.35):
            start = Vector((piece.middle[0] + across * piece.size[0], piece.low[1] - 0.01 * face.scale, piece.middle[2] + up * piece.size[2]))
            for _ in range(12):
                at, _, index, _ = face.tree.ray_cast(start, Vector((0, 1, 0)))
                if not at or at.y > piece.high[1] + 0.1 * face.scale:
                    return False
                if face.owner[index][0] is not o or face.owner[index][1].index not in own:
                    deepest.append(at.y)
                    break
                start = at + Vector((0, 1e-4 * face.scale, 0))
            else:
                return False
    if o.data.users > 1:
        o.data = o.data.copy()
    matrix, _ = face.places[o.name]
    back = matrix.inverted().to_3x3() @ Vector((0, max(deepest) - piece.low[1] + 0.02 * face.scale, 0))
    for points in (o.data.vertices, *(k.data for k in (o.data.shape_keys.key_blocks if o.data.shape_keys else ()))):
        for v in used:
            points[v].co += back
    return True


def mouth(face, eyes, wide, narrow, smiles, name):
    if any(NO_MOUTH.search(n) for p in face.pieces for n in (p.name, p.mesh.name)):
        return []
    found = place_of_mouth(face, eyes)
    if not found:
        return []
    x, z, half, room, there_is = found
    own, flat = there_is != "new", there_is in ("bar", "hole", "jaw")
    hit = face.front(x, z - (0.1 * half if there_is == "smile" else 0))
    if not hit:
        return []
    source, polygon = face.owner[hit[1]]
    there = next(p for p in face.pieces if p.mesh is source and polygon in p.polygons)
    narrow_beak = not own and half < 0.04 * (eyes[0][1].middle[0] - eyes[0][0].middle[0])
    if narrow_beak or not own and any((there.name, there.colour) == (p.name, p.colour) for pair in eyes for p in pair):
        return []
    matrix, _ = face.places[source.name]
    inverse, lift = matrix.inverted(), 0.06 * half
    drop = min(1.1 * half, room)
    line = {"new": 0.07 * half, "bar": 0.14 * half}.get(there_is, 0.0)  # with a mouth of its own, nothing shows until it opens
    if there_is == "smile":  # the lower edge of the drawn line
        drawn = next(p for p in face.pieces if float(p.low[2]) == z and p.size[0] * 0.42 == half)
        on_it, edge = {(drawn.mesh.name, p.index) for p in drawn.polygons}, []
        for across in np.linspace(x - 1.1 * half, x + 1.1 * half, 45):
            for height in np.linspace(z, z + drawn.size[2], 120):
                seen = face.front(across, height)
                if seen and (face.owner[seen[1]][0].name, face.owner[seen[1]][1].index) in on_it:
                    edge.append((across, height))
                    break
        edge = np.array(edge)

    # some heads are a bit turned in the rest pose: the mouth is level with the eyes
    left, right = eyes[0]
    apart = right.middle - left.middle
    tilt, turned = (float(apart[k] / apart[0]) if abs(left.size[2] - right.size[2]) < 0.1 * left.size[2] else 0.0 for k in (2, 1))

    def points(width, up, down, smile):
        out = []
        for r in range(ROWS):
            v = r / (ROWS - 1)
            for c in range(COLUMNS):
                u = 2 * c / (COLUMNS - 1) - 1
                round_ = math.sqrt(max(0.0, 1 - u * u))
                middle = z + smile * half * u * u
                high, low = middle + (line + up) * round_, middle - (line + down) * round_
                if there_is == "smile":  # it opens downwards from that line
                    high = low = float(np.interp(x + u * width, *edge.T))
                    if down:
                        low += (z - down - low) * round_
                elif there_is == "jaw":
                    high, low = z, z - down * round_
                elif own and there_is != "bar":
                    high, low = z + up * round_, z - down * round_
                out.append((x + u * width, high + (low - high) * v + (tilt * u * width if there_is != "smile" else 0)))
        hits = [face.front(*p) for p in out]
        # past the edge of the face it goes on at the same depth
        if flat:
            nearest = min(h[0].y - turned * (p[0] - x) for p, h in zip(out, hits) if h)
            return [inverse @ Vector((p[0], nearest + turned * (p[0] - x) - lift, p[1])) for p in out]
        known = [h[0].y for h in hits if h]
        nearest = min(known)
        return [inverse @ Vector((p[0], (nearest if not h else min(h[0].y, nearest + 0.5 * half)) - lift, p[1])) for p, h in zip(out, hits)]

    polygons = [[r * COLUMNS + c, (r + 1) * COLUMNS + c, (r + 1) * COLUMNS + c + 1, r * COLUMNS + c + 1] for r in range(ROWS - 1) for c in range(COLUMNS - 1)]
    inner, teeth, tongue = colour("mouth_inside", (0.05, 0.008, 0.01)), colour("mouth_teeth", (0.8, 0.77, 0.7)), colour("mouth_tongue", (0.42, 0.07, 0.08))
    weights = [groups_of(source.data.vertices[polygon.vertices[0]])] * (ROWS * COLUMNS)
    o = attached(f"mouth_{name}", source, points(half, 0, 0, 0.10), polygons, weights, [inner, teeth, tongue])
    for i, p in enumerate(o.data.polygons):
        r, c = divmod(i, COLUMNS - 1)
        across = 1 < c < COLUMNS - 3
        p.material_index = 1 if r == 1 and across else 2 if r == ROWS - 2 and 3 < c < COLUMNS - 5 else 0
    upwards = {"hole": 0.85, "round hole": 0.95}.get(there_is)
    shape(o, "wide", points(1.05 * half, (upwards or 0.18) * drop, 0.95 * drop, 0.06))
    shape(o, "round", points((0.95 if flat else 0.7 if own else 0.55) * half, (upwards or 0.25) * drop, 0.8 * drop, 0.0))
    if there_is == "new" or there_is == "bar" and sink(face, there):
        shape(o, "smile", points(1.12 * half, 0, 0, 0.42))
        shape(o, "frown", points(0.92 * half, 0, 0, -0.26))
        for key, values in (("smile", np.clip(smiles, 0, 1)), ("frown", np.clip(-smiles, 0, 1))):
            animate(o.data.shape_keys, f'key_blocks["{key}"].value', values)
    for key, values in (("wide", wide), ("round", narrow)):
        animate(o.data.shape_keys, f'key_blocks["{key}"].value', values)
    return [o]


def build(act, head, words, frames, fps, seed, mood=None, happenings=()):
    """Gives an actor lids and a mouth. `words` are those of the narration: {text, start, end} in seconds."""
    face = Face(act, head)
    eyes, added, act.gazes = face.eyes() if face.found else [], [], []
    if face.found and not eyes:
        o, eyes, act.gazes = new_eyes(face, act.name)
        added = [o] if o else []
    if not eyes:
        print(f"face {act.name}: no eyes found")
        return []
    rng = random.Random(f"{seed} {act.name}")
    made = lids(face, eyes, blinks(frames, fps, rng, [first for _, first, _, _ in act.parts[1:]]), act.name)
    new = []
    if not added:
        new, act.gazes = repaint(face, eyes, act.name)
    for g in act.gazes:
        if g["bone"]:
            g["rig_from_actor"] = g["bone"][0].matrix_world.inverted() @ act.holder.matrix_world
    wide, narrow = speech(words or babble(frames, fps, rng), frames, fps)
    talks = np.zeros(frames)
    for action, first, last, _ in act.parts:
        if motions.named(action) in TALKING:
            talks[first - 1:last] = 1
    both = np.maximum(wide + narrow, 1)  # the two shapes add up, so together they stay within one
    wide, narrow = np.maximum(wide * talks / both, tables.bites(act, frames, fps)), narrow * talks / both
    moving = jaw(face, eyes, wide + 0.7 * narrow)
    high, tilt, smiles = mood_track(act, mood, happenings, words, frames, fps, rng)
    brow = brows(face, eyes, high, tilt)
    mouths = [] if moving else mouth(face, eyes, wide, narrow, smiles, act.name)
    act.lips = place_to_eat(face, eyes, act.holder)
    if not head:
        act.face = extent_of(face, eyes, mouths, act.holder)
    print(f"face {act.name}: {len(made)} lids, {'a mouth' if mouths else 'a jaw' if moving else 'no mouth'}{', brows' if brow else ''}{', new eyes' if added else ''}{f', {len(act.gazes)} moving pupils' if act.gazes else ''}")
    return added + new + made + mouths
