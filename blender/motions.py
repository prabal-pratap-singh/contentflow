"""
Plays the shared movements (assets/props/motions.npz, made by build_motions.py) on any character that
stands upright, whatever its skeleton: the ready-made people, the cube people, creatures with one-piece
arms and legs, and the people of make_character.py.

    motions.play(armature, "talk", fps=30, start=12)  → True when it could

Each bone is turned as far from its rest pose as the library's bone is from its T-pose. Where the two
rest poses differ (arms hanging instead of stretched out) that difference is added first.
"""
import os
import re

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "props", "motions.npz")
FPS = 30  # of the file

# What a script may ask for, and the movement that shows it. The first word found in the action counts.
WORDS = (
    ("sit-talk", "sit-talk"), ("sit", "sit"), ("shake", "shake-head"), ("disagree", "shake-head"), ("nod", "nod"), ("agree", "nod"),
    ("fold", "fold-arms"), ("cross", "fold-arms"), ("sneak", "sneak"), ("crouch", "crouch"), ("hide", "crouch"), ("push", "push"),
    ("pick", "pick-up"), ("grab", "pick-up"), ("take", "pick-up"), ("eat", "eat"), ("drink", "eat"), ("taste", "eat"), ("throw", "throw"),
    ("swim", "swim"), ("float", "float"), ("dive", "swim"), ("harvest", "harvest"), ("plant", "plant"), ("dig", "plant"), ("repair", "fix"),
    ("fix", "fix"), ("build", "fix"), ("phone", "phone"), ("call", "phone"), ("get-up", "get-up"), ("wake", "get-up"), ("stagger", "stagger"),
    ("look", "look-around"), ("search", "look-around"), ("point", "point"), ("show", "point"), ("explain", "talk"), ("talk", "talk"),
    ("speak", "talk"), ("danc", "dance"), ("celebrat", "dance"), ("jump", "jump"), ("hop", "jump"), ("run", "run"), ("jog", "run"),
    ("walk", "walk"), ("idle", "idle"), ("stand", "idle"),
)

ONCE = ("jump", "pick-up", "eat", "throw", "plant", "harvest", "get-up", "point", "nod", "shake-head")  # begin at their beginning

_data = None


def named(action):
    action = action.lower().replace("_", "-").replace(" ", "-")
    return next((motion for word, motion in WORDS if re.search(rf"(^|-){word}", action)), None)


def load():
    global _data
    if _data is None:
        raw = np.load(FILE)
        _data = {k: raw[k] for k in raw.files}
    return _data


def length(motion):
    """Seconds that a movement takes at its normal speed."""
    return (len(load()[f"{motion}/hips"]) - 1) / FPS


FINGERS = {"Index": "index", "Middle": "middle", "Ring": "ring", "Pinky": "pinky", "Thumb": "thumb"}


def skeleton(rig):
    """How this rig's bones match the library's: [(bone, library bone or limb, next bone), …] from the
    hips outwards, and the bone that carries the hips. None when it isn't built like a person."""
    have = rig.data.bones
    if "UpperArm.L" in have and "UpperLeg.L" in have and "LowerArm.L" in have and "Torso" in have and "Body" in have and "Foot.L" in have and "MidLeg.L" not in have:
        hand = "Wrist" if "Wrist.L" in have else "Fist"
        pairs = [("Body", "pelvis", None), ("Hips", "pelvis", None), ("Abdomen", "spine_01", None)]
        pairs += [("Torso", "spine_02", None), ("Chest", "spine_03", None)] if "Chest" in have else [("Torso", "spine_03", None)]
        pairs += [("Neck", "neck_01", None), ("Head", "Head", None)]
        for side in "LR":
            low = side.lower()
            fingers = [b for b in have if b.name.endswith("." + side) and b.name[:-3] in FINGERS]
            first = min((b.name for b in fingers if b.name.startswith("Middle")), default=None)
            hand_bone = f"{hand}.{side}" if f"{hand}.{side}" in have else None
            pairs += [(f"Shoulder.{side}", f"clavicle_{low}", None), (f"UpperArm.{side}", f"upperarm_{low}", f"LowerArm.{side}"),
                      (f"LowerArm.{side}", f"lowerarm_{low}", hand_bone or first)]
            if hand_bone:
                pairs.append((hand_bone, f"hand_{low}", first))
            for b in sorted(fingers, key=lambda b: b.name):
                number = int(b.name[-3])
                if number <= 3:
                    pairs.append((b.name, f"{FINGERS[b.name[:-3]]}_0{number}_{low}", None))
            pairs += [(f"UpperLeg.{side}", f"thigh_{low}", f"LowerLeg.{side}"), (f"LowerLeg.{side}", f"calf_{low}", f"Foot.{side}"), (f"Foot.{side}", f"foot_{low}", None)]
        return [p for p in pairs if p[0] in have], "Body"
    lower = {b.name.lower(): b.name for b in have}
    if all(n in lower for n in ("root", "arm.l", "arm.r", "leg.l", "leg.r", "head")) and ("torso" in lower or "body" in lower):
        pairs = [("root", "pelvis*", None), ("torso" if "torso" in lower else "body", "spine_03", None), ("head", "Head", None)]
        pairs += [(f"{limb}.{side}", f"{limb}_{side}", "tip") for limb in ("arm", "leg") for side in "lr"]
        return [(lower[a], b, c) for a, b, c in pairs], lower["root"]
    return None


def can_play(rig, action):
    return bool(named(action) and skeleton(rig))


def play(rig, action, fps, start=0.0, rate=1.0):
    """Gives the rig an action that loops the movement, starting `start` seconds into it, at `rate` times
    its normal speed. Returns where the hips are (in the rig's own units), or None."""
    motion, found = named(action), skeleton(rig)
    if not motion or not found:
        return None
    data = load()
    pairs, carrier = found
    library = {n: i for i, n in enumerate(data["bones"])}
    limb_index = {n: i for i, n in enumerate(data["limbs"])}
    heads = {n: Vector(h) for n, h in zip(data["bones"], data["heads"])}
    turns = data[f"{motion}/turns"].astype(np.float32) / 32767
    hips, limbs = data[f"{motion}/hips"], data[f"{motion}/limbs"]
    count = len(turns)
    bones = rig.data.bones
    rest = {b.name: b.matrix_local for b in bones}
    one_piece = any(n == "arm_l" for _, n, _ in pairs)

    def tip(name):
        b = bones[name]
        return b.tail_local if (b.tail_local - b.head_local).length > 1e-3 else b.head_local

    # what to add before the library's turn: from this rig's rest pose to a T-pose
    onto_rest = {}
    next_of = {"upperarm": "lowerarm", "lowerarm": "hand", "thigh": "calf", "calf": "foot"}
    for name, source, following in pairs:
        part = source.rsplit("_", 1)[0]
        if following and following != "tip" and part in next_of:
            mine = bones[following].head_local - bones[name].head_local
            theirs = heads[f"{next_of[part]}_{source[-1]}"] - heads[source]
            onto_rest[name] = mine.rotation_difference(theirs)
        else:
            onto_rest[name] = Quaternion()
    foot_bones = [n for n, s, _ in pairs if s.startswith("foot_")]
    leg_bones = [n for n, s, _ in pairs if s in ("leg_l", "leg_r")]
    upper_leg = next(n for n, s, _ in pairs if s in ("thigh_l", "leg_l"))
    ground = min((bones[n].head_local.z for n in foot_bones), default=min((tip(n).z for n in leg_bones), default=0.0))
    leg = bones[upper_leg].head_local.z - (0.0 if foot_bones else ground)
    # arms of stocky characters would go through their body when they hang down
    shoulder = next(n for n, s, _ in pairs if s in ("upperarm_l", "arm_l"))
    stocky = not one_piece and abs(bones[shoulder].head_local.x) / bones[shoulder].head_local.z > 0.16

    order = [b.name for b in bones]  # parents come before their children
    matched = {n: s for n, s, _ in pairs}
    follow = {f"Foot.{x}": f"LowerLeg.{x}" for x in "LR"} if foot_bones else {}
    order.sort(key=lambda n: (n in follow, 0))  # feet hang on the legs, though their parent is the root
    relative = {b.name: (rest[b.parent.name].inverted() @ rest[b.name]) if b.parent else rest[b.name] for b in bones}
    curves = {n: [] for n in matched}
    lowest, sat = [], []
    for f in range(count):
        pose = {}
        for name in order:
            parent = bones[name].parent
            free = (pose[parent.name] if parent else Matrix()) @ relative[name]  # where it is when it isn't turned
            source = matched.get(name)
            if source is None:
                pose[name] = free
                continue
            at = free.to_translation()
            if name in follow:
                at = pose[follow[name]] @ (rest[follow[name]].inverted() @ bones[name].head_local)
            if name == carrier:
                at = at + Vector(hips[f]) * leg
            if source == "pelvis*":
                turn = Quaternion()  # the legs hang on the same bone, so only its place changes
            elif source in limb_index:
                aim = Vector(limbs[f][limb_index[source]])
                if motion.startswith("sit") and source.startswith("leg"):
                    aim = Vector((0.1 if source.endswith("l") else -0.1, -1, -0.15))  # stiff legs stick out
                turn = (tip(name) - bones[name].head_local).rotation_difference(aim)
            else:
                turn = Quaternion(turns[f][library[source]]).normalized() @ onto_rest[name]
                if stocky and source.startswith(("upperarm", "lowerarm", "hand")):
                    side = 1 if source.endswith("l") else -1
                    down = max(0.0, -(turn @ (bones[name].head_local * 0 + Vector((side, 0, 0)))).z)
                    turn = Quaternion((0, 1, 0), np.radians(-24 * side * down)) @ turn
            pose[name] = Matrix.Translation(at) @ (turn @ rest[name].to_quaternion()).to_matrix().to_4x4()
            local = free.inverted() @ pose[name]
            curves[name].append((*local.to_translation(), *local.to_quaternion()))
        points = [pose[n].to_translation().z for n in foot_bones] or [(pose[n] @ rest[n].inverted() @ tip(n)).z for n in leg_bones]
        lowest.append(min(points))
        sat.append(pose[carrier].to_translation() if foot_bones else pose[upper_leg].to_translation())
    write(rig, motion, curves, carrier, set(follow), lowest, ground, one_piece, fps * (1 / rate), start, rest)
    return sum(sat, Vector()) / count


AIRBORNE = ("swim", "float", "jump", "sit", "sit-talk", "get-up")


def write(rig, motion, curves, carrier, feet, lowest, ground, one_piece, fps, start, rest):
    count = len(lowest)
    # the feet on the ground: in every frame for stiff legs, otherwise at their lowest point
    lift = np.zeros(count)
    if motion == "jump":
        lift += ground - lowest[0]
    elif motion not in AIRBORNE:
        lift += (ground - np.array(lowest)) if one_piece else ground - min(lowest)
    up = rest[carrier].to_quaternion().inverted() @ Vector((0, 0, 1))
    action = bpy.data.actions.new(f"motion_{motion}")
    period = (count - 1) * fps / FPS
    frames = 1 + np.arange(count) * fps / FPS - (start * fps) % period
    for name, values in curves.items():
        values = np.array(values, dtype=np.float64)
        for i in range(1, count):  # q and -q are the same turn: keep to one side, or the bone spins
            if np.dot(values[i, 3:], values[i - 1, 3:]) < 0:
                values[i, 3:] *= -1
        channels = [("rotation_quaternion", k, values[:, 3 + k]) for k in range(4)]
        if name == carrier:
            values[:, :3] += np.outer(lift, up)
        if name == carrier or name in feet:
            if name in feet:  # they don't hang on the carrier, so they're lifted with it
                mine = rest[name].to_quaternion().inverted() @ Vector((0, 0, 1))
                values[:, :3] += np.outer(lift, mine)
            channels += [("location", k, values[:, k]) for k in range(3)]
        for path, k, column in channels:
            curve = action.fcurves.new(f'pose.bones["{name}"].{path}', index=k)
            curve.keyframe_points.add(count)
            curve.keyframe_points.foreach_set("co", np.column_stack([frames, column]).ravel())
            curve.keyframe_points.foreach_set("interpolation", [1] * count)  # linear
            curve.modifiers.new("CYCLES")
            curve.update()
    for b in rig.pose.bones:
        b.matrix_basis.identity()
        b.rotation_mode = "QUATERNION"
    if not rig.animation_data:
        rig.animation_data_create()
    for track in rig.animation_data.nla_tracks:
        track.mute = True
    rig.animation_data.action = action
