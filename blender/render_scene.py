"""
Render one scene from a SceneSpec JSON (written by src/services/renderers/renderer.ts).

    blender -b --factory-startup -P blender/render_scene.py -- scene.json

Builds the scene's set (spec.setting + spec.timeOfDay, see sets.py), imports each actor's GLB,
plays the requested animation clip (falls back to a procedural motion if the model has no
matching clip), animates the camera and renders an H.264 MP4 with EEVEE. Targets Blender 4.x.
Actors stay inside the centre 9:16 band, which is all that is rendered by default.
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

ROOMS = ("indoor-room", "kitchen", "bedroom", "office", "spaceship")

# ---- render settings -------------------------------------------------------
for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        scene.render.engine = engine
        break
    except TypeError:
        continue
# `size` is the height. The view is set by the longer side, so a narrower picture shows exactly
# the middle of the square one.
scene.render.resolution_x = int(spec.get("width", spec["size"]))
scene.render.resolution_y = int(spec["size"])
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
if spec.get("setting") in (*ROOMS, "cave", "space", "underwater"):
    scene.view_settings.exposure = 0.7
else:
    scene.view_settings.exposure = {"day": 0.15, "sunset": 0.4, "night": 2.2}.get(spec.get("timeOfDay"), 0.15)

# EEVEE quality. Samples are the main cost per frame; 32 keeps a 45 s video near the
# RENDER_BUDGET_MINUTES default (measure with `npm run blender:smoke -- --timing`).
# Rooms have two big soft lights, whose shadows double the cost of a sample. Half the samples
# halves their render time, for a slight grain in the shadows. Don't drop a light's shadow
# instead: without the ceiling light's, the actors seem to float.
# The outdoor places are dense, so a sample costs more there; 20 look the same as 32 and keep them in budget.
OUTDOORS = {"meadow", "forest", "riverbank", "lake", "park", "ocean", "beach", "desert", "snow", "sky", "space", "alien-planet", "farm", "cave"}
in_room = spec.get("setting") in ROOMS
eevee = scene.eevee
eevee.taa_render_samples = int(spec.get("samples", 16 if in_room else 20 if spec.get("setting") in OUTDOORS else 32))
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
import motions  # noqa: E402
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


SWIMMER_HEIGHT, SWIMMER_TURN = 1.3, 55
FLAT_TILT = 50  # rays: show their back instead of their edge
swimmers = set()  # holders of actors that swim


def is_swimmer(actions):
    names = " ".join(a.name.lower() for a in actions)
    return "swim" in names and "idle" not in names and "walk" not in names


def in_style(m):
    """The shared blocky models get the surface of the video's style: plastic, or pixels that move along
    with the body."""
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    if style == "roblox":
        bsdf.inputs["Roughness"].default_value = 0.35
        return
    new, link = nt.nodes.new, nt.links.new
    base = bsdf.inputs["Base Color"]
    if not base.is_linked:
        return
    snap, dice, level, mix = new("ShaderNodeVectorMath"), new("ShaderNodeTexWhiteNoise"), new("ShaderNodeMapRange"), new("ShaderNodeMix")
    snap.operation, mix.data_type, mix.blend_type = "SNAP", "RGBA", "MULTIPLY"
    snap.inputs[1].default_value = (0.0613, 0.0613, 0.0613)  # about 16 pixels over the height of the body
    level.inputs["To Min"].default_value, level.inputs["To Max"].default_value = 0.8, 1.08
    mix.inputs["Factor"].default_value = 1.0
    link(new("ShaderNodeTexCoord").outputs["Generated"], snap.inputs[0])  # measured on the rest pose
    link(snap.outputs[0], dice.inputs["Vector"])
    link(dice.outputs["Value"], level.inputs["Value"])
    link(base.links[0].from_socket, mix.inputs[6])
    link(level.outputs[0], mix.inputs[7])
    link(mix.outputs[2], base)


def import_actor(actor):
    before = set(bpy.data.objects)
    actions_before = set(bpy.data.actions)
    options = {}
    if "disable_bone_shape" in bpy.ops.import_scene.gltf.get_rna_type().properties:
        # otherwise the importer adds a helper sphere that throws off size and framing
        options["disable_bone_shape"] = True
    bpy.ops.import_scene.gltf(filepath=actor["modelPath"], **options)
    new = [o for o in bpy.data.objects if o not in before]
    actor_objects.extend(new)
    holder = bpy.data.objects.new(f"actor_{actor['name']}", None)
    scene.collection.objects.link(holder)
    for o in new:
        if o.parent is None:
            o.parent = holder
    actions = [a for a in bpy.data.actions if a not in actions_before]
    for m in {s.material for o in new if o.type == "MESH" for s in o.material_slots if s.material}:
        if m.name.startswith("Atlas") and style in ("roblox", "minecraft"):
            in_style(m)
    # Measure the rest pose: the importer leaves some clip playing, and a grazing or crouching
    # pose would make the same model come out bigger in one scene than in the next.
    rigs = [o.data for o in new if o.type == "ARMATURE"]
    for r in rigs:
        r.pose_position = "REST"
    deps = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in new:
        if o.type == "MESH":
            e = o.evaluated_get(deps)
            pts += [e.matrix_world @ Vector(c) for c in e.bound_box]
    for r in rigs:
        r.pose_position = "POSE"
    low, high = (f((p.z for p in pts), default=d) for f, d in ((min, 0.0), (max, 1.0)))
    flat = sorted(max((p[k] for p in pts), default=1.0) - min((p[k] for p in pts), default=0.0) for k in range(2))
    holder.location = (actor["position"]["x"] * STAGE_HALF_WIDTH, actor["position"]["z"] * 2.0, 0)
    if is_swimmer(actions):
        swimmers.add(holder)
        if high - low < 0.35 * flat[0]:
            holder.rotation_mode = "ZYX"  # turn first, then tilt towards the camera
            holder.rotation_euler.x = math.radians(FLAT_TILT)
        # half turned, towards the middle: a fish seen head-on is hard to recognise
        holder.rotation_euler.z = math.radians(-SWIMMER_TURN if actor["position"]["x"] > 0 else SWIMMER_TURN)
    return holder, new, actions, (low, high, flat[1])


ADULT = 1.75  # metres
PER_METRE = 2.0 / ADULT  # the sets are built for people 2 units tall
SMALLEST, CLOSE_UP, LARGEST = 0.35, 1.7, 3.4 if in_room else 4.5


def resize(cast):
    """Scales the actors to their real sizes, so they're in proportion to each other.

    What fills the picture is an actor's extent: its height, or for long ones a bit less than
    their length. If even the biggest is small (a fox on its own) all are enlarged together, as
    in a close-up, and if it's huge (a T-rex) all are made smaller. The one exception to real
    proportions: nobody gets smaller than SMALLEST, or a bee next to a person couldn't be seen."""
    sizes = []
    for holder, real, (low, high, length) in cast:
        tall, length = max(high - low, 1e-3), max(length, 1e-3)
        scale = (real["length"] / max(length, tall) if "length" in real else real.get("height", ADULT) / tall) * PER_METRE
        extent = max(length, tall) / 1.1 if holder in swimmers else max(tall, length / 1.5)
        sizes.append((holder, scale, scale * extent, low, high))
    biggest = max((extent for _, _, extent, _, _ in sizes), default=1.0)
    largest = min(LARGEST, 3.8) if swimmers else LARGEST  # long ones need room at the sides
    zoom = min(max(1.0, CLOSE_UP / biggest), largest / biggest)
    for holder, scale, extent, low, high in sizes:
        scale *= max(zoom, SMALLEST / extent)
        holder.scale = [scale] * 3
        if holder in swimmers:  # fish hang in the water instead of standing
            holder.location.z = max(SWIMMER_HEIGHT, (high - low) / 2 * scale + 0.2) - (low + high) / 2 * scale
        else:  # feet on the ground wherever the model's origin is
            holder.location.z = -low * scale
        print(f"size {holder.name} {(high - low) * scale:.2f} high")
    bpy.context.view_layer.update()


# Downloaded models name their clips differently, so each action lists what to look for.
CLIP_NAMES = {
    "idle": ("idle", "stand", "breath", "survey", "swimming_normal", "swim", "flying"),
    "talk": ("talk", "speak", "chat"),
    "wave": ("wave", "waving", "greet", "hello"),
    "nod": ("yes", "nod"),
    "shake-head": ("no",),
    "walk": ("walk", "swimming_normal", "swim"),
    "run": ("run", "sprint", "gallop", "walk", "swimming_fast"),
    "jump": ("jump", "hop", "swimming_impulse"),
    "dance": ("dance", "dancing", "cheer"),
    "look-around": ("look", "survey"),
    "point": ("point", "interact"),
    "sit": ("sit",),
    "eat": ("eating", "eat", "peck"),
}


def find_clip(actions, name):
    for word in CLIP_NAMES.get(name, (name,)):
        # "no" is only a word of its own: it's also in "swimming_normal"
        hits = [a for a in actions if (word in a.name.lower() if len(word) > 2 else word == a.name.lower())]
        if hits:
            return min(hits, key=lambda a: len(a.name))  # "Walk" rather than "Walk_Carry"
    return None


UNDERWATER = spec.get("setting") == "underwater"
WET = ("swim", "float")
seats, divers = [], {}  # who sits, with where their hips are; who swims like a person: holder → movement


def shared_motion(holder, armatures, action):
    """People and creatures on two legs move with the shared library (motions.py), which has more and
    better movements than their own clips. Only a wave is their own."""
    rig = next((a for a in armatures if motions.can_play(a, action)), None)
    if not rig and UNDERWATER:  # whatever they do there, they have to stay afloat
        rig = next((a for a in armatures if motions.can_play(a, "float")), None)
    if not rig:
        return False
    motion = motions.named(action) or "float"
    if UNDERWATER:
        motion = "swim" if motion in ("walk", "run", "swim", "sneak", "push") else "float"
        divers[holder] = motion
    elif motion in WET:
        motion = "walk" if motion == "swim" else "idle"
    speed = PACE[motion][1] if motion in PACE else 1.0
    # two talkers shouldn't move in step, but what happens once starts at the beginning
    start = 0 if motion in motions.ONCE else random.uniform(0, 3)
    hips = motions.play(rig, motion, fps, start=start, rate=speed)
    if motion.startswith("sit"):
        seats.append((holder, hips))
    return True


def seat(holder, hips):
    """Something to sit on: a wooden stool, or a block in the blocky styles."""
    k = holder.scale.x
    top = hips.z * k - 0.13 * PER_METRE + holder.location.z
    place = (holder.location.x + hips.x * k, holder.location.y + hips.y * k)
    wood = sets.material("seat", "#a8713f", rough=0.7)
    if style in ("roblox", "minecraft"):
        sets.cube("seat", (*place, top / 2), (0.62, 0.62, top), wood)
        return
    sets.cylinder("seat", (*place, top - 0.04), (0.3, 0.3, 0.08), wood, verts=24)
    for i in range(4):
        a = math.tau * (i + 0.5) / 4
        sets.cylinder("seat_leg", (place[0] + 0.19 * math.cos(a), place[1] + 0.19 * math.sin(a), (top - 0.08) / 2), (0.035, 0.035, top - 0.08), wood, verts=10)


def play_clip(holder, armatures, actions, name):
    """Loop the clip for an action. Without one, loop the idle clip, so the model isn't frozen
    in its rest pose, and return False so the caller adds root motion too."""
    if not ("wav" in name.lower() and not UNDERWATER) and shared_motion(holder, armatures, name):
        return True
    for a in armatures:
        if not a.animation_data:
            continue
        for t in a.animation_data.nla_tracks:
            t.mute = True
        exact = find_clip(actions, name.lower())
        match = exact or find_clip(actions, "idle")
        if not match:
            return False
        a.animation_data.action = match
        for fc in match.fcurves:
            if not any(m.type == "CYCLES" for m in fc.modifiers):
                fc.modifiers.new("CYCLES")
        return exact is not None
    return False


# Walking on the spot looks odd, so whoever walks or runs comes towards the camera and is at their planned
# place at the end. How far they come (less in a room, where the wall is close) and how fast their legs go.
SECONDS = frames / fps
NATURAL = {"walk": 1.5, "run": 3.4, "sneak": 0.7, "stagger": 0.6}  # units per second
ROOM = 1.3 if in_room else 2.9
PACE = {}
for gait, natural in NATURAL.items():
    way = min(natural * SECONDS, ROOM)
    PACE[gait] = (way, min(1.0, max(0.7, way / SECONDS / natural)))


def approach(holder, gait):
    y = holder.location.y
    for f, back in ((1, PACE[gait][0]), (frames, 0.0)):
        holder.location.y = y + back
        holder.keyframe_insert("location", index=1, frame=f)
    for fc in holder.animation_data.action.fcurves:
        for point in fc.keyframe_points:
            point.interpolation = "LINEAR"


def procedural(holder, action):
    """Fallback motion on the actor root so every scene has life."""
    x0, y0, z0 = holder.location
    turn = holder.rotation_euler.z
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
        holder.location = (x, y0, z0 + z)
        holder.rotation_euler.z = turn + rz
        holder.keyframe_insert("location", frame=f)
        holder.keyframe_insert("rotation_euler", frame=f)


def ancestors(o):
    while o.parent:
        o = o.parent
        yield o


def bounds(objects):
    """Corners of the objects' bounds, sampled over the scene so gestures and steps count too."""
    points = []
    for f in sorted({round(1 + (frames - 1) * i / 7) for i in range(8)}):
        scene.frame_set(f)
        deps = bpy.context.evaluated_depsgraph_get()
        for o in objects:
            if o.type == "MESH":
                e = o.evaluated_get(deps)
                corners = e.bound_box
                if o.find_armature() and any(p in swimmers for p in ancestors(o)):
                    # turned sideways, a long body's box is much wider than the body itself
                    corners = [v.co for v in e.data.vertices]
                points += [e.matrix_world @ Vector(c) for c in corners]
    scene.frame_set(1)
    return points


GAP = 0.15  # space between neighbours


def spread(cast):
    """Move actors apart, keeping their order, when they'd overlap at their planned positions.
    Long, low swimmers are stacked instead."""
    spans, heights = [], []
    for holder, objects in cast:
        points = bounds(objects)
        xs = [p.x for p in points] or [holder.location.x]
        zs = [p.z for p in points] or [0.0]
        heights.append(max(zs) - min(zs))
        spans.append((holder, min(xs), max(xs)))
    spans.sort(key=lambda s: s[0].location.x)
    step = max(heights, default=0.0) + 0.1
    if len(spans) > 1 and all(holder in swimmers for holder, _, _ in spans) and step <= 1.7:
        # long, low swimmers go above and below each other: side by side they'd fill the
        # width and end up tiny
        for i, (holder, lo, hi) in enumerate(spans):
            holder.location.x += (i - (len(spans) - 1) / 2) * (hi - lo) * 0.55 - (lo + hi) / 2
            # the lower ones stay clear of the sea floor
            low = max(SWIMMER_HEIGHT - step / 2, step / 2 + 0.2)
            holder.location.z += low - SWIMMER_HEIGHT + (step if i % 2 else 0)
        return
    if all(b[1] - a[2] >= GAP for a, b in zip(spans, spans[1:])):
        return
    x = -(sum(hi - lo for _, lo, hi in spans) + GAP * (len(spans) - 1)) / 2
    for holder, lo, hi in spans:
        holder.location.x += x - lo
        x += hi - lo + GAP


cast, needs_motion, measured, walkers = [], [], [], []
for actor in spec["actors"]:
    holder, objects, actions, measures = import_actor(actor)
    measured.append((holder, actor.get("size") or {}, measures))
    cast.append((holder, objects))
    if not play_clip(holder, [o for o in objects if o.type == "ARMATURE"], actions, actor["action"]):
        needs_motion.append((holder, actor["action"]))
    elif motions.named(actor["action"]) in PACE and holder not in swimmers and holder not in divers:
        walkers.append((holder, motions.named(actor["action"])))
resize(measured)
for holder, motion in divers.items():
    if motion == "swim":  # seen from the side, like the fish
        holder.rotation_euler.z = math.radians(-SWIMMER_TURN if holder.location.x > 0 else SWIMMER_TURN)
    bpy.context.view_layer.update()
    holder.location.z += (0.45 if motion == "float" else 1.1) - min(p.z for p in bounds(dict(cast)[holder]))
spread(cast)
for holder, hips in seats:
    seat(holder, hips)
for holder, gait in walkers:
    approach(holder, gait)
for holder, action in needs_motion:  # after spread: this motion starts from the final position
    procedural(holder, action)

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


if actor_objects:  # with nothing to link to, it would light the whole set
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


def fit_distance(points, yaws=(0.0,), shifts=(0.0,)):
    """Closest camera distance that keeps every actor inside the 9:16 crop."""
    need = MIN_DISTANCE
    for p in points:
        x0, y0 = p.x - AIM.x, p.y - AIM.y
        for yaw in yaws:
            x = x0 * math.cos(yaw) + y0 * math.sin(yaw)
            y = -x0 * math.sin(yaw) + y0 * math.cos(yaw)
            need = max(need, (p.z - AIM.z) / (HALF_VIEW * 0.85) - y)  # tall ones: keep the head in
            for s in shifts:
                need = max(need, abs(x - s) / (HALF_CROP * FILL) - y)
    return min(need, MAX_DISTANCE)


move = spec.get("camera", "static")
distance = fit_distance(
    bounds(actor_objects),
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

# Blender's default shadow maps are finer than the picture can show
for light in bpy.data.lights:
    light.shadow_maximum_resolution = 0.01 if in_room else 0.004

bpy.ops.render.render(animation=True)
print("rendered", spec["out"])
