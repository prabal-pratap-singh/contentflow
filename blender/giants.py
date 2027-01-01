"""
Giants: animals and robots far too big for the stage, such as most dinosaurs.

Everybody else stands on the stage as always. A giant keeps its real size and stands behind it, among the trees,
and a camera close to the ground looks up, so that person, trees and giant are in proportion to each other.
`pick` says who is one, `Giant` finds its place and moves it, and `View` is the camera for the whole scene.

On the ground a giant only goes the way it looks: a body that long can't turn round in a scene.
"""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

import acting
import motions
import shots

# where there is ground and sky behind the stage; elsewhere the giant is made smaller, as before
SETS = ("meadow", "forest", "riverbank", "lake", "beach", "desert", "snow", "farm", "city-street", "park", "space", "alien-planet")
FROM = 1.2  # times what fits on the stage: a bit too big doesn't matter
LENS = 24
EYE = 0.9  # height of the camera: lower than a person's eyes
NEAREST = 6.2  # from the camera to the stage
WIDE, HIGH = shots.SENSOR / 2 / LENS * 9 / 16, shots.SENSOR / 2 / LENS  # half the picture, per unit of distance
GROUND_LINE = 0.28  # where the feet on the stage are, below the middle of the picture: above the captions
TAIL = 0.3  # this part of a long body may be outside the picture
ROUTE = 22.0  # the longest way it goes in a scene
TURNS = (12, 20, 30, 40, 50, 62)  # degrees away from the camera


def pick(sizes, largest, setting):
    """The holders of who is too big: `sizes` is [(holder, extent)]."""
    if setting not in SETS or max((e for _, e in sizes), default=0) <= FROM * largest:
        return set()
    return {holder for holder, extent in sizes if extent > largest}


class Ground:
    """How high the ground is at a place. Water doesn't count: they wade through it."""

    def __init__(self, roots):
        deps = bpy.context.evaluated_depsgraph_get()
        self.land = []
        for o in everything(roots):
            name = o.name.lower()
            if o.type == "MESH" and max(o.dimensions.x, o.dimensions.y) > 25 and not any(w in name for w in ("water", "river", "sea", "lake", "cloud", "sky", "wave", "foam", "star", "_model")):
                self.land.append((o.evaluated_get(deps), o.matrix_world.inverted()))

    def at(self, x, y):
        found = []
        for o, inward in self.land:
            hit, spot, _, _ = o.ray_cast(inward @ Vector((x, y, 60)), (inward.to_3x3() @ Vector((0, 0, -1))).normalized())
            if hit:
                found.append((o.matrix_world @ spot).z)
        return max(found, default=0.0)


def everything(roots):
    for o in roots:
        yield o
        yield from o.children_recursive


class View:
    """The camera for everybody: close to the ground, looking up. Points on the picture go from -1 to 1."""

    def __init__(self, front, room=False):
        """`front` has the places that the actors on the stage take up."""
        near = min((p.y for p in front), default=shots.AIM.y)
        self.distance = NEAREST + shots.AIM.y - min(near, shots.AIM.y)
        for p in front:
            self.distance = max(self.distance, abs(p.x) / (WIDE * 0.9) - (p.y - shots.AIM.y), (p.z - EYE) / (HIGH * 0.8) - (p.y - shots.AIM.y))
        self.eye = Vector((0, shots.AIM.y - self.distance, EYE))
        down = math.atan2(EYE, near - self.eye.y) if front else 0.04
        self.pitch = math.atan(GROUND_LINE * HIGH) - down
        self.top = 0.56 if room else 0.74  # clear of what the apps show there, and of effects above the head
        self.behind = max((p.y for p in front), default=-2.0) + 2.0
        boxes = np.array(front).reshape(-1, 8, 3) if front else np.empty((0, 8, 3))  # eight corners for every part
        low, high = boxes.min(axis=1), boxes.max(axis=1)
        steps = [np.array((a, b, c)) / 3 for a in range(4) for b in range(4) for c in range(4)]
        self.front = np.concatenate([low + (high - low) * s for s in steps])  # and what is between them

    def project(self, points):
        """(across, up, distance) of an array of places."""
        x, y, z = (points[:, k] - self.eye[k] for k in range(3))
        c, s = math.cos(self.pitch), math.sin(self.pitch)
        deep = np.maximum(y * c + z * s, 0.1)
        return np.column_stack([x / deep / WIDE, (z * c - y * s) / deep / HIGH, deep])

    def frame(self):
        """For shots.film. It moves less than on the stage, or the giant would be out of the picture."""
        aim = Vector((0, shots.AIM.y, EYE + math.tan(self.pitch) * self.distance))
        return dict(aim=aim, distance=self.distance, lens=LENS, up=EYE - aim.z, yaw=0.0, push=1.18, orbit=math.radians(4), pan=0.25, blur=1.5)

    def on_stage(self, place):
        """The place on the stage that is at the same spot in the picture."""
        way = place - self.eye
        return self.eye + way * (self.distance / max(way.y, 0.1))

    def like_usual(self):
        """How far the usual camera would have to be to see as much of the stage."""
        return self.distance * shots.LENS / LENS


class Giant:
    """Where a giant stands and how it moves; takes the place of Act.perform."""

    def __init__(self, act, front, head):
        self.act = act
        mean = sum(a.holder.location.x for a in front) / len(front) if front else 0.0
        ways = {kind: side for kind, side in act.trips.values() if kind in ("exit", "enter")}
        # it looks to where it goes, or over the heads of the others
        self.side = ways["exit"] if "exit" in ways else -ways["enter"] if "enter" in ways else 1 if mean > 0.05 else -1
        bpy.context.scene.frame_set(1)
        bpy.context.view_layer.update()
        deps, start, points = bpy.context.evaluated_depsgraph_get(), act.holder.location.copy(), []
        for o in act.objects:
            if o.type == "MESH":
                e = o.evaluated_get(deps)
                mesh = e.to_mesh()
                co = np.empty(3 * len(mesh.vertices))
                mesh.vertices.foreach_get("co", co)
                points.append(co.reshape(-1, 3) @ np.array(e.matrix_world.to_3x3()).T + np.array(e.matrix_world.translation - start))
                e.to_mesh_clear()
        body = np.concatenate(points)
        self.feet = body[:, 2].min()  # from the model's origin
        body[:, 2] -= self.feet
        self.body = body[::max(1, len(body) // 2500)]
        ahead, behind = body[:, 1].min(), body[:, 1].max()
        long = behind - ahead
        self.main = self.body[self.body[:, 1] < behind - TAIL * long] if long > 1.3 * np.ptp(body[:, 2]) else self.body
        self.skull = self.head_points(*head) if head else []  # [(mesh, numbers of its points)]
        tip = self.skull_at(1)
        tip = tip - np.array(start) - (0, 0, self.feet) if len(tip) else self.body[self.body[:, 1] < ahead + 0.12 * long]
        self.head = Vector((tip.min(axis=0) + tip.max(axis=0)) / 2)
        self.head_size = float(np.ptp(tip, axis=0).max()) / 2
        self.upright = any(o.type == "ARMATURE" and motions.skeleton(o) for o in act.objects)

    def head_points(self, rig, bone):
        """The points of the head: what hangs on its bone, and on a jaw or ears."""
        names, found = {bone, *(b.name for b in rig.data.bones[bone].children_recursive)}, []
        for o in self.act.objects:
            if o.type == "MESH" and o.find_armature() == rig:
                groups = {g.index for g in o.vertex_groups if g.name in names}
                points = [v.index for v in o.data.vertices if sum(g.weight for g in v.groups if g.group in groups) > 0.6]
                if points:
                    found.append((o, points))
        return found

    def skull_at(self, f):
        """Where the points of the head are in a frame."""
        bpy.context.scene.frame_set(f)
        bpy.context.view_layer.update()
        deps, out = bpy.context.evaluated_depsgraph_get(), []
        for o, points in self.skull:
            e = o.evaluated_get(deps)
            out += [e.matrix_world @ e.data.vertices[i].co for i in points]
        return np.array(out)

    def find_place(self, view, ground, low, high):
        """The heading and the nearest place at which it's as big as possible between two sides of the picture."""
        best = None
        for angle in (TURNS[:2] if self.upright else TURNS):
            heading = math.radians(angle * self.side)
            turned = np.array(Matrix.Rotation(heading, 3, "Z"))
            main = self.main @ turned.T
            for far in np.arange(view.behind, 110, 1.0):
                x = 0.0
                for _ in range(4):  # into the middle of its part of the picture
                    seen = view.project(main + (x, far, 0))
                    middle = np.argmax(seen[:, 0]), np.argmin(seen[:, 0])
                    off = (seen[middle[0], 0] + seen[middle[1], 0]) / 2 - (low + high) / 2
                    x -= off * WIDE * (seen[middle[0], 2] + seen[middle[1], 2]) / 2
                placed = main + (x, far, 0)
                seen = view.project(placed)
                legs = placed[:, 2] < 4
                if seen[:, 0].min() < low or seen[:, 0].max() > high or placed[legs, 1].min() < view.behind or placed[:, 1].min() < view.behind - 1:
                    continue
                rise = ground.at(x, far)
                seen = view.project(placed + (0, 0, rise))
                if seen[:, 1].max() > view.top:
                    continue
                score = np.ptp(seen[:, 1]) + 0.3 * np.ptp(seen[:, 0]) / 2
                if best is None or score > best[0]:
                    best = score, heading, x, float(far)
                break  # further away it only gets smaller
        _, self.heading, x, y = best or (0, math.radians(30 * self.side), 0.0, 60.0)
        print(f"giant {self.act.name} at {x:.1f} {y:.1f}, heading {math.degrees(self.heading):.0f}, head {self.head.z:.1f} high")
        return x, y

    def perform(self, view, ground, low, high, frames, fps):
        act = self.act
        act.sits, act.shoots, act.plans = [], [], {}
        x, y = self.find_place(view, ground, low, high)
        # with its own steps, at their own speed
        act.paces, far = {}, np.zeros(frames)
        moving = sorted({*act.walks, *act.trips})
        ways = {i: act.pace(i) * (act.parts[i][2] - act.parts[i][1] + 1) / fps for i in moving}
        share = min(1.0, ROUTE / max(sum(ways.values()), 1e-6))
        if moving and not act.trips:  # it's in the picture already when it sets out
            there = self.main @ np.array(Matrix.Rotation(self.heading, 3, "Z")).T + (x, y, 0)
            back = np.array((-math.sin(self.heading), math.cos(self.heading), 0)) * sum(ways.values())

            def inside(s):
                across = view.project(there + back * s)[:, 0]
                return min(1, across.max()) - max(-1, across.min()) > 0.95 * np.ptp(across)
            share = next((s for s in np.arange(share, 0.15, -0.05) if inside(s)), 0.15)
        for i in moving:
            ways[i] *= share
            act.fit(i, ways[i] * fps / (act.parts[i][2] - act.parts[i][1] + 1))
        act.animate()
        for i in moving:
            first, last = act.parts[i][1:3]
            far[first - 1:last] += ways[i] * np.linspace(0, 1, last - first + 1)
            far[last:] += ways[i]
        leaves = [act.parts[i][1] for i, (kind, _) in act.trips.items() if kind == "exit"]
        far = acting.smooth(far - far[min(leaves) - 1 if leaves else -1], fps)  # at its place when it has come, or before it goes
        across, along = far * math.sin(self.heading), -far * math.cos(self.heading)
        every = np.unique(np.append(np.arange(0, frames, max(1, fps // 3)), frames - 1))
        rises = np.interp(np.arange(frames), every, [self.under(ground, x + across[f], y + along[f]) for f in every])
        rise = float(rises[0 if not leaves else min(leaves) - 1])
        up = acting.smooth(rises - rise, fps, 0.8) if moving else np.zeros(frames)
        holder = act.holder
        holder.location = (x, y, rise - self.feet)
        holder.rotation_euler.z = self.heading
        act.home, act.heading, act.turn = holder.location.copy(), self.heading, np.zeros(frames)
        act.facing, act.stands, act.grounded = math.degrees(self.heading), self.feet, False
        act.path = [Vector(p) for p in zip(across, along, up)]
        weights = acting.weights_of(act.parts, frames, fps)
        for i in act.alone:  # the model has no movement for it
            extra = np.array([acting.own_motion(act.parts[i][0], (f - act.parts[i][1] + 1) / fps) for f in range(1, frames + 1)]) * weights[i][:, None]
            act.path = [p + Vector((e[0], 0, e[1])) for p, e in zip(act.path, extra)]
        action = bpy.data.actions.new(holder.name)
        for k in range(3):
            acting.write(action, "location", k, np.array([act.home[k] + p[k] for p in act.path]))
        acting.write(action, "rotation_euler", 2, np.full(frames, self.heading))
        holder.animation_data_create().action = action

    def under(self, ground, x, y):
        """The ground under its legs: the lowest of it, so that no foot hangs in the air."""
        reach = 0.12 * np.ptp(self.body[:, 2])
        return min(ground.at(x + a * reach, y + b * reach) for a, b in ((0, 0), (1, 1), (-1, 1), (1, -1), (-1, -1)))

    def face(self, f):
        """Where its head is in a frame."""
        act = self.act
        return act.place(f) + Vector((0, 0, self.feet)) + Matrix.Rotation(act.heading_at(f), 3, "Z") @ self.head

    def points(self, f, main=False):
        """Where its body is in a frame, without the movement of its limbs."""
        turned = np.array(Matrix.Rotation(self.act.heading_at(f), 3, "Z"))
        return (self.main if main else self.body) @ turned.T + np.array(self.act.place(f)) + (0, 0, self.feet)

    def near(self, view, close, first, last):
        """The camera for a shot of the giant alone, all of it or `close` to its head, and not so near that it has to
        look straight up. `crowded` says that others are in the way even in the best place: see `leave_out`."""
        when = sorted({round(first + (last - first) * k / 6) for k in range(7)})
        if close:  # this one goes along with it
            size = np.array([(a, 0, b) for a in (-1, 1) for b in (-1, 1)]) * self.head_size
            places = np.concatenate([(self.skull_at(f) if self.skull else np.array(self.face(f)) + size) - np.array(self.act.walked(f)) for f in when])
            places = places + (places - places.mean(axis=0)) * 0.15  # some air around it
        else:
            places = np.concatenate([self.points(f, main=True) for f in when])
        best = None
        for y in np.arange(shots.AIM.y + 1.2, -11, -0.8):
            for x in (-0.6, 0.6, -1.6, 1.6, -2.6, 2.6):
                eye = Vector((x * self.side, y, 0.7))
                yaw, pitch, half, far = look(eye, places)
                hidden = covered(eye, yaw, pitch, half, view.front)
                # what is above 40 degrees or wider than the wide shot looks distorted
                cost = 4 * max(0, math.degrees(pitch) - 40) + 60 * max(0, half - 0.7) + 3 * hidden + 2 * (hidden > 0) + abs(x) + (shots.AIM.y - y) * 0.3
                if best is None or cost < best[0]:
                    best = cost, eye, yaw, pitch, half, far, hidden > 0
        _, eye, yaw, pitch, half, far, crowded = best
        pitch -= math.atan(0.14 * half)  # higher in the picture, clear of the captions
        aim = eye + Vector((math.sin(yaw) * far, math.cos(yaw) * far, math.tan(pitch) * far))
        return dict(aim=aim, distance=far, lens=min(135.0, max(16.0, shots.SENSOR / 2 / half)), up=eye.z - aim.z, yaw=-yaw,
                    push=1 + 1.0 / far, orbit=math.radians(1.5), pan=0.03 * far, blur=2 if close else 0.8, crowded=crowded)


def look(eye, places):
    """How a camera sees all of the places: (to the side, up, half the picture per unit of distance, how far)."""
    rel = places - np.array(eye)
    side = np.arctan2(rel[:, 0], np.maximum(rel[:, 1], 0.3))
    yaw = (side.min() + side.max()) / 2
    ahead = np.maximum(rel[:, 0] * math.sin(yaw) + rel[:, 1] * math.cos(yaw), 0.3)
    beside = rel[:, 0] * math.cos(yaw) - rel[:, 1] * math.sin(yaw)
    rising = np.arctan2(rel[:, 2], ahead)
    pitch = (rising.min() + rising.max()) / 2
    deep = np.maximum(ahead * math.cos(pitch) + rel[:, 2] * math.sin(pitch), 0.3)
    half = max(np.abs(beside / deep).max() * 16 / 9 / 0.9, np.abs((rel[:, 2] * math.cos(pitch) - ahead * math.sin(pitch)) / deep).max() / 0.78)
    return yaw, pitch, half, float(np.median(ahead))


def covered(eye, yaw, pitch, half, others):
    """Which part of the others is in the picture."""
    if not len(others):
        return 0.0
    rel = others - np.array(eye)
    ahead = rel[:, 0] * math.sin(yaw) + rel[:, 1] * math.cos(yaw)
    beside = rel[:, 0] * math.cos(yaw) - rel[:, 1] * math.sin(yaw)
    deep = ahead * math.cos(pitch) + rel[:, 2] * math.sin(pitch)
    up = rel[:, 2] * math.cos(pitch) - ahead * math.sin(pitch)
    half *= 1.2  # a bit more: an arm at the edge looks odd as well
    wide = half * 9 / 16
    return float(((deep > 0) & (np.abs(beside) < wide * deep) & (np.abs(up) < half * deep)).mean())


class OnStage:
    """Stands in for a giant when effects look for a place: at the same spot in the picture, but on the stage."""

    def __init__(self, giant, view):
        self.giant, self.view, self.objects = giant, view, giant.act.objects
        spot = view.on_stage(giant.face(1))
        self.home = Vector((spot.x, shots.AIM.y, 0))

    def walked(self, f):
        return Vector((self.view.on_stage(self.giant.face(f)).x - self.home.x, 0, 0))

    def top(self, first, last):
        g = self.giant
        return max(self.view.on_stage(g.face(f) + Vector((0, 0, 0.7 * g.head_size))).z for f in (first, (first + last) // 2, last))


def leave_out(act, first, last, frames):
    """Doesn't show an actor during a shot."""
    for o in {*act.objects, *act.props, *act.holder.children_recursive}:
        if o.type != "MESH":
            continue
        own = o.animation_data.action if o.animation_data else None
        action = own or bpy.data.actions.new(f"{o.name}_shown")
        curve = next((c for c in action.fcurves if c.data_path == "hide_render"), None)
        hidden = [bool(curve.evaluate(f)) if curve else o.hide_render for f in range(1, frames + 1)]
        hidden[first - 1:last] = [True] * (last - first + 1)
        if curve:
            action.fcurves.remove(curve)
        curve = action.fcurves.new("hide_render")
        for f, value in enumerate(hidden, 1):
            if f == 1 or value != hidden[f - 2]:
                curve.keyframe_points.insert(f, float(value)).interpolation = "CONSTANT"
        if not own:  # only now: an action without curves isn't played
            o.animation_data_create().action = action


def sides(giants):
    """{giant: (left, right)}: the part of the picture that each one gets."""
    ordered = sorted(giants, key=lambda g: g.act.holder.location.x)
    step = 1.84 / max(1, len(ordered))
    return {g: (-0.92 + i * step, -0.92 + (i + 1) * step) for i, g in enumerate(ordered)}


def box_of(root):
    """(lowest corner, highest corner, all corners) of a thing with its parts, or None when it can't be seen."""
    parts = [o for o in (root, *root.children_recursive) if o.type == "MESH" and o.visible_camera]
    corners = np.array([o.matrix_world @ Vector(c) for o in parts for c in o.bound_box])
    return (corners.min(axis=0), corners.max(axis=0), corners) if len(corners) else None


def clear(giants, view, roots, frames):
    """Takes away trees and such where a giant stands or walks, and those that would hide it."""
    bodies = [g.points(f) for g in giants for f in sorted({1, 1 + frames // 3, 1 + 2 * frames // 3, frames})]
    resting = [g.points(max(1, frames // 2), main=True) for g in giants]
    gone = []
    driving = [o for o in roots if o.animation_data and o.animation_data.action and any(c.data_path == "location" for c in o.animation_data.action.fcurves)]
    crash, ways = set(), {o: [] for o in driving}  # cars that would drive through it, and the way of everything that moves
    for f in range(1, frames + 1, 5) if driving else ():
        bpy.context.scene.frame_set(f)
        bodies_now = [g.points(f) for g in giants]
        for root in driving:
            box = box_of(root)
            ways[root].append((box[0] + box[1]) / 2 if box else np.full(3, 999.0))
            if box and root not in crash and box[1][2] - box[0][2] >= 0.5 and "cloud" not in root.name.lower():
                crash.update(root for b in bodies_now if ((b > box[0] - 0.2) & (b < box[1] + 0.2)).all(axis=1).any())
    for hit in list(crash):  # some are made of parts that only drive next to each other
        for root in driving:
            apart = np.array(ways[root]) - np.array(ways[hit])
            if np.abs(apart[0]).max() < 4 and np.ptp(apart, axis=0).max() < 0.05:
                crash.add(root)
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()
    for root in roots:
        box = box_of(root)
        if not box or "cloud" in root.name.lower():
            continue
        low, high, corners = box
        if root not in crash and (max(high[:2] - low[:2]) > 16 or high[2] - low[2] < 0.5 or low[2] < -50):
            continue  # the land, grass and flowers, and the models that are copied
        inside = root in crash or any((((b > low - 0.2) & (b < high + 0.2)).all(axis=1)).any() for b in bodies)
        hides = False
        if not inside and low[1] > view.eye.y:
            flat = view.project(corners)
            (a, c), (b, d), deep = flat[:, :2].min(axis=0), flat[:, :2].max(axis=0), flat[:, 2].mean()
            for points in resting:
                seen = view.project(points)
                covered = (seen[:, 0] > a) & (seen[:, 0] < b) & (seen[:, 1] > c) & (seen[:, 1] < d) & (seen[:, 2] > deep)
                hides = hides or covered.mean() > 0.14
        if inside or hides:
            gone.append((root, (low + high) / 2))
    for root, middle in gone:
        # its shadow is made by something else that the camera can't see
        shades = [o for o in roots if o.type == "MESH" and not o.visible_camera and math.hypot(o.location.x - middle[0], o.location.y - middle[1]) < 1.5]
        for o in (root, *root.children_recursive, *shades):
            o.hide_render = o.hide_viewport = True
    bpy.context.view_layer.update()
    print(f"giants: {len(gone)} things out of the way")
