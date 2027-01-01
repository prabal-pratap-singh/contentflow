"""
Render one scene from a SceneSpec JSON (written by src/services/renderers/renderer.ts).

    blender -b --factory-startup -P blender/render_scene.py -- scene.json

Builds the scene's set (spec.setting + spec.timeOfDay, see sets.py), imports each actor's GLB,
plays the requested actions one after the other (acting.py; falls back to a procedural motion if the
model has no matching clip), films them in one or more shots (shots.py) and renders an H.264 MP4 with
EEVEE. Targets Blender 4.x.
Actors stay inside the centre 9:16 band, which is all that is rendered by default.
"""
import json
import math
import os
import random
import sys

import bpy
import numpy as np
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

# EEVEE quality. Samples are the main cost per frame; these keep a 45 s video within RENDER_BUDGET_MINUTES
# (measure with `npm run blender:smoke -- --timing`). 20 are within about 1% of a picture with 200; going to
# 32 costs 20 more minutes for next to nothing, and so does a denoiser for 5. Don't drop a light's shadow to
# save time: without the ceiling light's, the actors seem to float.
OUTDOORS = {"meadow", "forest", "riverbank", "lake", "park", "ocean", "beach", "desert", "snow", "sky", "space", "alien-planet", "farm", "cave"}
in_room = spec.get("setting") in ROOMS
eevee = scene.eevee
eevee.taa_render_samples = int(spec.get("samples", 20 if in_room or spec.get("setting") in OUTDOORS else 32))
eevee.use_shadows = True
# Half a frame's worth of movement, like a film camera: quick movements look smooth instead of jerky.
scene.render.use_motion_blur = True
scene.render.motion_blur_shutter = 0.5
if hasattr(eevee, "use_gtao"):
    eevee.use_gtao = True  # ambient occlusion: grounds characters and props
if hasattr(eevee, "use_volumetric_shadows"):
    eevee.use_volumetric_shadows = False  # costly; fog/underwater look fine without
if hasattr(eevee, "volumetric_tile_size"):
    eevee.volumetric_tile_size = "8"

# ---- world + set -----------------------------------------------------------
# sets.py lives next to this script; Blender doesn't add the script's folder to the path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import acting  # noqa: E402
import effects  # noqa: E402
import motions  # noqa: E402
import sets  # noqa: E402
import shots  # noqa: E402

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


measures_of = {}  # holder → its height, its extent (what fills the picture) and how far its origin is above its feet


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
        sizes.append((holder, scale, extent, low, high))
    biggest = max((scale * extent for _, scale, extent, _, _ in sizes), default=1.0)
    largest = min(LARGEST, 3.8) if swimmers else LARGEST  # long ones need room at the sides
    zoom = min(max(1.0, CLOSE_UP / biggest), largest / biggest)
    for holder, scale, extent, low, high in sizes:
        scale *= max(zoom, SMALLEST / (scale * extent))
        holder.scale = [scale] * 3
        measures_of[holder] = ((high - low) * scale, extent * scale, -low * scale)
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
seats, divers = {}, {}  # who sits, with where their hips are; who swims like a person: holder → movement


def shared_motion(holder, armatures, action, speed):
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
        if divers.get(holder) != "swim":
            divers[holder] = motion
    elif motion in WET:
        motion = "walk" if motion == "swim" else "idle"
    # two talkers shouldn't move in step, but what happens once starts at the beginning
    start = 0 if motion in motions.ONCE else random.uniform(0, 3)
    hips = motions.play(rig, motion, fps, start=start, rate=speed)
    if motion.startswith("sit"):
        seats[holder] = hips
    return True


def seat(holder, hips, back):
    """Something to sit on, `back` behind the planned place: a wooden stool, or a block in the blocky styles."""
    k = holder.scale.x
    top = hips.z * k - 0.13 * PER_METRE + holder.location.z
    place = (holder.location.x + hips.x * k, holder.location.y + back + hips.y * k)
    wood = sets.material("seat", "#a8713f", rough=0.7)
    if style in ("roblox", "minecraft"):
        sets.cube("seat", (*place, top / 2), (0.62, 0.62, top), wood)
        return
    sets.cylinder("seat", (*place, top - 0.04), (0.3, 0.3, 0.08), wood, verts=24)
    for i in range(4):
        a = math.tau * (i + 0.5) / 4
        sets.cylinder("seat_leg", (place[0] + 0.19 * math.cos(a), place[1] + 0.19 * math.sin(a), (top - 0.08) / 2), (0.035, 0.035, top - 0.08), wood, verts=10)


def play_clip(holder, armatures, actions, name, speed=1.0):
    """Loop the clip for an action. Without one, loop the idle clip, so the model isn't frozen
    in its rest pose, and return False so the caller adds root motion too."""
    if not ("wav" in name.lower() and not UNDERWATER) and shared_motion(holder, armatures, name, speed):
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
# place at the end of it. How far they come (less in a room, where the wall is close) and how fast their legs go.
NATURAL = {"walk": 1.5, "run": 3.4, "sneak": 0.7, "stagger": 0.6}  # units per second
ROOM = 1.3 if in_room else 2.9
STEP_UP = 0.5  # who is going to sit stands this far in front of the seat
TURN = 0.45  # seconds to turn to the camera


class Act:
    """Everything one actor does in the scene."""

    def __init__(self, holder, objects, actions, wanted, starts):
        self.holder, self.objects = holder, objects
        self.parts = acting.schedule(wanted, frames, fps, starts)
        names = [motions.named(a) for a, *_ in self.parts]
        armatures = [o for o in objects if o.type == "ARMATURE"]
        on_foot = holder not in swimmers and not UNDERWATER
        self.sits = [i for i, n in enumerate(names) if n in ("sit", "sit-talk") and on_foot and any(motions.can_play(a, "sit") for a in armatures)]
        # walks: part → distance. Together they stay within the room there is behind the planned place.
        self.walks = {i: NATURAL[n] * (b - a + 1) / fps for i, ((_, a, b, _), n) in enumerate(zip(self.parts, names)) if n in NATURAL and on_foot}
        # on the way to a seat they come from the side, or they'd walk through it
        self.entries = {i for i in self.walks if self.sits and i < self.sits[0]}
        ahead = sum(w for i, w in self.walks.items() if i not in self.entries)
        aside = sum(w for i, w in self.walks.items() if i in self.entries)
        for i in self.walks:
            if self.sits and self.sits[0] < i < self.sits[-1]:
                self.walks[i] = 0.0  # there is one seat, so they have to stay with it
            self.walks[i] *= min(1.0, 1.6 / aside if i in self.entries else ROOM / ahead)
        self.alone = []  # parts for which the model has no clip
        clips = {a: [] for a in armatures}
        for i, (action, first, last, speed) in enumerate(self.parts):
            if i in self.walks:
                natural = NATURAL[names[i]] * (last - first + 1) / fps
                speed = min(1.0, max(0.7, self.walks[i] / natural))
            if not play_clip(holder, armatures, actions, action, speed):
                self.alone.append(i)
                self.walks.pop(i, None)
            for a in armatures:
                clips[a].append(a.animation_data.action if a.animation_data else None)
        self.entries &= set(self.walks)
        if len(self.parts) > 1:
            for a, played in clips.items():
                if any(played):
                    acting.join(a, played, self.parts, frames, fps)

    def perform(self):
        """Moves the actor over the stage. Called when everybody has their place."""
        holder = self.holder
        side = -1 if holder.location.x < 0 else 1
        x, y, z, turn = (np.zeros(frames) for _ in range(4))
        seated = None
        for i, (_, first, last, _) in reversed(list(enumerate(self.parts))):
            here = slice(first - 1, last)
            t = np.linspace(0, 1, last - first + 1)
            if i in self.sits:
                seated = y[here][0]
            elif self.sits:  # clear of the seat
                y[here] -= STEP_UP
            if i in self.entries:
                x[here] += side * self.walks[i] * (1 - t)
                x[:first - 1] += side * self.walks[i]
                turn[here] = math.radians(-85 * side)
            elif i in self.walks:
                y[here] += self.walks[i] * (1 - t)
                y[:first - 1] += self.walks[i]
        x, y = (acting.smooth(v, fps, 0.5 if self.sits else acting.BLEND) for v in (x, y))
        turn = acting.smooth(turn, fps, TURN)
        weights = acting.weights_of(self.parts, frames, fps)
        for i in self.alone:
            action, first, _, _ = self.parts[i]
            extra = np.array([acting.own_motion(action, (f - first + 1) / fps) for f in range(1, frames + 1)])
            extra[:, 1] *= min(1.0, measures_of[holder][1])  # small ones jump less high
            extra *= weights[i][:, None]
            x, z, turn = x + extra[:, 0], z + extra[:, 1], turn + extra[:, 2]
        self.path = [Vector(p) for p in zip(x, y, z)]
        if seated is not None:
            seat(holder, seats[holder], seated)
        start, heading = holder.location.copy(), holder.rotation_euler.z
        self.home = start
        if any(np.ptp(v) > 1e-6 for v in (x, y, z, turn)):
            action = bpy.data.actions.new(holder.name)
            for k, v in enumerate((x, y, z)):
                acting.write(action, "location", k, start[k] + v)
            acting.write(action, "rotation_euler", 2, heading + turn)
            holder.animation_data_create().action = action  # only now: an action without curves isn't played
        else:
            holder.location = start + self.path[0]

    def walked(self, f):
        """How far from the planned place in frame f, along the ground."""
        p = self.path[min(max(f, 1), frames) - 1]
        return Vector((p.x, p.y, 0))

    def arrived(self):
        """The frame from which the actor is in the picture (they may come in from the side)."""
        return max((self.parts[i][2] for i in self.entries), default=1)


def ancestors(o):
    while o.parent:
        o = o.parent
        yield o


def samples(first, last, count):
    return sorted({round(first + (last - first) * i / (count - 1)) for i in range(count)})


def bounds(objects, first=1, last=frames):
    """Corners of the objects' bounds, sampled over the scene so gestures and steps count too."""
    points = []
    for f in samples(first, last, 8):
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


cast, measured, acts = [], [], {}
for actor in spec["actors"]:
    holder, objects, actions, measures = import_actor(actor)
    measured.append((holder, actor.get("size") or {}, measures))
    cast.append((holder, objects))
    acts[actor["name"]] = Act(holder, objects, actions, actor.get("actions") or [actor["action"]], actor.get("starts"))
resize(measured)
for holder, motion in divers.items():
    if motion == "swim":  # seen from the side, like the fish
        holder.rotation_euler.z = math.radians(-SWIMMER_TURN if holder.location.x > 0 else SWIMMER_TURN)
    bpy.context.view_layer.update()
    holder.location.z += (0.45 if motion == "float" else 1.1) - min(p.z for p in bounds(dict(cast)[holder]))
spread(cast)
for act in acts.values():
    act.perform()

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
def head_of(act):
    """The bone at the base of the head: (armature, bone name), or None."""
    for o in act.objects:
        if o.type == "ARMATURE":
            heads = [b.name for b in o.data.bones if "head" in b.name.lower()]
            if heads:
                return o, min(heads, key=len)
    return None


def head_width(act, rig, bone):
    """How wide the head is, hair and hat included: everything that hangs on its bone."""
    xs = []
    for o in act.objects:
        group = o.vertex_groups.get(bone) if o.type == "MESH" and o.find_armature() == rig else None
        if group:
            place = act.holder.matrix_world.inverted() @ o.matrix_world
            xs += [(place @ v.co).x for v in o.data.vertices if any(g.group == group.index and g.weight > 0.5 for g in v.groups)]
    return (max(xs) - min(xs)) * act.holder.scale.x if xs else 0.0


def subject(act, first, last):
    """What the nearer views need to know about an actor: where the head is during the shot, how big it is
    and how much it moves. `at` is without the distance walked, which the camera follows."""
    height, extent, origin = measures_of[act.holder]
    upright = any(o.type == "ARMATURE" and motions.skeleton(o) for o in act.objects)
    found, spots = head_of(act), []
    for f in samples(first, last, 7):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        if found:
            rig, bone = found
            spots.append(rig.matrix_world @ rig.pose.bones[bone].head - act.walked(f))
        else:  # no head to be found: its upper half
            spots.append(act.holder.matrix_world.translation - act.walked(f) + Vector((0, 0, height * 0.6)))
    size, width = 0.3 * extent, 0.0
    if found:
        rig, bone = found
        base = origin + act.holder.scale.z * (act.holder.matrix_world.inverted() @ rig.matrix_world @ rig.data.bones[bone].head_local).z
        size = min(0.6 * height, max(height - base, 0.12 * extent))
        width = head_width(act, rig, bone)
    low, high = min(p.z for p in spots), max(p.z for p in spots)
    at = sum(spots, Vector()) / len(spots)
    body = []
    if not upright:
        for f in samples(first, last, 12):
            body += [p - act.walked(f) for p in bounds(act.objects, f, f)]
    return dict(at=Vector((at.x, at.y, (low + high) / 2)), body=body, head_size=size, head_width=width, extent=height if upright else extent,
                travel=max(high - low, 1.2 * (max(p.x for p in spots) - min(p.x for p in spots))), upright=upright)


happenings = effects.timed(spec.get("effects"), frames, fps)
beats = sorted({first for act in acts.values() for _, first, _, _ in act.parts[1:]} | {e["first"] for e in happenings if e["first"] > 1})
everybody = list(acts.values())


def middle(f):
    """Where the actors are, for the focus."""
    return sum((a.home + a.walked(f) for a in everybody), Vector()) / len(everybody) if everybody else shots.AIM


def in_the_way(act, first, last):
    """→ blocked(frame): how much of the actor's head is hidden from a camera position by something else."""
    mine = {o.name for o in act.objects}

    def blocked(eye, spot, size):
        hidden = 0
        for f in samples(first, last, 3):
            scene.frame_set(f)
            deps = bpy.context.evaluated_depsgraph_get()
            start = eye + act.walked(f)
            for dx, dz in ((0, 0), (-0.3, 0), (0.3, 0), (0, 0.35), (0, -0.35), (-0.3, -0.5), (0.3, -0.5)):
                way = spot + act.walked(f) + Vector((dx * size, -0.4 * size, dz * size)) - start
                hit, _, _, _, what, _ = scene.ray_cast(deps, start, way.normalized(), distance=way.length)
                hidden += hit and what.name not in mine
        return hidden

    return blocked


def wide_frame(first, last, move):
    """The camera for a shot of everybody."""
    # somebody who comes in from the side is allowed to start outside the picture
    seen = [p for act in everybody for p in bounds(act.objects, min(max(first, act.arrived()), last), last)]
    return shots.wide(seen, move, room=1.12 if effects.needs_room(happenings) else 1.0)


planned = shots.plan(spec.get("shots") if acts else None, spec.get("camera", "static"), frames, fps, beats)
planned = effects.in_view(planned, happenings, shots.NEAR, fps)
wides = {n: wide_frame(a, b, s.get("move") or "static") for n, (s, a, b) in enumerate(planned) if s.get("view", "wide") not in shots.NEAR}
if happenings:
    def top_of(act, first, last):
        """The highest point of an actor in a part of the scene."""
        return max((p.z for p in bounds(act.objects, first, last)), default=0.0)

    nearest = min((w["distance"] for w in wides.values()), default=shots.MIN_DISTANCE)
    effects.build(happenings, acts, top_of, nearest, spec, frames, fps, scene)

for number, (shot, first, last) in enumerate(planned):
    view, move = shot.get("view", "wide"), shot.get("move") or "static"
    star = acts.get(shot.get("on")) or next(iter(everybody), None)
    if view not in shots.NEAR:
        shots.film(scene, number, first, last, "wide", move, wides[number], lambda f: Vector(), middle)
    else:
        what = subject(star, first, last)
        face = what["at"] - Vector((0, 0.35 * what["head_size"], 0))
        shots.film(scene, number, first, last, view, move, shots.near(view, what, in_the_way(star, first, last)), star.walked, lambda f: face + star.walked(f))
scene.frame_set(1)

# Blender's default shadow maps are finer than the picture can show
for light in bpy.data.lights:
    light.shadow_maximum_resolution = 0.01 if in_room else 0.004

bpy.ops.render.render(animation=True)
print("rendered", spec["out"])
