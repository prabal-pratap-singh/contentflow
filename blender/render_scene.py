"""
Render one scene from a SceneSpec JSON (written by src/services/renderers/renderer.ts).

    blender -b --factory-startup -P blender/render_scene.py -- scene.json

Builds the scene's set (spec.setting + spec.timeOfDay, see sets.py), imports each actor's GLB,
plays the requested animation clip (falls back to a procedural motion if the model has no
matching clip), animates the camera and renders an H.264 MP4 with EEVEE. Targets Blender 4.x.
Actors stay inside the centre 9:16 band of the square frame so platform crops never cut them.
"""
import json
import math
import os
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
scene.render.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"  # re-encoded twice later, so start clean
scene.render.filepath = spec["out"]
try:
    scene.view_settings.view_transform = "AgX"
except TypeError:
    scene.view_settings.view_transform = "Filmic"
try:
    scene.view_settings.look = "AgX - Punchy"  # plain AgX looks washed out
except TypeError:
    pass  # look not available with this view transform
# Punchy darkens the picture. Sunlit sets need little correction, dark ones need more.
if spec.get("setting") in ("indoor-room", "cave", "space", "underwater"):
    scene.view_settings.exposure = 0.7
else:
    scene.view_settings.exposure = {"day": 0.15, "sunset": 0.4, "night": 2.2}.get(spec.get("timeOfDay"), 0.15)

# EEVEE quality. Samples are the main cost per frame; 32 keeps a 45 s video near the
# RENDER_BUDGET_MINUTES default (measure with `npm run blender:smoke -- --timing`).
eevee = scene.eevee
eevee.taa_render_samples = int(spec.get("samples", 32))
eevee.use_shadows = True
if hasattr(eevee, "use_gtao"):
    eevee.use_gtao = True  # ambient occlusion: grounds characters and props
if hasattr(eevee, "use_volumetric_shadows"):
    eevee.use_volumetric_shadows = False  # costly; fog/underwater look fine without
if hasattr(eevee, "volumetric_tile_size"):
    eevee.volumetric_tile_size = "8"

# ---- world + set -----------------------------------------------------------
# sets.py lives next to this script; Blender doesn't add the script's folder to the path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sets  # noqa: E402

setting = sets.build(
    setting=spec.get("setting"),
    time_of_day=spec.get("timeOfDay", "day"),
    style=style,
    frames=frames,
    fps=fps,
    seed=spec["sceneId"],
)
print("set", setting)

# ---- actors ----------------------------------------------------------------
STAGE_HALF_WIDTH = 2.2  # world units at |x|=1 → stays inside the 9:16 centre crop


actor_objects = []  # every imported object, for the rim light and camera framing


def import_actor(actor):
    before = set(bpy.data.objects)
    actions_before = set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=actor["modelPath"])
    new = [o for o in bpy.data.objects if o not in before]
    actor_objects.extend(new)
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

# ---- rim light --------------------------------------------------------------
def rim_light():
    """A light behind the actors that outlines them against the background."""
    bpy.ops.object.light_add(type="AREA", location=(-3, 5.5, 4.5))
    rim = bpy.context.object
    rim.name = "rim"
    rim.data.size = 3
    rim.data.energy = 400 if spec.get("timeOfDay") == "night" else 1500
    rim.data.use_shadow = False  # cheaper, and trees behind the actors can't block it
    rim.rotation_euler = (Vector((0, 1, 1.2)) - rim.location).to_track_quat("-Z", "Y").to_euler()
    if not hasattr(rim, "light_linking"):
        return
    # light the actors only, so there's no bright patch on the ground
    linked = bpy.data.collections.new("rim_receivers")
    for o in actor_objects:
        if o.type == "MESH":
            linked.objects.link(o)
    rim.light_linking.receiver_collection = linked


rim_light()

# ---- camera ----------------------------------------------------------------
LENS, SENSOR = 40, 36
HALF_VIEW = SENSOR / 2 / LENS  # half the square frame's width, per unit of distance
HALF_CROP = HALF_VIEW * 9 / 16  # the same for the 9:16 platform crop
FILL = 0.9  # actors may use this much of the crop's width
MIN_DISTANCE, MAX_DISTANCE = 5.2, 12.0
ORBIT = math.radians(20)
PAN = 0.25
# Aiming below the actors' middle lifts them in the frame, clear of the captions.
AIM = Vector((0, 1, 0.8))


def actor_points():
    """Corners of the actors' bounds, sampled over the scene so gestures and steps count too."""
    points = []
    for f in sorted({round(1 + (frames - 1) * i / 7) for i in range(8)}):
        scene.frame_set(f)
        deps = bpy.context.evaluated_depsgraph_get()
        for o in actor_objects:
            if o.type == "MESH":
                e = o.evaluated_get(deps)
                points += [e.matrix_world @ Vector(c) for c in e.bound_box]
    scene.frame_set(1)
    return points


def fit_distance(points, yaws=(0.0,), shifts=(0.0,)):
    """Closest camera distance that keeps every actor inside the 9:16 crop."""
    need = MIN_DISTANCE
    for p in points:
        x0, y0 = p.x - AIM.x, p.y - AIM.y
        for yaw in yaws:
            x = x0 * math.cos(yaw) + y0 * math.sin(yaw)
            y = -x0 * math.sin(yaw) + y0 * math.cos(yaw)
            for s in shifts:
                need = max(need, abs(x - s) / (HALF_CROP * FILL) - y)
    return min(need, MAX_DISTANCE)


move = spec.get("camera", "static")
distance = fit_distance(
    actor_points(),
    yaws=(-ORBIT, 0.0, ORBIT) if move == "orbit" else (0.0,),
    shifts=(-PAN, PAN) if move in ("pan-left", "pan-right") else (0.0,),
)
print(f"camera {move} distance {distance:.2f}")

target = bpy.data.objects.new("target", None)
scene.collection.objects.link(target)
target.location = AIM
rig = bpy.data.objects.new("cam_rig", None)
scene.collection.objects.link(rig)
rig.location = AIM
bpy.ops.object.camera_add()
cam = bpy.context.object
cam.parent = rig
cam.location = (0, -distance, 0.6)
cam.data.lens = LENS
cam.data.sensor_width = SENSOR
c = cam.constraints.new("TRACK_TO")
c.target = target
c.track_axis, c.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"
scene.camera = cam

if move == "push-in":
    cam.location.y = -distance * 1.35; cam.keyframe_insert("location", frame=1)
    cam.location.y = -distance; cam.keyframe_insert("location", frame=frames)
elif move == "orbit":
    rig.rotation_euler.z = -ORBIT; rig.keyframe_insert("rotation_euler", frame=1)
    rig.rotation_euler.z = ORBIT; rig.keyframe_insert("rotation_euler", frame=frames)
elif move in ("pan-left", "pan-right"):
    s = 1 if move == "pan-right" else -1
    for o in (rig, target):
        o.location.x = -PAN * s; o.keyframe_insert("location", frame=1)
        o.location.x = PAN * s; o.keyframe_insert("location", frame=frames)

bpy.ops.render.render(animation=True)
print("rendered", spec["out"])
