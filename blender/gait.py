"""
Feet that stay where they are put.

    pace(meshes, …)               how fast a model moves forward with its own steps, measured on its feet
    route(depth, length, widest)  a way of a given length through the room there is
    planted(meshes, …)            how far to lift a model in every frame, so its soles don't go into the ground
    walk(rig, …)                  steps for animals: many have no walk of their own, and in the others the feet slide
    paced(action, rate)           a clip at another speed
"""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

import acting


# How the legs are built: the bone at the hip, the one below the joint that bends, and the foot, which hangs on nothing.
JOINTED = (
    ("FrontUpLeg", "FrontLowLeg", "FrontFoot"), ("BackUpLeg", "BackLowLeg", "BackFoot"),
    ("FrontUpperLeg", "FrontLowerLeg", "IKFrontLeg"), ("BackLeg", "BackLowerLeg", "IKBackLeg"),
    ("UpperLeg", "LowerLeg", "Foot"),
)
STIFF = ("FrontLeg", "BackLeg", "Leg")  # in one piece
# when each foot is put down, as a part of the round: left and right behind, left and right in front
WALK, TROT, TWO = (0.0, 0.5, 0.25, 0.75), (0.0, 0.5, 0.5, 0.0), (0.0, 0.5)
SHARPEST = math.radians(40)  # how far somebody turns in a second on the way: the feet of long animals are far from the middle


def points_of(meshes, scene, frame):
    """Every point of an actor's surface in a frame, in the world."""
    scene.frame_set(frame)
    deps, rows = bpy.context.evaluated_depsgraph_get(), []
    for o in meshes:
        e = o.evaluated_get(deps)
        flat = np.empty(len(e.data.vertices) * 3, np.float32)
        e.data.vertices.foreach_get("co", flat)
        m = np.array(e.matrix_world)
        rows.append(flat.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
    return np.concatenate(rows)


def pace(meshes, heading, seconds, fps, scene):
    """Units per second that what is on the ground moves backwards, while the model walks on the spot."""
    back = np.array([-math.sin(heading), math.cos(heading), 0.0])
    count = max(8, min(round(1.5 * fps), round(seconds * fps))) + 1
    shots = [points_of(meshes, scene, f) for f in range(1, count + 1)]
    if not len(shots[0]):
        return None
    tall, low = np.ptp(shots[0][:, 2]), np.array([p[:, 2].min() for p in shots])
    found = []
    for a, b, la, lb in zip(shots, shots[1:], low, low[1:]):
        if max(la, lb) > low.min() + 0.04 * tall:
            continue  # in the air
        down = (a[:, 2] < la + 0.015 * tall) & (b[:, 2] < lb + 0.015 * tall)
        if down.any():
            found.append(float(np.median((b - a)[down] @ back)) * fps)
    found = [v for v in found if v > 0]
    return float(np.median(found)) if len(found) >= 3 else None


def route(depth, length, seconds, widest, side=1):
    """A way towards the camera that takes some seconds, if possible as long as the steps would like: straight, or in
    curves when there isn't enough room. Shorter is better than sharp bends: in those, feet slide. One bow goes out
    on the `side`. → (sideways, forwards, heading) as functions of how much of it is done (0–1), and how long it is."""
    left = 1 - np.linspace(0, 1, 400)

    def curve(wide, times):
        out = side if times == 0.5 else -side  # several end on the other side
        return out * wide * np.sin(2 * math.pi * times * left) * np.sin(0.5 * math.pi * np.minimum(1, left * (1 if times == 0.5 else 1.6))), depth * left

    def done(way):
        return np.concatenate([[0], np.cumsum(np.hypot(np.diff(way[0]), np.diff(way[1])))])

    def heading(way):
        return np.unwrap(np.arctan2(np.gradient(way[0]), -np.gradient(way[1]))) if depth else np.zeros(400)

    def turning(way):
        """The fastest, in radians per second."""
        far = done(way)
        return np.abs(np.diff(heading(way)) / np.maximum(np.diff(far), 1e-9)).max() * far[-1] / seconds

    best = curve(0.0, 1)
    if depth:
        for way in (curve(w, n) for n in (0.5, 1, 1.5, 2) for w in np.linspace(0.05, 1, 20) * widest):
            if done(best)[-1] + 0.02 * length < done(way)[-1] <= 1.02 * length and turning(way) < SHARPEST:
                best = way
    far = done(best)
    total = float(far[-1]) or 1.0
    return tuple((lambda t, v=v: np.interp(np.asarray(t) * total, far, v)) for v in (*best, heading(best))), total


def planted(meshes, frames, fps, scene, steps=()):
    """How far to lift a model in each frame. What is in the air stays there, but somebody who walks (`steps`:
    from which frame to which) comes down when the feet never reach the ground."""
    points = [points_of(meshes, scene, f) for f in range(1, frames + 1)]
    tall = np.ptp(points[0][:, 2])
    under = np.array([-p[:, 2].min() for p in points])
    lower = np.zeros(frames)
    for first, last in steps:
        hovers = np.sort(-under[first - 1:last])[(last - first + 1) // 10]
        if 0 < hovers < 0.1 * tall:
            lower[first - 1:last] = hovers
    lower = acting.smooth(lower, fps)
    under = under + lower
    under = np.clip(under - 0.004 * tall, 0, 0.1 * tall)
    k = max(1, round(0.05 * fps))
    highest = np.max([np.roll(np.pad(under, k, mode="edge"), s)[k:-k] for s in range(-k, k + 1)], axis=0)
    return np.convolve(np.pad(highest, k, mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), mode="valid") - lower


def legs_of(rig):
    """([(hip bone, bone below the joint, foot), …] or [(bone,), …] for stiff ones, behind before in front), or None."""
    have, found = rig.data.bones, []
    top = max((b.head_local.length for b in have), default=1.0)
    for names in JOINTED:
        for side in "LR":
            leg = tuple(f"{n}.{side}" for n in names)
            if all(n in have for n in leg) and not (have[leg[2]].parent and have[leg[2]].parent == have[leg[1]]):
                found.append(leg)
    if found:
        height = lambda leg: abs((rig.matrix_world @ have[leg[2]].head_local).z)
        tall = max((rig.matrix_world @ b.head_local).z for b in have)
        found = [leg for leg in found if height(leg) < 0.2 * tall]  # a T-rex doesn't walk on its arms
    else:
        found = [(f"{n}.{side}",) for n in STIFF for side in "LR" if f"{n}.{side}" in have]
        if any(have[leg[0]].children and any("eg" in c.name for c in have[leg[0]].children) for leg in found):
            return None
    found.sort(key=lambda leg: leg[0].startswith("Front"))
    return found if len(found) in (2, 4) and top else None


def walk(rig, holder, fps, rate=1.0, run=False, clip=None, rest=None, steps=1.0):
    """Gives an animal an action that loops its steps: each foot goes back along the ground at an even speed and
    forward through the air, and the leg follows it. Tail, neck and head move as in its own `clip`; `rest` is the
    clip in which it stands still. Smaller `steps` than 1 are for little room. → how fast the steps take it forward, in units per second."""
    bones, legs = rig.data.bones, legs_of(rig)
    stiff = len(legs[0]) == 1
    rig.animation_data_create()
    for track in rig.animation_data.nla_tracks:
        track.mute = True
    for b in rig.pose.bones:
        b.matrix_basis.identity()
        b.rotation_mode = "QUATERNION"
    if stiff and rest:  # some are tilted before a clip sets them straight
        rig.animation_data.action = rest
        bpy.context.scene.frame_set(1)
    else:
        rig.animation_data.action = None
    bpy.context.view_layer.update()
    base = {b.name: (b.matrix_basis.copy(), b.matrix.copy()) for b in rig.pose.bones}
    place = lambda n: base[n][1].to_translation()
    turned = lambda n: base[n][1].to_quaternion()

    world = (holder.matrix_world.inverted() @ rig.matrix_world)
    inward = world.to_3x3().inverted()
    ahead, up = ((inward @ Vector(v)).normalized() for v in ((0, -1, 0), (0, 0, 1)))
    beside = ahead.cross(up)
    unit = (inward @ Vector((0, 0, 1))).length  # of the rig, per unit of the actor
    if stiff:
        long = sum((world @ place(leg[0])).z for leg in legs) / len(legs) * unit
        step, lift, down, period = (1.1 if run else 0.85) * long, 0.12 * long, 0.5, 0.5 if run else 1.0
    else:
        long = sum((place(leg[0]) - place(leg[2])).length for leg in legs) / len(legs)
        step, lift, down, period = (1.0 * long, 0.2 * long, 0.42, 0.55) if run else (0.62 * long, 0.13 * long, 0.64, 1.0)
    step *= steps
    period *= min(1.5, max(0.7, math.sqrt(long / unit * holder.scale.x / 0.8))) / rate  # short legs step faster
    phases = TWO if len(legs) == 2 else TROT if run or stiff else WALK
    over = lambda n: [p.name for p in bones[n].parent_recursive]
    if stiff:
        carriers = [b.name for b in bones if not b.parent]
    else:
        feet = {n for leg in legs for n in over(leg[2])}
        carriers = [next(n for n in reversed([legs[0][0], *over(legs[0][0])]) if n not in feet)]
    count, curves = 32, {}

    def key(name, moved, turn):
        """Moves and turns a bone from where it is, in the directions of the rig."""
        own, now = base[name]
        q = own.to_quaternion() @ (turned(name).inverted() @ turn @ turned(name))
        free = now @ own.inverted()  # without its own movement
        curves.setdefault(name, []).append((*(own.to_translation() + free.to_3x3().inverted() @ moved), *q))

    still = Matrix().to_quaternion()
    for f in range(count + 1):
        t = f / count
        if stiff:  # the body goes up and down with the legs it stands on
            lean = (0.5 - ((t / down) % 1.0)) * step
            bob = up * (math.sqrt(long ** 2 - lean ** 2) - long)
        else:
            bob = up * long * ((-0.07 + 0.05 * math.sin(4 * math.pi * t)) if run else (-0.045 + 0.012 * math.cos(4 * math.pi * t)))
        for name in carriers:
            key(name, bob, still)
        for leg, phase in zip(legs, phases):
            p = (t + phase) % 1.0
            if p < down:
                along, high = 0.5 - p / down, 0.0
            else:
                s = (p - down) / (1 - down)
                along, high = -0.5 + s * s * (3 - 2 * s), math.sin(math.pi * s)
            if stiff:
                key(leg[0], up * lift * high, Matrix.Rotation(math.asin(max(-0.9, min(0.9, along * step / long))), 3, beside).to_quaternion())
                continue
            moved = ahead * step * along + up * lift * high
            hip, knee, ankle = (place(n) for n in leg)
            a, b = (knee - hip).length, (ankle - knee).length
            at, goal = hip + bob, ankle + moved
            way = goal - at
            far = max(abs(a - b) * 1.01, min(way.length, 0.999 * (a + b)))
            way.normalize()
            bent = (knee - hip) - (ankle - hip) * ((knee - hip).dot(ankle - hip) / (ankle - hip).length_squared)  # the side the knee is on
            bent = (bent - way * bent.dot(way)).normalized()
            x = (a * a - b * b + far * far) / (2 * far)
            joint = at + way * x + bent * math.sqrt(max(0.0, a * a - x * x))
            upper = (knee - hip).rotation_difference(joint - at)
            lower = (ankle - knee).rotation_difference(goal - joint)
            key(leg[0], Vector(), upper)
            key(leg[1], Vector(), upper.inverted() @ lower)
            key(leg[2], moved, still)
    action = bpy.data.actions.new("steps")

    def write(path, k, frames, values):
        curve = action.fcurves.new(path, index=k)
        curve.keyframe_points.add(len(values))
        curve.keyframe_points.foreach_set("co", np.column_stack([frames, values]).ravel())
        curve.keyframe_points.foreach_set("interpolation", [1] * len(values))
        curve.modifiers.new("CYCLES")
        curve.update()

    for name, values in curves.items():
        values = np.array(values)
        for i in range(1, len(values)):
            if np.dot(values[i, 3:], values[i - 1, 3:]) < 0:
                values[i, 3:] *= -1
        for k in range(7):
            write(f'pose.bones["{name}"].' + ("location" if k < 3 else "rotation_quaternion"), k % 3 if k < 3 else k - 3, 1 + np.arange(count + 1) * period * fps / count, values[:, k])
    # what has nothing to do with the legs
    carrying = {n for leg in legs for bone in leg for n in (bone, *over(bone), *(c.name for c in bones[bone].children_recursive if stiff or bone == leg[2]))}
    free = [b.name for b in bones if b.name not in carrying and b.name not in curves and not any(b.name in (c.name for c in bones[leg[0]].children_recursive) for leg in legs)]
    if clip:
        first, last = clip.frame_range
        for curve in clip.fcurves:
            name = curve.data_path.split('"')[1] if '"' in curve.data_path else ""
            if name in free and curve.data_path.endswith("rotation_quaternion"):
                write(curve.data_path, curve.array_index, 1 + np.arange(count + 1) * period * fps / count, [curve.evaluate(first + (last - first) * i / count) for i in range(count + 1)])
    else:
        for name, size in (("Neck", 4), ("Head", -3)):
            if name in free:
                q = base[name][1].to_quaternion()
                nods = [q.inverted() @ Matrix.Rotation(math.radians(size * math.sin(4 * math.pi * i / count + 0.6)), 3, beside).to_quaternion() @ q for i in range(count + 1)]
                for k in range(4):
                    write(f'pose.bones["{name}"].rotation_quaternion', k, 1 + np.arange(count + 1) * period * fps / count, [n[k] for n in nods])
    rig.animation_data.action = action
    return step / (down * period) / unit * holder.scale.x


def paced(action, rate):
    """A copy of a clip that plays at another speed."""
    if abs(rate - 1) < 0.01:
        return action
    action = action.copy()
    for curve in action.fcurves:
        for what in ("co", "handle_left", "handle_right"):
            values = np.empty(len(curve.keyframe_points) * 2)
            curve.keyframe_points.foreach_get(what, values)
            values[::2] = 1 + (values[::2] - 1) / rate
            curve.keyframe_points.foreach_set(what, values)
        curve.update()
    return action
