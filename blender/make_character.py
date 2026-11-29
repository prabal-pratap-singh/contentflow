"""
Procedurally build an ORIGINAL rigged character in a given style and export it as GLB.

    blender -b --factory-startup -P blender/make_character.py -- spec.json

spec.json: {"style": "roblox|minecraft|animal|human", "kind": "...", "description": "...",
            "colors": ["#hex", ...], "out": "/abs/path/model.glb"}

Produces bone-parented primitive parts (head / torso / arms / legs) on a small armature with
five clips: idle, walk, wave, jump, talk. Targets Blender 4.x. Built to be readable and easy to
extend — swap in sculpted/text-to-3D meshes for hero characters.
"""
import json
import math
import sys

import bpy

spec = json.load(open(sys.argv[sys.argv.index("--") + 1]))
style = spec.get("style", "roblox")
colors = spec.get("colors") or ["#ff8a00", "#ffffff", "#2b2b2b"]

bpy.ops.wm.read_factory_settings(use_empty=True)


def hex_rgba(h):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return (r ** 2.2, g ** 2.2, b ** 2.2, 1.0)  # sRGB → linear


def material(name, hex_color, rough=0.6):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = hex_rgba(hex_color)
    bsdf.inputs["Roughness"].default_value = rough
    return m


primary = material("primary", colors[0])
secondary = material("secondary", colors[1 % len(colors)])
dark = material("dark", colors[2] if len(colors) > 2 else "#2b2b2b")
skin = material("skin", "#f2c18d" if style in ("human", "roblox") else colors[0])

# ---- proportions per style -------------------------------------------------
P = {
    #            head(w,h)   torso(w,d,h)       limb(w,h)   head shape
    "minecraft": ((0.8, 0.8), (0.8, 0.4, 1.2), (0.4, 1.2), "cube"),
    "roblox":    ((0.75, 0.6), (1.0, 0.5, 1.0), (0.5, 1.0), "cyl"),
    "human":     ((0.55, 0.65), (0.75, 0.4, 1.0), (0.24, 1.1), "sphere"),
    "animal":    ((0.9, 0.8), (0.9, 0.9, 0.9), (0.28, 0.6), "sphere"),
}[style]
(hw, hh), (tw, td, th), (lw, lh), head_shape = P
hip = lh
shoulder = hip + th

# ---- armature --------------------------------------------------------------
bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
arm = bpy.context.object
arm.name = f"{spec.get('kind', 'character')}_rig"
eb = arm.data.edit_bones
root = eb[0]
root.name = "root"
root.head, root.tail = (0, 0, 0), (0, 0, hip)


def bone(name, head, tail, parent):
    b = eb.new(name)
    b.head, b.tail, b.parent = head, tail, eb[parent]
    return b


bone("torso", (0, 0, hip), (0, 0, shoulder), "root")
bone("head", (0, 0, shoulder), (0, 0, shoulder + hh), "torso")
for side, x in (("L", tw / 2 + lw / 2), ("R", -(tw / 2 + lw / 2))):
    bone(f"arm.{side}", (x, 0, shoulder), (x, 0, shoulder - lh), "torso")
    bone(f"leg.{side}", (x * 0.5, 0, hip), (x * 0.5, 0, 0), "root")
bpy.ops.object.mode_set(mode="OBJECT")


# ---- body parts (bone-parented primitives) ---------------------------------
def part(name, kind, size, loc, mat, bone_name):
    if kind == "cube":
        bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    elif kind == "cyl":
        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.5, depth=1, location=loc)
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=0.5, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    o.data.materials.append(mat)
    if kind != "cube" and style not in ("minecraft",):
        bpy.ops.object.shade_smooth()
    mw = o.matrix_world.copy()
    o.parent, o.parent_type, o.parent_bone = arm, "BONE", bone_name
    o.matrix_world = mw
    return o


blocky = style in ("minecraft", "roblox")
part("torso", "cube" if blocky else "sphere", (tw, td, th), (0, 0, hip + th / 2), primary, "torso")
part("head", head_shape, (hw, hw, hh), (0, 0, shoulder + hh / 2 + 0.02), skin, "head")
for side, x in (("L", tw / 2 + lw / 2), ("R", -(tw / 2 + lw / 2))):
    part(f"arm.{side}", "cube" if blocky else "cyl", (lw, lw, lh), (x, 0, shoulder - lh / 2), skin if style == "minecraft" else primary, f"arm.{side}")
    part(f"leg.{side}", "cube" if blocky else "cyl", (lw, lw, lh), (x * 0.5, 0, hip / 2), secondary, f"leg.{side}")
# eyes — the single cheapest thing that makes a character read as alive
for x in (-hw * 0.2, hw * 0.2):
    part("eye", "cube" if blocky else "sphere", (hw * 0.14, 0.05, hh * 0.18), (x, -hw / 2 - 0.01, shoulder + hh * 0.55), dark, "head")

# ---- animation clips -------------------------------------------------------
FPS = 30
bpy.context.scene.render.fps = FPS
arm.animation_data_create()
pb = arm.pose.bones
for b in pb:
    b.rotation_mode = "XYZ"


def key(bone_name, frame, rot=None, loc=None):
    b = pb[bone_name]
    if rot is not None:
        b.rotation_euler = [math.radians(a) for a in rot]
        b.keyframe_insert("rotation_euler", frame=frame)
    if loc is not None:
        b.location = loc
        b.keyframe_insert("location", frame=frame)


def clip(name, length, fn):
    act = bpy.data.actions.new(name)
    arm.animation_data.action = act
    for b in pb:
        b.rotation_euler = (0, 0, 0)
        b.location = (0, 0, 0)
    fn(length)
    track = arm.animation_data.nla_tracks.new()
    track.name = name
    track.strips.new(name, 1, act)
    arm.animation_data.action = None


def idle(n):
    for f, z in ((1, 0), (n // 2, 0.03), (n, 0)):
        key("torso", f, loc=(0, z, 0))
        key("head", f, rot=(0, 0, 4 if f == n // 2 else 0))


def walk(n):
    for f, s in ((1, 1), (n // 2, -1), (n, 1)):
        key("leg.L", f, rot=(30 * s, 0, 0)); key("leg.R", f, rot=(-30 * s, 0, 0))
        key("arm.L", f, rot=(-25 * s, 0, 0)); key("arm.R", f, rot=(25 * s, 0, 0))


def wave(n):
    key("arm.R", 1, rot=(0, 0, 0))
    for i, f in enumerate(range(6, n + 1, 6)):
        key("arm.R", f, rot=(0, 160, 20 if i % 2 else -20))


def jump(n):
    for f, z, k in ((1, 0, 0), (n // 4, -0.15, 20), (n // 2, 0.9, -10), (3 * n // 4, 0, 10), (n, 0, 0)):
        key("root", f, loc=(0, z, 0))
        key("leg.L", f, rot=(k, 0, 0)); key("leg.R", f, rot=(k, 0, 0))


def talk(n):
    for f in range(1, n + 1, 5):
        key("head", f, rot=(6 if (f // 5) % 2 else -2, 0, 0))
        key("arm.L", f, rot=(-15 if (f // 5) % 2 else 0, 0, 10))


for name, length, fn in (("idle", 60, idle), ("walk", 30, walk), ("wave", 36, wave), ("jump", 30, jump), ("talk", 40, talk)):
    clip(name, length, fn)

bpy.ops.export_scene.gltf(filepath=spec["out"], export_format="GLB", export_animations=True, export_animation_mode="NLA_TRACKS")
print("exported", spec["out"])
