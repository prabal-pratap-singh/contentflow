"""
The giant sun: a huge sun that hangs behind an open place at sunset, in a purple and orange sky (effect "giant-sun").

It is drawn in the sky itself, so hills, trees and characters are always in front of it. Cartoon has a smooth round
one, roblox one in clean bands with rings of glow, minecraft a square one made of pixels. render_scene.py calls
`wanted` before the set is built, because everything about the light depends on it, and `rise` afterwards.
"""
import math

import bpy
import numpy as np
from mathutils import Vector

NAME = "giant-sun"
# Where it can't be: there is a roof, no free view to the horizon, or the sky has planets of its own (on the farm the silo and the windmill hide it).
NOT_IN = ("underwater", "cave", "indoor-room", "kitchen", "bedroom", "office", "space", "spaceship", "forest", "city-street", "farm", "alien-planet")
VIEW, EXPOSURE = "Standard", -0.35  # AgX would turn its orange into brown
DISC = ((-1, "#ff4a1c"), (-0.45, "#ff7420"), (0.15, "#ffa62e"), (0.75, "#ffd257"), (1, "#ffe27a"))  # from its lower to its upper edge
SKY = ((0.0, "#ff9a4a"), (0.07, "#ff7a3e"), (0.17, "#d9443f"), (0.30, "#7d2450"), (0.50, "#260f38"))  # by height above the horizon, as a share of the distance
GLOW = 2.0  # the picture is this many times as wide as the disc
SIZE, HIGH, RISE = {"cartoon": 0.185, "roblox": 0.185, "minecraft": 0.165}, 0.135, 0.012  # radius, height of its middle and how far it rises in a scene


def wanted(spec):
    return spec.get("setting") not in NOT_IN and any(e.get("effect") == NAME for e in spec.get("effects") or [])


def linear(color):
    return [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))]


def ramp(t, stops):
    return np.stack([np.interp(t, [at for at, _ in stops], [int(c[i:i + 2], 16) / 255 for _, c in stops]) for i in (1, 3, 5)], -1)


def pictures(style, n=1024):
    """→ (its colours, how much it covers the sky), as images."""
    c = ((np.arange(n) + 0.5) / n * 2 - 1) * GLOW
    x, y = np.meshgrid(c, c)
    if style == "minecraft":  # 16 × 16 pixels
        x, y = (np.floor(x * 8) + 0.5) / 8, (np.floor(y * 8) + 0.5) / 8
        shade = np.random.default_rng(2).uniform(0.93, 1.04, (64, 64))[((y + 2) * 8).astype(int), ((x + 2) * 8).astype(int)]
        disc, inside = np.clip(ramp(y, DISC) * shade[..., None], 0, 1), (np.maximum(abs(x), abs(y)) < 1).astype(float)
        away = np.hypot(np.clip(abs(x) - 1, 0, None), np.clip(abs(y) - 1, 0, None))
    else:
        r = np.hypot(x, y)
        away, inside = np.clip(r - 1, 0, None), np.clip((1 - r) / 0.012 + 0.5, 0, 1)
        disc = ramp(y, DISC)
        if style == "roblox":
            disc, away = ramp(np.round((y + 1) * 3.5) / 3.5 - 1, DISC), np.round(away * 7) / 7
    halo = 0.72 * np.exp(-away * 4.1) * np.clip(1 - away / (GLOW - 1), 0, 1) * (away < 0.95)
    color = disc * inside[..., None] + np.array([1.0, 0.45, 0.16]) * (1 - inside[..., None])
    out = []
    for name, px in (("giant_sun", color), ("giant_sun_cover", np.repeat(np.maximum(inside, halo)[..., None], 3, -1))):
        img = bpy.data.images.new(name, n, n)
        if name.endswith("cover"):
            img.colorspace_settings.name = "Non-Color"
        img.pixels.foreach_set(np.dstack([px, np.ones((n, n))]).astype(np.float32).ravel())
        img.update()
        out.append(img)
    return out


def rise(scene, style, frames, high=HIGH):
    """Puts it in the sky that the camera sees, and lights the set from behind. `high`: see HIGH."""
    nt = scene.world.node_tree
    new, link = nt.nodes.new, nt.links.new
    bright = 1 / 2 ** scene.view_settings.exposure
    coords, axes = new("ShaderNodeTexCoord"), new("ShaderNodeSeparateXYZ")
    link(coords.outputs["Generated"], axes.inputs[0])

    def math_(kind, a, b):
        n = new("ShaderNodeMath")
        n.operation = kind
        for socket, v in zip(n.inputs, (a, b)):
            if isinstance(v, (int, float)):
                socket.default_value = v
            else:
                link(v, socket)
        return n.outputs[0]

    ahead = math_("MAXIMUM", axes.outputs["Y"], 0.05)
    across, up = math_("DIVIDE", axes.outputs["X"], ahead), math_("DIVIDE", axes.outputs["Z"], ahead)
    sky = new("ShaderNodeValToRGB")
    stops = sky.color_ramp.elements
    while len(stops) < len(SKY):
        stops.new(0.5)
    for stop, (at, _) in zip(stops, SKY):
        stop.position = at
    for stop, (_, color) in zip(stops, SKY):
        stop.color = (*linear(color), 1)
    link(up, sky.inputs["Fac"])
    middle = new("ShaderNodeValue").outputs[0]
    for f, z in ((1, high - RISE / 2), (max(2, frames), high + RISE / 2)):
        middle.default_value = z
        middle.keyframe_insert("default_value", frame=f)
    for curve in nt.animation_data.action.fcurves:
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR"
    wide = 2 * SIZE[style] * GLOW
    at = new("ShaderNodeCombineXYZ")
    link(math_("ADD", math_("DIVIDE", across, wide), 0.5), at.inputs[0])
    link(math_("ADD", math_("DIVIDE", math_("SUBTRACT", up, middle), wide), 0.5), at.inputs[1])
    seen = []
    for img in pictures(style):
        t = new("ShaderNodeTexImage")
        t.image, t.extension = img, "CLIP"
        link(at.outputs[0], t.inputs[0])
        seen.append(t.outputs["Color"])
    both = new("ShaderNodeMix")
    both.data_type = "RGBA"
    link(seen[1], both.inputs["Factor"])
    link(sky.outputs["Color"], both.inputs[6])
    link(seen[0], both.inputs[7])
    view = new("ShaderNodeBackground")
    view.inputs["Strength"].default_value = bright
    link(both.outputs[2], view.inputs["Color"])
    # everything else is still lit by the sky of the place
    light = nt.nodes["Background"]
    path, mix = new("ShaderNodeLightPath"), new("ShaderNodeMixShader")
    link(path.outputs["Is Camera Ray"], mix.inputs[0])
    link(light.outputs[0], mix.inputs[1])
    link(view.outputs[0], mix.inputs[2])
    link(mix.outputs[0], next(n for n in nt.nodes if n.type == "OUTPUT_WORLD").inputs["Surface"])

    for o in scene.objects:
        if o.type == "LIGHT" and o.data.type == "SUN":
            o.data.energy *= 0.6
    back = bpy.data.lights.new("giant_sun", "SUN")
    back.color, back.energy, back.angle = linear("#ffb15a"), 2.8 if style == "roblox" else 4.5, math.radians(5)
    o = bpy.data.objects.new("giant_sun", back)
    o.rotation_euler = Vector((0.12, -1, -0.34)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(o)


def notice(e, stage, crowd):
    """The effect itself: it's in the sky already, this is only where to look or point at."""
    stage.look = Vector((0, 2.5, 0.8 * stage.top(2.5)))
