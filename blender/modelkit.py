"""Small helpers for building low-poly models from code: coloured parts that hang on bones."""
import math

import bpy
from mathutils import Matrix, Quaternion, Vector

MATS = {}


def mat(name, hexa, rough=0.6, metal=0.0):
    if name not in MATS:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        c = [int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*c, 1)
        b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = rough, metal
        MATS[name] = m
    return MATS[name]


class Mesh:
    """Collects points, faces with a material, and the bones each point hangs on."""

    def __init__(self):
        self.points, self.faces, self.mats, self.weights = [], [], [], []

    def add(self, points, faces, material, weights):
        n = len(self.points)
        self.points += [Vector(p) for p in points]
        self.weights += [weights(i) if callable(weights) else weights for i in range(len(points))]
        for k, f in enumerate(faces):
            self.faces.append([n + i for i in f])
            self.mats.append(material(k) if callable(material) else material)

    def loft(self, rings, sides, material, weights, caps=True):
        """A tube through rings of (centre, width, depth, axis). `weights(ring)`, `material(ring, side)`."""
        pts, faces, where = [], [], []
        for r, (centre, rx, ry, axis) in enumerate(rings):
            axis = Vector(axis).normalized()
            side = Vector((1, 0, 0)) if abs(axis.x) < 0.8 else Vector((0, 1, 0))
            side = (side - axis * side.dot(axis)).normalized()
            deep = axis.cross(side)
            for s in range(sides):
                a = math.tau * (s + 0.5 * (r % 2)) / sides
                pts.append(Vector(centre) + side * math.cos(a) * rx + deep * math.sin(a) * ry)
        for r in range(len(rings) - 1):
            for s in range(sides):
                a, b = r * sides + s, r * sides + (s + 1) % sides
                c, d = a + sides, b + sides
                two = [(a, b, c), (b, d, c)] if r % 2 == 0 else [(a, d, c), (a, b, d)]
                for t in two:
                    faces.append(t)
                    where.append((r, s))
        if caps:
            faces += [tuple(range(sides))[::-1], tuple((len(rings) - 1) * sides + s for s in range(sides))]
            where += [(0, 0), (len(rings) - 2, 0)]
        m = (lambda k: material(*where[k])) if callable(material) else material
        w = (lambda i: weights(i // sides)) if callable(weights) else weights
        self.add(pts, faces, m, w)

    def blade(self, root, direction, normal, length, width, material, weights, tip=None, thick=0.004, point=0.5):
        """A feather: a long leaf with a ridge. `tip` is the material of its last part."""
        d = Vector(direction).normalized()
        n = Vector(normal)
        n = (n - d * n.dot(d)).normalized()
        x = d.cross(n)
        root = Vector(root)
        cuts = [(0, 0.35), (0.25, 0.9), (0.6, 1.0), (0.85, 0.8 if point < 0.7 else 0.55)]
        pts = []
        for t, w in cuts:
            at = root + d * length * t - n * 0.05 * length * t * t
            pts += [at - x * width / 2 * w, at + n * thick * 2, at + x * width / 2 * w, at - n * thick]
        end = len(pts)
        pts.append(root + d * length - n * 0.05 * length)
        faces = []
        for i in range(len(cuts) - 1):
            a, b = i * 4, i * 4 + 4
            for k in range(4):
                faces.append((a + k, a + (k + 1) % 4, b + (k + 1) % 4, b + k))
        last = (len(cuts) - 1) * 4
        faces += [(last + k, last + (k + 1) % 4, end) for k in range(4)]
        self.add(pts, faces, lambda k: (tip or material) if k >= 8 else material, weights)

    def build(self, name, rig=None):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.points, [], self.faces)
        used = list(dict.fromkeys(self.mats))
        for m in used:
            mesh.materials.append(m)
        for p, m in zip(mesh.polygons, self.mats):
            p.material_index = used.index(m)
        o = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(o)
        bpy.context.view_layer.objects.active = o
        o.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.normals_make_consistent(inside=False)
        bpy.ops.object.mode_set(mode="OBJECT")
        o.select_set(False)
        if rig:
            groups = {}
            for i, w in enumerate(self.weights):
                for bone, k in (w.items() if isinstance(w, dict) else ((w, 1.0),)):
                    if bone not in groups:
                        groups[bone] = o.vertex_groups.new(name=bone)
                    groups[bone].add([i], k, "REPLACE")
            o.parent = rig
            o.modifiers.new("rig", "ARMATURE").object = rig
        return o


def armature(name, bones):
    """bones: name → (head, tail, parent, normal or None)."""
    data = bpy.data.armatures.new(name)
    rig = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for n, (head, tail, parent, normal) in bones.items():
        b = data.edit_bones.new(n)
        b.head, b.tail = head, tail
        if parent:
            b.parent = data.edit_bones[parent]
        if normal:
            b.align_roll(Vector(normal))
    bpy.ops.object.mode_set(mode="OBJECT")
    for b in rig.pose.bones:
        b.rotation_mode = "QUATERNION"
    rig.animation_data_create()
    return rig


def turn(axis, degrees):
    return Quaternion(axis, math.radians(degrees))


class Poser:
    """Poses a rig from turns given in the model's own space, and keeps them as keyframes."""

    def __init__(self, rig):
        self.rig = rig
        self.rest = {b.name: b.matrix_local.copy() for b in rig.data.bones}
        self.order = [b.name for b in rig.data.bones]
        self.parent = {b.name: b.parent.name if b.parent else None for b in rig.data.bones}
        self.last = {}

    def start(self, name):
        self.action = bpy.data.actions.new(name)
        self.action.use_fake_user = True
        self.rig.animation_data.action = self.action
        self.last = {}

    def solve(self, turns=None, moves=None, aims=None, shifts=None):
        """{bone: (its own turn, its own shift)}. turns: bone → extra turn on top of its parent's. aims: bone → its
        turn in space, whatever the parent does. moves: bone → shift in the model's space; shifts: the same after
        the parent's turn."""
        turns, moves, aims, shifts = turns or {}, moves or {}, aims or {}, shifts or {}
        self.pose, out = {}, {}
        for n in self.order:
            p = self.parent[n]
            base = self.pose[p] @ self.rest[p].inverted() if p else Matrix()  # what the parent did, in model space
            at = base @ self.rest[n].to_translation() + Vector(moves.get(n, (0, 0, 0)))
            spin = base.to_quaternion()
            if n in shifts:
                at += spin @ Vector(shifts[n])
            if n in aims:
                spin = aims[n]
            elif n in turns:
                spin = turns[n] @ spin
            self.pose[n] = Matrix.Translation(at) @ (spin @ self.rest[n].to_quaternion()).to_matrix().to_4x4()
            local = (base @ self.rest[n]).inverted() @ self.pose[n]
            q = local.to_quaternion()
            if n in self.last and q.dot(self.last[n]) < 0:
                q.negate()
            self.last[n] = q
            out[n] = q.copy(), local.to_translation()
        return out

    def key(self, frame, *how):
        """Keeps a pose (see `solve`) as keyframes."""
        for n, (q, at) in self.solve(*how).items():
            b = self.rig.pose.bones[n]
            b.rotation_quaternion, b.location = q, at
            b.keyframe_insert("rotation_quaternion", frame=frame)
            b.keyframe_insert("location", frame=frame)


def save(path):
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", export_animations=True, export_animation_mode="ACTIONS",
                              export_cameras=False, export_lights=False, export_force_sampling=True)


def face_turn(direction, normal, rest_direction, rest_normal):
    """The turn that takes one direction and face onto another."""
    def frame(d, n):
        d = Vector(d).normalized()
        n = Vector(n)
        n = (n - d * n.dot(d)).normalized()
        return Matrix((d.cross(n), d, n)).transposed()
    return (frame(direction, normal) @ frame(rest_direction, rest_normal).inverted()).to_quaternion()
