"""
What the actors do with each other and with what happens around them: where they go (`trips`, `travel`), at
whom or what they look, what they point at and what they hand over (`perform`).

An action can have a target (acting.Do): the name of another actor, "effect", or "left" / "right" for walking
out of the picture. Without one, whoever has nothing else to do looks at the speaker and at new effects.
"""
import math

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

import acting
import archery
import effects
import fxkit as kit
import giants
import motions
import shots
import tables

TRAVEL = ("walk", "run", "sneak", "swim", "stagger")
AWAY = 2.6  # about how far it is from an actor's place to outside the picture
SIDES = {"left": -1, "right": 1}
WATCHING = ("idle", "nod", "shake-head", "fold-arms", "crouch", "sit", "float")  # free to look at others
TALKING = ("talk", "sit-talk", "phone")
HANDS_BUSY = ("eat", "pick-up", "plant", "harvest", "fix", "stir", "set-table")  # they look at what they do
GLANCE = 1.8  # seconds that everybody looks at a new effect
BODY, NECK, UP, DOWN = 38, 42, 28, 17  # furthest turns, in degrees
DEPTH = 0.8  # everything counts as at least this far in front of an actor, so faces stay in view
REACH = 0.4  # seconds to lift an arm
POINTS = 2.6  # the longest that somebody points at something


# ---- going somewhere ---------------------------------------------------------
def trips(parts, names, enter, others):
    """{part: (kind, side or actor)} for the actions that take an actor to another place."""
    found = {}
    if enter in SIDES and names[0] in TRAVEL:
        found[0] = ("enter", SIDES[enter])
    for i, ((action, *_), name) in enumerate(zip(parts, names)):
        to = getattr(action, "to", None)
        if name not in TRAVEL or i in found:
            continue
        if to in SIDES:
            found[i] = ("exit", SIDES[to])
        elif to in others:
            found[i] = ("to", to)
    return found


def distance(trip, seconds):
    """How far a trip is, roughly: only known exactly once everybody has a place."""
    return 1.0 if trip[0] == "to" else AWAY


def edges(homes, widths, heights, lengths, half=None):
    """{actor: how far from the middle it's just out of the picture}, in the wide shot that fits everybody, or in
    one that shows `half` a width."""
    # they are only out of it with the last step of their walk, so the picture isn't left empty
    if half:
        return {n: half * 1.15 + max(widths[n], 0.8 * lengths[n]) / 2 for n in homes}
    reach = max(abs(homes[n].x) + widths[n] / 2 for n in homes)
    tall = max(heights.values()) - shots.AIM.z
    far = max(shots.MIN_DISTANCE, reach / (shots.HALF_CROP * shots.FILL), tall / (shots.HALF_VIEW * 0.85))
    # a bit more: an orbit, a pan and a push-in show more of the sides
    half = min(far, shots.MAX_DISTANCE) * shots.HALF_CROP * 1.02
    return {n: half + max(0.6 * widths[n], 0.8 * lengths[n] if lengths[n] > heights[n] + 1e-6 else 0) / 2 for n in homes}


QUEUE = 0.75  # how far apart those are who come in from the same side


def queue(act, acts, homes):
    """How far behind the first one an actor comes in: who has to go furthest goes first, or they'd cover each other."""
    side = next((what for kind, what in act.trips.values() if kind == "enter"), None)
    if side is None or act.name not in homes:
        return 0.0
    ahead = [n for n, o in acts.items() if n != act.name and n in homes and ("enter", side) in o.trips.values() and homes[n].x * side < homes[act.name].x * side]
    return QUEUE * len(ahead)


def turn_room(act, acts, homes, widths, x):
    """How far a long animal can turn to each side before its head is in somebody: {-1: radians, 1: radians}."""
    out = {}
    for side in (-1, 1):
        near = min([(homes[n].x - x) * side - widths[n] / 2 for n in homes if n != act.name and (homes[n].x - x) * side > 0], default=99.0)
        room = (near - 0.15) / max(act.front, 1e-3)
        out[side] = math.asin(max(0.12, min(1.0, room)))
    return out


def travel(act, acts, homes, widths, edge, frames):
    """(sideways, forwards, heading in degrees or nan) for every frame."""
    x, y, heading = np.zeros(frames), np.zeros(frames), np.full(frames, np.nan)
    home, now = homes[act.name].x, 0.0
    for i, (_, first, last, _) in enumerate(act.parts):
        if i not in act.trips:
            continue
        kind, what = act.trips[i]
        here = slice(first - 1, last)
        t = np.linspace(0, 1, last - first + 1)
        if kind == "enter":
            start, goal = what * (edge[act.name] + queue(act, acts, homes)) - home, 0.0
            x[:first - 1] = start
        elif kind == "exit":
            start, goal = now, what * edge[act.name] - home
        elif what not in homes:  # a giant, far behind the stage: a few steps towards its body
            start, goal = now, now - acts[what].giant.side * 0.8
        else:
            other = acts[what]
            gap = (max(widths[act.name], 2 * act.front) + widths[what]) / 2 + 0.2  # turned to the side, a cow is long
            apart = homes[what].x - (home + now)
            goal = now + math.copysign(max(0.0, abs(apart) - gap), apart)
            if any(trip == ("to", act.name) for trip in other.trips.values()):
                goal = (now + goal) / 2  # they meet halfway
            start = now
        x[here] = start + (goal - start) * t
        x[last:] = goal
        now = goal
        if abs(goal - start) > 0.15:
            way = math.copysign(1, goal - start)
            heading[here] = 85 * way
            if kind == "to" and act.long:  # and it stays turned as far as there is room
                room = math.degrees(turn_room(act, acts, homes, widths, home + goal)[int(way)])
                heading[here] = np.where(t < 0.75, 85 * way, min(85.0, room) * way)
            a, b = sorted((home + start, home + goal))
            crossed = [acts[n] for n in homes if n != act.name and a < homes[n].x < b]
            if kind != "to" and crossed:
                # passes behind who stands in between, so they stay in view; in front of a cow, whose body is in the way there
                behind = any(getattr(o, "work", None) for o in acts.values()) or not any(getattr(o, "long", False) for o in crossed)
                y[here] += (0.9 if behind else -0.9) * np.sin(math.pi * t)
    return x, y, heading


# ---- bones ---------------------------------------------------------------------
def turn_of(matrix):
    return matrix.to_3x3().normalized().to_quaternion()


class Rig:
    """Turns bones on top of the movement that's there already."""

    def __init__(self, act, rig, frames):
        self.rig, self.frames = rig, frames
        self.action = rig.animation_data.action if rig.animation_data else None
        # from the actor's own directions (it looks along -Y) to those of the armature
        self.inward = turn_of(act.holder.matrix_world.inverted() @ rig.matrix_world).inverted()
        self.changed = {}

    def rest(self, bone):
        return turn_of(self.rig.data.bones[bone].matrix_local)

    def now(self, bone):
        """The bone's turn in every frame, as the movement has it."""
        if bone not in self.changed:
            path = f'pose.bones["{bone}"].rotation_quaternion'
            curves = {c.array_index: c for c in self.action.fcurves if c.data_path == path}
            self.changed[bone] = [
                Quaternion([curves[k].evaluate(f) if k in curves else float(k == 0) for k in range(4)]).normalized()
                for f in range(1, self.frames + 1)
            ]
        return self.changed[bone]

    def add(self, bone, turns):
        """Turns a bone further: one turn for every frame, in the actor's directions."""
        rest, now = self.rest(bone), self.now(bone)
        for i, turn in enumerate(turns):
            now[i] = rest.inverted() @ (self.inward @ turn @ self.inward.inverted()) @ rest @ now[i]

    def aim(self, arm, directions, weights):
        """Stretches an arm out along a direction for every frame, as far as the weight says."""
        bones, rests = self.rig.data.bones, {b: self.rest(b) for b in arm}
        along = []
        for k, bone in enumerate(arm):
            end = bones[arm[k + 1]].head_local if k + 1 < len(arm) else bones[bone].tail_local
            along.append((end - bones[bone].head_local).normalized())
        for i, weight in enumerate(weights):
            if weight <= 0.001:
                continue
            want = (self.inward @ directions[i]).normalized()
            before = Quaternion()  # how far the bone above is turned from its rest pose
            for bone, way in zip(arm, along):
                turn = way.rotation_difference(want)
                own = rests[bone].inverted() @ before.inverted() @ turn @ rests[bone]
                now = self.now(bone)
                now[i] = now[i].slerp(own if now[i].dot(own) >= 0 else -own, float(weight))
                before = turn

    def hold(self, side, bends, weights):
        """Bends the fingers of one hand ("l" or "r") as in motions.hand, as far as the weight says."""
        for bone, own in motions.hand(self.rig, side, bends).items():
            now = self.now(bone)
            for i, weight in enumerate(weights):
                if weight > 0.001:
                    now[i] = now[i].slerp(own if now[i].dot(own) >= 0 else -own, float(weight))

    def write(self):
        for bone, turns in self.changed.items():
            path = f'pose.bones["{bone}"].rotation_quaternion'
            for curve in [c for c in self.action.fcurves if c.data_path == path]:
                self.action.fcurves.remove(curve)
            values = np.array([tuple(q) for q in turns])
            for i in range(1, len(values)):
                if np.dot(values[i], values[i - 1]) < 0:
                    values[i] *= -1
            for k in range(4):
                acting.write(self.action, path, k, values[:, k])
            self.rig.pose.bones[bone].rotation_mode = "QUATERNION"


def arms_of(rig):
    """{1: bones of the arm on the actor's +X side, -1: the other} for who is built like a person."""
    found = motions.skeleton(rig)
    if not found:
        return {}
    names = {source: bone for bone, source, _ in found[0]}
    out = {}
    for side in "lr":
        arm = [names[f"{p}_{side}"] for p in ("upperarm", "lowerarm", "hand") if f"{p}_{side}" in names] or [b for b in (names.get(f"arm_{side}"),) if b]
        if arm:
            out[1 if rig.data.bones[arm[0]].head_local.x > 0 else -1] = arm
    return out


def necks_of(rig, head):
    """The head and the part of the neck it hangs on, with their share of a turn."""
    necks = sorted(b.name for b in rig.data.bones if b.name.lower().startswith("neck"))
    return [(necks[-1], 0.4), (head, 0.6)] if necks else [(head, 1.0)]


# ---- looking, pointing and giving -------------------------------------------------
class Scene:
    def __init__(self, acts, spots, happenings, heights, head_of, frames, fps, scene):
        self.acts, self.spots, self.happenings, self.heights = acts, spots, happenings, heights
        self.head_of, self.frames, self.fps, self.scene = head_of, frames, fps, scene
        self.appear = [(e["first"], spots[id(e)]) for e in happenings if id(e) in spots and not e.get("already")]

    def face(self, act, f):
        """About where an actor's face is."""
        if act.giant:
            return act.giant.face(f)
        sits = any(act.parts[i][1] <= f <= act.parts[i][2] for i in act.sits)
        return act.home + act.path[f - 1] + Vector((0, 0, act.stands + self.heights[act.name] * (0.62 if sits else 0.85)))

    def chest(self, act, f):
        return self.face(act, f) - Vector((0, 0, 0.36 * self.heights[act.name]))

    def doing(self, act, f):
        return next(((i, a, motions.named(a)) for i, (a, first, last, _) in enumerate(act.parts) if first <= f <= last), (0, "idle", "idle"))

    def effect_at(self, f):
        """The newest effect at a time, or the first one that's still to come."""
        there = [spot for first, spot in self.appear if first <= f + 0.5 * self.fps]
        return there[-1] if there else self.appear[0][1] if self.appear else None

    def target(self, act, f):
        """(what the actor looks at in a frame, whether the body turns along), or None for the camera."""
        i, action, name = self.doing(act, f)
        if i in act.trips or i in act.plans:
            return None
        to = getattr(action, "to", None)
        if name == "point" and f > act.parts[i][1] + (POINTS + 0.6) * self.fps and to not in self.acts:
            return None  # seen enough
        if to in self.acts and f < self.acts[to].left():
            return self.face(self.acts[to], f), True
        if to == "effect" or (name == "point" and not to):
            spot = self.effect_at(f)
            if spot:
                return spot, True
        if act.hands and tables.works(action):  # down at their work, and up again now and then
            return (self.work_at(act), False) if self.busy(act, i, f) else None
        if name not in WATCHING + TALKING and action != "give":
            return None
        for first, spot in self.appear:
            if first <= f < first + GLANCE * self.fps:
                return spot, False
        if name in TALKING:
            return None
        for other in self.acts.values():
            j, theirs, what = self.doing(other, f)
            if other is not act and (what in TALKING or theirs == "give" or j in other.trips or j in other.plans) and f < other.left():
                return self.face(other, f), True
        return None

    def busy(self, act, i, f):
        """Whether somebody looks at their work in this frame."""
        return ((f - act.parts[i][1]) / self.fps) % (2 * tables.LOOKS) < tables.LOOKS

    def work_at(self, act):
        """Where somebody's hands are at work."""
        if act.table:
            return Vector((act.home.x, act.table.y, act.table.top))
        return self.chest(act, 1) + Vector((0, -0.3 * self.heights[act.name], 0))

    def gaze(self, act, f):
        """What the pupils look at: a place, "ahead" (the way it goes) or None for the camera."""
        i, _, name = self.doing(act, f)
        if i in act.trips:
            kind, to = act.trips[i]
            return self.face(self.acts[to], f) if kind == "to" else "ahead"
        if i in act.plans:
            to = act.plans[i]["to"]
            return self.face(self.acts[to], f) if to in self.acts else "ahead"
        if act.hands and tables.works(act.parts[i][0]):
            return self.work_at(act) if self.busy(act, i, f) else None
        if name in HANDS_BUSY:
            way = Quaternion((0, 0, 1), act.heading_at(f)) @ Vector((0, -0.45 * self.heights[act.name], 0))
            return act.place(f) + way + Vector((0, 0, act.stands + 0.25 * self.heights[act.name]))
        found = self.target(act, f)
        return found[0] if found else None

    def look(self, act):
        """Turns the body a bit and the head further."""
        body, side, up = (np.zeros(self.frames) for _ in range(3))
        steady = act.swims or act.sits or act.giant or act.work
        for f in range(1, self.frames + 1):
            found = self.target(act, f)
            if not found:
                continue
            spot, along = found
            way = spot - self.face(act, f)
            turn = math.degrees(math.atan2(way.x, max(DEPTH, -way.y)))
            if any(o.giant and (spot - self.face(o, f)).length < 0.01 for o in self.acts.values()):  # up at somebody behind them
                turn = math.copysign(max(75.0, abs(turn)), way.x)
            if act.giant:  # only its head, and not away from where it goes
                turn = max(-25.0, min(25.0, math.degrees(math.atan2(way.x, -way.y)) - act.facing))
            elif act.swims:
                turn = max(-25.0, min(25.0, turn - act.facing))
            b = max(-BODY, min(BODY, 0.55 * turn)) if along and not steady else 0.0
            body[f - 1], side[f - 1] = b, max(-NECK, min(NECK, turn - b))
            up[f - 1] = max(-DOWN, min(UP, math.degrees(math.atan2(way.z, max(DEPTH, Vector((way.x, way.y)).length)))))
        if act.long and not act.giant:  # its head is far in front of its feet
            homes = {n: a.home for n, a in self.acts.items() if not a.giant}
            room = turn_room(act, self.acts, homes, {n: 0.45 * self.heights[n] for n in homes}, act.home.x + act.path[0].x)
            body = np.clip(body, -math.degrees(room[-1]), math.degrees(room[1]))
            side = np.clip(side, -0.5 * math.degrees(room[-1]) - 5, 0.5 * math.degrees(room[1]) + 5)
        body, side, up = (acting.smooth(v, self.fps, 0.5) for v in (body, side, up))
        if act.giant and self.head_of(act):
            rig, bone = self.head_of(act)
            turned, raised = giants.gestures(act, self.frames, self.fps)
            for name, share in giants.necks_of(rig, bone) if rig.name in act.rigs and (turned.any() or raised.any()) else ():
                act.rigs[rig.name].add(name, [Quaternion((0, 0, 1), math.radians(s * share)) @ Quaternion((1, 0, 0), math.radians(-u * share)) for s, u in zip(turned, raised)])
        if np.ptp(body) > 0.1 or abs(body[0]) > 0.1:
            act.turn_more(np.radians(body))
        found = self.head_of(act)
        rig = act.rigs.get(found[0].name) if found else None
        if rig:
            for bone, share in necks_of(found[0], found[1]):
                rig.add(bone, [Quaternion((0, 0, 1), math.radians(s * share)) @ Quaternion((1, 0, 0), math.radians(-u * share)) for s, u in zip(side, up)])

    def reach(self, act, first, last, where, fingers=motions.POINTING, side=0):
        """Stretches out the arm that's on the side of a place, or on the given `side`; `where(f)` → place. Returns the hand's place, or None."""
        for rig in act.rigs.values():
            arms = arms_of(rig.rig)
            if not arms:
                continue
            f = np.arange(1, self.frames + 1)
            weight = np.clip(np.minimum((f - first) / (REACH * self.fps), (last - f) / (REACH * self.fps) if last < self.frames else 1), 0, 1)
            weight = weight * weight * (3 - 2 * weight)
            middle = min(self.frames, max(1, (first + last) // 2))
            beside = Quaternion((0, 0, -1), act.heading_at(middle)) @ (where(middle) - act.place(middle))
            arm = arms.get(side or (1 if beside.x >= 0 else -1)) or next(iter(arms.values()))
            bones = rig.rig.data.bones
            shoulder = rig.inward.inverted() @ bones[arm[0]].head_local * act.holder.scale.x
            length = sum((bones[b].head_local - bones[a].head_local).length for a, b in zip(arm, arm[1:])) or bones[arm[0]].length
            length *= act.holder.scale.x

            def line(frame):
                heading = act.heading_at(frame)
                start = act.place(frame) + Quaternion((0, 0, 1), heading) @ shoulder
                way = (where(frame) - start).normalized()
                way.y = min(way.y, 0.3)  # not behind the back
                return start, way.normalized(), heading

            directions = [Quaternion((0, 0, -1), h) @ way for _, way, h in (line(k) for k in range(1, self.frames + 1))]
            rig.aim(arm, directions, weight)
            pairs = motions.skeleton(rig.rig)[0]
            side = next(s for bone, s, _ in pairs if bone == arm[0])[-1]
            rig.hold(side, fingers, weight)
            tips = [bone for bone, s, _ in pairs if s.startswith(("index", "middle", "ring")) and s.endswith(f"_{side}")]

            def hand():
                """Between the fingers, or at the end of an arm without any."""
                place, pose = rig.rig.matrix_world, rig.rig.pose.bones
                if tips:
                    return place @ (sum((pose[b].tail for b in tips), Vector()) / len(tips))
                return place @ pose[arm[-1]].tail

            return self.seen(hand)
        return None

    def mouth(self, act):
        """Where somebody without hands holds something: in front of the head."""
        found = self.head_of(act)
        ahead = 0.16 * self.heights[act.name] + 0.12

        if not found:
            return lambda f: self.face(act, f) + Vector((0, -ahead, 0))
        rig, bone = found
        return self.seen(lambda: rig.matrix_world @ rig.pose.bones[bone].tail + Vector((0, -ahead, 0)))

    def seen(self, place):
        """Where a place on a body really is: frame → place. Every third frame is looked at, and what's between them."""
        memory = {}

        def look(k):
            if k not in memory:
                self.scene.frame_set(k)
                bpy.context.view_layer.update()
                memory[k] = place().copy()
            return memory[k]

        def at(f):
            k = 3 * ((f - 1) // 3) + 1
            return look(k).lerp(look(min(self.frames, k + 3)), (f - k) / 3)

        return at

    def give(self, act, action, first, last):
        """Hands something over: one holds it out, the other takes it and shows it."""
        other = self.acts.get(action.to)
        show = effects.SHAPES.get(action.show)
        if not other or not show:
            return
        middle = first + round(0.55 * (last - first))
        over = max(4, round(0.35 * self.fps))
        mine = self.reach(act, first, middle + over, lambda f: self.chest(other, f), motions.GRASP)

        def theirs_at(f):
            if f < middle + over:
                return self.chest(act, f)
            return self.chest(other, f) + Vector((0.5 * math.copysign(1, act.home.x - other.home.x), -1, 0))  # shows it

        theirs = self.reach(other, middle - over, self.frames, theirs_at, motions.GRASP)
        smallest = min(self.heights[act.name], self.heights[other.name])
        size = max(0.13, min(0.24, 0.13 * smallest))
        # hands hold it at the top, and those without show it above their mouth
        from_, to = (-0.35 if mine else 0.6), (-0.35 if theirs else 0.6)

        def hand_over():
            """Only when the arms have their movement: then it's known where the hands are."""
            held, taken = mine or self.mouth(act), theirs or self.mouth(other)
            path = []
            for f in range(1, self.frames + 1):
                t = min(1.0, max(0.0, (f - middle) / over))
                t = t * t * (3 - 2 * t)
                a = held(max(f, first)) if t < 1 else Vector()
                b = taken(f) if t > 0 else Vector()
                path.append(a * (1 - t) + b * t + Vector((0, -0.05, size * (from_ * (1 - t) + to * t) + 0.1 * math.sin(math.pi * t))))
            path = np.array(path)
            kit.first = first
            root = kit.grouped("gift", show)
            e = {"first": first, "last": self.frames}
            shown = np.maximum(effects.presence(e, self.frames, self.fps) * size, 1e-4)
            effects.curves(root, self.frames, {**{("location", k): path[:, k] for k in range(3)}, **{("scale", k): shown for k in range(3)}})
            effects.hide_outside(root, e, self.frames)
            print(f"{act.name} gives {other.name} a {action.show}")

        return hand_over


def perform(acts, spots, happenings, heights, head_of, frames, fps, scene):
    """Called when everybody has their place and the effects are there."""
    stage = Scene(acts, spots, happenings, heights, head_of, frames, fps, scene)
    for act in acts.values():
        rigs = (Rig(act, o, frames) for o in act.objects if o.type == "ARMATURE")
        act.rigs = {r.rig.name: r for r in rigs if r.action}
    for act in acts.values():
        stage.look(act)
    for act in acts.values():
        if act.archer:
            archery.lower(act, frames)
    bows = [archery.simple(stage, act) for act in acts.values() if act.plans and not act.archer]
    for act in acts.values():
        for action, first, last, _ in act.parts:
            spot, to = None, None
            if motions.named(action) == "point":
                to = getattr(action, "to", None)
                spot = (lambda f, other=acts[to]: stage.face(other, f) - Vector((0, 0, 0.2 * heights[other.name]))) if to in acts else None
                at = stage.effect_at(first) if not spot and to in (None, "effect") else None
                spot = spot or (at and (lambda f, at=at: at))
            if to in acts:
                last = min(last, acts[to].left())  # not at somebody who is gone
            last = min(last, first + round(POINTS * fps))
            if spot and last - first > REACH * fps:
                stage.reach(act, first, last, spot)
    for act in acts.values():
        for rig in act.rigs.values():
            rig.write()
    gifts = [stage.give(act, action, first, last) for act in acts.values() for action, first, last, _ in act.parts if action == "give" and getattr(action, "to", None) in acts and not act.giant and not acts[action.to].giant]
    for act in acts.values():
        for rig in act.rigs.values():
            rig.write()
    for hand_over in gifts:
        if hand_over:
            hand_over()
    tables.work(list(acts.values()), arms_of, head_of, frames, fps, scene)
    for equip in bows:
        if equip:
            equip()
    for act in acts.values():
        if act.archer:
            archery.loose(act, act.archer.arrow, act.holder.scale.x, scene, frames)
    scene.frame_set(1)
    return stage
