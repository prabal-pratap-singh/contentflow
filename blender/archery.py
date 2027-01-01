"""
The action "shoot": somebody takes an arrow out of the quiver, draws the bow and shoots. Bow, quiver and arrows
(assets/props, made by build_bow.py) come by themselves.

    plans(act, …)   where everybody who shoots turns to, and where the arrows come down
    Archer          people with fingers: the hands are worked out from the bow, which stays in the hand all scene
    simple          everybody else with arms (the cube people, robots): both arms forward, the bow appears in the hand
    loose           the arrows that fly

An arrow never hits a character: it comes down in the ground next to who it's aimed at.
"""
import math
import os

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

import acting
import modelkit as kit
from modelkit import Mesh, Poser, face_turn, mat, turn

PROPS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "props")
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
STRING, PULL = 0.184, 0.40  # the string behind the grip, and how far it's drawn
HIGH = 0.045  # the arrow lies on the hand, this far above the middle of the grip
ARROW = 0.8  # its length
# how far the joints of the fingers bend: (palm, knuckle, middle, end)
FIST, HOOK = (4, 80, 85, 55), (0, 40, 80, 45)
SWING = 11  # the elbow goes around the arm at most this far per frame, in degrees
# The moments of a shot, in frames at RATE per second.
RATE, LENGTH = 30, 140
GRAB, NOCK, AIM, DRAWN, HOLD, LOOSE, LOWER = 20, 42, 54, 78, 88, 94, 116
SECONDS = LENGTH / RATE
SPEED, GRAVITY = 10.5, 11.2  # units per second: slower than a real arrow, so that it can be seen
BACK = (2.0, 1.6, 1.2, 0.8, 0.4)  # an archer stands this far behind the others, if there is room
BONES = ("Wrist.L", "Wrist.R", "Index2.L", "Middle2.R", "UpperArm.L", "LowerArm.L", "LowerLeg.L", "Foot.L", "Chest", "Torso", "Abdomen", "Hips", "Body", "Neck", "Head")


def fits(rig):
    """Whether this is one of the people with hands that can hold a bow."""
    return all(b in rig.data.bones for b in BONES)


def ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def bend(root, target, a, b, pole):
    """Two bones from root to target: (middle joint, end), the joint pointing towards the pole."""
    way = target - root
    d = min(way.length, (a + b) * 0.995)
    way.normalize()
    side = (pole - way * pole.dot(way)).normalized()
    along = (a * a - b * b + d * d) / (2 * d)
    return root + way * along + side * math.sqrt(max(0, a * a - along * along)), root + way * d


def load(name):
    """A prop: its armature (if it has one) and its mesh, standing still."""
    before = set(bpy.data.objects)
    options = {"disable_bone_shape": True} if "disable_bone_shape" in bpy.ops.import_scene.gltf.get_rna_type().properties else {}
    bpy.ops.import_scene.gltf(filepath=os.path.join(PROPS, f"{name}.glb"), **options)
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:
        o.animation_data_clear()
        o.rotation_mode = "QUATERNION"
    rim = bpy.data.collections.get("rim_receivers")
    for o in new:
        if rim and o.type == "MESH":
            rim.objects.link(o)
    return next((o for o in new if o.type == "ARMATURE"), None), next(o for o in new if o.type == "MESH")


def key(o, frames, values):
    """Curves for an object: {(path, index): a value for every frame}."""
    action = bpy.data.actions.new(o.name)
    for (path, index), v in values.items():
        acting.write(action, path, index, np.asarray(v, dtype=float))
    o.animation_data_create().action = action


def key_place(o, places, scale=None):
    """Puts an object in a place, (where, turn) or None, in every frame; without one it's hidden."""
    have = [i for i, p in enumerate(places) if p]
    near = [places[min(have, key=lambda k: abs(k - i))] for i in range(len(places))]
    turns = np.array([tuple(q) for _, q in near])
    for i in range(1, len(turns)):
        if np.dot(turns[i], turns[i - 1]) < 0:
            turns[i] *= -1
    values = {("location", k): [at[k] for at, _ in near] for k in range(3)}
    key(o, len(places), {**values, **{("rotation_quaternion", k): turns[:, k] for k in range(4)}})
    if scale:
        o.scale = [scale] * 3
    hide(o, [not p for p in places])


def hide(o, hidden):
    for i, now in enumerate(hidden):
        if i == 0 or now != hidden[i - 1]:
            o.hide_render = o.hide_viewport = now
            o.keyframe_insert("hide_render", frame=i + 1)
            o.keyframe_insert("hide_viewport", frame=i + 1)


def key_bow(rig, draws, pull):
    """Bends the bow: how far it's drawn in every frame, from 0 to 1."""
    poser, curves = Poser(rig), {}
    for i, draw in enumerate(draws):
        limbs = {f"{n}{j}": turn(X, -k * a * draw * pull / PULL) for n, k in (("Up", 1), ("Low", -1)) for j, a in ((1, 9), (2, 9), (3, 8))}
        for bone, (q, at) in poser.solve(limbs, {"String": (0, pull * draw, HIGH * max(0, draw))}).items():
            curves.setdefault(bone, []).append((*q, *at))
    values = {}
    for bone, rows in curves.items():
        rig.pose.bones[bone].rotation_mode = "QUATERNION"
        rows = np.array(rows)
        for k in range(4):
            values[f'pose.bones["{bone}"].rotation_quaternion', k] = rows[:, k]
        for k in range(3):
            values[f'pose.bones["{bone}"].location', k] = rows[:, 4 + k]
    key(rig, len(draws), values)


# ---- when and where to ----------------------------------------------------------
def moments(first, last, fps):
    """[(frame, shot, moment in the shot)] of an action: one shot, or more if there is time. In a long one
    the bow is held drawn a bit longer."""
    seconds = (last - first + 1) / fps
    count = max(1, round(seconds / SECONDS))
    each = seconds / count
    rate = max(0.8, SECONDS / each)
    hold = min(0.7, max(0.0, each - SECONDS / rate))
    out = []
    for frame in range(first, last + 1):
        t = (frame - first) / fps
        shot = min(count - 1, int(t / each))
        t -= shot * each
        held = (HOLD - 1) / RATE / rate
        t = t if t < held else max(held, t - hold)
        out.append((frame, shot, min(float(LENGTH), 1 + t * rate * RATE)))
    return out


def drawn_at(m):
    """How far the string is pulled at a moment of the shot; it swings a little after it."""
    if m < LOOSE:
        return ease((m - AIM) / (DRAWN - AIM))
    swing = (-0.10, 0.07, -0.05, 0.03, -0.02, 0.0)
    return swing[min(5, int(m - LOOSE))]


def velocity(start, spot):
    """How fast and in which direction an arrow has to leave to come down at a place."""
    way, t = spot - start, 0.3
    for _ in range(30):
        t = (way + Z * GRAVITY * t * t / 2).length / SPEED
    return (way + Z * GRAVITY * t * t / 2) / t


def step_back(acts, scene):
    """Whoever shoots at somebody goes further back, so that there is a distance for the arrow, which the tall
    picture has in its depth and not at the sides."""
    scene.frame_set(1)
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    cast = {o.name for act in acts.values() for o in act.objects}

    def free(x, y):
        for dx, dy in ((0, 0), (0.45, 0), (-0.45, 0), (0, 0.45), (0, -0.45)):
            at = Vector((x + dx, y + dy, 2.2))
            for _ in range(8):
                hit, spot, _, _, what, _ = scene.ray_cast(deps, at, -Z, distance=at.z - 0.3)
                if not hit:
                    break
                if what.name not in cast:
                    return False
                at = spot - Z * 0.01
        return True

    for act in acts.values():
        if act.shoots and any(getattr(act.parts[i][0], "to", None) in acts for i in act.shoots):
            at = act.holder.location
            act.back = next((b for b in BACK if free(at.x, at.y + b)), 0.0)
            at.y += act.back
            print(f"{act.name} stands {act.back} further back to shoot")


def plans(act, acts, gone, widths, heights):
    """{part: what the archer does in it}: the heading, which hand holds the bow, and every shot's angle and
    the place where the arrow comes down. `gone(act, frame)` → how far somebody is from their planned place."""
    out = {}
    for i in act.shoots:
        action, first, last, _ = act.parts[i]
        to = getattr(action, "to", None)
        times = moments(first, last, act.fps)
        here = act.home_at(gone(act, first))
        start = here + Z * 0.86 * heights[act.name]
        count, spots = times[-1][1] + 1, []
        if to in acts and to != act.name:
            there = acts[to].home_at(gone(acts[to], (first + last) // 2))
            way = Vector((there.x - here.x, there.y - here.y, 0))
            far = way.length
            way.normalize()
            beside = Vector((-way.y, way.x, 0)) * (min(widths[to] / 2, 0.45 * heights[to]) + 0.25)  # open wings don't count
            others = [a.home for n, a in acts.items() if n not in (to, act.name)]
            sides = sorted((1, -1), key=lambda s: (any((there + beside * s - o).to_2d().length < 0.6 for o in others), (there + beside * s).y > there.y, abs((there + beside * s).x)))
            for shot in range(count):  # the last one comes closest
                short = (count - 1 - shot) * 0.45
                spots.append(Vector((there.x, there.y, 0)) + beside * sides[0] - way * min(0.5 * far, 0.1 + short))
            look = (sum(spots, Vector()) / count) - here
        else:  # out of the picture
            side = {"left": -1, "right": 1}.get(to) or (1 if here.x <= 0.05 else -1)
            look = Vector((math.sin(math.radians(75)) * side, -math.cos(math.radians(75)), 0))
            spots = [here + look.normalized() * (11 + shot) for shot in range(count)]
            for s in spots:
                s.z = 0
        lifts = []
        for spot in spots:
            v = velocity(start, spot)
            lifts.append(math.degrees(math.atan2(v.z, Vector((v.x, v.y)).length)))
        out[i] = dict(heading=math.atan2(look.x, -look.y), lifts=lifts, spots=spots, times=times, flip=look.x < 0, to=to)
        print(f"{act.name} shoots {count}x, heading {math.degrees(out[i]['heading']):.0f}, angle {[round(v) for v in lifts]}")
    return out


def mirrored(name):
    return name[:-1] + {"L": "R", "R": "L"}[name[-1]] if name.endswith((".L", ".R")) else name


class Archer:
    """Works everything out for a right-handed archer who looks and shoots towards -Y, in the rig's own space.
    Who shoots to the left is the mirror image of that, or they'd turn their back to the camera."""

    def __init__(self, rig, flip):
        self.rig, self.flip, self.lift = rig, flip, 0.0
        self.poser = Poser(rig)
        self.at = {n: m.to_translation() for n, m in self.poser.rest.items()}
        self.moves, self.legs, self.elbows = {}, {}, {}
        self.ends = {s: rig.data.bones[f"LowerLeg.{s}"].tail_local.copy() for s in "LR"}
        self.long = (self.at["LowerArm.L"] - self.at["UpperArm.L"]).length + (self.at["Wrist.L"] - self.at["LowerArm.L"]).length
        pose_position, rig.data.pose_position = rig.data.pose_position, "REST"
        bpy.context.view_layer.update()
        self.measure()
        self.quiver()
        rig.data.pose_position = pose_position
        # where the grip is in the closed left hand, and the string in the right one (from the wrist, at rest)
        self.grip = self.hold("L", FIST)
        self.hook = self.hold("R", HOOK)
        self.bow, mesh = load("bow")
        _, self.arrow = load("arrow")
        self.props = [self.carried, mesh, self.arrow]

    # ---- hands -------------------------------------------------------------
    def fingers(self, side):
        for f in ("Index", "Middle", "Ring", "Pinky"):
            yield f, [f"{f}{i}.{side}" for i in range(1, 5) if f"{f}{i}.{side}" in self.at]

    def hold(self, side, curl):
        """The middle of what the curled fingers close around."""
        way = X if side == "L" else -X
        axis = way.cross(-Z)
        chain = dict(self.fingers(side))["Middle"]
        spin, place = Quaternion(), self.at[chain[0]]
        points = [place]
        for i, (a, b) in enumerate(zip(chain, chain[1:])):
            spin = Quaternion(axis, math.radians(curl[i])) @ spin
            place = place + spin @ (self.at[b] - self.at[a])
            points.append(place)
        # the grip lies under the knuckle, the string in the bend of the middle joint
        middle = points[1] + Vector((-0.006, 0, -0.034)) if side == "L" else points[2] + Vector((0.010, 0, -0.004))
        return middle - self.at[f"Wrist.{side}"]

    def measure(self):
        """The body at rest: for the quiver, its strap, and how far beside the head the string has to be."""
        self.skin, polygons, self.hangs = [], [], []
        for o in self.rig.children_recursive:
            if o.type != "MESH" or not o.find_armature():
                continue
            n = len(self.skin)
            names = [g.name for g in o.vertex_groups]
            place = self.rig.matrix_world.inverted() @ o.matrix_world
            for v in o.data.vertices:
                self.skin.append(place @ v.co)
                self.hangs.append({names[g.group]: g.weight for g in v.groups if g.weight > 0.02})
            polygons += [[n + i for i in p.vertices] for p in o.data.polygons]
        self.tree = BVHTree.FromPolygons(self.skin, polygons)
        jaw = self.at["Head"].z
        self.cheek = max((abs(p.x) for p, w in zip(self.skin, self.hangs) if w.get("Head", 0) > 0.5 and jaw - 0.02 < p.z < jaw + 0.09), default=0.07)

    def back(self, x, z):
        hit = self.tree.ray_cast(Vector((x, 0.8, z)), -Y)[0]
        return hit.y if hit else 0.08

    def strap(self, c, d, material):
        """A belt around the body, in the plane of the quiver."""
        ring = []
        for i in range(36):
            a = math.tau * i / 36
            out = d * math.cos(a) + (Y - d * Y.dot(d)).normalized() * math.sin(a)
            hit = self.tree.ray_cast(c + out * 0.7, -out)[0]
            ring.append((hit - c).length if hit else 0.15)
            ring[-1] = (out, ring[-1])
        reach = [min(r, sorted(ring[(i + k) % 36][1] for k in (-2, -1, 0, 1, 2))[2] + 0.01) for i, (_, r) in enumerate(ring)]
        across = d.cross(Y).normalized() * 0.019
        points, weights = [], []
        for (out, _), r in zip(ring, reach):
            for q in (-1, 1):
                for more in (0.004, 0.013):
                    p = c + out * (r + more) + across * q
                    near = min(range(len(self.skin)), key=lambda k: (self.skin[k] - p).length_squared)
                    points.append(p)
                    weights.append({b: w for b, w in self.hangs[near].items() if b in self.at} or {"Chest": 1.0})
        faces = []
        for i in range(36):
            a, b = i * 4, (i + 1) % 36 * 4
            for u, v in ((1, 3), (3, 2), (2, 0), (0, 1)):
                faces.append((a + u, a + v, b + v, b + u))
        return points, faces, material, lambda i: weights[i]

    def quiver(self):
        """A quiver with arrows on the back, hanging on the chest bone."""
        leather, rim = mat("QuiverLeather", "#6b3a20", 0.8), mat("QuiverRim", "#3c2012", 0.8)
        shaft, red, pale = mat("QuiverShaft", "#c08a4a"), mat("QuiverRed", "#b8322a"), mat("QuiverPale", "#efe2c4")
        m = Mesh()
        low, top = Vector((0.08, 0, 1.06)), Vector((-0.12, 0, 1.50))
        low.y, top.y = self.back(0.06, 1.12) + 0.035, self.back(-0.08, 1.38) + 0.05
        d = (top - low).normalized()
        self.mouth = top + d * 0.10
        m.loft([(low, 0.045, 0.04, d), (low + d * 0.03, 0.055, 0.05, d), (top - d * 0.03, 0.066, 0.058, d), (top, 0.066, 0.058, d)], 10, leather, "Chest")
        for c in (low + d * 0.05, top - d * 0.02):
            m.loft([(c - d * 0.014, 0.068, 0.061, d), (c + d * 0.014, 0.070, 0.063, d)], 10, rim, "Chest")
        m.add(*self.strap(Vector((-0.02, self.at["Chest"].y, 1.27)), d, rim))
        for k in range(6):
            a = math.tau * k / 6
            p = top + Vector((math.cos(a) * 0.034, math.sin(a) * 0.026, 0))
            m.loft([(p - d * 0.1, 0.006, 0.006, d), (p + d * 0.14, 0.006, 0.006, d)], 5, shaft, "Chest")
            for q in range(3):
                out = Quaternion(d, math.tau * q / 3 + k) @ (d.orthogonal().normalized())
                m.add([p + d * 0.03 + out * 0.004, p + d * 0.05 + out * 0.024, p + d * 0.12 + out * 0.028, p + d * 0.135 + out * 0.004], [(0, 1, 2, 3)], red if q else pale, "Chest")
        if self.flip:
            m.points = [Vector((-p.x, p.y, p.z)) for p in m.points]
            m.weights = [{mirrored(b): k for b, k in w.items()} if isinstance(w, dict) else mirrored(w) for w in m.weights]
        o = m.build("Quiver", self.rig)
        o.matrix_parent_inverse.identity()
        self.carried = o

    # ---- the movement --------------------------------------------------------
    def stage(self, f):
        """What everything does in frame f (1…LENGTH): plain numbers, mixed between the moments of the shot."""
        up = math.radians(self.lift)
        aim = Vector((0, -math.cos(up), math.sin(up)))
        low = Vector((0.10, -0.80, -0.60)).normalized()
        ready = Vector((-0.10, -0.95, -0.28)).normalized()
        raised = ease((f - NOCK + 6) / (AIM - NOCK + 6)) * (1 - ease((f - LOWER) / (LENGTH - LOWER - 4)))
        half = ease((f - 4) / (NOCK - 8)) * (1 - ease((f - LOWER) / (LENGTH - LOWER - 4)))
        draw = drawn_at(f)
        way = low.lerp(ready, half).lerp(aim, raised).normalized()
        return dict(aim=aim, way=way, half=half, raised=raised, draw=draw)

    def pose(self, f):
        s = self.stage(f)
        raised, half = s["raised"], s["half"]
        lift = self.lift * raised
        p = self.poser
        tilt = lambda k: turn(X, -lift * k)  # noqa: E731
        chest = -56 - 22 * raised - 6 * half
        aims = {
            "Body": turn(Z, -48), "Hips": turn(Z, -50), "Abdomen": tilt(0.15) @ turn(Z, -54 - 6 * raised), "Torso": tilt(0.35) @ turn(Z, (chest - 54) / 2),
            "Chest": tilt(0.55) @ turn(Z, chest), "Neck": tilt(0.6) @ turn(Z, -30 - 4 * raised), "Head": tilt(0.75) @ turn(Z, -14 + 8 * raised) @ turn(X, 10 * (1 - raised) * half),
        }
        drop = Vector((0, 0.0, -0.035))
        # feet in line with the target, the left one in front
        for side, place, yaw, knee in (("L", Vector((0.03, -0.27, 0)), -34, Vector((-0.55, -0.9, 0))), ("R", Vector((0.0, 0.24, 0)), -88, Vector((-1, -0.1, 0)))):
            foot = f"Foot.{side}"
            aims[foot] = turn(Z, yaw)
            p_foot = Vector((place.x, place.y, self.at[foot].z))
            self.moves[foot] = p_foot - self.at[foot]
            ankle = p_foot + aims[foot] @ (self.ends[side] - self.at[foot])
            self.legs[side] = (ankle, knee)
        base = self.solve(aims, drop)
        for side, (ankle, knee) in self.legs.items():
            a, b = f"UpperLeg.{side}", f"LowerLeg.{side}"
            hip = base[a]
            j, end = bend(hip, ankle, (self.at[b] - self.at[a]).length, (self.ends[side] - self.at[b]).length, knee)
            pole = (j - (hip + end) / 2).normalized() if (j - (hip + end) / 2).length > 1e-3 else knee
            aims[a] = face_turn(j - hip, pole, self.at[b] - self.at[a], -Y)
            aims[b] = face_turn(end - j, pole, self.ends[side] - self.at[b], -Y)
        # ---- bow: at full draw the string is at the corner of the mouth
        way = s["way"]
        upward = (Z - way * Z.dot(way)).normalized()
        across = way.cross(upward)  # to the archer's right... of the bow
        lean = Quaternion(way, math.radians(-10 - 25 * (1 - raised)))  # held a little slanted
        upward, across = lean @ upward, lean @ across
        head = base["Head"]
        anchor = head + aims["Head"] @ Vector((-max(0.045, self.cheek * 0.8), -0.10, 0.0))
        aimed = anchor + way * (STRING + self.pull) - upward * HIGH
        shoulder = base["UpperArm.L"]
        resting = shoulder + Vector((-0.04, -0.20, -0.44))
        halfway = shoulder + Vector((-0.20, -0.30, -0.20))
        grip = resting.lerp(halfway, half).lerp(aimed, raised)
        if f >= LOOSE:
            grip = grip + way * 0.02 * math.exp(-(f - LOOSE) / 5)  # the hand jumps forward a bit
        nock = grip - way * (STRING + self.pull * max(0, s["draw"])) + upward * HIGH
        side_way = across
        # ---- hands: direction of the fingers and where the palm looks
        left = face_turn(way, side_way, X, -Z)
        wrist_l = grip - left @ self.grip
        self.stretch = (wrist_l - shoulder).length / (self.long * 0.985)
        hooked = face_turn(way, -side_way, -X, -Z)
        at_string = nock - hooked @ self.hook
        chest_turn = aims["Chest"]
        mouth = base["Chest"] + chest_turn @ (self.mouth - self.at["Chest"])
        quiver_way = chest_turn @ Vector((0.42, 0.0, -0.9))
        grabbing = face_turn(quiver_way, chest_turn @ Vector((0.2, -1, 0)), -X, -Z)
        at_quiver = mouth - grabbing @ self.hook
        hang = base["UpperArm.R"] + chest_turn @ Vector((-0.10, -0.06, -0.40))
        hanging = face_turn(chest_turn @ Vector((0.05, -0.15, -1)), chest_turn @ Vector((1, 0.1, 0)), -X, -Z)
        loose = ease((f - LOOSE) / 3)
        gone = ease((f - LOWER + 4) / (LENGTH - LOWER))
        if f <= GRAB:
            k = ease((f - 2) / (GRAB - 6))
            # up and around the shoulder, not through it
            wrist_r = hang.lerp(at_quiver, k) + chest_turn @ Vector((-0.22, -0.05, 0.0)) * math.sin(math.pi * k)
            right = hanging.slerp(grabbing, k)
        elif f < NOCK:
            k = ease((f - GRAB) / (NOCK - GRAB))
            wrist_r = at_quiver.lerp(at_string, k) + (chest_turn @ Vector((-0.20, -0.16, 0.10))) * math.sin(math.pi * k)
            right = grabbing.slerp(hooked, k)
        else:
            wrist_r, right = at_string, hooked
            if f >= LOOSE:  # the hand slips back along the cheek, then sinks
                full = grip - way * (STRING + self.pull) + upward * HIGH - hooked @ self.hook
                wrist_r = (full - way * 0.07 * loose).lerp(hang, gone)
                right = hooked.slerp(hanging, gone)
        # where the right elbow points: back, over the top to the quiver, and back again for the draw. It goes
        # around gradually, or the arm would flip when the hand passes the shoulder
        back, over, front = (chest_turn @ Vector(v) for v in ((-0.2, 1, 0), (-0.5, 0.2, 1), (-0.9, -0.5, 0.5)))
        drawing = Vector((-0.35, 1, 0.15)) + chest_turn @ Vector((-0.5, 0, 0))
        k = ease((f - 2) / (GRAB - 6))
        elbow = back.lerp(over, min(1, 2 * k)).lerp(front, max(0, 2 * k - 1))
        elbow = elbow.lerp(over, ease((f - GRAB) / 11)).lerp(drawing, ease((f - GRAB - 9) / 16)).lerp(back, gone)
        for side, wrist, spin, pole in (("L", wrist_l, left, Vector((0.35, 0.25, -1)) + side_way * -0.4), ("R", wrist_r, right, elbow)):
            a, b, c = (f"{n}.{side}" for n in ("UpperArm", "LowerArm", "Wrist"))
            root = base[a]
            pole = self.calm(side, f, wrist - root, pole)
            j, end = bend(root, wrist, (self.at[b] - self.at[a]).length, (self.at[c] - self.at[b]).length, pole)
            out = j - (root + end) / 2
            out = out.normalized() if out.length > 1e-3 else pole.normalized()
            aims[a] = face_turn(j - root, out, self.at[b] - self.at[a], Y)
            low_arm = face_turn(end - j, out, self.at[c] - self.at[b], Y)
            # the forearm turns along with the hand, half as far
            along = (end - j).normalized()
            twist = spin @ low_arm.inverted()
            angle = 2 * math.atan2(Vector((twist.x, twist.y, twist.z)).dot(along), twist.w)
            angle = math.remainder(angle, math.tau)
            aims[b] = Quaternion(along, angle * 0.5) @ low_arm
            aims[c] = spin
        turns = {}
        closed = 0.25 + 0.75 * (ease((f - GRAB + 6) / 6) if f < LOOSE else 1 - loose)
        for side, spin, curl, k in (("L", left, FIST, 1.0), ("R", right, HOOK, closed)):
            axis = spin @ (X if side == "L" else -X).cross(-Z)
            for name, chain in self.fingers(side):
                for i, bone in enumerate(chain[:4]):
                    more = 1.25 if side == "R" and name == "Pinky" else 1.0
                    turns[bone] = Quaternion(axis, math.radians(curl[i] * k * more))
            thumb = Quaternion(spin @ (-Y).cross(-Z), math.radians(28 if side == "L" else 32 * k))
            for i in (1, 2, 3):
                if f"Thumb{i}.{side}" in self.at:
                    turns[f"Thumb{i}.{side}"] = thumb
        # the arrow: in the hand on its way from the quiver, then on the string
        past = (grip + upward * HIGH - across * 0.03) - nock  # along the left side of the bow
        on_string = face_turn(past, upward, -Y, Z)
        in_quiver = face_turn(quiver_way, chest_turn @ -Y, -Y, Z)
        if f < GRAB:
            arrow = None
        elif f < NOCK:
            k = ease((f - GRAB - 4) / (NOCK - GRAB - 4))
            arrow = (wrist_r + right @ self.hook, in_quiver.slerp(on_string, k))
        elif f < LOOSE:
            arrow = (nock, on_string)
        else:
            arrow = None
        return aims, turns, drop, (grip, face_turn(way, upward, -Y, Z), s["draw"]), arrow

    def calm(self, side, f, way, pole):
        """The direction of the elbow, turned at most SWING degrees around the arm since the frame before."""
        way = way.normalized()
        want = (pole - way * pole.dot(way)).normalized()
        before = self.elbows.get(side)
        if before and before[0] == f - 1:
            had = before[1] - way * before[1].dot(way)
            if had.length > 0.05:
                had.normalize()
                angle = math.atan2(had.cross(want).dot(way), had.dot(want))
                most = math.radians(SWING)
                want = Quaternion(way, max(-most, min(most, angle))) @ had
        self.elbows[side] = (f, want)
        return want

    def solve(self, aims, drop):
        """Where the bones start, with these turns."""
        pose, out = {}, {}
        for n in self.poser.order:
            parent = self.poser.parent[n]
            base = pose[parent] @ self.poser.rest[parent].inverted() if parent else Matrix()
            at = base @ self.at[n] + (drop if n == "Body" else Vector())
            spin = aims.get(n, base.to_quaternion())
            pose[n] = Matrix.Translation(at) @ (spin @ self.poser.rest[n].to_quaternion()).to_matrix().to_4x4()
            out[n] = at
        return out

    # ---- for the scene ---------------------------------------------------------
    def mirror(self, turns):
        return {mirrored(n): Quaternion((q.w, q.x, -q.y, -q.z)) for n, q in turns.items()} if self.flip else turns

    def shifted(self, moves):
        return {mirrored(n): Vector((-v.x, v.y, v.z)) for n, v in moves.items()} if self.flip else moves

    def placed(self, place):
        if not (place and self.flip):
            return place
        (x, y, z), q = place[0], place[1]
        return Vector((-x, y, z)), Quaternion((q.w, q.x, -q.y, -q.z))

    def shot(self, lift):
        """Every moment of a shot: [(bones, arrow or None)]."""
        self.lift, self.elbows, out = lift, {}, []
        for f in range(1, LENGTH + 1):
            aims, turns, drop, (grip, spin, _), arrow = self.pose(f)
            bones = self.poser.solve(self.mirror(turns), self.shifted({"Body": drop, **self.moves}), self.mirror(aims))
            if not hasattr(self, "in_hand"):  # the bow stays where it is in the hand
                at, q = self.placed((grip, spin))
                self.hand = mirrored("Wrist.L") if self.flip else "Wrist.L"
                self.in_hand = self.poser.pose[self.hand].inverted() @ Matrix.Translation(at) @ q.to_matrix().to_4x4()
                self.closed = {b: bones[b][0] for _, chain in self.fingers(self.hand[-1]) for b in chain[:4]}
            out.append((bones, self.placed(arrow)))
        return out

    def prepare(self, plans):
        """Works out all shots. The string is drawn no further than the arm is long."""
        self.pull = PULL
        lifts = [v for p in plans.values() for v in p["lifts"]]
        for self.lift in lifts:
            while self.pull > 0.15:
                self.elbows = {}
                self.pose(DRAWN + 4)
                if self.stretch <= 1:
                    break
                self.pull -= 0.01
        self.shots = {(i, n): self.shot(lift) for i, p in plans.items() for n, lift in enumerate(p["lifts"])}

    def clip(self, i, plan):
        """The movement of one part of the scene, from frame 1."""
        rows = {}
        for _, shot, m in plan["times"]:
            poses = self.shots[i, shot]
            k = int(m) - 1
            one, two, t = poses[k][0], poses[min(LENGTH - 1, k + 1)][0], m - int(m)
            for bone, (q, at) in one.items():
                q2, at2 = two[bone]
                rows.setdefault(bone, []).append((*q.slerp(q2 if q.dot(q2) >= 0 else -q2, t), *at.lerp(at2, t)))
        action = bpy.data.actions.new("shoot")
        for bone, values in rows.items():
            values = np.array(values)
            for r in range(1, len(values)):
                if np.dot(values[r, :4], values[r - 1, :4]) < 0:
                    values[r, :4] *= -1
            self.rig.pose.bones[bone].rotation_mode = "QUATERNION"
            for k in range(4):
                acting.write(action, f'pose.bones["{bone}"].rotation_quaternion', k, values[:, k])
            for k in range(3):
                acting.write(action, f'pose.bones["{bone}"].location', k, values[:, 4 + k])
        return action

    def equip(self, plans, frames):
        """Puts the bow into the hand for the whole scene, closes the fingers around it, and moves the string
        and the arrow along with the shots."""
        action = self.rig.animation_data.action
        for bone, q in self.closed.items():
            path = f'pose.bones["{bone}"].rotation_quaternion'
            for curve in [c for c in action.fcurves if c.data_path == path]:
                action.fcurves.remove(curve)
            for k in range(4):
                acting.write(action, path, k, np.full(frames, q[k]))
        bone = self.rig.data.bones[self.hand]
        self.bow.parent, self.bow.parent_type, self.bow.parent_bone = self.rig, "BONE", self.hand
        self.bow.matrix_parent_inverse = Matrix.Translation((0, -bone.length, 0))  # a child hangs on the bone's end
        self.bow.matrix_basis = self.in_hand
        self.arrow.parent = self.rig
        self.arrow.matrix_parent_inverse.identity()
        draws, arrows = [0.0] * frames, [None] * frames
        for i, plan in plans.items():
            for frame, shot, m in plan["times"]:
                draws[frame - 1] = drawn_at(m)
                poses, k = self.shots[i, shot], int(m) - 1
                one, two = poses[k][1], poses[min(LENGTH - 1, k + 1)][1]
                if one and two:
                    arrows[frame - 1] = one[0].lerp(two[0], m - int(m)), one[1].slerp(two[1], m - int(m))
                elif one:  # the last moment before it leaves
                    arrows[frame - 1] = one
        key_bow(self.bow, draws, self.pull)
        key_place(self.arrow, arrows)


# ---- arrows that fly, and archers without fingers ---------------------------------
def releases(plan):
    """[(the first frame in which the arrow is away, shot)]"""
    times = plan["times"]
    return [(b[0], b[1]) for a, b in zip(times, times[1:]) if a[1] == b[1] and a[2] < LOOSE <= b[2]]


def loose(act, arrow, size, scene, frames):
    """The arrows leave from where the one on the string is, and come down where they should."""
    for plan in act.plans.values():
        for frame, shot in releases(plan):
            scene.frame_set(frame - 1)
            bpy.context.view_layer.update()
            at, spin, _ = arrow.matrix_world.decompose()
            tip = at + spin @ -Y * ARROW * size
            v = velocity(tip, plan["spots"][shot])
            flight = (v.z + math.sqrt(v.z ** 2 + 2 * GRAVITY * tip.z)) / GRAVITY + 0.10 * size / SPEED  # a bit into the ground
            places = [None] * frames
            for f in range(frame, frames + 1):
                t = (f - frame + 0.5) / act.fps
                after = (t - flight) * RATE
                t = min(t, flight)
                way = v - Z * GRAVITY * t
                where = tip + v * t - Z * GRAVITY * t * t / 2
                if after > 0:  # it trembles in the ground
                    way = Quaternion(way.cross(Z).normalized(), math.radians(5 * math.sin(after * 2.3) * math.exp(-after / 4))) @ way
                way.normalize()
                places[f - 1] = where - way * ARROW * size, face_turn(way, Z if abs(way.z) < 0.95 else X, -Y, Z)
            _, flying = load("arrow")
            key_place(flying, places, size)
            act.props.append(flying)
            print(f"{act.name}'s arrow leaves at {frame}, lands at {frame + math.ceil(flight * act.fps)} on {[round(c, 2) for c in plan['spots'][shot]]}")


def lower(act, frames):
    """With the bow in it, that arm hangs down while they do something else, or the bow would wave in front of
    the face of who talks."""
    rig = act.rigs.get(act.archer.rig.name)
    if not rig:
        return
    busy = np.zeros(frames)
    for i, (action, first, last, _) in enumerate(act.parts):
        if i not in act.plans and i not in act.walks and i not in act.trips and act.names[i] != "point" and action != "give":
            busy[first - 1:last] = 1
    side = act.archer.hand[-1]
    down = Vector((0.28 if side == "L" else -0.28, -0.12, -1))
    rig.aim([f"{b}.{side}" for b in ("UpperArm", "LowerArm", "Wrist")], [down] * frames, np.clip(acting.smooth(busy, act.fps, 0.5), 0, 1))


def simple(stage, act):
    """Both arms forward with the bow in one of them: for who has arms, but no fingers. Returns what is left to do
    when the arms have their movement, or None for who can't hold a bow at all."""
    hands = {}
    for i, plan in act.plans.items():
        at = {m: next((f for f, _, now in plan["times"] if now >= m), plan["times"][-1][0]) for m in (GRAB, LOWER)}
        last = next((f for f, shot, now in reversed(plan["times"]) if now <= LOWER + 12), at[LOWER])

        def ahead(f, plan=plan):
            lift, h = math.radians(plan["lifts"][0]), act.heading_at(f)
            way = Vector((math.sin(h) * math.cos(lift), -math.cos(h) * math.cos(lift), math.sin(lift)))
            return act.place(f) + Z * (act.stands + 0.72 * stage.heights[act.name]) + way * 0.6 * stage.heights[act.name]  # the hands come together

        side = 1 if plan["flip"] else -1  # the bow is in the hand nearer to the camera
        bow_hand = stage.reach(act, at[GRAB], last, ahead, side=side)
        stage.reach(act, at[GRAB], last, ahead, side=-side)
        if not bow_hand:
            return None
        hands[i] = bow_hand

    def equip():
        frames, size = stage.frames, stage.heights[act.name] / 1.75
        bow, mesh = load("bow")
        _, arrow = load("arrow")
        bows, arrows, draws = [None] * frames, [None] * frames, [0.0] * frames
        for i, plan in act.plans.items():
            lift = math.radians(plan["lifts"][0])
            for f, _, m in plan["times"]:
                h = act.heading_at(f)
                way = Vector((math.sin(h) * math.cos(lift), -math.cos(h) * math.cos(lift), math.sin(lift)))
                up = (Z - way * Z.dot(way)).normalized()
                spin, grip = face_turn(way, up, -Y, Z), hands[i](f)
                draws[f - 1] = drawn_at(m)
                bows[f - 1] = grip, spin
                if NOCK <= m < LOOSE:
                    arrows[f - 1] = grip - way * size * (STRING + PULL * draws[f - 1]) + up * size * HIGH, spin
        key_bow(bow, draws, PULL)
        key_place(bow, bows, size)
        hide(mesh, [not b for b in bows])
        key_place(arrow, arrows, size)
        act.props += [mesh, arrow]
        loose(act, arrow, size, stage.scene, frames)

    return equip
