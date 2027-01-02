"""Builds the blocky eagles, assets/models/roblox/eagle.glb and assets/models/minecraft/eagle.glb:
blender -b --factory-startup -P blender/build_blocky_eagle.py
One skeleton and one set of movements; looks towards -Y, stands on z = 0, 0.9 m tall, wings open at rest."""
import math, os, random, sys
import bpy, bmesh
import numpy as np
from mathutils import Matrix, Quaternion, Vector
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import modelkit as kit
from modelkit import Poser, armature, face_turn, mat, save, turn
UP, X, Y, Z = Vector((0, 0, 1)), (1, 0, 0), (0, 1, 0), (0, 0, 1)
COLORS = {"body": "#5a3721", "chest": "#70482b", "cover": "#7a4f2f", "quill": "#3d2616", "tip": "#22150d", "white": "#f3eee2", "beak": "#f6b21c", "hook": "#d98d12", "foot": "#f0a81e", "claw": "#2b2522", "eye": "#ffc21f", "pupil": "#0d0b0b", "brow": "#d9d2c2"}
bones = {"Root": ((0, .02, 0), (0, .02, .1), None, None), "Body": ((0, .02, .32), (0, .02, .66), "Root", None),
         "Head": ((0, 0, .68), (0, 0, .88), "Body", None), "Jaw": ((0, -.10, .735), (0, -.2, .735), "Head", None), "Tail": ((0, .12, .36), (0, .2, .1), "Body", None)}
for side, s in (("L", 1), ("R", -1)):
    bones |= {f"Leg.{side}": ((.075 * s, .02, .32), (.075 * s, .02, .06), "Root", None), f"Foot.{side}": ((.075 * s, .02, .05), (.075 * s, -.06, .05), f"Leg.{side}", None),
              f"Wing.{side}": ((.168 * s, .0, .62), (.43 * s, .0, .62), "Body", UP), f"Wing2.{side}": ((.43 * s, .0, .62), (.73 * s, .0, .62), f"Wing.{side}", UP), f"Wing3.{side}": ((.73 * s, .0, .62), (.95 * s, .0, .62), f"Wing2.{side}", UP)}


def parts(style):
    """(bone, low corner, high corner, colour, pattern, turn around X or Y or None)"""
    mc = style == "minecraft"
    out = [("Body", (-.1375, -.125, .30), (.1375, .15, .675), "body", "scales", None), ("Body", (-.11, -.15, .36), (.11, -.10, .65), "chest", "scales", None),
           ("Head", (-.1, -.12, .675), (.1, .1, .9), "white", "face", None),
           ("Head", (-.04, -.225, .745), (.04, -.1, .815), "beak", "", None), ("Head", (-.04, -.25, .70), (.04, -.2, .79), "hook", "", None),
           ("Jaw", (-.03, -.19, .715), (.03, -.09, .745), "hook", "", None),
           ("Head", (-.115, -.135, .835), (-.015, .02, .865), "brow", "", ("Y", 12)), ("Head", (.015, -.135, .835), (.115, .02, .865), "brow", "", ("Y", -12)),
           ("Head", (-.075, .075, .70), (.075, .125, .86), "white", "", None)]
    if not mc:
        for s in (1, -1):  # eyes: a yellow plate with a pupil, on the front and round the corner
            a, b = sorted((.035 * s, .104 * s)); out.append(("Head", (a, -.127, .775), (b, -.07, .832), "eye", "", None))
            a, b = sorted((.06 * s, .085 * s)); out.append(("Head", (a, -.133, .785), (b, -.1, .825), "pupil", "", None))
    tail = ("X", 28)
    for i, x in enumerate((-.065, 0, .065)):
        out.append(("Tail", (x - .0325, .115 + .012 * (i == 1), .03 - .03 * (i == 1)), (x + .0325, .155 + .012 * (i == 1), .36), "white", "quills", tail))
    for s in (1, -1):
        side = "L" if s == 1 else "R"
        def put(bone, x0, x1, y0, y1, z0, z1, c, p="", t=None):
            a, b = sorted((x0 * s, x1 * s)); out.append((f"{bone}.{side}", (a, y0, z0), (b, y1, z1), c, p, t))
        put("Leg", .02, .13, -.04, .09, .17, .36, "body", "scales"); put("Leg", .05, .10, -.005, .045, .03, .18, "foot")
        put("Foot", .035, .115, -.06, .06, 0, .045, "foot")
        for x in (.03, .065, .10): put("Foot", x - .012 + .005, x + .018, -.125, -.055, 0, .035, "foot"); put("Foot", x - .007 + .005, x + .013, -.15, -.12, 0, .022, "claw")
        put("Foot", .062, .088, .055, .10, 0, .03, "claw")
        put("Wing", .13, .44, -.06, .10, .59, .65, "cover", "scales"); put("Wing2", .42, .74, -.055, .085, .595, .645, "cover", "scales")
        for bone, x0, x1, n, deep in (("Wing", .14, .43, 3, .30), ("Wing2", .43, .73, 3, .31)):
            w = (x1 - x0) / n
            for i in range(n): put(bone, x0 + w * i, x0 + w * (i + 1), .06, deep + .018 * (i % 2), .603 + .004 * (i % 2), .633 + .004 * (i % 2), "quill", "tips")
        for i, (y0, long) in enumerate(((-.05, .20), (.03, .24), (.11, .22), (.19, .16))):  # the fingers
            put("Wing3", .70, .73 + long, y0, y0 + .07, .607 + .003 * (i % 2), .633 + .003 * (i % 2), "quill", "ends")
    return out


SIDES = {(1, 0, 0): ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)), (-1, 0, 0): ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)),
         (0, 1, 0): ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)), (0, -1, 0): ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)),
         (0, 0, 1): ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)), (0, 0, -1): ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0))}
rgb = lambda k: np.array([int(COLORS[k][i:i + 2], 16) / 255 for i in (1, 3, 5)])
PX, SIZE = .025, 256


class Atlas:
    """A picture with a patch of pixels for every side of every box."""
    def __init__(self):
        self.img, self.x, self.y, self.row, self.rnd = np.ones((SIZE, SIZE, 4), np.float32), 0, 0, 0, np.random.default_rng(6)

    def patch(self, side, lo, hi, colour, pattern):
        k = next(i for i in range(3) if side[i]); u, v = [i for i in range(3) if i != k]
        w, h = (max(1, round((hi[i] - lo[i]) / PX)) for i in (u, v))
        p = np.tile(rgb(colour), (h, w, 1)) * self.rnd.uniform(.88, 1.08, (h, w, 1))
        for j in range(h):
            for i in range(w):
                at = {u: lo[u] + (i + .5) / w * (hi[u] - lo[u]), v: lo[v] + (j + .5) / h * (hi[v] - lo[v])}
                if pattern == "scales" and (j + (i // 2 % 2) * 2) % 4 == 0: p[j, i] *= .74
                if pattern == "quills" and i == 0: p[j, i] *= .85
                if pattern == "tips" and at.get(1, 0 if k != 1 else (hi if side[1] > 0 else lo)[1]) > .23: p[j, i] = rgb("tip") * self.rnd.uniform(.9, 1.2)
                if pattern == "ends" and abs(at.get(0, (hi if side[0] > 0 else lo)[0])) > .84: p[j, i] = rgb("tip") * self.rnd.uniform(.9, 1.2)
                if pattern == "face" and j in (4, 5):
                    if side == (0, -1, 0) and i in (0, 1, 6, 7): p[j, i] = rgb("pupil" if i in (1, 6) else "eye")
                    if side[0] and i in (0, 1): p[j, i] = rgb("eye" if i == 0 else "pupil") if i == 0 else rgb("eye")
        if self.x + w + 1 > SIZE: self.x, self.y, self.row = 0, self.y + self.row + 1, 0
        x, y = self.x, self.y
        assert y + h < SIZE
        self.img[y:y + h, x:x + w, :3] = np.clip(p, 0, 1); self.x += w + 1; self.row = max(self.row, h)
        return lambda c: ((x + c[u] * w) / SIZE, (y + c[v] * h) / SIZE)


def build(style):
    bpy.ops.wm.read_factory_settings(use_empty=True); kit.MATS.clear()
    rig = armature("Eagle", bones)
    verts, faces, uvs, looks, groups, atlas = [], [], [], [], [], Atlas()
    names = list(COLORS)
    for bone, lo, hi, colour, pattern, spin in parts(style):
        mid = (Vector(lo) + Vector(hi)) / 2; about = Vector(bones[bone][0]) if bone == "Tail" else mid
        M = Matrix.Translation(about) @ Matrix.Rotation(math.radians(spin[1]), 4, spin[0]) @ Matrix.Translation(-about) if spin else Matrix()
        place = lambda c: [lo[i] + c[i] * (hi[i] - lo[i]) for i in range(3)]
        n = len(verts)
        if style == "minecraft":
            for side, ring in SIDES.items():
                uv = atlas.patch(side, lo, hi, colour, pattern)
                faces.append(list(range(len(verts), len(verts) + 4))); uvs.append([uv(c) for c in ring]); looks.append(0)
                verts += [M @ Vector(place(c)) for c in ring]
        else:
            bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1)
            for v in bm.verts: v.co = Vector(place([q + .5 for q in v.co]))
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(.016, .28 * min(b - a for a, b in zip(lo, hi))), segments=2, profile=.5, affect="EDGES")
            bm.verts.index_update(); verts += [M @ v.co for v in bm.verts]
            edge = .24 if pattern == "tips" else None
            for f in bm.faces:
                faces.append([n + v.index for v in f.verts]); looks.append(names.index(colour))
            bm.free()
            if pattern in ("tips", "ends"):  # dark ends of the long feathers: a cap a hair bigger
                i = 1 if pattern == "tips" else 0
                a, b = list(lo), list(hi)
                if i == 1: a[1] = b[1] - .06
                elif hi[0] > 0: a[0] = b[0] - .09
                else: b[0] = a[0] + .09
                e = .002; a, b = [q - e for q in a], [q + e for q in b]
                bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1)
                for v in bm.verts: v.co = Vector([a[q] + (v.co[q] + .5) * (b[q] - a[q]) for q in range(3)])
                bmesh.ops.bevel(bm, geom=bm.edges[:], offset=.008, segments=2, profile=.5, affect="EDGES"); bm.verts.index_update()
                m = len(verts); verts += [v.co.copy() for v in bm.verts]
                for f in bm.faces: faces.append([m + v.index for v in f.verts]); looks.append(names.index("tip"))
                bm.free()
        groups += [bone] * (len(verts) - n)
    me = bpy.data.meshes.new("Eagle"); me.from_pydata(verts, [], faces)
    if style == "minecraft":
        img = bpy.data.images.new("EaglePixels", SIZE, SIZE); img.pixels.foreach_set(atlas.img.ravel()); img.update(); img.pack()
        m = bpy.data.materials.new("EaglePixels"); m.use_nodes = True; b = m.node_tree.nodes["Principled BSDF"]
        t = m.node_tree.nodes.new("ShaderNodeTexImage"); t.image, t.interpolation = img, "Closest"
        m.node_tree.links.new(t.outputs[0], b.inputs["Base Color"]); b.inputs["Roughness"].default_value = .95
        me.materials.append(m); layer = me.uv_layers.new()
        for p, uv in zip(me.polygons, uvs):
            for l, q in zip(p.loop_indices, uv): layer.data[l].uv = q
    else:
        for c in names: me.materials.append(mat(c, COLORS[c], .2 if c in ("eye", "pupil") else .38))
        me.polygons.foreach_set("material_index", looks)
    o = bpy.data.objects.new("EagleMesh", me); bpy.context.scene.collection.objects.link(o)
    for g in bones: o.vertex_groups.new(name=g)
    for i, g in enumerate(groups): o.vertex_groups[g].add([i], 1, "REPLACE")
    o.parent = rig; o.modifiers.new("rig", "ARMATURE").object = rig
    move(rig)
    print("EAGLE", style, "faces", len(faces), "height", max(v[2] for v in verts), "span", 2 * max(v[0] for v in verts))
    save(os.path.join(os.path.dirname(HERE), "assets", "models", style, "eagle.glb"))


LEAN = 20
def folded(lean):
    """The wings closed: down the side of the body, their ends back over the tail."""
    aims = {}
    for side, s in (("L", 1), ("R", -1)):
        for n, d, out in (("Wing", (.04 * s, .10, -1), (s, .20, .06)), ("Wing2", (-.05 * s, .50, -.80), (s, .12, .03)), ("Wing3", (-.12 * s, .62, -.75), (s, .15, 0))):
            aims[f"{n}.{side}"] = lean @ face_turn(d, out, (s, 0, 0), UP)
    return aims
def spread(a, b, c, tilt=0, sweep=0, base=Quaternion()):
    """The wings open: how far each part is raised (degrees) above the one before."""
    aims = {}
    for side, s in (("L", 1), ("R", -1)):
        for n, up in (("Wing", a), ("Wing2", a + b), ("Wing3", a + b + c)):
            aims[f"{n}.{side}"] = base @ turn(Y, -up * s) @ turn(X, -tilt) @ turn(Z, sweep * s)
    return aims
def stand(extra=0, yaw=0, pitch=0, roll=0, jaw=0, tail=0):
    lean, q = turn(X, LEAN + extra), turn(Z, yaw) @ turn(X, pitch) @ turn(Y, roll)
    return {"Body": lean, "Head": q, "Jaw": q @ turn(X, jaw), "Tail": lean @ turn(X, tail), **folded(lean)}
def mix(a, b, t): return {k: a[k].slerp(b[k], t) for k in a}


def move(rig):
    p = Poser(rig)
    p.start("Idle")  # breathing, and small quick turns of the head
    for f, br, yaw, pitch, roll, jaw in ((1, 0, 0, 0, 0, 0), (20, 1, 0, 0, 0, 0), (40, 0, 0, 2, 0, 0), (45, 0, 24, 0, 5, 0), (66, 1, 24, 0, 5, 0), (71, 1, -14, 4, -7, 0), (92, 0, -14, 4, -7, 0), (97, 0, 0, 0, 0, 0), (120, 0, 0, 0, 0, 0)):
        p.key(f, None, {"Body": (0, 0, .005 * br)}, stand(-2 * br, yaw, pitch, roll, jaw, 3 * br))
    p.start("Look_Around")
    for f, yaw, pitch, roll in ((1, 0, 0, 0), (10, 62, 0, 0), (34, 62, 0, 0), (40, 58, 4, 16), (52, 58, 4, 16), (64, -65, 0, 0), (88, -65, 0, 0), (98, 0, 24, 0), (122, 0, 24, 0), (132, 0, 0, 0), (140, 0, 0, 0)):
        p.key(f, None, None, stand(6 if pitch > 20 else 0, yaw, pitch, roll))
    p.start("Flap")  # opens its wings, three strong beats, closes them
    p.key(1, None, None, stand()); p.key(8, None, {"Body": (0, 0, -.03)}, stand(8, 0, 4))
    f = 20
    for beat in range(3):
        for df, rise, w in ((0, -.01, (46, 8, 6, 32)), (5, .015, (8, 4, 12, 42)), (10, .03, (-28, -6, -2, 50)), (15, .01, (8, -14, -22, 20))):
            p.key(f + df, None, {"Body": (0, 0, rise)}, {**stand(-6, tail=-14), **spread(*w)})
        f += 20
    last = {**stand(-6), **spread(34, 6, 4, 30)}
    p.key(f, None, None, last); p.key(f + 10, None, None, mix(last, stand(2), .55)); p.key(f + 20, None, None, stand(4)); p.key(f + 30, None, None, stand())
    p.start("Fly")  # on the spot, body level, legs drawn in
    base = {"Body": turn(X, 66), "Head": turn(X, 8), "Jaw": turn(X, 8), "Tail": turn(X, 62), "Leg.L": turn(X, 74), "Leg.R": turn(X, 74), "Foot.L": turn(X, 110), "Foot.R": turn(X, 110)}
    for k in range(2):
        for df, w, rise in ((0, (40, 8, 6), -.03), (6, (8, 4, 14), 0), (12, (-30, -8, -4), .05), (18, (6, -16, -22, 10), .02)):
            p.key(1 + 24 * k + df, None, {"Root": (0, 0, .45 + rise)}, {**base, **spread(*w)})
    p.key(49, None, {"Root": (0, 0, .42)}, {**base, **spread(40, 8, 6)})
    p.start("Walk")  # a proud waddle: two steps
    for i in range(9):
        a = math.tau * i / 8; c, up = math.cos(a), abs(math.sin(a))
        feet = {"Leg.L": turn(X, -26 * c), "Leg.R": turn(X, 26 * c), "Foot.L": turn(X, 22 * max(0, math.sin(a))), "Foot.R": turn(X, 22 * max(0, -math.sin(a)))}
        drop = -.30 * (1 - math.cos(math.radians(26 * abs(c))))
        sway = turn(Y, 4 * math.sin(a))
        pose = {k: sway @ q if k.startswith(("Body", "Wing", "Tail")) else q for k, q in stand(2, 0, 3 * c * c).items()}
        p.key(1 + 3 * i, None, {"Root": (0, 0, drop)}, {**pose, **feet}, {"Leg.L": (0, 0, .035 * max(0, math.sin(a))), "Leg.R": (0, 0, .035 * max(0, -math.sin(a)))})
    p.start("Screech")  # throws its head up with an open beak and half open wings
    half = lambda t, jaw, pitch, yaw=0: {**mix(stand(-10 * t), {**stand(-10 * t), **spread(30, -10, -12, 30)}, t), "Head": turn(Z, yaw) @ turn(X, pitch), "Jaw": turn(Z, yaw) @ turn(X, pitch + jaw)}
    for f, t, jaw, pitch, yaw in ((1, 0, 0, 0, 0), (8, 0, 0, 14, 0), (16, .8, 34, -28, 0), (22, .88, 24, -24, 7), (28, .84, 36, -30, -6), (34, .88, 26, -24, 6), (40, .82, 34, -28, 0), (47, .6, 4, -8, 0), (60, 0, 0, 0, 0), (70, 0, 0, 0, 0)):
        p.key(f, None, None, half(t, jaw, pitch, yaw))
    rig.animation_data.action = bpy.data.actions["Idle"]; bpy.context.scene.render.fps = 30


if __name__ == "__main__":
    for style in ("roblox", "minecraft"): build(style)
