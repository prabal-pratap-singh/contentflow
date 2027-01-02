"""
Work at a table: cooking (`stir`), laying the table (`set-table`) and eating (`eat` with something to eat), with the
furniture, the food and the tools that belong to it.

    tables.plan(wanted, starts, enter)   before the actions get their time: who eats from a plate sits at a table
    tables.furnish(acts, setting)        the tables, once everybody has their place
    tables.work(stage, ...)              the arms and what the hands hold, on top of the movement that's there

The arms bend at the elbow so that the hand is exactly where it has to be (`Arm`); what it holds is moved along.
"""
import math

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

import acting
import food
import fxkit as kit
import motions
import sets

FROM_PLATE = ("meal", "steak", "beans", "broccoli")
WORK = ("stir", "set-table")
REACH = 0.4  # seconds to get to work
BITE = 2.4  # seconds from one bite to the next
SNACK = 0.08  # how big food in the hand is
LOOKS = 1.7  # seconds that somebody looks at their work, and then up again
KITCHENS = ("indoor-room", "kitchen", "bedroom", "office", "spaceship")


def works(action):
    """Whether the hands of a person do something with things on a table or with food."""
    name = motions.named(action)
    return name in WORK or (name == "eat" and bool(getattr(action, "show", None)))


def plan(wanted, starts, enter):
    """→ (actions, starts, enter, what kind of table: "cook", "dine" or None, whether they sit at it)."""
    names = [motions.named(a) for a in wanted]
    starts = [*(starts or []), *[None] * len(wanted)][:len(wanted)]
    cooks = "stir" in names
    plates = "set-table" in names or any(n == "eat" and a.show in FROM_PLATE for a, n in zip(wanted, names))
    if cooks:  # they stand at the stove
        stands = {"sit": "idle", "sit-talk": "talk"}
        return [acting.Do(stands[n], a.to) if n in stands else a for a, n in zip(wanted, names)], starts, enter, "cook", False
    if not plates:
        return wanted, starts, enter, None, False
    if not any(n in ("sit", "sit-talk") or (n == "eat" and a.show in FROM_PLATE) for a, n in zip(wanted, names)):
        return wanted, starts, enter, "dine", False
    # at the table from the beginning: walking to the chair would lead through the table
    kept = []
    for action, name, at in zip(wanted, names, starts):
        if works(action):
            kept.append((action, at))
        elif name in ("talk", "sit-talk", "phone"):
            kept.append((acting.Do("sit-talk", action.to), at))
        elif name in ("sit", "nod", "shake-head", "look-around", "point", "idle"):
            kept.append((acting.Do("sit", action.to), at))
    return [a for a, _ in kept], [s for _, s in kept], "here" if enter else enter, "dine", True


# ---- the furniture -----------------------------------------------------------------------------
class Table:
    def __init__(self, kind, middle, wide, top, y, deep):
        self.kind, self.middle, self.wide, self.top, self.y, self.deep = kind, middle, wide, top, y, deep


def measure(act, arms_of):
    """How high the shoulders are and how big the tools should be: characters with a big head have short arms.
    Both are 1 for a grown-up."""
    act.shoulder = act.unit = act.tall / 2
    for o in act.objects if act.hands else ():
        if o.type == "ARMATURE" and (arms := arms_of(o)):
            inside = act.holder.matrix_world.inverted() @ o.matrix_world
            high = (inside @ o.data.bones[arms[1][0]].head_local).z * act.holder.scale.z + act.home.z + act.stands if 1 in arms else 0
            if 0 < high < act.tall:
                act.shoulder = min(act.tall / 2, high / 1.6)
                act.unit = math.sqrt(act.tall / 2 * act.shoulder)


def furnish(acts, setting):
    """A stove for who cooks, and a table for who eats; neighbours share one. Returns the new objects."""
    before = set(bpy.data.objects)
    busy = sorted((a for a in acts if a.work), key=lambda a: a.home.x)
    groups = []
    for act in busy:
        if groups and act.work == "dine" == groups[-1][-1].work and act.sits_there == groups[-1][-1].sits_there:
            groups[-1].append(act)
        else:
            groups.append([act])
    homes = sorted(a.home.x for a in acts)
    for group in groups:
        u = sum(a.unit for a in group) / len(group)
        kind, sits = group[0].work, group[0].sits_there
        left, right = group[0].home.x, group[-1].home.x
        # no wider than there is room before the next one
        room = min([abs(x - h) for x in (left, right) for h in homes if not left <= h <= right], default=9.0) - 0.05
        wide = (right - left) + 2 * min(0.66 * u, max(0.4 * u, room / 2 if any(a not in group for a in busy) else 9.0))
        top = (1.0 if kind == "cook" else 0.8 if sits else 0.88) * sum(a.shoulder for a in group) / len(group)
        deep = (0.62 if kind == "cook" else 0.66) * u
        y = group[0].home.y - (0.27 if not sits else 0.33) * u - deep / 2
        table = Table(kind, (left + right) / 2, wide, top, y, deep)
        (stove if kind == "cook" and setting in KITCHENS else wooden)(table, u)
        for act in group:
            act.table = table
            if kind == "cook":
                hob(table, act.home.x, act.unit)
    made = [o for o in bpy.data.objects if o not in before]
    for act in busy:
        act.props += [o for o in made if o.type == "MESH"]
    return made


def stove(t, u):
    """A kitchen island with a worktop."""
    front, top, dark = sets.material("island", "#e08a5b", rough=0.6), sets.material("worktop", "#f4efe6", rough=0.35), sets.material("island_foot", "#5b4a43", rough=0.8)
    thick = 0.06 * u
    low = 0.09 * u
    sets.cube("island", (t.middle, t.y, low + (t.top - thick - low) / 2), (t.wide - 0.08 * u, t.deep - 0.06 * u, t.top - thick - low), front)
    sets.cube("island_foot", (t.middle, t.y, low / 2), (t.wide - 0.16 * u, t.deep - 0.14 * u, low), dark)
    sets.cube("island_top", (t.middle, t.y, t.top - thick / 2), (t.wide, t.deep, thick), top)
    panel, grip = sets.material("island_door", "#eda275", rough=0.6), sets.material("island_grip", "#c9ced4", rough=0.3, metallic=0.6)
    count = max(2, round(t.wide / (0.55 * u)))
    step = (t.wide - 0.16 * u) / count
    face = t.y - t.deep / 2 + 0.03 * u
    for i in range(count):
        x = t.middle - (t.wide - 0.16 * u) / 2 + step * (i + 0.5)
        sets.cube("island_door", (x, face - 0.008 * u, 0.47 * t.top), (step - 0.05 * u, 0.03 * u, 0.62 * t.top), panel)
        sets.cube("island_grip", (x, face - 0.035 * u, 0.7 * t.top), (0.2 * u, 0.03 * u, 0.025 * u), grip)


def wooden(t, u):
    wood, dark = sets.material("table", "#c08850", rough=0.65), sets.material("table_leg", "#9a673a", rough=0.7)
    thick = 0.06 * u
    sets.cube("table_top", (t.middle, t.y, t.top - thick / 2), (t.wide, t.deep, thick), wood)
    sets.cube("table_rim", (t.middle, t.y, t.top - thick - 0.035 * u), (t.wide - 0.14 * u, t.deep - 0.14 * u, 0.07 * u), dark)
    leg = 0.075 * u
    for side in (-1, 1):
        for end in (-1, 1):
            sets.cube("table_leg", (t.middle + side * (t.wide / 2 - 0.09 * u), t.y + end * (t.deep / 2 - 0.09 * u), (t.top - thick) / 2), (leg, leg, t.top - thick), dark)


def hob(t, x, u):
    sets.cube("hob", (x, t.y, t.top + 0.012 * u), (0.66 * u, 0.5 * u, 0.024 * u), sets.material("hob", "#23262b", rough=0.15))


# ---- arms that reach ------------------------------------------------------------------------------
def turned(matrix):
    return matrix.to_3x3().normalized().to_quaternion()


class Arm:
    """One arm of a rig, of which the wrist goes to a place. `samples[f]` has (the rig's place, the pose of the bone above
    the arm) for some frames."""

    def __init__(self, rig, side, bones, unit):
        self.rig, self.side, self.bones, self.unit = rig, side, bones, unit
        data = rig.rig.data.bones
        self.above = data[bones[0]].parent
        ends = [data[b].head_local for b in bones[1:]] + [data[bones[-1]].tail_local]
        self.along = [end - data[b].head_local for b, end in zip(bones, ends)]
        self.samples = {}

    def sample(self, f):
        rig = self.rig.rig
        self.samples[f] = (rig.matrix_world.copy(), rig.pose.bones[self.above.name].matrix.copy() if self.above else Matrix())

    def at(self, f):
        """The same for every frame, from the samples around it."""
        if f in self.samples:
            return self.samples[f]
        a = max(k for k in self.samples if k <= f)
        b = min((k for k in self.samples if k >= f), default=a)
        t = (f - a) / max(1, b - a)
        return tuple(m.lerp(n, t) for m, n in zip(self.samples[a], self.samples[b]))

    def reach(self, f, wrist, way, weight):
        """Bends the arm in frame f. `way` is where the hand points to. Returns (where the wrist is, the grip) in the world."""
        world, above = self.at(f)
        into = world.inverted()
        bones, rest = self.rig.rig.data.bones, {b: self.rig.rig.data.bones[b].matrix_local for b in self.bones}
        target = into @ wrist
        turn = turned(into)
        points = (turn @ way).normalized()
        carried = above @ self.above.matrix_local.inverted() if self.above else Matrix()
        lengths = [a.length for a in self.along]
        out = []
        start = carried @ bones[self.bones[0]].head_local
        span = target - start
        if len(self.bones) == 1:  # a stiff arm only points at it
            ways = [span.normalized()]
        else:
            far = min(max(span.length, abs(lengths[0] - lengths[1]) * 1.05 + 1e-6), 0.995 * (lengths[0] + lengths[1]))
            ahead = span.normalized()
            pole = turn @ Vector((0.55 * self.side, 0.35, -0.8))
            pole = (pole - ahead * pole.dot(ahead)).normalized()
            c = max(-1.0, min(1.0, (lengths[0] ** 2 + far ** 2 - lengths[1] ** 2) / (2 * lengths[0] * far)))
            elbow = ahead * lengths[0] * c + pole * lengths[0] * math.sqrt(1 - c * c)
            ways = [elbow.normalized(), (ahead * far - elbow).normalized(), points][:len(self.bones)]
        place = start
        for bone, along, length, want in zip(self.bones, self.along, lengths, ways):
            free = turned(carried @ rest[bone])
            twist = (turned(carried) @ along).rotation_difference(want)
            own = free.inverted() @ twist @ free
            now = self.rig.now(bone)
            now[f - 1] = now[f - 1].slerp(own if now[f - 1].dot(own) >= 0 else -own, float(weight))
            head = carried @ bones[bone].head_local
            carried = Matrix.Translation(head) @ (twist @ turned(carried)).to_matrix().to_4x4() @ Matrix.Translation(-bones[bone].head_local)
            if bone in self.bones[:2]:
                place = head + want * length
        end = world @ place
        return end, end + (way.normalized() * 0.085 * self.unit if len(self.bones) > 2 else Vector())


def ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


# ---- what the hands do ---------------------------------------------------------------------------
class Worker:
    """Everything that one actor does with their hands."""

    def __init__(self, act, arms, lips, frames, fps):
        self.act, self.arms, self.lips, self.frames, self.fps = act, arms, lips, frames, fps
        self.u = act.unit
        # the right hand works, but next to somebody else the outer one does, so that you can see it
        self.side = 1 if act.home.x >= 0 else -1
        self.right, self.left = arms[self.side], arms[-self.side]
        self.mouths = {}

    def sample(self, f):
        for arm in self.arms.values():
            arm.sample(f)
        self.mouths[f] = self.lips()

    def mouth(self, f):
        a = max(k for k in self.mouths if k <= f)
        b = min((k for k in self.mouths if k >= f), default=a)
        return self.mouths[a].lerp(self.mouths[b], (f - a) / max(1, b - a))

    def near(self, x, y, z):
        """A place in front of the actor: sideways (towards the working hand), forwards, and above the ground."""
        return Vector((self.act.home.x + self.side * x * self.u, self.act.home.y - y * self.u, z))

    def weight(self, f, first, last):
        """How much the hands are at work: they come from what they did before, and go on to what comes next."""
        come = 1.0 if first <= 1 else (f - first) / (REACH * self.fps)
        go = 1.0 if last >= self.frames else (last - f) / (REACH * self.fps)
        return ease(min(come, go))

    def hold(self, arm, bends, weights):
        side = next((s[-1] for b, s, _ in motions.skeleton(arm.rig.rig)[0] if b == arm.bones[0]), "r")
        arm.rig.hold(side, bends, weights)

    def frames_of(self, first, last):
        return range(max(1, first), min(self.frames, last) + 1)

    # ---- cooking
    def stir(self, parts, show):
        t, u = self.act.table, self.u
        wide = 0.27 * u
        x = self.act.home.x
        middle = Vector((x, t.y, t.top + 0.05 * u))
        angle = math.atan2(0.75, -self.side)  # the handle points to the other hand
        grip = {}

        def make():
            grip["at"] = food.pan(wide, angle)
        pan = solid_group("pan", make, 0.085 * wide)
        bits = [pan, *self.bits(wide, show)]
        for o in bits:
            o.location = middle
        kit.first = 1
        if not kit.blocky():
            food.steam(middle + Vector((0, 0, 0.12 * u)), 0.36 * u, 7, 1.2)
        handle = middle + grip["at"]
        tool = self.tool("spoon")
        ends = {}
        for first, last in parts:
            weights = np.zeros(self.frames)
            for f in self.frames_of(first, last):
                w = weights[f - 1] = self.weight(f, first, last)
                a = self.stirring(f)
                turn = Vector((0.55 * wide * math.cos(a) * self.side, 0.5 * wide * math.sin(a), 0))
                tip = middle + turn + Vector((0, 0, 0.05 * u))
                wrist = middle + 0.7 * turn + Vector((self.side * 0.13 * u, 0.15 * u, 0.33 * u))
                _, palm = self.right.reach(f, wrist, tip - wrist, w)
                ends[f] = (palm, tip, w)
                over = handle + Vector((-self.side * 0.02, 0.05, 0.075)) * u
                self.left.reach(f, over, handle - over + Vector((0, -0.05 * u, 0)), w)
            for arm in (self.right, self.left):
                self.hold(arm, motions.GRASP, weights)
        self.carry(tool, ends)

    def stirring(self, f):
        """The angle of the spoon: round and round, with a short rest."""
        t = f / self.fps
        return 2 * math.pi * 0.85 * t + 0.5 * math.sin(t * 2.1)

    def bits(self, wide, show):
        """Pieces that go round with the spoon and jump now and then."""
        colors = {"broccoli": ("#4a9a3d", "#7fbf52"), "carrot": ("#f0781e", "#f79a45"), "beans": ("#8c2a24", "#c98a4c"), "egg": ("#fff3d6", "#ffc936"), "cheese": ("#ffcf4a", "#f2b125")}
        meat = ("#9c4a2c", "#b8603a", "#7f3520")
        tones = colors.get(show, meat if show in (None, "steak", "chicken-leg", "meal") else (*meat, "#4a9a3d", "#f0781e"))
        mats = [food.tasty(f"bit{i}", c, c, 0.35, glow=0.2) for i, c in enumerate(tones)]
        out, t = [], kit.seconds()
        rng = np.random.default_rng(4)
        for i in range(18):
            size = wide * rng.uniform(0.1, 0.145)
            o = sets.cube("bit", (0, 0, 0), (2 * size, 1.5 * size, 1.3 * size), mats[i % len(mats)])
            if not kit.blocky():
                edge = o.modifiers.new("round", "BEVEL")
                edge.width, edge.segments = 0.55 * size, 3
                o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
            holder = kit.grouped("bits", lambda o=o: None)
            o.parent = holder
            far, a0 = wide * 0.68 * math.sqrt((i + 0.5) / 18), i * 2.4
            a = a0 + 0.9 * t + 0.25 * np.sin(1.7 * t + i)
            hop = ((t + 0.05 * rng.uniform(-1, 1)) % 2.1) / 0.55  # all of them together, like a cook who tosses the pan
            high = np.where(hop < 1, 4 * hop * (1 - hop), 0) * self.u * rng.uniform(0.16, 0.34)
            kit.move(o, at=(far * np.cos(a), far * np.sin(a), size + 0.05 * wide + 0.03 * wide * (i % 3) + high), turn=a, lean=np.where(hop < 1, hop * 6.28, 0.0))
            o.scale = o.scale
            out.append(holder)
        return out

    def tool(self, kind):
        """A spoon or a fork: 1 long, from the grip (the origin) downwards along -Z."""
        def make():
            if kind == "spoon":
                wood = food.plain("spoon", "#d9a566", 0.6, 0.12)
                kit.lines("spoon", [[((0, 0, 0.35), 1.0), ((0, 0, -0.75), 0.9), ((0, 0, -0.82), 1.6), ((0, 0, -1.0), 1.9)]], wood, 0.05, 3)
            else:
                steel = food.plain("fork", "#d5dae0", 0.2, 0.12, metallic=0.8)
                kit.lines("fork", [[((0, 0, 0.3), 1.3), ((0, 0, -0.55), 0.8), ((0, 0, -0.66), 1.3)]] + [[((x * 0.5, 0, -0.66), 0.8), ((x, 0, -0.74), 0.6), ((x, 0, -1.0), 0.4)] for x in (-0.1, 0.0, 0.1)], steel, 0.045, 3)
        root = kit.grouped(kind, make)
        shadows(root)
        return root

    def carry(self, root, ends):
        """Moves a tool: {frame: (where it's held, where its tip is, how much the hand is there)}. Hidden when nobody holds it."""
        at, turns, size = np.zeros((3, self.frames)), np.zeros((4, self.frames)), np.zeros(self.frames)
        turns[0] = 1
        before = Quaternion()
        for f, (palm, tip, w) in ends.items():
            way = tip - palm
            q = Vector((0, 0, -1)).rotation_difference(way)
            if before.dot(q) < 0:
                q.negate()
            before = q
            at[:, f - 1], turns[:, f - 1], size[f - 1] = palm, q, way.length * (1.0 if w > 0.93 else 0.0)
        show(root, at, size, turns)

    # ---- laying the table
    def place_of_plate(self):
        t = self.act.table
        return Vector((self.act.home.x, t.y + 0.04 * self.u, t.top + 0.012 * self.u))

    def lay(self, first, last, show_):
        """Puts down a plate, and then a glass when there's time."""
        u, spot = self.u, self.place_of_plate()
        wide = 0.25 * u
        dish = solid_group("dish", lambda: food.plate(show_ or "meal", 1.0), 0.085)
        rest = self.near(0, 0.36, spot.z + 0.32 * u)
        seconds = (last - first) / self.fps
        both = seconds > 3.0
        end = first + (0.5 if both else 0.75) * (last - first)
        at, size = np.tile(np.array(spot)[:, None], self.frames), np.zeros(self.frames)
        weights = np.zeros((2, self.frames))

        def down(f, a, b, from_, to):
            """From one place to another with a small bow, and there for the rest."""
            t = ease((f - a) / max(1, b - a))
            return from_.lerp(to, t) + Vector((0, 0, 0.07 * u * math.sin(math.pi * t)))
        begin = 1 if first <= 1 else first
        for f in range(begin, self.frames + 1):
            p = down(f, first + 0.25 * (end - first), end - 0.2 * self.fps, rest, spot)
            at[:, f - 1] = p
            size[f - 1] = wide * (1.0 if first <= 1 else ease((f - first) / (0.35 * self.fps)))
            if f <= min(last, end + REACH * self.fps):
                w = min(1.0 if first <= 1 else ease((f - first) / (0.3 * self.fps)), 1 - ease((f - end) / (REACH * self.fps)))
                for arm, side in ((self.right, 1), (self.left, -1)):
                    edge = p + Vector((self.side * side * 0.94 * wide, 0.05 * u, 0.03 * u))
                    wrist = edge + Vector((self.side * side * 0.05, 0.09, 0.06)) * u
                    arm.reach(f, wrist, edge - wrist, w)
                    weights[0 if arm is self.right else 1, f - 1] = w
        show(dish, at, size)
        for arm, row in ((self.right, 0), (self.left, 1)):
            self.hold(arm, motions.GRASP, weights[row])
        if not both:
            return
        glass = solid_group("glass", food.milk, 0.14)
        k = 0.1 * u
        goal = Vector((spot.x + self.side * 0.36 * u, spot.y - 0.1 * u, spot.z + 0.95 * k))
        from_ = self.near(0.42, 0.3, spot.z + 0.42 * u)
        begin = end + 0.25 * self.fps
        stop = last - 0.1 * self.fps
        at, size, much = np.tile(np.array(goal)[:, None], self.frames), np.zeros(self.frames), np.zeros(self.frames)
        for f in range(max(1, int(begin)), self.frames + 1):
            p = down(f, begin + 0.15 * (stop - begin), stop - REACH * self.fps, from_, goal)
            at[:, f - 1], size[f - 1] = p, k * ease((f - begin) / (0.3 * self.fps))
            if f <= stop:
                w = much[f - 1] = min(ease((f - begin) / (0.3 * self.fps)), 1 - ease((f - stop + REACH * self.fps) / (REACH * self.fps)))
                wrist = p + Vector((self.side * 0.09, 0.11, 0.07)) * u
                self.right.reach(f, wrist, p - wrist, w)
        show(glass, at, size)
        self.hold(self.right, motions.GRASP, much)

    def serve(self, show_):
        """A plate that is on the table already."""
        dish = solid_group("dish", lambda: food.plate(show_, 1.0), 0.085)
        dish.location, dish.scale = self.place_of_plate(), (0.25 * self.u,) * 3

    # ---- eating
    def phase(self, f, first):
        """(how near the hand is to the mouth 0–1, whether something is on the fork) for a frame."""
        t = ((f - first) / self.fps % BITE) / BITE
        up = ease((t - 0.22) / 0.2) * (1 - ease((t - 0.62) / 0.2))
        return up, 0.18 < t < 0.52

    def eat(self, parts, show_):
        u = self.u
        plated = show_ in FROM_PLATE and self.act.table
        ends, bite, held = {}, {}, {}
        for first, last in parts:
            weights = np.zeros(self.frames)
            for f in self.frames_of(first, last):
                w = weights[f - 1] = self.weight(f, first, last)
                near, loaded = self.phase(f, first)
                lips = self.mouth(f) + Vector((0, -0.015 * u, 0))
                if plated:
                    spot = self.place_of_plate() + Vector((self.side * 0.05 * u, 0.02 * u, 0.07 * u))
                    tip = spot.lerp(lips, near)
                    wrist = tip + Vector((self.side * 0.13, 0.1, 0.17)).lerp(Vector((self.side * 0.24, -0.1, -0.13)), near) * u
                    _, palm = self.right.reach(f, wrist, tip - wrist, w)
                    ends[f] = (palm, tip, w)
                    if loaded and w > 0.93:
                        bite[f] = tip
                    t = self.act.table
                    rest = Vector((self.act.home.x - self.side * 0.3 * u, t.y + 0.12 * u, t.top + 0.06 * u))
                    self.left.reach(f, rest, Vector((self.side * 0.3, -1, -0.15)), w)
                else:
                    low = self.near(0.13, 0.36, self.act.stands_at + (1.28 if not self.act.sits_there and not self.act.sits else 0.98) * self.act.shoulder)
                    k = SNACK * u
                    goal = low.lerp(lips + Vector((0, -(0.9 if show_ != "milk" else 0.75) * k, -0.1 * k)), near)
                    wrist = goal + Vector((self.side * 0.08, 0.03 - 0.06 * near, -0.1)) * u
                    _, palm = self.right.reach(f, wrist, goal - wrist, w)
                    held[f] = (palm + (goal - wrist).normalized() * 0.03 * u, near, w)
            self.hold(self.right, motions.GRASP, weights)
        if plated:
            self.carry(self.tool("fork"), ends)
            piece = kit.grouped("bite", lambda: kit.sphere("bite", 1, food.tasty("bite", *{"beans": ("#8c2a24", "#b4703a"), "broccoli": ("#2f7d2c", "#5bb04a")}.get(show_, ("#93321f", "#c4573a"))), 12))
            at, size = np.zeros((3, self.frames)), np.zeros(self.frames)
            for f, p in bite.items():
                at[:, f - 1], size[f - 1] = p, 0.034 * u
            show(piece, at, size)
        elif held:
            kit.first = 1
            thing = kit.grouped("snack", kitchen_shapes()[show_])
            shadows(thing)
            at, size, lean = np.zeros((3, self.frames)), np.zeros(self.frames), np.zeros(self.frames)
            for f, (p, near, w) in held.items():
                at[:, f - 1], size[f - 1], lean[f - 1] = p, SNACK * u * (1.0 if w > 0.93 else 0.0), near * (0.75 if show_ == "milk" else 0.15)
            kit.move(thing, at=at, scale=np.maximum(size, 1e-4), lean=lean)
            hide(thing, size)


def kitchen_shapes():
    import objects
    return {n: (lambda n=n: objects.part(n)) for n in (*food.NAMES, *objects.REAL)}


def shadows(root):
    for o in root.children_recursive:
        o.visible_shadow = "halo" not in o.name


def solid_group(name, make, cell):
    """Something made of parts, or of blocks in the blocky styles; on a table it has a shadow."""
    if kit.blocky():
        import objects
        inner = make
        make = lambda: objects.blocks(name, inner, cell)
    root = kit.grouped(name, make)
    shadows(root)
    return root


def hide(root, size):
    for o in (root, *root.children_recursive):
        values = (np.asarray(size) < 1e-3).astype(float)
        if values.any():
            data = o.animation_data_create()
            action = data.action or bpy.data.actions.new(f"{o.name}_seen")
            acting.write(action, "hide_render", -1, values)
            for p in action.fcurves[-1].keyframe_points:
                p.interpolation = "CONSTANT"
            data.action = action


def show(root, at, size, turns=None):
    """A place, a size and a turn for every frame; not there where its size is 0."""
    # while it isn't there it waits where it will be, or the motion blur would draw a line
    there = np.nonzero(size > 1e-3)[0]
    if len(there):
        nearest = np.array([there[np.argmin(np.abs(there - i))] for i in range(len(size))])
        at = np.asarray(at)[:, nearest]
        turns = None if turns is None else turns[:, nearest]
        big = np.asarray(size)[nearest]
    else:
        big = np.full(len(size), 1e-4)
    root.rotation_mode = "QUATERNION" if turns is not None else root.rotation_mode
    action = bpy.data.actions.new(f"{root.name}_fx")
    for k in range(3):
        acting.write(action, "location", k, np.asarray(at[k], float))
        acting.write(action, "scale", k, np.maximum(big, 1e-4))
    for k in range(4) if turns is not None else ():
        acting.write(action, "rotation_quaternion", k, turns[k])
    root.animation_data_create().action = action
    hide(root, size)


def lips_of(act, head):
    """Where somebody's mouth is, in the current frame."""
    found = getattr(act, "lips", None)
    if found:
        return found
    if head:
        rig, bone = head
        return lambda: rig.matrix_world @ rig.pose.bones[bone].matrix @ Vector((0, 0.3 * rig.data.bones[bone].length, 0)) + Vector((0, -0.09 * act.tall / 2, 0))
    return lambda: act.home + Vector((0, -0.12, 0.85 * act.tall))


def work(acts, arms_of, head_of, frames, fps, scene):
    """Called when everybody has their place and has been turned to what they look at."""
    workers = []
    for act in acts:
        jobs = [(motions.named(a), getattr(a, "show", None), first, last) for a, first, last, _ in act.parts if act.hands and works(a)]
        if not jobs and not act.work:
            continue
        rig = next((r for r in act.rigs.values() if len(arms_of(r.rig)) == 2), None)
        if not rig:
            continue
        arms = {side: Arm(rig, side, bones, act.unit) for side, bones in arms_of(rig.rig).items()}
        act.stands_at = act.home.z + act.stands
        workers.append((Worker(act, arms, lips_of(act, head_of(act)), frames, fps), jobs))
    if not workers:
        return
    for f in sorted({*range(1, frames + 1, 3), frames}):
        scene.frame_set(f)
        for worker, _ in workers:
            worker.sample(f)
    for worker, jobs in workers:
        act = worker.act
        cooks = [(a, b) for name, _, a, b in jobs if name == "stir"]
        if act.work == "cook":
            worker.stir(cooks, next((s for name, s, _, _ in jobs if name == "stir"), None))
        laid = next(((s, a, b) for name, s, a, b in jobs if name == "set-table"), None)
        foods = [s for name, s, _, _ in jobs if name == "eat"]
        if laid:
            worker.lay(laid[1], laid[2], laid[0] if laid[0] in (*FROM_PLATE, "chicken-leg", "carrot", "bread", "cheese", "apple") else next((s for s in foods if s in FROM_PLATE), "meal"))
        elif act.work == "dine":
            worker.serve(next((s for s in foods if s in FROM_PLATE), "meal"))
        for s in dict.fromkeys(foods):
            worker.eat([(a, b) for name, x, a, b in jobs if name == "eat" and x == s], s)
        for rig in {id(a.rig): a.rig for a in worker.arms.values()}.values():
            rig.write()
        print(f"{act.name} at work: {', '.join(f'{name} {s or chr(45)} {a}-{b}' for name, s, a, b in jobs)}")
    scene.frame_set(1)


def bites(act, frames, fps):
    """How far the mouth is open while eating, for every frame: a bite, and chewing."""
    out = np.zeros(frames)
    if not act.hands:
        return out
    t = np.arange(frames) / fps
    for action, first, last, _ in act.parts:
        if motions.named(action) != "eat" or not works(action):
            continue
        p = ((t - (first - 1) / fps) % BITE) / BITE
        open_ = np.clip(1 - np.abs(p - 0.44) / 0.09, 0, 1) * 0.75
        chew = np.where((p > 0.56) | (p < 0.12), 0.16 * (1 + np.sin(t * 15)) / 2, 0)
        out[first - 1:last] = (open_ + chew)[first - 1:last]
    return out
