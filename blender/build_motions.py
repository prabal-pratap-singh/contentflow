"""
Pack the movements that characters share: assets/props/motions.npz (played by motions.py).

    blender -b --factory-startup -P blender/build_motions.py

Source, in assets/raw-models (CC0, by Quaternius): Universal Animation Library 1 and 2. Only needed
again to change the movements: rendering uses the packed file.

Stored for every frame, at 30 per second: how far each bone is turned from the T-pose (a quaternion,
along the world's axes), where the hips are (in leg lengths) and which way each whole limb points
(for block characters, whose arms and legs are one piece).
"""
import math
import os

import bpy
import numpy as np
from mathutils import Quaternion, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = os.path.join(ROOT, "assets", "raw-models")
FILES = ("Universal Animation Library[Standard] 2/Unreal-Godot/UAL1_Standard.glb",
         "Universal Animation Library 2[Standard]/Unreal-Godot/UAL2_Standard.glb")
OUT = os.path.join(ROOT, "assets", "props", "motions.npz")
FPS = 30

# action: its clip. Movements with a tool or a weapon in the hand are left out: the hand would be empty.
CLIPS = {
    "idle": "Idle_Loop", "talk": "Idle_Talking_Loop", "walk": "Walk_Loop", "run": "Jog_Fwd_Loop", "dance": "Dance_Loop",
    "sit": "Sitting_Idle_Loop", "sit-talk": "Sitting_Talking_Loop", "nod": "Yes", "shake-head": "Idle_No_Loop",
    "fold-arms": "Idle_FoldArms_Loop", "crouch": "Crouch_Idle_Loop", "sneak": "Crouch_Fwd_Loop", "push": "Push_Loop",
    "pick-up": "PickUp_Table", "eat": "Consume", "throw": "OverhandThrow", "swim": "Swim_Fwd_Loop", "float": "Swim_Idle_Loop",
    "plant": "Farm_PlantSeed", "harvest": "Farm_Harvest", "fix": "Fixing_Kneeling", "phone": "Idle_TalkingPhone_Loop",
    "get-up": "LayToIdle", "stagger": "Zombie_Walk_Fwd_Loop",
    "_start": "Jump_Start", "_air": "Jump_Loop", "_land": "Jump_Land",
}
ONCE = {"pick-up", "eat", "throw", "plant", "harvest", "get-up"}  # these end differently from how they start
STANDING = ("idle", "talk", "nod", "shake-head", "fold-arms", "phone", "eat", "pick-up")
LIMBS = {"arm_l": ("upperarm_l", "hand_l"), "arm_r": ("upperarm_r", "hand_r"), "leg_l": ("thigh_l", "foot_l"), "leg_r": ("thigh_r", "foot_r")}


def read():
    """Every clip as {action: (turns [frame, bone, 4], hips [frame, 3], limbs [frame, limb, 3])}."""
    clips, rest = {}, None
    for file in FILES:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.fps = FPS
        bpy.ops.import_scene.gltf(filepath=os.path.join(PACKS, file), disable_bone_shape=True)
        rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
        for track in rig.animation_data.nla_tracks:
            track.mute = True
        bones = [b for b in rig.data.bones if "leaf" not in b.name and b.name != "root"]
        names = [b.name for b in bones]
        back = [b.matrix_local.to_quaternion().inverted() for b in bones]
        leg = rig.data.bones["thigh_l"].head_local.z
        hips0 = rig.data.bones["pelvis"].head_local.copy()
        rest = {"names": names, "parents": [b.parent.name for b in bones], "heads": [b.head_local[:] for b in bones]}
        for action, clip in CLIPS.items():
            act = bpy.data.actions.get(clip)
            if not act:
                continue
            for b in rig.pose.bones:
                b.matrix_basis.identity()
            rig.animation_data.action = act
            count = round(act.frame_range[1]) + 1
            turns, hips, limbs = [], [], []
            for f in range(count):
                scene.frame_set(f)
                pose = rig.pose.bones
                turns.append([(pose[n].matrix.to_quaternion() @ b)[:] for n, b in zip(names, back)])
                hips.append((pose["pelvis"].head - hips0) / leg)
                limbs.append([(pose[b].head - pose[a].head).normalized()[:] for a, b in LIMBS.values()])
            clips[action] = tuple(np.array(a, dtype=np.float32) for a in (turns, hips, limbs))
            print(action, clip, count)
    missing = set(CLIPS) - set(clips)
    if missing:
        raise RuntimeError(f"not in the packs: {missing}")
    return clips, rest


def mix(a, b, k):
    """Between two poses (k from 0 to 1)."""
    turns = []
    for p, q in zip(a[0], b[0]):
        turns.append(Quaternion(p).slerp(Quaternion(q), k)[:])
    limbs = a[2] * (1 - k) + b[2] * k
    return np.array(turns, dtype=np.float32), a[1] * (1 - k) + b[1] * k, limbs / np.maximum(np.linalg.norm(limbs, axis=1, keepdims=True), 1e-6)


def frame(clip, i):
    return tuple(a[i % len(a)] for a in clip)


def stack(frames):
    return tuple(np.array(a, dtype=np.float32) for a in zip(*frames))


def smooth(k):
    return k * k * (3 - 2 * k)


def join(*parts, blend=6):
    """Clips one after the other, each fading into the next."""
    out = [frame(parts[0], i) for i in range(len(parts[0][0]))]
    for part in parts[1:]:
        last = out[-1]
        out += [mix(last, frame(part, i), smooth(min(1, (i + 1) / blend))) for i in range(len(part[0]))]
    return stack(out)


def closed(clip, blend=8):
    """Makes a clip end where it starts, so it can repeat."""
    first = frame(clip, 0)
    return stack([frame(clip, i) for i in range(len(clip[0]))] + [mix(frame(clip, -1), first, smooth((i + 1) / blend)) for i in range(blend)])


def part(clip, a, b):
    return tuple(x[a:b] for x in clip)


def turned(clip, names, change):
    """A copy with some bones turned further: change(frame) gives {bone: (turn, whole new turn?)}."""
    turns, hips, limbs = (a.copy() for a in clip)
    for i in range(len(turns)):
        for bone, turn in change(i, turns[i]).items():
            turns[i][names.index(bone)] = turn[:]
    return turns, hips, limbs


def narrow(clip, names, degrees=9):
    """Brings the feet closer together: the library's people stand like fighters."""
    def change(i, turns):
        return {f"{bone}_{side}": Quaternion((0, 1, 0), math.radians(degrees * way)) @ Quaternion(turns[names.index(f"{bone}_{side}")])
                for bone in ("thigh", "calf") for side, way in (("l", 1), ("r", -1))}
    turns, hips, limbs = turned(clip, names, change)
    for i in range(len(limbs)):
        for k, way in ((2, 1), (3, -1)):
            limbs[i][k] = (Quaternion((0, 1, 0), math.radians(degrees * way)) @ Vector(limbs[i][k]))[:]
    return turns, hips, limbs


def look_around(idle, names):
    """Standing, with the head (and a little of the chest) turning to one side, then the other."""
    long = join(idle, idle)
    n = len(long[0])

    def change(i, turns):
        a = math.sin(math.tau * i / (n - 1))
        side = math.copysign(abs(a) ** 0.6, a)  # stays a while at each side
        out = {}
        for bone, amount in (("spine_02", 7), ("spine_03", 14), ("neck_01", 30), ("Head", 48)):
            out[bone] = Quaternion((0, 0, 1), math.radians(amount * side)) @ Quaternion(turns[names.index(bone)])
        return out
    return turned(long, names, change)


def point(idle, names):
    """The right arm comes up and points to the side and ahead, holds, and goes down again."""
    long = join(idle, part(idle, 0, len(idle[0]) // 2))
    n = len(long[0])
    aim = Vector((-0.8, -0.55, 0.22)).normalized()
    whole = Vector((-1, 0, 0)).rotation_difference(aim)
    curl = lambda degrees: whole @ Quaternion((0, 1, 0), math.radians(-degrees))
    pose = {"upperarm_r": whole, "lowerarm_r": whole, "hand_r": whole}
    for k in (1, 2, 3):
        pose[f"index_0{k}_r"] = whole
        for finger in ("middle", "ring", "pinky"):
            pose[f"{finger}_0{k}_r"] = curl((70, 150, 200)[k - 1])

    def amount(i):
        up = smooth(min(1, i / 12)) * smooth(min(1, (n - 1 - i) / 12))
        return up * (1 - 0.06 * (0.5 - 0.5 * math.cos(math.tau * i / 24)))

    def change(i, turns):
        out = {b: Quaternion(turns[names.index(b)]).slerp(q, amount(i)) for b, q in pose.items()}
        out["Head"] = Quaternion((0, 0, 1), math.radians(-22 * amount(i))) @ Quaternion(turns[names.index("Head")])
        return out
    turns, hips, limbs = turned(long, names, change)
    for i in range(n):
        v = Vector(limbs[i][1]).lerp(aim, amount(i)).normalized()
        limbs[i][1] = v[:]
    return turns, hips, limbs


def jump(clips):
    """Bend, leap, land and a moment's rest. The library's own clip stays at one height."""
    start, air, land = clips["_start"], clips["_air"], clips["_land"]
    low = int(np.argmin(start[1][:, 2]))
    up = 16  # frames in the air
    flight = part(join(part(start, low, len(start[0])), air), 0, up)
    for i in range(up):
        k = (i + 1) / (up + 1)
        flight[1][i, 2] = flight[1][0, 2] * (1 - min(1, k * 4)) + 4 * k * (1 - k) * 0.42
    return closed(join(part(start, 0, low + 1), flight, land, part(clips["idle"], 0, 14), blend=4))


clips, rest = read()
names = rest["names"]
for action in STANDING:
    clips[action] = narrow(clips[action], names)
for action in ONCE:
    clips[action] = closed(join(clips[action], part(clips["idle"], 0, 10)) if action not in ("eat",) else clips[action])
clips["get-up"] = closed(join(part(clips["get-up"], 0, 47), *[clips["idle"]] * 4))  # then stays up for a whole scene
clips["look-around"] = look_around(clips["idle"], names)
clips["point"] = point(clips["idle"], names)
clips["jump"] = jump(clips)
data = {"bones": np.array(names), "parents": np.array(rest["parents"]), "heads": np.array(rest["heads"], dtype=np.float32), "limbs": np.array(list(LIMBS))}
for action, (turns, hips, limbs) in clips.items():
    if action.startswith("_"):
        continue
    data[f"{action}/turns"], data[f"{action}/hips"], data[f"{action}/limbs"] = (turns * 32767).round().astype(np.int16), hips, limbs
np.savez_compressed(OUT, **data)
print("wrote", OUT, os.path.getsize(OUT) // 1024, "KB", sorted(a for a in clips if a[0] != "_"))
