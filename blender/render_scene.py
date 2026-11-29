"""
Render one scene from a SceneSpec JSON (written by src/services/renderers/renderer.ts).

    blender -b --factory-startup -P blender/render_scene.py -- scene.json

Imports each actor's GLB, plays the requested animation clip (falls back to a procedural
motion if the model has no matching clip), builds a style-appropriate set, animates the
camera and renders an H.264 MP4 with EEVEE. Targets Blender 4.x.
Actors stay inside the centre 9:16 band of the square frame so platform crops never cut them.
"""
import json
import math
import random
import sys

import bpy
from mathutils import Vector

spec = json.load(open(sys.argv[sys.argv.index("--") + 1]))
style = spec["style"]
fps = int(spec["fps"])
frames = max(1, round(spec["durationSec"] * fps))
random.seed(spec["sceneId"])

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ---- render settings -------------------------------------------------------
for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        scene.render.engine = engine
        break
    except TypeError:
        continue
scene.render.resolution_x = scene.render.resolution_y = int(spec["size"])
scene.render.resolution_percentage = 100
scene.render.fps = fps
scene.frame_start, scene.frame_end = 1, frames
scene.render.image_settings.file_format = "FFMPEG"
scene.render.ffmpeg.format = "MPEG4"
scene.render.ffmpeg.codec = "H264"
scene.render.ffmpeg.constant_rate_factor = "HIGH"
scene.render.filepath = spec["out"]
try:
    scene.view_settings.view_transform = "AgX"
except TypeError:
    scene.view_settings.view_transform = "Filmic"

# ---- world + set -----------------------------------------------------------
SKY = {"roblox": (0.35, 0.6, 1.0), "minecraft": (0.45, 0.7, 1.0), "animal": (0.6, 0.85, 1.0), "human": (0.95, 0.85, 0.75)}
GROUND = {"roblox": (0.35, 0.55, 0.3), "minecraft": (0.25, 0.5, 0.15), "animal": (0.4, 0.65, 0.3), "human": (0.8, 0.78, 0.75)}

world = bpy.data.worlds.new("world")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (*SKY[style], 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0


def mat(rgb, rough=0.8):
    m = bpy.data.materials.new("m")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    return m


if style == "minecraft":
    # voxel ground with a little height noise
    g = mat(GROUND[style])
    d = mat((0.45, 0.3, 0.18))
    for x in range(-10, 11):
        for y in range(-4, 16):
            h = 0 if abs(x) < 4 and y < 6 else random.choice((0, 0, 1))
            bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, -0.5 + h))
            bpy.context.object.data.materials.append(g if h == 0 or random.random() > 0.3 else d)
else:
    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0))
    bpy.context.object.data.materials.append(mat(GROUND[style]))
    for _ in range(14):  # background props (simple trees/blocks)
        x, y = random.uniform(-14, 14), random.uniform(6, 20)
        if style == "roblox":
            bpy.ops.mesh.primitive_cube_add(size=random.uniform(1, 2.5), location=(x, y, 1))
            bpy.context.object.data.materials.append(mat((random.random(), random.random(), random.random()), 0.4))
        else:
            bpy.ops.mesh.primitive_cone_add(radius1=1.2, depth=3, location=(x, y, 1.5))
            bpy.context.object.data.materials.append(mat((0.15, 0.45, 0.2)))

bpy.ops.object.light_add(type="SUN", location=(4, -6, 10))
sun = bpy.context.object
sun.data.energy = 3.5
sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(30))
bpy.ops.object.light_add(type="AREA", location=(-4, -6, 5))
bpy.context.object.data.energy = 400
bpy.context.object.data.size = 6

# ---- actors ----------------------------------------------------------------
STAGE_HALF_WIDTH = 2.2  # world units at |x|=1 → stays inside the 9:16 centre crop


def import_actor(actor):
    before = set(bpy.data.objects)
    actions_before = set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=actor["modelPath"])
    new = [o for o in bpy.data.objects if o not in before]
    holder = bpy.data.objects.new(f"actor_{actor['name']}", None)
    scene.collection.objects.link(holder)
    for o in new:
        if o.parent is None:
            o.parent = holder
    # normalise height to ~2 units
    pts = [o.matrix_world @ Vector(c) for o in new if o.type == "MESH" for c in o.bound_box]
    if pts:
        height = max(p.z for p in pts) - min(p.z for p in pts)
        holder.scale = [2.0 / max(height, 1e-3)] * 3
    holder.location = (actor["position"]["x"] * STAGE_HALF_WIDTH, actor["position"]["z"] * 2.0, 0)
    holder.rotation_euler = (0, 0, math.radians(180 if style == "minecraft" else 0))
    actions = [a for a in bpy.data.actions if a not in actions_before]
    return holder, [o for o in new if o.type == "ARMATURE"], actions


def play_clip(armatures, actions, name):
    """Assign a clip by name and loop it; returns False if the model has no such clip."""
    for a in armatures:
        if not a.animation_data:
            continue
        for t in a.animation_data.nla_tracks:
            t.mute = True
        match = next((ac for ac in actions if name.lower() in ac.name.lower()), None)
        if not match:
            return False
        a.animation_data.action = match
        for fc in match.fcurves:
            if not any(m.type == "CYCLES" for m in fc.modifiers):
                fc.modifiers.new("CYCLES")
        return True
    return False


def procedural(holder, action):
    """Fallback motion on the actor root so every scene has life."""
    x0, y0, _ = holder.location
    for f in range(1, frames + 1, 3):
        t = f / fps
        z, rz, x = 0.0, 0.0, x0
        if action == "jump":
            z = abs(math.sin(t * 3)) * 0.8
        elif action in ("walk", "run"):
            x = x0 + math.sin(t * 0.8) * 0.6
            z = abs(math.sin(t * 8)) * 0.08
        elif action in ("wave", "dance"):
            rz = math.sin(t * 6) * 0.25
        elif action == "look-around":
            rz = math.sin(t * 1.5) * 0.6
        else:  # idle / talk / point
            z = math.sin(t * 2) * 0.03
        holder.location = (x, y0, z)
        holder.rotation_euler.z = rz
        holder.keyframe_insert("location", frame=f)
        holder.keyframe_insert("rotation_euler", frame=f)


for actor in spec["actors"]:
    holder, arms, actions = import_actor(actor)
    if not play_clip(arms, actions, actor["action"]):
        procedural(holder, actor["action"])

# ---- camera ----------------------------------------------------------------
target = bpy.data.objects.new("target", None)
scene.collection.objects.link(target)
target.location = (0, 1, 1.1)
rig = bpy.data.objects.new("cam_rig", None)
scene.collection.objects.link(rig)
rig.location = target.location
bpy.ops.object.camera_add(location=(0, -9, 2.4))
cam = bpy.context.object
cam.parent = rig
cam.location = (0, -10, 1.3)
cam.data.lens = 40
c = cam.constraints.new("TRACK_TO")
c.target = target
c.track_axis, c.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"
scene.camera = cam

move = spec.get("camera", "static")
if move == "push-in":
    cam.location.y = -11; cam.keyframe_insert("location", frame=1)
    cam.location.y = -7.5; cam.keyframe_insert("location", frame=frames)
elif move == "orbit":
    rig.rotation_euler.z = math.radians(-20); rig.keyframe_insert("rotation_euler", frame=1)
    rig.rotation_euler.z = math.radians(20); rig.keyframe_insert("rotation_euler", frame=frames)
elif move in ("pan-left", "pan-right"):
    s = 1 if move == "pan-right" else -1
    for o in (rig, target):
        o.location.x = -1.2 * s; o.keyframe_insert("location", frame=1)
        o.location.x = 1.2 * s; o.keyframe_insert("location", frame=frames)

bpy.ops.render.render(animation=True)
print("rendered", spec["out"])
