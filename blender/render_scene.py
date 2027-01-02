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

# modules live next to this script; Blender doesn't add the script's folder to the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import giantsun  # noqa: E402

giant_sun = giantsun.wanted(spec)
if giant_sun:
    spec["timeOfDay"] = "sunset"
on_cliff = spec.get("setting") == "cliff"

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
if giant_sun:
    scene.view_settings.look = "None"
    scene.view_settings.view_transform = giantsun.VIEW
    scene.view_settings.exposure = giantsun.EXPOSURE

# EEVEE quality. Samples are the main cost per frame; these keep a 45 s video within RENDER_BUDGET_MINUTES
# (measure with `npm run blender:smoke -- --timing`). 20 are within about 1% of a picture with 200; going to
# 32 costs 20 more minutes for next to nothing, and so does a denoiser for 5. Don't drop a light's shadow to
# save time: without the ceiling light's, the actors seem to float.
OUTDOORS = {"meadow", "forest", "riverbank", "lake", "park", "ocean", "beach", "desert", "snow", "sky", "space", "alien-planet", "farm", "cave", "cliff"}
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
import acting  # noqa: E402
import archery  # noqa: E402
import cliff  # noqa: E402
import effects  # noqa: E402
import faces  # noqa: E402
import fxkit  # noqa: E402
import gait  # noqa: E402
import giants  # noqa: E402
import interact  # noqa: E402
import motions  # noqa: E402
import sets  # noqa: E402
import shots  # noqa: E402
import tables  # noqa: E402

setting = sets.build(
    setting=spec.get("setting"),
    time_of_day=spec.get("timeOfDay", "day"),
    style=style,
    frames=frames,
    fps=fps,
    seed=spec.get("place") or spec["sceneId"],
    giant_sun=giant_sun,
)
if giant_sun:
    giantsun.rise(scene, sets._style, frames, 0.085 if on_cliff else giantsun.HIGH)
if on_cliff:  # further away and almost level, so the rock and the depth below it can be seen
    shots.AIM, shots.MIN_DISTANCE, shots.MAX_DISTANCE, shots.UP = Vector((0, 1, 0.3)), 6.2 if len(spec["actors"]) == 1 else 7.2, 13.0, 0.1
print("set", setting)
set_parts = [o for o in scene.objects if o.parent is None]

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
    ahead_of[holder] = max((-p.y for p in pts), default=0.0)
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


too_big = set()  # holders of giants (giants.py)
ahead_of = {}  # holder → how far its nose is in front of its origin, in its own units
measures_of = {}  # holder → its height, its extent (what fills the picture) and how far its origin is above its feet


def resize(cast):
    """Scales the actors to their real sizes, so they're in proportion to each other.

    What fills the picture is an actor's extent: its height, or for long ones a bit less than
    their length. If even the biggest is small (a fox on its own) all are enlarged together, as
    in a close-up, and if it's huge all are made smaller, unless there is room for a giant behind
    the stage (giants.py): then everybody has their real size. The one exception to real proportions:
    nobody gets smaller than SMALLEST, or a bee next to a person couldn't be seen."""
    sizes = []
    for holder, real, (low, high, length) in cast:
        tall, length = max(high - low, 1e-3), max(length, 1e-3)
        scale = (real["length"] / max(length, tall) if "length" in real else real.get("height", ADULT) / tall) * PER_METRE
        extent = max(length, tall) / 1.1 if holder in swimmers else max(tall, length / 1.5)
        sizes.append((holder, scale, extent, low, high))
    biggest = max((scale * extent for _, scale, extent, _, _ in sizes), default=1.0)
    largest = min(LARGEST, 3.8) if swimmers else LARGEST  # long ones need room at the sides
    zoom = min(max(1.0, CLOSE_UP / biggest), largest / biggest)
    if not swimmers:
        too_big.update(giants.pick([(holder, scale * extent) for holder, scale, extent, _, _ in sizes], LARGEST, spec.get("setting")))
    if too_big:
        zoom = 1.0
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
    "walk": ("walk", "swimming_normal", "swim", "run", "fast_flying"),
    "run": ("run", "sprint", "gallop", "walk", "swimming_fast", "fast_flying"),
    "jump": ("jump", "hop", "swimming_impulse"),
    "dance": ("dance", "dancing", "cheer"),
    "look-around": ("look", "survey"),
    "point": ("point", "interact"),
    "sit": ("sit",),
    "eat": ("eating", "eat", "peck"),
    "fly": ("fly", "flap"),
    "flap": ("flap", "fly"),
    "screech": ("screech", "flap"),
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
strides = {}  # (holder, "walk" or "run") → how fast its steps take it forward, where that is known exactly
seats, divers = {}, {}  # who sits, with where their hips are; who swims like a person: holder → movement


def shared_motion(holder, armatures, action, speed, steps):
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
    hips = motions.play(rig, motion, fps, start=start, rate=speed, stride=steps)
    if rig.name in motions.forward:
        strides[holder.name, str(action)] = motions.forward[rig.name] * rig.matrix_world.to_scale().z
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


def play_clip(holder, armatures, actions, name, speed=1.0, steps=1.0):
    """Loop the clip for an action. Without one, loop the idle clip, so the model isn't frozen
    in its rest pose, and return False so the caller adds root motion too."""
    if not ("wav" in name.lower() and not UNDERWATER) and shared_motion(holder, armatures, name, speed, steps):
        return True
    for a in armatures:
        if not a.animation_data:
            continue
        for t in a.animation_data.nla_tracks:
            t.mute = True
        exact = find_clip(actions, name.lower())
        if name in ("walk", "run") and not UNDERWATER and gait.legs_of(a):
            strides[holder.name, name] = gait.walk(a, holder, fps, speed, name == "run", exact, find_clip(actions, "idle"), steps) / speed
            return True
        match = exact or find_clip(actions, "idle")
        if not match:
            return False
        if exact:
            if name == "walk" and "run" in match.name.lower():
                speed *= 0.6  # it has no other steps than these
            match = gait.paced(match, speed)
        a.animation_data.action = match
        for fc in match.fcurves:
            if not any(m.type == "CYCLES" for m in fc.modifiers):
                fc.modifiers.new("CYCLES")
        return exact is not None
    return False


# Walking on the spot looks odd, so whoever walks or runs comes towards the camera and is at their planned
# place at the end of it. They go as fast as their own steps take them (gait.pace), or their feet would slide;
# these units per second are for models without feet. With more time than room they take a curve, go a bit slower
# and take smaller steps.
NATURAL = {"walk": 0.9, "run": 1.8, "sneak": 0.6, "stagger": 0.6}
SLOWEST, SMALLEST = 0.75, 0.35  # times the normal speed, times the normal steps
ROOM = 1.3 if in_room else 2.9
RUN_UP = 1.3 if in_room else 4.2  # the sets keep this clear (sets.away_from_stage)
STEP_UP = 0.5  # who is going to sit stands this far in front of the seat
TURN = 0.45  # seconds to turn to the camera


def point_on_time(wanted, starts):
    """Nobody points at something that isn't there yet: that waits until it appears."""
    coming = [(e["first"] - 1) / fps for e in happenings if not e.get("already") and e["effect"] in effects.OVERHEAD]
    starts = [*(starts or []), *[None] * len(wanted)][:len(wanted)]
    if not coming:
        return starts
    shown = 0
    for i, a in enumerate(wanted):
        if motions.named(a) != "point" or getattr(a, "to", None) not in (None, "effect"):
            continue
        said = starts[i]
        there = [t for t in coming if said is not None and t <= said + 0.3]
        if not there:  # the one that comes next
            starts[i] = coming[min(shown, len(coming) - 1)] if said is None else min(t for t in coming)
        shown += 1
    return starts


class Act:
    """Everything one actor does in the scene."""

    def __init__(self, name, holder, objects, actions, wanted, starts, enter, others):
        self.name, self.holder, self.objects = name, holder, objects
        self.swims = holder in swimmers
        self.giant = None  # giants.Giant for who doesn't fit on the stage
        # who has hands can cook and eat at a table; `work` is the kind of table
        self.hands = holder not in swimmers and not UNDERWATER and any(o.type == "ARMATURE" and len(interact.arms_of(o)) == 2 for o in objects)
        self.work, self.sits_there, self.table = None, False, None
        starts = point_on_time(wanted, starts)
        if self.hands:
            wanted, starts, enter, self.work, self.sits_there = tables.plan(wanted, starts, enter)
        self.parts = acting.schedule(wanted, frames, fps, starts, grazes=not any(o.type == "ARMATURE" and motions.can_play(o, "eat") for o in objects))
        self.parts = acting.leave_late(self.parts, fps, "look-around" if len(self.parts) == 1 else "idle")
        names = [motions.named(a) for a, *_ in self.parts]
        self.trips = interact.trips(self.parts, names, enter, others)
        armatures = [o for o in objects if o.type == "ARMATURE"]
        on_foot = holder not in swimmers and not UNDERWATER
        self.sits = []
        if on_foot and any(motions.can_play(a, "sit") for a in armatures):
            for i, (n, (action, *_)) in enumerate(zip(names, self.parts)):  # who eats something after sitting down stays where they are
                if n in ("sit", "sit-talk") or self.sits_there or (i - 1 in self.sits and self.hands and tables.works(action)):
                    self.sits.append(i)
        self.names, self.clips_of, self.armatures, self.enter = names, actions, armatures, enter
        # with the bow (archery.py); who sits or floats keeps doing that
        self.shoots = [i for i, n in enumerate(names) if n == "shoot" and on_foot and not self.sits]
        self.plans, self.archer, self.props, self.back, self.fps = {}, None, [], 0.0, fps
        self.walks = {i: 0.0 for i, n in enumerate(names) if n in NATURAL and on_foot and i not in self.trips}  # part → how far
        # on the way to a seat they come from the side, or they'd walk through it
        self.entries = {i for i in self.walks if self.sits and i < self.sits[0]}
        self.rates, self.steps, self.routes = {}, {}, {}  # part → how fast and how big its steps are, and the way they take
        self.grounded = on_foot and not self.sits
        self.animate()

    def animate(self):
        """One movement out of the clips for all parts."""
        self.alone = []  # parts for which the model has no clip
        clips = {a: [] for a in self.armatures}
        for i, (action, _, _, speed) in enumerate(self.parts):
            if i in self.plans and self.archer:
                for a in self.armatures:
                    clips[a].append(self.archer.clip(i, self.plans[i]) if a is self.archer.rig else a.animation_data and a.animation_data.action)
                    if a is self.archer.rig:
                        a.animation_data.action = clips[a][-1]
                continue
            # pointing at something and giving are made by interact.py, on top of standing still
            aimed = action == "give" or (self.names[i] == "point" and (getattr(action, "to", None) or happenings))
            if self.hands and tables.works(action):  # made by tables.py, in the same way
                action = "sit" if i in self.sits else "idle"
            elif self.names[i] in tables.WORK:
                action = "idle"
            if not play_clip(self.holder, self.armatures, self.clips_of, "idle" if aimed or self.names[i] == "shoot" else action, self.rates.get(i, speed), self.steps.get(i, 1.0)):
                self.alone.append(i)
            for a in self.armatures:
                clips[a].append(a.animation_data.action if a.animation_data else None)
        if len(self.parts) > 1:
            for a, played in clips.items():
                if any(played):
                    acting.join(a, played, self.parts, frames, fps)

    def pace(self, i, steps=1.0):
        """How fast the steps of a part take the actor forward at their normal speed, in units per second."""
        action, name = self.parts[i][0], self.names[i]
        if (name, steps) not in self.paces:
            chance = random.getstate()
            meshes = [o for o in self.objects if o.type == "MESH"]
            found = None
            if play_clip(self.holder, self.armatures, self.clips_of, action, 1.0, steps):
                found = strides.get((self.holder.name, str(action))) or gait.pace(meshes, self.holder.rotation_euler.z, 1.5, fps, scene)
            random.setstate(chance)
            natural = NATURAL.get(name, 0.9) * min(1.3, max(0.5, measures_of[self.holder][0] / 1.8))
            self.paces[name, steps] = found if found and found > 0.25 * natural * steps else natural
        return self.paces[name, steps]

    def fit(self, i, speed):
        """Makes the steps of a part take the actor forward at this speed: slower ones first, then also smaller ones."""
        share, steps = speed / self.pace(i), 1.0
        if share < SLOWEST and (self.holder.name, str(self.parts[i][0])) in strides:
            rate = max(SLOWEST, math.sqrt(share))
            for _ in range(3):
                steps = round(min(1.0, max(SMALLEST, steps * speed / (rate * self.pace(i, steps)))), 3)
        self.steps[i], self.rates[i] = steps, min(1.7, speed / self.pace(i, steps))

    def set_out(self, acts, homes, widths, edge):
        """Fits the steps to the ways, now that everybody has their size and place."""
        self.paces = {}
        if not (self.walks or self.trips):
            return
        seconds = {i: (self.parts[i][2] - self.parts[i][1] + 1) / fps for i in (*self.walks, *self.trips)}
        if self.trips:
            x, y, _ = interact.travel(self, acts, homes, widths, edge, frames)
            gone = np.hypot(np.diff(x, prepend=x[0]), np.diff(y, prepend=y[0]))
            for i in self.trips:
                _, first, last, _ = self.parts[i]
                self.fit(i, max(0.15 * self.pace(i), gone[first:last].sum() / seconds[i]))
        for group, room in ((self.entries, 2.6), (set(self.walks) - self.entries, 0.8 if self.enter == "here" else max(0.6, (RUN_UP if "run" in self.names else ROOM) - self.back))):  # who was there already doesn't start far away again
            group = sorted(i for i in group if not (self.sits and self.sits[0] < i < self.sits[-1]))  # there is one seat, so they have to stay with it
            wanted = sum(self.pace(i) * seconds[i] for i in group)
            for i in group:
                far = self.pace(i) * seconds[i]
                self.walks[i] = length = far * min(1.0, room / wanted)
                if i not in self.entries:
                    widest = 0.5 if in_room else 1.1 if len(acts) == 1 else 0.7
                    self.routes[i], length = gait.route(length, far, seconds[i], widest, 1 if self.holder.location.x > 0 else -1)
                self.fit(i, length / seconds[i])
        self.animate()

    def home_at(self, gone):
        """The planned place, and how far along their way they are."""
        return Vector((self.holder.location.x + gone, self.holder.location.y, 0))

    def take_aim(self, acts, homes, widths, edge):
        """Works out the shots with the bow, once it's known who stands where."""
        acts = {n: a for n, a in acts.items() if n in homes}  # nobody shoots at a giant
        ways = {}

        def gone(act, f):
            if act.name not in ways:
                ways[act.name] = interact.travel(act, acts, homes, widths, edge, frames)[0]
            return float(ways[act.name][f - 1])

        self.plans = archery.plans(self, acts, gone, widths, {n: measures_of[a.holder][0] for n, a in acts.items()})
        rig = next((a for a in self.armatures if archery.fits(a)), None)
        if rig:
            self.archer = archery.Archer(rig, next(iter(self.plans.values()))["flip"])
            self.archer.prepare(self.plans)
            self.props += self.archer.props
            actor_objects.extend(self.archer.props)
            self.animate()
            self.archer.equip(self.plans, frames)

    def perform(self, acts, homes, widths, edge):
        """Moves the actor over the stage. Called when everybody has their place."""
        self.set_out(acts, homes, widths, edge)
        if self.shoots:
            self.take_aim(acts, homes, widths, edge)
        holder = self.holder
        side = -1 if holder.location.x < 0 else 1
        x, y, z, turn = (np.zeros(frames) for _ in range(4))
        aside, ahead, way_there = (np.zeros(frames) for _ in range(3))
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
            elif i in self.routes:
                aside[here], ahead[here], way_there[here] = (v(t) for v in self.routes[i])
                ahead[:first - 1] += self.walks[i]
            elif i in self.plans:
                turn[here] = self.plans[i]["heading"] - self.holder.rotation_euler.z
        x, y = (acting.smooth(v, fps, 0.5 if self.sits else acting.BLEND) for v in (x, y))
        # a bit only: that would cut off the corners of a way, and the feet would slide
        x, y = x + acting.smooth(aside, fps, 0.1), y + acting.smooth(ahead, fps, 0.1)
        start, heading = holder.location.copy(), holder.rotation_euler.z
        self.facing = math.degrees(heading)
        gone, aside, way = interact.travel(self, acts, homes, widths, edge, frames)
        x, y = x + acting.smooth(gone, fps), y + acting.smooth(aside, fps)
        turn = np.where(np.isnan(way), turn, np.radians(np.nan_to_num(way)) - heading)
        turn = acting.smooth(turn, fps, TURN) + acting.smooth(way_there, fps, 0.15)
        weights = acting.weights_of(self.parts, frames, fps)
        for i in self.alone:
            action, first, _, _ = self.parts[i]
            extra = np.array([acting.own_motion(action, (f - first + 1) / fps) for f in range(1, frames + 1)])
            extra[:, 1] *= min(1.0, measures_of[holder][1])  # small ones jump less high
            extra[:, 2] *= 0.45 if self.long else 1.0  # a cow that turns needs a lot of room
            extra *= weights[i][:, None]
            x, z, turn = x + extra[:, 0], z + extra[:, 1], turn + extra[:, 2]
        self.path = [Vector(p) for p in zip(x, y, z)]
        if seated is not None:
            seat(holder, seats[holder], seated)
        self.home, self.heading, self.turn = start, heading, turn
        self.stands = 0.0 if self.swims else -start.z  # from the model's origin to its feet
        if any(np.ptp(v) > 1e-6 for v in (x, y, z, turn)):
            action = bpy.data.actions.new(holder.name)
            for k, v in enumerate((x, y, z)):
                acting.write(action, "location", k, start[k] + v)
            acting.write(action, "rotation_euler", 2, heading + turn)
            holder.animation_data_create().action = action  # only now: an action without curves isn't played
        else:
            holder.location = start + self.path[0]

    def plant(self):
        """Lifts the actor where its feet would go into the ground."""
        if not self.grounded:
            return
        meshes = [o for o in self.objects if o.type == "MESH"]
        steps = [self.parts[i][1:3] for i in (*self.walks, *self.trips) if i not in self.alone]
        lift = gait.planted(meshes, frames, fps, scene, steps) if meshes else np.zeros(frames)
        if np.abs(lift).max() < 0.003:
            return
        self.path = [p + Vector((0, 0, z)) for p, z in zip(self.path, lift)]
        data = self.holder.animation_data
        action = data.action if data and data.action else bpy.data.actions.new(self.holder.name)
        for curve in [c for c in action.fcurves if c.data_path == "location" and c.array_index == 2]:
            action.fcurves.remove(curve)
        acting.write(action, "location", 2, np.array([self.home.z + p.z for p in self.path]))
        self.holder.animation_data_create().action = action

    def turn_more(self, extra):
        """Turns the whole body, on top of what it does already."""
        self.turn = self.turn + extra
        data = self.holder.animation_data
        if not (data and data.action):
            action = bpy.data.actions.new(self.holder.name)
            acting.write(action, "rotation_euler", 2, self.heading + self.turn)
            self.holder.animation_data_create().action = action
            return
        for curve in [c for c in data.action.fcurves if c.data_path == "rotation_euler" and c.array_index == 2]:
            data.action.fcurves.remove(curve)
        acting.write(data.action, "rotation_euler", 2, self.heading + self.turn)

    def heading_at(self, f):
        return float(self.heading + self.turn[min(max(f, 1), frames) - 1])

    def place(self, f):
        """Where the model's origin is in frame f."""
        return self.home + self.path[min(max(f, 1), frames) - 1]

    def left(self):
        """The frame in which the actor starts to walk out of the picture."""
        return min((self.parts[i][1] for i, (kind, _) in self.trips.items() if kind == "exit"), default=frames + 1)

    def walked(self, f):
        """How far from the planned place in frame f, along the ground."""
        p = self.path[min(max(f, 1), frames) - 1]
        return Vector((p.x, p.y, 0))

    def arrived(self):
        """The frame from which the actor is in the picture (they may come in from the side)."""
        return max([self.parts[i][2] for i in self.entries] + [self.parts[i][2] for i, (kind, _) in self.trips.items() if kind == "enter"], default=1)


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
        widths[holder] = max(xs) - min(xs)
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


def head_of(act):
    """The bone at the base of the head: (armature, bone name), or None."""
    for o in act.objects:
        if o.type == "ARMATURE":
            heads = [b.name for b in o.data.bones if "head" in b.name.lower()]
            if heads:
                return o, min(heads, key=len)
    return None


cast, measured, acts, widths = [], [], {}, {}
happenings = effects.timed(spec.get("effects"), frames, fps)
fxkit.begin(scene, frames, fps)
for actor in spec["actors"]:
    holder, objects, actions, measures = import_actor(actor)
    measured.append((holder, actor.get("size") or {}, measures))
    cast.append((holder, objects))
    wanted = actor.get("actions") or [actor["action"]]
    aims = zip(wanted, actor.get("targets") or [None] * len(wanted), actor.get("shows") or [None] * len(wanted))
    others = [a["name"] for a in spec["actors"] if a is not actor]
    acts[actor["name"]] = Act(actor["name"], holder, objects, actions, [acting.Do(*a) for a in aims], actor.get("starts"), actor.get("enter"), others)
resize(measured)
for holder, motion in divers.items():
    if motion == "swim":  # seen from the side, like the fish
        holder.rotation_euler.z = math.radians(-SWIMMER_TURN if holder.location.x > 0 else SWIMMER_TURN)
    bpy.context.view_layer.update()
    holder.location.z += (0.45 if motion == "float" else 1.1) - min(p.z for p in bounds(dict(cast)[holder]))
spread([(holder, objects) for holder, objects in cast if holder not in too_big])
on_stage = {name: act for name, act in acts.items() if act.holder not in too_big}
archery.step_back(on_stage, scene)
homes = {name: act.holder.location.copy() for name, act in on_stage.items()}
wide_by = {name: widths[act.holder] for name, act in on_stage.items()}
edge = interact.edges(homes, wide_by, *({n: measures_of[a.holder][k] for n, a in on_stage.items()} for k in (0, 1)), half=giants.NEAREST * giants.WIDE if too_big else None) if on_stage else {}
for act in acts.values():
    if act.holder in too_big:
        act.giant = giants.Giant(act, list(on_stage.values()), head_of(act))
for act in acts.values():  # four legs: longer than wide
    act.front = ahead_of[act.holder] * act.holder.scale.x
    act.long = act.holder not in swimmers and act.front > 0.75 * widths.get(act.holder, 9.0)
for act in on_stage.values():
    act.perform(acts, homes, wide_by, edge)
for act in on_stage.values():
    act.plant()
for act in acts.values():
    act.tall, act.hands = measures_of[act.holder][0], act.hands and not act.giant
    if not act.giant:
        tables.measure(act, interact.arms_of)
tables.furnish(list(on_stage.values()), spec.get("setting"))


def footprint(actors, reach=0.07):
    """(least x, most x, least y, most y) of where they touch the ground or come near it, over the whole scene."""
    found = []
    for f in samples(1, frames, min(60, max(8, frames // 6))):
        scene.frame_set(f)
        deps = bpy.context.evaluated_depsgraph_get()
        for o in (o for act in actors for o in act.objects if o.type == "MESH"):
            e = o.evaluated_get(deps)
            co = np.empty(len(e.data.vertices) * 3, np.float32)
            e.data.vertices.foreach_get("co", co)
            at = np.c_[co.reshape(-1, 3), np.ones(len(co) // 3)] @ np.array(e.matrix_world).T
            low = at[at[:, 2] < reach]
            if len(low):
                found.append((*low[:, :2].min(0), *low[:, :2].max(0)))
    scene.frame_set(1)
    if not found:
        return -0.4, 0.4, 0.7, 1.3
    a = np.array(found)
    return a[:, 0].min(), a[:, 2].max(), a[:, 1].min(), a[:, 3].max()


if on_cliff:
    cliff.rock(footprint(acts.values()), len(acts), [e["effect"] for e in happenings])


def in_picture(actors, first, last):
    """The places that actors take up in a shot. Somebody who comes in from the side is allowed to start outside
    the picture, and to leave it at the end."""
    seen = []
    for act in actors:
        end = min(last, act.left())
        if end > first or len(actors) == 1:
            end = max(end, first)
            seen += bounds([*act.objects, *act.props], min(max(first, act.arrived()), end), end)
    return seen


giant_view = None
if too_big:
    giant_view = giants.View(in_picture(list(on_stage.values()), 1, frames), effects.needs_room(happenings))
    ground = giants.Ground(set_parts)
    for giant, (left, right) in giants.sides([a.giant for a in acts.values() if a.giant]).items():
        giant.perform(giant_view, ground, left, right, frames, fps)
    giants.clear([a.giant for a in acts.values() if a.giant], giant_view, set_parts, frames)

# ---- faces -------------------------------------------------------------------
# lids and a mouth; the rim light below has to shine on them as well
scene.frame_set(1)
bpy.context.view_layer.update()
moods = {a["name"]: a.get("mood") for a in spec["actors"]}
for act in acts.values():
    try:
        actor_objects.extend(faces.build(act, (head_of(act) or (None, None))[1], spec.get("words") or [], frames, fps, spec["sceneId"], moods.get(act.name), happenings))
    except Exception as e:  # a model with an unusual face still can be filmed
        print(f"face {act.name}: {e!r}")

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
        if o.type == "MESH" and not any(p in too_big for p in ancestors(o)):  # a giant is behind this light
            linked.objects.link(o)
    rim.light_linking.receiver_collection = linked


if actor_objects:  # with nothing to link to, it would light the whole set
    rim_light()

# ---- camera ----------------------------------------------------------------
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
    found, spots, face = head_of(act), [], []
    corners = None if found else getattr(act, "face", None)  # a fish has no bone for its head, but it has a face
    for f in samples(first, last, 7):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        if found:
            rig, bone = found
            spots.append(rig.matrix_world @ rig.pose.bones[bone].head - act.walked(f))
        elif corners:
            face += [p - act.walked(f) for p in corners()]
            spots.append(sum(face[-len(corners()):], Vector()) / len(corners()))
        else:  # no head and no face to be found: near the top, or the middle of a fish
            spots.append(act.holder.matrix_world.translation - act.walked(f) + Vector((0, 0, 0 if act.swims else height * 0.78)))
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
    if face:
        size = max(p.z for p in face) - min(p.z for p in face)
    return dict(at=Vector((at.x, at.y, (low + high) / 2)), body=body, face=face, heading=act.heading_at((first + last) // 2), head_size=size, head_width=width, extent=height if upright else extent,
                travel=max(high - low, 1.2 * (max(p.x for p in spots) - min(p.x for p in spots))), upright=upright, table=act.table)


beats = sorted({first for act in acts.values() for _, first, _, _ in act.parts[1:]} | {e["first"] for e in happenings if e["first"] > 1})
everybody = list(acts.values())
sharp = list(on_stage.values()) or everybody


def middle(f):
    """Where the actors are, for the focus."""
    return sum((a.home + a.walked(f) for a in sharp), Vector()) / len(sharp) if sharp else shots.AIM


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
    if giant_view:
        return giant_view.frame()
    return shots.wide(in_picture(everybody, first, last), move, room=1.12 if effects.needs_room(happenings) else 1.0)


planned = shots.plan(spec.get("shots") if acts else None, spec.get("camera", "static"), frames, fps, beats)
planned = effects.in_view(planned, happenings, shots.NEAR, fps)
WHOLE_BODY = (*interact.TRAVEL, "jump", "dance", "throw", "push", "give", "shoot", "fly", "flap", "point", "get-up")


def worth_a_look(first, last):
    """Who can be seen from near for a while without missing something that only a wide shot shows."""
    if any(first - 1.5 * fps < e["first"] <= last and e["effect"] in effects.OVERHEAD for e in happenings):
        return None
    does = {name: [n for n, (_, a, b, _) in zip(act.names, act.parts) if a <= last and b >= first] for name, act in acts.items()}
    if any(n in WHOLE_BODY for names in does.values() for n in names):
        return None
    rank = {name: 0 if "talk" in names or "sit-talk" in names else 1 if any(n in interact.HANDS_BUSY for n in names) else 2
            for name, names in does.items() if acts[name].left() > last}
    return min(rank, key=rank.get, default=None)


if spec.get("longestWide") and not giant_view:
    planned = shots.break_up(planned, spec["longestWide"], worth_a_look, fps)
wides = {n: wide_frame(a, b, s.get("move") or "static") for n, (s, a, b) in enumerate(planned) if s.get("view", "wide") not in shots.NEAR}
spots = {}
if happenings:
    def top_of(act, first, last):
        """The highest point of an actor in a part of the scene."""
        if isinstance(act, giants.OnStage):
            return act.top(first, last)
        return max((p.z for p in bounds(act.objects, first, last)), default=0.0)

    nearest = min((w["distance"] for w in wides.values()), default=shots.MIN_DISTANCE)
    if giant_view:
        nearest = giant_view.like_usual()
    there = {name: giants.OnStage(act.giant, giant_view) if act.giant else act for name, act in acts.items()}
    close_by = np.zeros(frames)
    for shot, first, last in planned:
        if shot.get("view", "wide") in shots.NEAR:
            star = acts.get(shot.get("on")) or next(iter(everybody), None)
            close_by[first - 1:last] = 2 if star and star.giant else 1
    spots = effects.build(happenings, there, top_of, nearest, spec, frames, fps, scene, close_by)

heights = {name: measures_of[act.holder][0] for name, act in acts.items()}
stage = interact.perform(acts, spots, happenings, heights, head_of, frames, fps, scene)

for number, (shot, first, last) in enumerate(planned):
    view, move = shot.get("view", "wide"), shot.get("move") or "static"
    star = acts.get(shot.get("on")) or next(iter(everybody), None)
    if view not in shots.NEAR:
        shots.film(scene, number, first, last, "wide", move, wides[number], lambda f: Vector(), middle)
    elif star.giant:
        frame = star.giant.near(giant_view, view == "close-up", first, last)
        for act in on_stage.values() if frame["crowded"] else ():
            giants.leave_out(giants.parts_of(act), first, last, frames)
        giants.leave_out([o for o in bpy.data.objects if o.name.startswith("butterfly")], first, last, frames)  # they'd fly across its face
        shots.film(scene, number, first, last, view, move, frame, lambda f: Vector(), star.giant.face)
    else:
        what = subject(star, first, last)
        face = what["at"] - Vector((0, 0.35 * what["head_size"], 0))
        shots.film(scene, number, first, last, view, move, shots.near(view, what, in_the_way(star, first, last)), star.walked, lambda f: face + star.walked(f))
faces.look(everybody, stage, scene, frames, fps)
fxkit.shake_cameras(scene)
scene.frame_set(1)

# Blender's default shadow maps are finer than the picture can show
for light in bpy.data.lights:
    light.shadow_maximum_resolution = 0.01 if in_room else 0.004

bpy.ops.render.render(animation=True)
print("rendered", spec["out"])
