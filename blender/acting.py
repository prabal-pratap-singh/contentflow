"""
Several actions in one scene: when each one happens (`schedule`) and one smooth movement made of them (`join`).
"""
import math

import bpy
import numpy as np

import motions

SHORTEST = 1.3  # seconds: a shorter action can't be recognised
BLEND = 0.35  # seconds it takes to go from one action over into the next
LEAST = {"shoot": 3.2, "stir": 2.2, "set-table": 2.2}  # these need longer
# How much of the scene an action gets compared with the others. What happens once takes its own time.
WEIGHT = {"talk": 1.5, "sit-talk": 1.5, "fix": 1.5, "phone": 1.3, "stagger": 0.8, "stir": 2.0, "set-table": 1.6, "eat": 1.6}


def need(action):
    """The least time an action has to get."""
    return LEAST.get(motions.named(action), SHORTEST)


class Do(str):
    """An action with what it's aimed at (interact.py)."""

    def __new__(cls, name, to=None, show=None):
        do = super().__new__(cls, name)
        do.to, do.show = to, show
        return do


def same(a, b):
    return a == b and getattr(a, "to", None) == getattr(b, "to", None)


def schedule(actions, frames, fps, starts=None, grazes=False):
    """[(action, first frame, last frame, speed), …]. What doesn't fit in the scene is left out.

    `starts` has the second at which an action has to begin, or None. Those without one share the time there
    is before, between and after the others. An animal `grazes`: it goes on eating, where a person takes one bite."""
    seconds = frames / fps
    starts = [*(starts or []), *[None] * len(actions)]
    wanted = [(a, at) for i, (a, at) in enumerate(zip(actions, starts)) if i == 0 or not same(a, actions[i - 1]) or at is not None]
    wanted = wanted or [("idle", None)]
    if wanted[0][1] is not None and wanted[0][1] >= SHORTEST:
        wanted.insert(0, ("idle", None))  # until it's time
    wanted = wanted[:max(1, int(seconds / SHORTEST))]
    groups = [(0.0, [wanted[0][0]])]
    for i, (action, at) in enumerate(wanted[1:], 1):
        if at is None:
            groups[-1][1].append(action)
            continue
        earliest = groups[-1][0] + SHORTEST * len(groups[-1][1])
        latest = max(earliest, seconds - sum(need(a) for a, _ in wanted[i:]))
        ready = groups[-1][0] + sum(need(a) for a in groups[-1][1])  # when what comes before is finished
        groups.append((min(max(at, ready), latest), [action]))
    parts = []
    for (at, names), end in zip(groups, [*(g[0] for g in groups[1:]), seconds]):
        offset = round(at * fps)
        parts += [(a, first + offset, last + offset, speed) for a, first, last, speed in share(names, round(end * fps) - offset, fps, grazes)]
    return parts


LEAVES = 3.0  # seconds to walk out of the picture; with more time they do something else first


def leave_late(parts, fps, still="idle"):
    """Who walks out of the picture at the end of a long scene doesn't take all of it, or the picture would be empty."""
    action, first, last, speed = parts[-1]
    start = last - round(LEAVES * fps) + 1
    if motions.named(action) not in ("walk", "run", "sneak") or getattr(action, "to", None) not in ("left", "right") or start - first < SHORTEST * fps * 0.5:
        return parts
    if len(parts) > 1 and start - first < 1.5 * SHORTEST * fps and motions.named(parts[-2][0]) not in motions.ONCE:
        before = parts[-2]
        return [*parts[:-2], (before[0], before[1], start - 1, before[3]), (action, start, last, speed)]
    return [*parts[:-1], (Do(still), first, start - 1, 1.0), (action, start, last, speed)]


def share(actions, frames, fps, grazes=False):
    """Divides a stretch of the scene over the actions in it."""
    seconds = frames / fps
    if len(actions) == 1:
        return [(actions[0], 1, frames, 1.0)]
    even = seconds / len(actions)
    names = [motions.named(a) for a in actions]
    once = [n in motions.ONCE and not (n == "eat" and (grazes or getattr(a, "show", None))) for a, n in zip(actions, names)]  # a meal takes several bites
    own = [min(max(motions.length(n), SHORTEST), even * 1.4) if o else None for n, o in zip(names, once)]
    own = [o and max(o, min(need(a), seconds - SHORTEST * (len(actions) - 1))) for a, o in zip(actions, own)]
    left = max(SHORTEST * own.count(None), seconds - sum(o for o in own if o))
    weights = [WEIGHT.get(n, 1.0) for n in names]
    loose = sum(w for w, o in zip(weights, own) if o is None)
    lengths = [o if o is not None else left * w / loose for w, o in zip(weights, own)]
    k = seconds / sum(lengths)  # when everything happens once, it's stretched to fill the scene
    parts, at = [], 0.0
    for action, name, length, single in zip(actions, names, lengths, once):
        first, at = at, at + length * k
        # a long one is played faster, so that it's finished in time
        speed = min(3.0 if name == "get-up" else 1.5, max(1.0, motions.length(name) / (length * k))) if single else 1.0
        parts.append((action, round(first * fps) + 1, round(at * fps), speed))
    return parts


def weights_of(parts, frames, fps):
    """How much each part counts in every frame: 1 within it, going over into the next around the border."""
    f = np.arange(1, frames + 1)
    half = BLEND * fps / 2
    rising = [np.ones(frames)]
    for _, first, _, _ in parts[1:]:
        t = np.clip((f - first + half) / (2 * half), 0, 1)
        rising.append(t * t * (3 - 2 * t))
    return [r * (1 - (rising[i + 1] if i + 1 < len(rising) else 0)) for i, r in enumerate(rising)]


def join(rig, clips, parts, frames, fps):
    """Gives the rig one action that plays the clips one after the other, each from its own start."""
    weights = weights_of(parts, frames, fps)
    channels = {}
    for i, clip in enumerate(clips):
        for curve in clip.fcurves if clip else ():
            channels.setdefault(curve.data_path, {}).setdefault(curve.array_index, {})[i] = curve
    action = bpy.data.actions.new("joined")
    for path, axes in channels.items():
        turn = path.endswith("rotation_quaternion")
        indices = range(4) if turn else sorted(axes)
        total = np.zeros((frames, len(indices)))
        for i, (weight, (name, first, _, _)) in enumerate(zip(weights, parts)):
            used = np.nonzero(weight)[0]
            if path.startswith("pose.bones"):
                rest = [1.0 if path.endswith("scale") or (turn and k == 0) else 0.0 for k in indices]
            else:  # of the skeleton itself, which has a size of its own in some models: our own steps don't set it
                rest = [float(getattr(rig, path)[k]) for k in indices]
            values = np.zeros((len(used), len(indices)))
            once = motions.named(name) in motions.ONCE
            for column, k in enumerate(indices):
                curve = axes.get(k, {}).get(i)
                if curve is None:
                    values[:, column] = rest[column]
                else:
                    at = used + 2 - first
                    values[:, column] = [curve.evaluate(float(max(1, a) if once else a)) for a in at]
            if turn:  # q and -q are the same turn: stay on the side of what's there already
                for row, f in enumerate(used):
                    before = total[f] if np.any(total[f]) else values[row - 1] if row else values[row]
                    if np.dot(values[row], before) < 0:
                        values[row] *= -1
            total[used] += weight[used, None] * values
        if turn:
            total /= np.maximum(np.linalg.norm(total, axis=1, keepdims=True), 1e-6)
            for f in range(1, frames):
                if np.dot(total[f], total[f - 1]) < 0:
                    total[f] *= -1
        for column, k in enumerate(indices):
            write(action, path, k, total[:, column])
    rig.animation_data.action = action


def write(action, path, index, values):
    """A curve with a value for every frame."""
    curve = action.fcurves.new(path, index=index)
    curve.keyframe_points.add(len(values))
    curve.keyframe_points.foreach_set("co", np.column_stack([np.arange(1, len(values) + 1), values]).ravel())
    curve.keyframe_points.foreach_set("interpolation", [1] * len(values))  # linear
    curve.update()


def smooth(values, fps, seconds=BLEND):
    """Rounds off the corners of a path, so that nobody starts or stops at once. The ends go straight on."""
    half = max(1, int(seconds * fps / 2))
    if len(values) <= half + 1:
        return values
    wide = np.pad(values, half, mode="reflect", reflect_type="odd")
    return np.convolve(wide, np.ones(2 * half + 1) / (2 * half + 1), mode="valid")


def own_motion(action, seconds):
    """Movement of the whole body for a model that has no clip for the action: (sideways, up, turn)."""
    t = seconds
    if action == "jump":
        return 0.0, abs(math.sin(t * 3)) * 0.8, 0.0
    if action in ("walk", "run"):
        return 0.0, abs(math.sin(t * 8)) * 0.08, math.sin(t * 8) * 0.09  # it hops along
    if action in ("wave", "dance"):
        return 0.0, 0.0, math.sin(t * 6) * 0.25
    if action == "look-around":
        return 0.0, 0.0, math.sin(t * 1.5) * 0.6
    return 0.0, math.sin(t * 2) * 0.03, 0.0  # idle, talk, point
