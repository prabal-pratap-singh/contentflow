"""
What the effects are made with: surfaces that are drawn with formulas and change over time (fire, glows, clouds),
glass, round and puffed-up shapes, and swarms of many small things (rain, confetti).

    with pictures:   sprite("halo", lambda k: (colour, how much it covers, how bright))  on a quad()
    with particles:  swarm("rain", drop, 900, lambda k: dict(at=k.vec(x, y, z), size=s))

`k` is a Calc: it makes the nodes for a formula, so `1 - k.u * 2` can be written the way it looks. The pictures in
the blocky styles are made of pixels. Everything is a picture or a formula, never a simulation or a volume: that
keeps a frame as quick to render as one without effects.
"""
import math

import bpy
import numpy as np

import acting
import sets

frames, fps = 1, 30
bright = 1.0  # what gives a white that just looks white, with the camera's exposure
first = 1  # the frame in which what is being made appears
moods = []  # [(how dark per frame, how grey per frame)]: what the weather does to the light
shakes = []  # how much the camera shakes per frame, 0–1


def begin(scene, count, per_second):
    global frames, fps, bright, first
    frames, fps, first = count, per_second, 1
    bright = 1 / 2 ** scene.view_settings.exposure
    moods.clear()
    shakes.clear()


def seconds():
    """The time in every frame, in seconds from the start of the scene."""
    return np.arange(frames) / fps


def since():
    """The same from the moment in which what is being made appears."""
    return seconds() - (first - 1) / fps


def blocky():
    return sets._style != "cartoon"


def pixels():
    return sets._style == "minecraft"


# ---- formulas ---------------------------------------------------------------------
def plug(nt, value, socket):
    if isinstance(value, V):
        nt.links.new(value.out, socket)
    else:
        socket.default_value = value


class V:
    """A number that is different in every place."""

    def __init__(self, nt, out):
        self.nt, self.out = nt, out

    def op(self, what, *others, clamp=False):
        n = self.nt.nodes.new("ShaderNodeMath")
        n.operation, n.use_clamp = what, clamp
        for socket, value in zip(n.inputs, (self, *others)):
            plug(self.nt, value, socket)
        return V(self.nt, n.outputs[0])

    def _flip(self, what, other):
        n = self.nt.nodes.new("ShaderNodeMath")
        n.operation = what
        plug(self.nt, other, n.inputs[0])
        plug(self.nt, self, n.inputs[1])
        return V(self.nt, n.outputs[0])

    def __add__(self, o): return self.op("ADD", o)
    def __sub__(self, o): return self.op("SUBTRACT", o)
    def __mul__(self, o): return self.op("MULTIPLY", o)
    def __truediv__(self, o): return self.op("DIVIDE", o)
    def __pow__(self, o): return self.op("POWER", o)
    def __mod__(self, o): return self.op("FLOORED_MODULO", o)
    def __radd__(self, o): return self.op("ADD", o)
    def __rmul__(self, o): return self.op("MULTIPLY", o)
    def __rsub__(self, o): return self._flip("SUBTRACT", o)
    def __rtruediv__(self, o): return self._flip("DIVIDE", o)
    def __neg__(self): return self * -1
    def __abs__(self): return self.op("ABSOLUTE")
    def __lt__(self, o): return self.op("LESS_THAN", o)
    def __gt__(self, o): return self.op("GREATER_THAN", o)
    def sin(self): return self.op("SINE")
    def cos(self): return self.op("COSINE")
    def exp(self): return self.op("EXPONENT")
    def sqrt(self): return self.op("SQRT")
    def floor(self): return self.op("FLOOR")
    def min(self, o): return self.op("MINIMUM", o)
    def max(self, o): return self.op("MAXIMUM", o)
    def clip(self): return self.op("ADD", 0.0, clamp=True)
    def snap(self, step): return ((self / step).floor() + 0.5) * step


class Calc:
    """Makes the nodes for formulas, in a material or in a swarm."""

    def __init__(self, nt):
        self.nt, self.seed = nt, 0

    def node(self, kind, inputs=None, **settings):
        n = self.nt.nodes.new(kind)
        for name, value in settings.items():
            setattr(n, name, value)
        for name, value in (inputs or {}).items():
            plug(self.nt, value, n.inputs[name])
        return n

    def get(self, kind, output=0, inputs=None, **settings):
        return V(self.nt, self.node(kind, inputs, **settings).outputs[output])

    def track(self, values):
        """A number with a value for every frame."""
        n = self.node("ShaderNodeValue")
        data = self.nt.animation_data or self.nt.animation_data_create()
        action = data.action or bpy.data.actions.new("fx_track")
        acting.write(action, f'nodes["{n.name}"].outputs[0].default_value', -1, np.broadcast_to(values, frames).astype(float))
        data.action = action  # only now: an action without curves isn't played
        return V(self.nt, n.outputs[0])

    def clock(self):
        return self.track(seconds())

    # places
    def vec(self, x=0.0, y=0.0, z=0.0):
        return self.get("ShaderNodeCombineXYZ", inputs={"X": x, "Y": y, "Z": z})

    def xyz(self, vector):
        n = self.node("ShaderNodeSeparateXYZ", {0: vector})
        return tuple(V(self.nt, o) for o in n.outputs)

    def dot(self, a, b):
        return self.get("ShaderNodeVectorMath", "Value", {0: a, 1: b}, operation="DOT_PRODUCT")

    # patterns
    def noise(self, at, scale=1.0, detail=2.0, w=0.0, rough=0.5):
        """Soft spots, 0–1 and mostly around 0.5; they change with `w`."""
        return self.get("ShaderNodeTexNoise", 0, {"Vector": at, "W": w, "Scale": scale, "Detail": detail, "Roughness": rough}, noise_dimensions="4D")

    def grain(self, at, scale=1.0, detail=2.0, rough=0.5):
        """Like noise, but it can't change by itself: half the work, for what is seen in many layers."""
        return self.get("ShaderNodeTexNoise", 0, {"Vector": at, "Scale": scale, "Detail": detail, "Roughness": rough}, noise_dimensions="3D")

    def cells(self, at, scale=1.0):
        """The distance to the nearest of many loose points."""
        return self.get("ShaderNodeTexVoronoi", "Distance", {"Vector": at, "Scale": scale})

    def smooth(self, low, high, x):
        """0 below `low`, 1 above `high`, and gently from one to the other."""
        return self.get("ShaderNodeMapRange", 0, {"Value": x, "From Min": low, "From Max": high}, interpolation_type="SMOOTHSTEP")

    def ramp(self, x, *stops):
        """Colours along a number: (place, "#rrggbb"), …"""
        n = self.node("ShaderNodeValToRGB", {0: x})
        line = n.color_ramp.elements
        while len(line) < len(stops):
            line.new(1.0)
        for e, (place, color) in zip(line, sorted(stops)):
            e.position, e.color = place, sets.srgb(color)
        return V(self.nt, n.outputs[0])

    def mix(self, share, a, b):
        """From one colour to another."""
        a, b = (sets.srgb(c) if isinstance(c, str) else c for c in (a, b))
        return self.get("ShaderNodeMix", 2, {0: share, 6: a, 7: b}, data_type="RGBA")

    # only in materials
    def uv(self, pixel=1 / 8):
        """Where on a quad: (-1…1, -1…1). `pixel`: how big one is in the blocky style; small for what fills the picture."""
        u, v, _ = self.xyz(self.get("ShaderNodeAttribute", "Vector", attribute_name="UVMap"))
        return (u.snap(pixel), v.snap(pixel)) if pixels() else (u, v)

    def rim(self):
        """0 where a surface faces the camera, 1 at its edge."""
        return self.get("ShaderNodeLayerWeight", "Facing", {"Blend": 0.5})

    def here(self):
        """The place on an object, which moves along with it."""
        return self.get("ShaderNodeTexCoord", "Object")

    def own(self):
        """A number of its own for every copy in a swarm, 0–1."""
        return self.get("ShaderNodeObjectInfo", "Random")

    def told(self, name):
        """What a swarm gave each copy."""
        return self.get("ShaderNodeAttribute", "Fac", attribute_name=name, attribute_type="INSTANCER")

    # only in swarms
    def dice(self, low=0.0, high=1.0):
        self.seed += 1
        return self.get("FunctionNodeRandomValue", 1, {2: low, 3: high, 8: self.seed}, data_type="FLOAT")

    def dice_of(self, *numbers):
        """Something random that belongs to these numbers: 0–1."""
        self.seed += 1
        return self.get("ShaderNodeTexWhiteNoise", 0, {"Vector": self.vec(*numbers), "W": self.seed * 7.13}, noise_dimensions="4D")

    def time(self):
        """Seconds from the start of the scene."""
        return self.get("GeometryNodeInputSceneTime") - 1 / fps

    def number(self):
        return self.get("GeometryNodeInputIndex")


# ---- surfaces ------------------------------------------------------------------------
def _material(name):
    m = bpy.data.materials.new(f"fx_{name}")
    m.use_nodes = True
    return m, m.node_tree, m.node_tree.nodes


def sprite(name, draw, shine=False):
    """A surface made of light: draw(k) → (colour, how much it covers 0–1, how bright). With `shine` it only adds
    to what is behind it."""
    m, nt, nodes = _material(name)
    nodes.clear()
    k = Calc(nt)
    color, cover, strength = draw(k)
    light = k.node("ShaderNodeEmission")
    plug(nt, sets.srgb(color) if isinstance(color, str) else color, light.inputs["Color"])
    if shine:
        plug(nt, cover * strength * bright, light.inputs["Strength"])
        both = k.node("ShaderNodeAddShader")
        nt.links.new(k.node("ShaderNodeBsdfTransparent").outputs[0], both.inputs[0])
        nt.links.new(light.outputs[0], both.inputs[1])
    else:
        plug(nt, strength * bright, light.inputs["Strength"])
        both = k.node("ShaderNodeMixShader")
        plug(nt, cover, both.inputs[0])
        nt.links.new(k.node("ShaderNodeBsdfTransparent").outputs[0], both.inputs[1])
        nt.links.new(light.outputs[0], both.inputs[2])
    nt.links.new(both.outputs[0], k.node("ShaderNodeOutputMaterial").inputs["Surface"])
    if shine or isinstance(cover, V) or cover < 1:
        m.surface_render_method = "BLENDED"
    return m


def surface(name, draw, see_through=False, **settings):
    """An ordinary surface of which some properties are formulas: draw(k) → {"Base Color": …, "Roughness": …}."""
    m, nt, nodes = _material(name)
    bsdf = nodes["Principled BSDF"]
    for key, value in settings.items():
        bsdf.inputs[key.replace("_", " ").title()].default_value = value
    for key, value in draw(Calc(nt)).items():
        plug(nt, sets.srgb(value) if isinstance(value, str) else value, bsdf.inputs[key])
    if see_through:
        m.surface_render_method = "BLENDED"
        m.use_transparency_overlap = False  # only the side that faces the camera
    return m


def glass(name, color, clear=0.25, edge=0.95, glow=0.35, rough=0.05):
    """Looks through in the middle and is brighter and denser at the edge, like a drop or a bulb."""
    def draw(k):
        rim = k.rim()
        return {"Base Color": color, "Alpha": clear + (edge - clear) * k.smooth(0.1, 0.95, rim),
                "Emission Color": color, "Emission Strength": (glow + glow * 2 * rim ** 2) * bright}
    return surface(name, draw, see_through=True, roughness=rough)


def soft(name, color, strength=3.0, cover=0.6, hard=2.0):
    """A glow around something round: strong in the middle and nothing at the edge. For balls and tubes."""
    return sprite(name, lambda k: (color, (1 - k.rim()).max(0.0) ** hard * cover, strength), shine=True)


# ---- shapes ----------------------------------------------------------------------------
def solid(name, points, faces, mat, smooth=True, uvs=None):
    mesh = bpy.data.meshes.new(f"fx_{name}")
    mesh.from_pydata(points, [], faces)
    if uvs is not None:
        layer = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            layer.data[loop.index].uv = uvs[loop.vertex_index]
    mesh.polygons.foreach_set("use_smooth", [smooth] * len(mesh.polygons))
    if mat:
        mesh.materials.append(mat)
    o = bpy.data.objects.new(f"fx_{name}", mesh)
    bpy.context.scene.collection.objects.link(o)
    return o


def quad(name, mat, wide=1.0, high=1.0, at=(0, 0, 0)):
    """A picture that faces the camera, `wide` and `high` to each side of its middle."""
    o = solid(name, [(-wide, 0, -high), (wide, 0, -high), (wide, 0, high), (-wide, 0, high)], [(0, 1, 2, 3)], mat, uvs=[(-1, -1), (1, -1), (1, 1), (-1, 1)])
    o.location = at
    return o


def sphere(name, radius, mat, sides=48):
    return lathe(name, [(radius * math.sin(math.pi * i / (sides // 2)), -radius * math.cos(math.pi * i / (sides // 2))) for i in range(sides // 2 + 1)], mat, sides)


def lathe(name, profile, mat, sides=48, smooth=True, bumps=None, ends=True):
    """Turns a line [(radius, height), …] around the upright axis. `bumps(angle, n)` changes the radius; without `ends`
    it stays open, like a ring."""
    points, faces = [], []
    for n, (r, z) in enumerate(profile):
        for i in range(sides):
            a = math.tau * i / sides
            far = r * (bumps(a, n) if bumps else 1)
            points.append((far * math.cos(a), far * math.sin(a), z))
    for n in range(len(profile) - 1):
        for i in range(sides):
            j = (i + 1) % sides
            faces.append((n * sides + i, n * sides + j, (n + 1) * sides + j, (n + 1) * sides + i))
    if ends:
        faces += [tuple(reversed(range(sides))), tuple(range((len(profile) - 1) * sides, len(profile) * sides))]
    return solid(name, points, faces, mat, smooth)


def puffed(name, outline, mat, deep=0.4, rings=10, middle=(0.0, 0.0), pointed=False):
    """An outline blown up like a cushion, or `pointed`: with flat sides that meet in the middle."""
    points, faces, count = [], [], len(outline)
    angles = [0.0] if pointed else [math.pi / 2 * i / rings for i in range(rings)]
    for side in (-1, 1):
        start = len(points)
        for a in angles:
            points += [(middle[0] + (x - middle[0]) * math.cos(a), side * deep * math.sin(a), middle[1] + (z - middle[1]) * math.cos(a)) for x, z in outline]
        points.append((middle[0], side * deep, middle[1]))
        tip = len(points) - 1
        for n in range(len(angles)):
            for i in range(count):
                j = (i + 1) % count
                here, there = start + n * count, start + (n + 1) * count
                face = (here + i, here + j, tip) if n == len(angles) - 1 else (here + i, here + j, there + j, there + i)
                faces.append(face if side > 0 else tuple(reversed(face)))
    o = solid(name, points, faces, mat, smooth=not pointed)
    import bmesh
    b = bmesh.new()
    b.from_mesh(o.data)
    bmesh.ops.remove_doubles(b, verts=b.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    b.to_mesh(o.data)
    b.free()
    return o


def lines(name, paths, mat, radius, round_=3):
    """Round lines through points; each path is a list of places, or of (place, thickness 0–1)."""
    curve = bpy.data.curves.new(f"fx_{name}", "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution, curve.use_fill_caps = "3D", radius, round_, True
    for path in paths:
        line = curve.splines.new("POLY")
        line.points.add(len(path) - 1)
        for point, p in zip(line.points, path):
            at, thick = p if len(p) == 2 else (p, 1.0)
            point.co, point.radius = (*at, 1), thick
    o = bpy.data.objects.new(f"fx_{name}", curve)
    bpy.context.scene.collection.objects.link(o)
    curve.materials.append(mat)
    return o


def lamp(name, color, energy, at=(0, 0, 0), size=0.3):
    """A light with an energy for every frame. Without a shadow, which would cost more than it shows."""
    data = bpy.data.lights.new(f"fx_{name}", "POINT")
    data.color, data.shadow_soft_size, data.use_shadow = sets.srgb(color)[:3], size, False
    o = bpy.data.objects.new(f"fx_{name}", data)
    bpy.context.scene.collection.objects.link(o)
    o.location = at
    action = bpy.data.actions.new(f"fx_{name}")
    acting.write(action, "energy", -1, np.broadcast_to(energy, frames).astype(float))
    data.animation_data_create().action = action
    return o


def flicker(seed=0.0, much=0.3):
    """How bright a fire is in every frame, around 1."""
    t = seconds() + seed
    return 1 + much * (0.5 * np.sin(t * 11.3) + 0.3 * np.sin(t * 17.9 + 1) + 0.2 * np.sin(t * 29.1 + 2))


# ---- plain surfaces and shapes, also for the blocky styles ------------------------------------
def paint(name, color, rough=0.35, alpha=1.0, glow=1.0, metallic=0.0):
    return sets.material(f"fx_{name}", color, rough=rough, emission=color, strength=0.3 * bright * glow, alpha=alpha, metallic=metallic)


def flat(name, outline, mat, thick=0.3, y=0.0):
    """A plate in the shape of an outline [(x, z), …], facing the camera; made of blocks in the blocky styles."""
    if sets._style != "cartoon":
        n = 13
        step = 2.0 / n
        cells = [(-1 + step * (i + 0.5), -1 + step * (j + 0.5)) for i in range(n) for j in range(n)]
        return sets.boxes(name, [((x, 0, z), (step, thick, step)) for x, z in cells if inside(x, z, outline)], mat, (0, y, 0))
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.fill_mode = "2D", "BOTH"
    curve.extrude, curve.bevel_depth, curve.bevel_resolution = thick / 2 - 0.05, 0.05, 2
    line = curve.splines.new("POLY")
    line.points.add(len(outline) - 1)
    for point, (x, z) in zip(line.points, outline):
        point.co = (x * 0.95, z * 0.95, 0, 1)
    line.use_cyclic_u = True
    return link(name, curve, mat, (0, y, 0), (math.radians(90), 0, 0))


def link(name, data, mat, location=(0, 0, 0), rotation=(0, 0, 0)):
    o = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(o)
    o.location, o.rotation_euler = location, rotation
    if mat:
        data.materials.append(mat)
    return o


def inside(x, z, outline):
    """Whether a point lies within an outline (even-odd rule)."""
    hit = False
    for (x0, z0), (x1, z1) in zip(outline, outline[1:] + outline[:1]):
        if (z0 > z) != (z1 > z) and x < (x1 - x0) * (z - z0) / (z1 - z0) + x0:
            hit = not hit
    return hit


def ring(count, radius, phase=0.0):
    """Points on a circle; `radius` may be a function of the point's number."""
    at = radius if callable(radius) else lambda _: radius
    return [(at(i) * math.cos(math.tau * i / count + phase), at(i) * math.sin(math.tau * i / count + phase)) for i in range(count)]


def text(name, body, mat, size, location=(0, 0, 0), thick=0.06, width=None):
    """Letters that face the camera, centred on `location`, no wider than `width`."""
    curve = bpy.data.curves.new(name, "FONT")
    curve.body, curve.size = body, size
    curve.align_x, curve.align_y = "CENTER", "CENTER"
    curve.extrude, curve.bevel_depth, curve.offset = thick, thick * 0.3, 0.012 * size
    o = link(name, curve, mat, location, (math.radians(90), 0, 0))
    bpy.context.view_layer.update()
    if width and o.dimensions.x > width:
        o.scale = [width / o.dimensions.x] * 3
    return o


def tube(name, points, mat, radius):
    """A round line through points; its visible length can be animated (`drawn`)."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.bevel_depth = "3D", radius
    curve.bevel_resolution = 0 if sets._style != "cartoon" else 4
    curve.use_fill_caps = True
    line = curve.splines.new("POLY")
    line.points.add(len(points) - 1)
    for point, p in zip(line.points, points):
        point.co = (*p, 1)
    return link(name, curve, mat)


def grouped(name, make):
    """Runs `make` and hangs everything it creates on one empty object."""
    before = set(bpy.data.objects)
    make()
    new = [o for o in bpy.data.objects if o not in before]
    root = bpy.data.objects.new(f"fx_{name}", None)
    bpy.context.scene.collection.objects.link(root)
    for o in new:
        if o.parent is None:
            o.parent = root
        o.visible_shadow = False
    return root


# ---- pictures that are used more often ------------------------------------------------------
def halo(name, color, size, strength=1.6, cover=0.7, rays=0.0, at=(0, 0.25, 0), pulse=None):
    """A soft glow behind something; with `rays` it has beams that slowly change. `pulse`: brightness per frame."""
    def draw(k):
        u, v = k.uv()
        r = (u * u + v * v).sqrt()
        fall = (1 - r).clip() ** 2
        if rays:
            around = k.noise(k.vec(u / (r + 0.01), v / (r + 0.01), 0.0), 2.6, 2, k.clock() * 0.35)
            fall = fall * (1 - rays + 2 * rays * k.smooth(0.35, 0.7, around))
        if pulse is not None:
            fall = fall * k.track(pulse)
        return color, (fall * cover).clip(), strength
    return quad(name, sprite(name, draw), size, size, at)


def flare(name, color="#fff6d0", strength=5.0):
    """The surface of a point of light with four beams, as a lens sees a sparkle."""
    def draw(k):
        u, v = k.uv()
        r = (u * u + v * v).sqrt()
        core = (1 - r * 2.2).clip() ** 2
        beams = ((1 - abs(u) * 14).clip() * (1 - abs(v)).clip() ** 2).max((1 - abs(v) * 14).clip() * (1 - abs(u)).clip() ** 2)
        glow = (1 - r).clip() ** 3 * 0.35
        return color, (core + beams + glow).clip(), strength
    return sprite(name, draw)


def glint(at, size, every=1.7, shift=0.0, color="#ffffff"):
    """A reflection that flashes now and then on something that shines."""
    o = quad("glint", flare("glint", color, 4.0), 1, 1, at)
    t = (seconds() + shift) % every / 0.45
    shown = np.where(t < 1, np.sin(np.pi * np.clip(t, 0, 1)), 0) * size
    move(o, scale=shown, spin=t * 0.6)
    return o


def move(o, at=None, scale=None, spin=None, turn=None, lean=None):
    """Gives something a movement: where (3 rows), how big (1 or 3), and turned around the view, upright and side axis."""
    channels = {}
    if at is not None:
        channels.update({("location", k): at[k] for k in range(3)})
    if scale is not None:
        scale = scale if isinstance(scale, (tuple, list)) else (scale,) * 3
        channels.update({("scale", k): np.maximum(scale[k], 1e-4) for k in range(3)})
    for k, v in ((1, spin), (2, turn), (0, lean)):
        if v is not None:
            channels["rotation_euler", k] = v
    action = bpy.data.actions.new(f"{o.name}_fx")
    for (path, index), values in channels.items():
        acting.write(action, path, index, np.broadcast_to(values, frames).astype(float))
    o.animation_data_create().action = action


# ---- many small things -----------------------------------------------------------------------
def swarm(name, piece, count, draw):
    """`count` copies of an object, or of a collection with its parts. draw(k) → {"at": place, "size": number or vec, "turn": angles, "tell": {name: number}}.
    What is told can be read in the material with k.told(name)."""
    whole = isinstance(piece, bpy.types.Collection)
    if not whole:
        piece.hide_render = True
        piece.location = (0, 0, -100)
    holder = solid(name, [(0, 0, 0)], [], None)
    tree = bpy.data.node_groups.new(f"fx_{name}", "GeometryNodeTree")
    tree.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    k = Calc(tree)
    k.node("NodeGroupInput")
    how = draw(k)
    points = k.get("GeometryNodePoints", inputs={"Count": count})
    for key, value in how.get("tell", {}).items():
        points = k.get("GeometryNodeStoreNamedAttribute", inputs={"Geometry": points, "Name": key, "Value": value}, data_type="FLOAT", domain="POINT")
    size = how.get("size", 1.0)
    shape = k.get("GeometryNodeCollectionInfo", 0, {"Collection": piece}) if whole else k.get("GeometryNodeObjectInfo", "Geometry", {"Object": piece}, transform_space="ORIGINAL")
    copies = k.node("GeometryNodeInstanceOnPoints", {"Instance": shape})
    # measured on the points before they move: what is random belongs to the number of the point
    placed = k.get("GeometryNodeSetPosition", inputs={"Geometry": points, "Position": how["at"]})
    plug(tree, placed, copies.inputs["Points"])
    if "turn" in how:
        plug(tree, k.get("FunctionNodeEulerToRotation", inputs={0: how["turn"]}), copies.inputs["Rotation"])
    plug(tree, size if isinstance(size, V) else (size,) * 3, copies.inputs["Scale"])
    tree.links.new(copies.outputs[0], k.node("NodeGroupOutput").inputs[0])
    holder.modifiers.new("swarm", "NODES").node_group = tree
    return holder


def rising(e, fade_in=0.8, fade_out=0.8):
    """How much of something that comes and goes is there in every frame, 0–1."""
    f = np.arange(1, frames + 1)
    there = np.clip((f - e["first"]) / (fade_in * fps), 0, 1)
    if e["last"] < frames:
        there = there * np.clip((e["last"] - f) / (fade_out * fps), 0, 1)
    return there * there * (3 - 2 * there)


# ---- the camera ----------------------------------------------------------------------------------
def shake(much):
    """The ground trembles: 1 is a blow close by, 0 nothing. Works once the cameras are there (shake_cameras)."""
    shakes.append(np.broadcast_to(much, frames))


def shake_cameras(scene):
    """Moves the picture of every camera by what was asked for."""
    if not shakes:
        return
    much, t = np.clip(np.max(shakes, axis=0), 0, 1), seconds()
    for index, path in enumerate(("shift_x", "shift_y")):
        wave = 0.5 * np.sin(t * (52 + 9 * index) + index) + 0.35 * np.sin(t * (31 - 5 * index) + 2) + 0.25 * np.sin(t * 77 + 4 * index)
        for o in [o for o in scene.objects if o.type == "CAMERA"]:
            action = bpy.data.actions.new(f"{o.name}_{path}") if not o.data.animation_data else o.data.animation_data.action
            acting.write(action, path, -1, getattr(o.data, path) + 0.016 * much * wave)
            o.data.animation_data_create().action = action


# ---- the light of the set ------------------------------------------------------------------------
def weather(dark, grey):
    """The sky gets darker (1 = as it was) and greyer (0 = as it was), frame by frame."""
    moods.append((np.broadcast_to(dark, frames), np.broadcast_to(grey, frames)))


def light_up(scene, flash=None, tint="#9aa6b5"):
    """Changes the light of the set by what the weather asked for. `flash`: extra light per frame."""
    if not moods and flash is None:
        return
    dark = np.min([d for d, _ in moods], axis=0) if moods else np.ones(frames)
    grey = np.max([g for _, g in moods], axis=0) if moods else np.zeros(frames)
    extra = np.zeros(frames) if flash is None else flash
    if scene.world and scene.world.use_nodes:
        nt = scene.world.node_tree
        k = Calc(nt)
        for bg in [n for n in nt.nodes if n.type == "BACKGROUND"]:
            color, power = bg.inputs["Color"], bg.inputs["Strength"]
            now = V(nt, color.links[0].from_socket) if color.is_linked else tuple(color.default_value)
            # as bright as it was, without the colour
            level = k.get("ShaderNodeRGBToBW", inputs={0: now})
            plain = k.get("ShaderNodeMix", 2, {0: 1.0, 6: k.get("ShaderNodeCombineColor", inputs={0: level, 1: level, 2: level}), 7: [1.5 * c for c in sets.srgb(tint)[:3]] + [1]}, data_type="RGBA", blend_type="MULTIPLY")
            plug(nt, k.mix(k.track(grey), now, plain), color)
            was = V(nt, power.links[0].from_socket) if power.is_linked else power.default_value
            plug(nt, k.track(dark + 0.45 * extra) * was, power)
    for o in [o for o in scene.objects if o.type == "LIGHT" and o.data.type in ("SUN", "AREA") and not o.name.startswith("fx_")]:
        sun = o.data.type == "SUN"
        action = bpy.data.actions.new(f"{o.name}_weather")
        acting.write(action, "energy", -1, o.data.energy * (dark ** (1.5 if sun else 1)))
        o.data.animation_data_create().action = action
    if flash is not None and flash.max() > 0:
        data = bpy.data.lights.new("fx_flash", "SUN")
        data.use_shadow, data.color = False, sets.srgb("#cfdcff")[:3]
        o = bpy.data.objects.new("fx_flash", data)
        o.rotation_euler = (math.radians(50), 0, math.radians(-35))
        scene.collection.objects.link(o)
        action = bpy.data.actions.new("fx_flash")
        acting.write(action, "energy", -1, 2.6 * bright * flash)
        data.animation_data_create().action = action
