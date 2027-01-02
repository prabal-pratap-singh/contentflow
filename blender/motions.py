"""
Plays the shared movements (assets/props/motions.npz, made by build_motions.py) on any character that
stands upright, whatever its skeleton: the ready-made people, the cube people, creatures with one-piece
arms and legs, and the people of make_character.py.

    motions.play(armature, "talk", fps=30, start=12)  → True when it could

Each bone is turned as far from its rest pose as the library's bone is from its T-pose. Where the two
rest poses differ (arms hanging instead of stretched out) that difference is added first.
"""
import math
import os
import re

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "props", "motions.npz")
FPS = 30  # of the file
MADE = {"shoot": 140 / 30, "stir": 3.0, "set-table": 3.5}  # not in the file but worked out for every scene (archery.py, tables.py): how long it takes

# What a script may ask for, and the movement that shows it. The first word found in the action counts.
WORDS = (
    ("sit-talk", "sit-talk"), ("sit", "sit"), ("shake", "shake-head"), ("disagree", "shake-head"), ("nod", "nod"), ("agree", "nod"),
    ("set-table", "set-table"), ("set-the-table", "set-table"), ("lay-table", "set-table"), ("lay-the-table", "set-table"), ("serve", "set-table"),
    ("stir", "stir"), ("cook", "stir"), ("fry", "stir"), ("mix", "stir"),
    ("fold", "fold-arms"), ("cross", "fold-arms"), ("sneak", "sneak"), ("crouch", "crouch"), ("hide", "crouch"), ("push", "push"),
    ("pick", "pick-up"), ("grab", "pick-up"), ("take", "pick-up"), ("eat", "eat"), ("drink", "eat"), ("taste", "eat"), ("throw", "throw"), ("shoot", "shoot"), ("aim", "shoot"),
    ("swim", "swim"), ("float", "float"), ("dive", "swim"), ("harvest", "harvest"), ("plant", "plant"), ("dig", "plant"), ("repair", "fix"),
    ("fix", "fix"), ("build", "fix"), ("phone", "phone"), ("call", "phone"), ("get-up", "get-up"), ("wake", "get-up"), ("stagger", "stagger"),
    ("look", "look-around"), ("search", "look-around"), ("point", "point"), ("show", "point"), ("explain", "talk"), ("talk", "talk"),
    ("speak", "talk"), ("danc", "dance"), ("celebrat", "dance"), ("jump", "jump"), ("hop", "jump"), ("run", "run"), ("jog", "run"),
    ("walk", "walk"), ("idle", "idle"), ("stand", "idle"),
)

ONCE = ("jump", "pick-up", "eat", "throw", "shoot", "plant", "harvest", "get-up", "point", "nod", "shake-head")  # begin at their beginning

_data = None
forward = {}  # armature → how fast the steps of the last walk or run take it forward, in its own units per second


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
    if motion in MADE:
        return MADE[motion]
    return (len(load()[f"{motion}/hips"]) - 1) / FPS


FINGERS = {"Index": "index", "Middle": "middle", "Ring": "ring", "Pinky": "pinky", "Thumb": "thumb"}


# The library's fingers are nearly a fist in every movement. Only a lifted hand that holds something is like
# that; all others keep this part of the bend, as a hand at rest does.
HOLDING = ("pick-up", "eat", "throw", "harvest", "plant", "fix", "push", "point")
RELAXED = 0.4
# In these it even is the same fist from beginning to end. There, the fingers get a movement of their own: how far
# they're bent (1 is a fist), how much that changes, and how often per second.
ALIVE = {"idle": (0.36, 0.09, 0.35), "walk": (0.44, 0.10, 0.75), "run": (0.72, 0.08, 1.0), "stagger": (0.3, 0.16, 0.7), "dance": (0.3, 0.2, 1.0),
         "look-around": (0.36, 0.09, 0.35), "nod": (0.36, 0.08, 0.4), "shake-head": (0.34, 0.1, 0.4), "talk": (0.24, 0.16, 0.6), "sit-talk": (0.24, 0.16, 0.6), "sneak": (0.3, 0.1, 0.5)}
ORDER = ("index", "middle", "ring", "pinky", "thumb")
POINTING = {"index": 0.0, "middle": 0.85, "ring": 0.95, "pinky": 1.0, "thumb": 0.6}
GRASP = {"index": 0.42, "middle": 0.46, "ring": 0.5, "pinky": 0.54, "thumb": 0.3}


def fist(data, library):
    """{finger bone: how it's turned compared with its hand} when the hand is closed."""
    turns = data["idle/turns"][0].astype(np.float32) / 32767
    closed = {}
    for name, i in library.items():
        if name.rsplit("_", 2)[0] in ORDER:
            palm = Quaternion(turns[library[f"hand_{name[-1]}"]]).normalized()
            closed[name] = palm.inverted() @ Quaternion(turns[i]).normalized()
    return closed


def hand(rig, side, bends):
    """{finger bone: its own turn} for one hand ("l" or "r"), with every finger bent as far as `bends` says."""
    data, found = load(), skeleton(rig)
    closed = fist(data, {n: i for i, n in enumerate(data["bones"])})
    matched = {n: s for n, s, _ in found[0]} if found else {}
    out = {}
    for name, source in matched.items():
        if source not in closed or source[-1] != side:
            continue
        finger, parent = source.rsplit("_", 2)[0], rig.data.bones[name].parent
        above = matched.get(parent.name) if parent else None
        mine = Quaternion().slerp(closed[source], bends[finger])
        theirs = Quaternion().slerp(closed[above], bends[finger]) if above in closed else Quaternion()
        rest = rig.data.bones[name].matrix_local.to_quaternion()
        out[name] = rest.inverted() @ (theirs.inverted() @ mine) @ rest
    return out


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
            # Where a finger has four bones, the first one lies inside the palm and the joints are the other
            # three: bending that one would fold the palm itself.
            in_palm = {b.name[:-3] for b in fingers if b.name[-3] == "4"} - {"Thumb"}
            first = min((b.name for b in fingers if b.name.startswith("Middle") and int(b.name[-3]) > ("Middle" in in_palm)), default=None)
            hand_bone = f"{hand}.{side}" if f"{hand}.{side}" in have else None
            pairs += [(f"Shoulder.{side}", f"clavicle_{low}", None), (f"UpperArm.{side}", f"upperarm_{low}", f"LowerArm.{side}"),
                      (f"LowerArm.{side}", f"lowerarm_{low}", hand_bone or first)]
            if hand_bone:
                pairs.append((hand_bone, f"hand_{low}", first))
            for b in sorted(fingers, key=lambda b: b.name):
                number = int(b.name[-3]) - (b.name[:-3] in in_palm)
                if 1 <= number <= 3:
                    pairs.append((b.name, f"{FINGERS[b.name[:-3]]}_0{number}_{low}", None))
            pairs += [(f"UpperLeg.{side}", f"thigh_{low}", f"LowerLeg.{side}"), (f"LowerLeg.{side}", f"calf_{low}", f"Foot.{side}"), (f"Foot.{side}", f"foot_{low}", None)]
        return [p for p in pairs if p[0] in have], "Body"
    lower = {b.name.lower(): b.name for b in have}
    if all(n in lower for n in ("root", "arm.l", "arm.r", "leg.l", "leg.r", "head")) and ("torso" in lower or "body" in lower):
        pairs = [("root", "pelvis*", None), ("torso" if "torso" in lower else "body", "spine_03", None), ("head", "Head", None)]
        pairs += [(f"{limb}.{side}", f"{limb}_{side}", "tip") for limb in ("arm", "leg") for side in "lr"]
        return [(lower[a], b, c) for a, b, c in pairs], lower["root"]
    return None


def soles_of(rig, feet):
    """{foot: (its heel, its toe)}: the lowest points at the back and the front of what hangs on it."""
    found = {n: [] for n in feet}
    for o in bpy.data.objects:
        if o.type != "MESH" or o.find_armature() != rig:
            continue
        place = rig.matrix_world.inverted() @ o.matrix_world
        groups = {o.vertex_groups[n].index: n for n in feet if n in o.vertex_groups}
        for v in o.data.vertices:
            for g in v.groups:
                if g.group in groups and g.weight > 0.5:
                    found[groups[g.group]].append(place @ v.co)
    soles = {}
    for name, points in found.items():
        if points:
            low = min(p.z for p in points)
            under = [p for p in points if p.z < low + 0.25 * (max(q.z for q in points) - low)]
            soles[name] = (max(under, key=lambda p: p.y), min(under, key=lambda p: p.y))
    return soles


def can_play(rig, action):
    return bool(named(action) not in (None, *MADE) and skeleton(rig))


def play(rig, action, fps, start=0.0, rate=1.0, stride=1.0):
    """Gives the rig an action that loops the movement, starting `start` seconds into it, at `rate` times
    its normal speed. A smaller `stride` than 1 is for who has little room to walk or run. Returns where the hips are (in the rig's own units), or None."""
    motion, found = named(action), skeleton(rig)
    if not motion or not found:
        return None
    data = load()
    pairs, carrier = found
    library = {n: i for i, n in enumerate(data["bones"])}
    limb_index = {n: i for i, n in enumerate(data["limbs"])}
    closed = fist(data, library)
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
    lowest, sat, steps = [], [], []
    swing = {}
    upright = Quaternion()
    big = (JOG if motion == "run" else 1.0) * stride  # the library's run is a sprint
    if big < 1 and motion in ("walk", "run", "sneak"):  # smaller steps, around the middle of the movement
        for name, source, _ in pairs:
            if source.startswith(("thigh", "calf", "foot")):
                k = library[source]
                near = turns[:, k] * np.where(turns[:, k] @ turns[0, k] < 0, -1, 1)[:, None]
                swing[source] = Quaternion(near.mean(axis=0)).normalized()
        if motion == "run":  # nor does a jogger lean forward with the legs behind them
            upright = Quaternion((1, 0, 0), -(1 - big) * UPRIGHT)
    # legs in one piece: the foot goes back at an even speed while it's on the ground, or it would slide
    even = {}
    if one_piece and motion in ("walk", "run", "sneak"):
        for side, other in (("l", 0.0), ("r", 0.5)):
            round_ = (np.arange(count) / (count - 1) - np.argmin(limbs[:, limb_index["leg_l"], 1]) / (count - 1) + other) % 1.0
            far = {"walk": 0.42, "run": 0.6, "sneak": 0.3}[motion] * stride
            even[f"leg_{side}"] = far * np.where(round_ < 0.5, 4 * round_ - 1, np.cos(2 * np.pi * (round_ - 0.5)))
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
                if source in even:
                    aim = Vector((0, even[source][f], -math.sqrt(1 - even[source][f] ** 2)))
                if motion.startswith("sit") and source.startswith("leg"):
                    aim = Vector((0.1 if source.endswith("l") else -0.1, -1, -0.15))  # stiff legs stick out
                turn = (tip(name) - bones[name].head_local).rotation_difference(aim)
            else:
                turn = Quaternion(turns[f][library[source]]).normalized()
                if one_piece and motion == "run" and source == "spine_03":
                    turn = Quaternion().slerp(turn, 0.4)  # long stiff arms would reach into the ground
                if source in swing:
                    turn = swing[source].slerp(turn, big)
                    if not source.startswith("foot"):
                        turn = upright @ turn
                elif source.startswith(("pelvis", "spine")):
                    turn = upright @ turn
                if source[:-5] in FINGERS.values():
                    palm = Quaternion(turns[f][library[f"hand_{source[-1]}"]]).normalized()
                    finger = source.rsplit("_", 2)[0]
                    lifted = (limbs[f][limb_index[f"arm_{source[-1]}"]][2] + 0.95) / 0.25 if motion in HOLDING else 0.0
                    lifted = min(1.0, max(0.0, lifted))
                    if motion in ALIVE:
                        middle, much, often = ALIVE[motion]
                        rounds = max(1, round(often * (count - 1) / FPS))  # whole ones, so that it can be repeated
                        wave = math.sin(2 * math.pi * rounds * f / (count - 1) - 0.55 * ORDER.index(finger) + (2.2 if source[-1] == "l" else 0))
                        bend = middle + 0.04 * ORDER.index(finger) * (finger != "thumb") + much * wave
                        turn = palm @ Quaternion().slerp(closed[source], bend)
                    elif motion == "point":
                        bend = RELAXED + (POINTING[finger] - RELAXED) * lifted
                        turn = palm @ Quaternion().slerp(closed[source], bend)
                    else:
                        turn = palm @ Quaternion().slerp(palm.inverted() @ turn, RELAXED + (1 - RELAXED) * lifted)
                turn = turn @ onto_rest[name]
                if stocky and source.startswith(("upperarm", "lowerarm", "hand")):
                    side = 1 if source.endswith("l") else -1
                    down = max(0.0, -(turn @ (bones[name].head_local * 0 + Vector((side, 0, 0)))).z)
                    turn = Quaternion((0, 1, 0), np.radians(-24 * side * down)) @ turn
            pose[name] = Matrix.Translation(at) @ (turn @ rest[name].to_quaternion()).to_matrix().to_4x4()
            local = free.inverted() @ pose[name]
            if name in follow:
                steps.append((name, len(curves[name]), at, turn, free))
            curves[name].append((*local.to_translation(), *local.to_quaternion()))
        points = [pose[n].to_translation().z for n in foot_bones] or [(pose[n] @ rest[n].inverted() @ tip(n)).z for n in leg_bones]
        lowest.append(min(points))
        sat.append(pose[carrier].to_translation() if foot_bones else pose[upper_leg].to_translation())
    forward.pop(rig.name, None)
    hop = np.zeros(count)
    if even:
        far = max(abs(v).max() for v in even.values())
        foot = (tip(upper_leg) - bones[upper_leg].head_local).length
        forward[rig.name] = 4 * far * foot * FPS / (count - 1)
    elif motion in ("walk", "run", "sneak", "stagger") and steps:
        found = []
        for n in foot_bones:  # a foot that is low and goes back is the one that stands
            way = np.array([tuple(at) for name, _, at, _, _ in steps if name == n])
            back, height = np.diff(way[:, 1]) * FPS, way[:-1, 2]
            found += list(back[(height < height.min() + 0.3 * np.ptp(height)) & (back > 0.5 * back.max())])
        forward[rig.name] = float(np.median(found))
        if motion == "run":  # between two steps both feet are in the air, also the toes of the one that's behind
            stands = np.zeros(count - 1, bool)
            for n in foot_bones:
                way = np.array([tuple(at) for name, _, at, _, _ in steps if name == n])
                stands |= np.diff(way[:, 1]) * FPS > 0.6 * forward[rig.name]
            if stands.any():
                first = int(np.argmax(stands))
                part = []
                for f in [(first + i) % (count - 1) for i in range(1, count)]:  # once around
                    if not stands[f]:
                        part.append(f)
                        continue
                    for i, k in enumerate(part):
                        hop[k] = HOP * leg * math.sin(math.pi * (i + 0.5) / len(part))
                    part = []
                hop[-1] = hop[0]
    if motion not in AIRBORNE:
        flatten(rig, curves, steps, ground - min(lowest), rest)
    write(rig, motion, curves, carrier, set(follow), lowest, ground, one_piece, fps * (1 / rate), start, rest, hop)
    return sum(sat, Vector()) / count


JOG = 0.62  # how much of the sprinter's steps is left
UPRIGHT = math.radians(13)  # how much more upright than a sprinter somebody with the smallest steps runs
HOP = 0.05  # how high a runner is between two steps, as part of the legs


def flatten(rig, curves, steps, lift, rest):
    """Keeps long shoes on short legs from going into the ground: the foot is tipped only as far as there is room."""
    soles = soles_of(rig, {s[0] for s in steps})
    for name, k, at, turn, free in steps:
        if name not in soles:
            continue
        head = rest[name].to_translation()
        ahead = turn @ Vector((0, -1, 0))
        flat = Quaternion((0, 0, 1), math.atan2(ahead.x, -ahead.y))

        def under(part):
            tipped = flat.slerp(turn, part)
            return max(p.z - (at.z + lift + (tipped @ (p - head)).z) for p in soles[name])

        room = 0.01 * abs(head.z - soles[name][0].z)
        if under(1.0) <= room:
            continue
        low, high = 0.0, 1.0
        for _ in range(7):
            middle = (low + high) / 2
            low, high = (middle, high) if under(middle) <= room else (low, middle)
        local = free.inverted() @ (Matrix.Translation(at) @ (flat.slerp(turn, low) @ rest[name].to_quaternion()).to_matrix().to_4x4())
        curves[name][k] = (*local.to_translation(), *local.to_quaternion())


AIRBORNE = ("swim", "float", "jump", "sit", "sit-talk", "get-up")


def write(rig, motion, curves, carrier, feet, lowest, ground, one_piece, fps, start, rest, hop=0.0):
    count = len(lowest)
    # the feet on the ground: in every frame for stiff legs, otherwise at their lowest point
    lift = np.zeros(count) + hop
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
