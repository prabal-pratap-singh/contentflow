"""
Procedurally build an ORIGINAL rigged person or animal in a given style and export it as GLB.

    blender -b --factory-startup -P blender/make_character.py -- spec.json

spec.json: {"style": "cartoon|roblox|minecraft",
            "body": "person|quadruped|bird|fish|snake|bug|octopus",
            "kind": "...", "description": "...", "colors": ["#hex", ...], "out": "/abs/path/model.glb"}

`body` decides the shape and skeleton, `style` how its parts look: pixelated cubes (minecraft),
smooth plastic blocks (roblox) or round shapes (cartoon). Words in `kind` and `description` add
details: horns, a mane, a trunk, long hair, a cap. Colours are main, second and dark.

Every body gets the clips idle, walk, wave, jump and talk, except fish, which only swim
(render_scene.py recognises swimmers by that). Characters face -Y. Targets Blender 4.x.
"""
import json
import math
import random
import re
import sys

import bpy
from mathutils import Euler, Vector

spec = json.load(open(sys.argv[sys.argv.index("--") + 1]))
style = spec.get("style", "cartoon")
body = spec.get("body", "person")
colors = spec.get("colors") or ["#ff8a00", "#ffffff"]
kind_words = re.sub(r"[^a-z]+", " ", spec.get("kind", "").lower())
words = kind_words + " " + re.sub(r"[^a-z]+", " ", spec.get("description", "").lower())
rng = random.Random(spec.get("kind", ""))

bpy.ops.wm.read_factory_settings(use_empty=True)


def is_kind(*names):
    """True when the character's kind is one of these animals or people."""
    return any(re.search(rf"\b{n}s?\b", kind_words) for n in names)


def mentions(*names):
    return any(re.search(rf"\b{n}s?\b", words) for n in names)


# ---- materials --------------------------------------------------------------
def srgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def shade(h, factor):
    return "#" + "".join(f"{max(0, min(255, round(c * 255 * factor))):02x}" for c in srgb(h))


def material(name, hex_color):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = {"roblox": 0.3, "minecraft": 0.9}.get(style, 0.6)
    rgb = srgb(hex_color)
    if style != "minecraft":
        bsdf.inputs["Base Color"].default_value = (*(c ** 2.2 for c in rgb), 1)
        return m
    # a small picture with a slightly different shade per pixel; a cube's side covers 8 x 8 of it
    n = 32
    image = bpy.data.images.new(name, n, n)
    pixels = []
    for _ in range(n * n):
        k = rng.uniform(0.84, 1.1)
        pixels += [min(1.0, c * k) for c in rgb] + [1.0]
    image.pixels = pixels
    image.pack()
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image, tex.interpolation = image, "Closest"
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return m


main_color = colors[0]
second_color = colors[1 % len(colors)]
primary = material("primary", main_color)
secondary = material("secondary", second_color)
dark = material("dark", colors[2] if len(colors) > 2 else "#3a2a20")
black = material("black", "#16161a")
white = material("white", "#ffffff")

# ---- parts and bones ---------------------------------------------------------
bones = {}  # name → (head, tail, parent)
parts = []


def bone(name, head, tail, parent=None):
    bones[name] = (Vector(head), Vector(tail), parent)


def part(bone_name, size, loc, mat, shape="box", turn=(0, 0, 0)):
    """One piece of the body, moving with `bone_name`. `shape` is box, cyl or ball; what a box
    looks like depends on the style, and minecraft makes every shape a cube."""
    if style == "minecraft":
        shape = "box"
    if shape == "box":
        bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    elif shape == "cyl":
        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.5, depth=1, location=loc)
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=0.5, location=loc)
    o = bpy.context.object
    o.scale = size
    o.rotation_euler = [math.radians(a) for a in turn]
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if style != "minecraft" and shape != "ball":
        bevel = o.modifiers.new("bevel", "BEVEL")
        bevel.width = min(size) * (0.12 if style == "roblox" else 0.38)
        bevel.segments = 3 if style == "roblox" else 5
        bpy.ops.object.modifier_apply(modifier="bevel")
    if style != "minecraft":
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(50))
    o.data.materials.append(mat)
    o.vertex_groups.new(name=bone_name).add(range(len(o.data.vertices)), 1.0, "REPLACE")
    parts.append(o)
    return o


def eyes(bone_name, gap, y, z, size, side=False):
    """A pair of eyes on the front of a head, or on its sides (fish)."""
    for s in (-1, 1):
        if side:
            part(bone_name, (0.05, size, size), (s * gap, y, z), white, "ball")
            part(bone_name, (0.05, size * 0.55, size * 0.6), (s * (gap + 0.02), y - size * 0.1, z), black, "ball")
        elif style == "minecraft":
            part(bone_name, (size, 0.04, size * 0.6), (s * gap, y, z), white)
            part(bone_name, (size * 0.5, 0.04, size * 0.6), (s * (gap - size * 0.25), y - 0.01, z), black)
        else:
            part(bone_name, (size * 0.75, 0.06, size * 1.2), (s * gap, y, z), black, "ball")
            part(bone_name, (size * 0.25, 0.03, size * 0.3), (s * gap + size * 0.12, y - 0.03, z + size * 0.28), white, "ball")


# ---- bodies ------------------------------------------------------------------
def person():
    head, torso, limb = {
        "minecraft": ((0.8, 0.8, 0.8), (0.8, 0.4, 1.2), (0.38, 1.2)),
        "roblox": ((0.72, 0.72, 0.62), (1.0, 0.5, 1.0), (0.48, 1.0)),
    }.get(style, ((0.85, 0.8, 0.85), (0.72, 0.5, 0.9), (0.26, 0.85)))
    machine = mentions("robot", "android", "alien", "monster", "ghost", "skeleton")
    skin = secondary if machine else material("skin", "#f2c18d")
    trousers = dark if machine else material("trousers", second_color if second_color.lower() not in ("#fff", "#ffffff") else "#35507a")
    (hw, hd, hh), (tw, td, th), (lw, lh) = head, torso, limb
    hip, shoulder = lh, lh + th
    bone("root", (0, 0, 0), (0, 0, hip))
    bone("torso", (0, 0, hip), (0, 0, shoulder), "root")
    bone("head", (0, 0, shoulder), (0, 0, shoulder + hh), "torso")
    part("torso", (tw, td, th), (0, 0, hip + th / 2), primary)
    mid = shoulder + hh / 2 + 0.02
    part("head", (hw, hd, hh), (0, 0, mid), skin, "cyl" if style == "roblox" else "box")
    for side, s in (("L", 1), ("R", -1)):
        x = s * (tw / 2 + lw / 2)
        bone(f"arm.{side}", (x, 0, shoulder - lw / 2), (x, 0, shoulder - lh), "torso")
        bone(f"leg.{side}", (s * tw / 4, 0, hip), (s * tw / 4, 0, 0), "root")
        part(f"arm.{side}", (lw, lw, lh * 0.62), (x, 0, shoulder - lh * 0.31), primary)
        part(f"arm.{side}", (lw * 0.94, lw * 0.94, lh * 0.4), (x, 0, shoulder - lh * 0.8), skin)
        leg = min(lw, tw / 2 - 0.005)
        part(f"leg.{side}", (leg, lw, lh * 0.86), (s * tw / 4, 0, hip - lh * 0.43), trousers)
        part(f"leg.{side}", (leg * 1.02, lw * 1.25, lh * 0.16), (s * tw / 4, -lw * 0.1, lh * 0.08), black)
    front = -hd / 2
    eyes("head", hw * 0.22, front - 0.005, mid + hh * 0.05, hw * 0.2)
    part("head", (hw * 0.3, 0.05, hh * 0.05), (0, front, mid - hh * 0.24), black)
    if machine:
        part("head", (0.06, 0.06, 0.3), (0, 0, mid + hh / 2 + 0.12), dark)
        part("head", (0.15, 0.15, 0.15), (0, 0, mid + hh / 2 + 0.3), primary, "ball")
        return
    top = mid + hh / 2
    if mentions("cap", "hat", "helmet"):
        part("head", (hw * 1.08, hd * 1.08, hh * 0.3), (0, 0, top - hh * 0.06), primary)
        part("head", (hw * 0.8, hd * 0.45, 0.06), (0, front - hd * 0.16, top - hh * 0.18), primary)
    elif not mentions("bald"):
        part("head", (hw * 1.08, hd * 1.08, hh * 0.24), (0, 0.01, top - hh * 0.04), dark)
        part("head", (hw * 1.06, hd * 0.3, hh * 0.6), (0, hd * 0.4, top - hh * 0.3), dark)
    if mentions("girl", "woman", "lady", "female", "mother", "mom", "queen", "princess", "sister", "grandmother", "grandma", "witch"):
        part("head", (hw * 1.1, hd * 0.28, hh * 1.25), (0, hd * 0.46, top - hh * 0.65), dark)
        for s in (-1, 1):
            part("head", (hw * 0.14, hd * 0.6, hh * 0.95), (s * hw * 0.52, hd * 0.18, top - hh * 0.5), dark)


def quadruped():
    # proportions: leg height and width, body (w, length, h), head (w, depth, h), neck height
    leg_h, leg_w, (bw, bl, bh), (hw, hd, hh), neck = 0.65, 0.26, (0.75, 1.4, 0.7), (0.66, 0.6, 0.6), 0.1
    if is_kind("giraffe"):
        leg_h, neck, (bw, bl, bh), (hw, hd, hh) = 1.25, 1.35, (0.7, 1.2, 0.75), (0.5, 0.6, 0.45)
    elif is_kind("horse", "zebra", "donkey", "deer", "stag", "moose", "camel", "llama", "alpaca", "unicorn", "antelope", "gazelle"):
        leg_h, neck, (hw, hd, hh) = 1.0, 0.5, (0.5, 0.75, 0.55)
    elif is_kind("elephant", "rhino", "rhinoceros", "hippo", "hippopotamus", "mammoth", "triceratops"):
        leg_h, leg_w, (bw, bl, bh), (hw, hd, hh) = 0.75, 0.4, (1.15, 1.7, 1.05), (0.9, 0.75, 0.85)
    elif is_kind("crocodile", "alligator", "lizard", "gecko", "salamander", "turtle", "tortoise"):
        leg_h, (bw, bl, bh), (hw, hd, hh), neck = 0.25, (0.85, 1.5, 0.4), (0.55, 0.55, 0.4), 0.0
    elif is_kind("rabbit", "bunny", "hare", "mouse", "rat", "hamster", "squirrel", "hedgehog", "frog", "toad"):
        leg_h, (bw, bl, bh), (hw, hd, hh) = 0.3, (0.7, 0.85, 0.65), (0.64, 0.58, 0.58)
    elif is_kind("bear", "panda", "gorilla", "lion", "tiger"):
        leg_h, leg_w, (bw, bl, bh), (hw, hd, hh) = 0.6, 0.32, (0.95, 1.45, 0.85), (0.8, 0.65, 0.7)

    front, back = -bl / 2, bl / 2
    mid = leg_h + bh / 2
    hx = Vector((0, front + 0.05, leg_h + bh * 0.8))  # where the neck starts
    face = Vector((0, front - hd * 0.3, leg_h + bh * 0.8 + neck + hh * 0.3))  # head centre
    bone("root", (0, 0, 0), (0, 0, leg_h))
    bone("torso", (0, back, mid), (0, front, mid), "root")
    bone("head", hx, hx + Vector((0, -0.1, neck + 0.3)), "torso")
    bone("tail", (0, back, leg_h + bh * 0.8), (0, back + 0.5, leg_h + bh * 0.6), "torso")
    part("torso", (bw, bl, bh), (0, 0, mid), primary)
    part("torso", (bw * 0.8, bl * 0.8, 0.1), (0, 0, leg_h + 0.02), secondary)
    if neck > 0.2:
        part("head", (hw * 0.7, hw * 0.7, neck + bh * 0.5), (0, front + 0.02, leg_h + bh * 0.6 + neck / 2), primary)
    part("head", (hw, hd, hh), face, primary)
    for side, s in (("L", 1), ("R", -1)):
        for end, y in (("F", front + leg_w * 0.6), ("B", back - leg_w * 0.6)):
            x = s * (bw / 2 - leg_w / 2)
            name = f"leg.{end}{side}"
            bone(name, (x, y, leg_h + 0.05), (x, y, 0), "root")
            part(name, (leg_w, leg_w, leg_h * 0.8 + 0.05), (x, y, leg_h * 0.6 + 0.025), primary)
            part(name, (leg_w * 1.04, leg_w * 1.04, leg_h * 0.22), (x, y, leg_h * 0.11), dark if is_kind("cow", "horse", "zebra", "goat", "sheep", "deer", "donkey", "fox") else secondary)

    nose_y = face.y - hd / 2
    eyes("head", hw * 0.27, nose_y - 0.005, face.z + hh * 0.14, hw * 0.2)
    top = face.z + hh / 2

    # snout
    if is_kind("elephant", "mammoth"):
        for i in range(4):  # trunk
            part("head", (hw * (0.34 - i * 0.04), 0.24, hh * 0.36), (0, nose_y - 0.08 - (0.06 if i == 3 else 0), face.z - hh * (0.05 + i * 0.27)), primary)
        for s in (-1, 1):
            part("head", (0.1, 0.34, 0.1), (s * hw * 0.34, nose_y - 0.12, face.z - hh * 0.38), white)
            part("head", (hw * 0.75, 0.1, hh * 1.0), (s * hw * 0.82, face.y + 0.12, face.z + 0.02), primary)
    elif is_kind("crocodile", "alligator"):
        part("head", (hw * 0.75, 0.8, hh * 0.45), (0, nose_y - 0.36, face.z - hh * 0.2), primary)
        for s in (-1, 1):
            part("head", (0.05, 0.6, 0.07), (s * hw * 0.36, nose_y - 0.4, face.z - hh * 0.42), white)
    else:
        pig = is_kind("pig", "piglet", "boar", "hog")
        long = 0.34 if is_kind("fox", "wolf", "horse", "donkey", "zebra", "deer", "anteater") else 0.2
        part("head", (hw * 0.5, long, hh * 0.36), (0, nose_y - long / 2 + 0.03, face.z - hh * 0.24), secondary)
        nose = material("nose", shade(second_color, 0.75)) if pig else black
        for dx in ((-0.1, 0.1) if pig else (0,)):
            part("head", (hw * (0.1 if pig else 0.2), 0.06, hh * 0.13), (dx * hw, nose_y - long + 0.01, face.z - hh * (0.22 if pig else 0.13)), nose)

    # ears, horns, mane
    if is_kind("rabbit", "bunny", "hare", "donkey"):
        for s in (-1, 1):
            part("head", (hw * 0.2, 0.1, hh * 1.0), (s * hw * 0.22, face.y + 0.08, top + hh * 0.42), primary)
            part("head", (hw * 0.1, 0.06, hh * 0.75), (s * hw * 0.22, face.y + 0.02, top + hh * 0.42), secondary)
    elif is_kind("frog", "toad"):
        eyes("head", hw * 0.3, face.y - 0.1, top + 0.04, hw * 0.26)
    elif not is_kind("elephant", "mammoth", "crocodile", "alligator", "lizard", "gecko", "salamander", "turtle", "tortoise"):
        round_ears = is_kind("bear", "panda", "mouse", "rat", "hamster", "lion", "tiger", "hippo")
        droopy = is_kind("cow", "pig", "sheep", "goat", "dog", "puppy", "bull", "lamb")
        for s in (-1, 1):
            if droopy:
                part("head", (hw * 0.3, 0.12, hh * 0.3), (s * hw * 0.6, face.y + 0.08, face.z + hh * 0.24), primary)
            else:
                part("head", (hw * 0.28, 0.12, hh * (0.28 if round_ears else 0.42)), (s * hw * 0.34, face.y + 0.05, top + hh * 0.1), dark if is_kind("panda") else primary, "ball" if round_ears else "box")
    horn = material("horn", "#e9dcc0")
    if is_kind("cow", "bull", "goat", "ram", "buffalo", "ox", "antelope", "triceratops"):
        for s in (-1, 1):
            part("head", (0.12, 0.12, 0.32), (s * hw * 0.4, face.y - 0.02, top + 0.1), horn, "cyl", (0, s * 18, 0))
    if is_kind("rhino", "rhinoceros", "triceratops", "unicorn"):
        part("head", (0.14, 0.14, 0.42), (0, nose_y - 0.05, top - (0 if is_kind("unicorn") else hh * 0.35)), horn, "cyl", (20, 0, 0))
    if is_kind("deer", "stag", "moose", "reindeer"):
        for s in (-1, 1):
            part("head", (0.09, 0.09, 0.6), (s * hw * 0.35, face.y + 0.05, top + 0.25), horn, "box", (0, s * 20, 0))
            part("head", (0.32, 0.08, 0.08), (s * (hw * 0.35 + 0.2), face.y + 0.05, top + 0.3), horn)
    if is_kind("lion"):
        part("head", (hw * 1.45, hd * 0.55, hh * 1.45), (0, face.y + hd * 0.25, face.z), dark)
    if is_kind("horse", "zebra", "unicorn", "donkey"):
        part("head", (0.14, 0.3, neck + hh), (0, face.y + hd * 0.5, face.z - neck * 0.3), dark)
    if is_kind("sheep", "lamb"):
        part("torso", (bw * 1.2, bl * 1.04, bh * 1.1), (0, 0.06, mid + 0.06), primary)
        part("head", (hw * 1.08, hd * 0.7, hh * 0.35), (0, face.y + 0.08, top), primary)
    if is_kind("turtle", "tortoise"):
        part("torso", (bw * 1.3, bl * 0.95, bh * 1.0), (0, 0.05, leg_h + bh * 0.95), dark, "ball")
    if is_kind("zebra", "tiger"):
        for i in range(4):
            part("torso", (bw * 1.02, bl * 0.07, bh * 0.8), (0, front + bl * (0.2 + i * 0.2), mid + bh * 0.12), dark)
    if is_kind("cow", "giraffe", "leopard", "cheetah", "jaguar", "dalmatian"):
        for i in range(7):  # spots
            side = rng.choice((-1, 1))
            size = rng.uniform(0.16, 0.34)
            part("torso", (0.04, size, size), (side * bw / 2, rng.uniform(front + 0.25, back - 0.25), mid + rng.uniform(-0.15, 0.2)), dark)

    # tail
    at = Vector((0, back, leg_h + bh * 0.8))
    if is_kind("fox", "wolf", "squirrel", "cat", "kitten", "dog", "puppy", "husky"):
        fluffy = 0.28 if is_kind("fox", "wolf", "squirrel", "husky") else 0.13
        part("tail", (fluffy, 0.6, fluffy), at + Vector((0, 0.26, 0.1)), primary, "box", (25, 0, 0))
        part("tail", (fluffy * 0.9, 0.16, fluffy * 0.9), at + Vector((0, 0.56, 0.24)), secondary, "box", (25, 0, 0))
    elif is_kind("rabbit", "bunny", "hare", "bear", "panda", "deer", "sheep", "goat", "lamb"):
        part("tail", (0.24, 0.2, 0.24), at + Vector((0, 0.06, 0)), secondary, "ball")
    elif is_kind("crocodile", "alligator", "lizard", "gecko", "salamander"):
        part("tail", (bw * 0.5, 0.7, bh * 0.6), at + Vector((0, 0.3, -bh * 0.3)), primary)
        part("tail", (bw * 0.28, 0.6, bh * 0.4), at + Vector((0, 0.9, -bh * 0.4)), primary)
    elif not is_kind("frog", "toad"):
        part("tail", (0.1, 0.1, 0.55), at + Vector((0, 0.1, -0.22)), primary, "box", (15, 0, 0))
        part("tail", (0.16, 0.16, 0.18), at + Vector((0, 0.17, -0.5)), dark)


def bird():
    dino = is_kind("t rex", "rex", "tyrannosaurus", "raptor", "velociraptor", "dinosaur", "dino")
    long_legs = is_kind("flamingo", "ostrich", "stork", "crane", "heron")
    leg_h = 1.0 if long_legs else 0.7 if dino else 0.35
    neck = 0.7 if long_legs or is_kind("swan", "goose") else 0.1
    bw, bl, bh = (0.75, 0.95, 0.85)
    if is_kind("penguin", "owl"):
        bl, bh = 0.7, 1.1
    hw = 0.78 if is_kind("owl") else 0.58
    mid = leg_h + bh / 2
    front = -bl / 2
    bone("root", (0, 0, 0), (0, 0, leg_h))
    bone("torso", (0, 0, leg_h), (0, 0, leg_h + bh), "root")
    bone("head", (0, front + 0.15, leg_h + bh * 0.85), (0, front + 0.1, leg_h + bh + neck + 0.5), "torso")
    bone("tail", (0, bl / 2, mid), (0, bl / 2 + 0.5, mid), "torso")
    part("torso", (bw, bl, bh), (0, 0, mid), primary)
    part("torso", (bw * 0.75, 0.12, bh * 0.8), (0, front - 0.01, mid - 0.03), secondary)
    if neck > 0.2:
        part("head", (0.26, 0.26, neck + 0.5), (0, front + 0.15, leg_h + bh * 0.85 + neck / 2), primary)
    face = Vector((0, front + 0.1, leg_h + bh + neck + hw * 0.32))
    hd = hw * (1.25 if dino else 0.9)
    part("head", (hw, hd, hw * 0.88), face, primary)
    nose = face.y - hd / 2
    eyes("head", hw * 0.25, nose - 0.005, face.z + hw * 0.1, hw * (0.32 if is_kind("owl") else 0.2))
    beak = material("beak", "#f5a623")
    if dino:
        part("head", (hw * 0.8, 0.45, hw * 0.42), (0, nose - 0.16, face.z - hw * 0.18), primary)
        part("head", (hw * 0.74, 0.4, 0.06), (0, nose - 0.17, face.z - hw * 0.4), white)
        part("tail", (bw * 0.55, 0.7, bh * 0.4), (0, bl / 2 + 0.25, mid), primary)
        part("tail", (bw * 0.3, 0.6, bh * 0.25), (0, bl / 2 + 0.8, mid), primary)
    else:
        wide = is_kind("duck", "goose", "swan", "platypus")
        length = 0.5 if is_kind("toucan", "stork", "pelican", "heron") else 0.24
        part("head", (hw * (0.5 if wide else 0.24), length, hw * 0.2), (0, nose - length / 2 + 0.03, face.z - hw * 0.12), beak)
        part("tail", (bw * 0.6, 0.35, 0.1), (0, bl / 2 + 0.1, mid - 0.05), dark, "box", (20, 0, 0))
    if is_kind("chicken", "hen", "rooster", "cockerel"):
        red = material("comb", "#d62828")
        part("head", (0.1, hd * 0.7, 0.2), (0, face.y, face.z + hw * 0.5), red)
        part("head", (0.12, 0.08, 0.16), (0, nose - 0.04, face.z - hw * 0.34), red)
    if is_kind("owl"):
        for s in (-1, 1):
            part("head", (0.14, 0.12, 0.2), (s * hw * 0.38, face.y, face.z + hw * 0.5), dark)
    if mentions("glasses"):
        for s in (-1, 1):
            part("head", (hw * 0.42, 0.04, 0.045), (s * hw * 0.25, nose - 0.06, face.z + hw * 0.32), black)
            part("head", (hw * 0.42, 0.04, 0.045), (s * hw * 0.25, nose - 0.06, face.z - hw * 0.1), black)
    for side, s in (("L", 1), ("R", -1)):
        x = s * (bw / 2 + 0.06)
        bone(f"arm.{side}", (x, 0, leg_h + bh * 0.85), (x, 0, leg_h + bh * 0.2), "torso")
        if dino:
            part(f"arm.{side}", (0.14, 0.34, 0.14), (x, front - 0.05, leg_h + bh * 0.6), primary)
        else:
            part(f"arm.{side}", (0.13, bl * 0.75, bh * 0.72), (x, 0.04, leg_h + bh * 0.52), dark if is_kind("penguin", "owl") else primary)
        lx, lw = s * bw * 0.24, 0.28 if dino else 0.11
        bone(f"leg.{side}", (lx, 0, leg_h + 0.05), (lx, 0, 0), "root")
        foot = primary if dino else beak
        part(f"leg.{side}", (lw, lw, leg_h + 0.05), (lx, 0, leg_h / 2 + 0.025), foot)
        part(f"leg.{side}", (lw * 1.9, lw + 0.24, 0.08), (lx, -0.1, 0.04), foot)


def fish():
    mammal = is_kind("whale", "dolphin", "orca", "porpoise", "narwhal")
    big = is_kind("whale", "orca")
    w, h = (0.95, 0.85) if big else (0.42, 0.55) if mammal or is_kind("shark", "tuna", "barracuda") else (0.38, 0.85)
    bone("root", (0, 0, 0), (0, 0, 0.3))
    bone("torso", (0, 0.2, 0.6), (0, -0.9, 0.6), "root")
    bone("body2", (0, 0.2, 0.6), (0, 0.8, 0.6), "root")
    bone("tail", (0, 0.8, 0.6), (0, 1.4, 0.6), "body2")
    z = 0.6
    part("torso", (w, 1.1, h), (0, -0.3, z), primary)
    part("torso", (w * 0.8, 0.3, h * 0.75), (0, -0.95, z - h * 0.05), primary)
    part("torso", (w * 0.9, 1.15, h * 0.3), (0, -0.38, z - h * 0.4), secondary)
    part("body2", (w * 0.75, 0.65, h * 0.7), (0, 0.5, z), primary)
    part("tail", (w * 0.45, 0.35, h * 0.4), (0, 0.9, z), primary)
    fin = dark if not mammal else primary
    if mammal:
        for s in (-1, 1):
            part("tail", (0.5, 0.3, 0.08), (s * 0.24, 1.15, z), fin, "box", (0, 0, s * 20))
    else:
        for s in (-1, 1):
            part("tail", (0.08, 0.28, h * 0.6), (0, 1.16, z + s * h * 0.3), fin, "box", (s * 25, 0, 0))
        if not is_kind("shark"):
            for y in (-0.5, 0.0):
                part("torso", (w * 1.03, 0.14, h * 0.96), (0, y, z), secondary)
    part("torso", (0.08, 0.4, 0.4 if is_kind("shark", "orca") else 0.24), (0, 0.0, z + h / 2 + 0.1), fin, "box", (-20, 0, 0))
    for side, s in (("L", 1), ("R", -1)):
        bone(f"arm.{side}", (s * w / 2, -0.35, z - h * 0.2), (s * (w / 2 + 0.4), -0.2, z - h * 0.3), "torso")
        part(f"arm.{side}", (0.4, 0.25, 0.07), (s * (w / 2 + 0.15), -0.25, z - h * 0.24), fin, "box", (0, s * 20, 0))
    eyes("torso", w / 2, -0.66, z + h * 0.12, 0.2, side=True)
    part("torso", (w * 0.6, 0.05, 0.05), (0, -1.1, z - h * 0.2), black)


def snake():
    w = 0.3
    bone("root", (0, 0, 0), (0, 0, 0.2))
    previous = "root"
    # the tail lies in waves on the ground, the front third stands up
    path = [(0.95, 0.9), (0.55, 0.65), (0.05, 0.75), (-0.45, 0.6), (-0.6, 0.2), (-0.25, -0.05), (0.0, -0.1)]
    points = [Vector((x, y, w / 2)) for x, y in path] + [Vector((0, -0.12, 0.6)), Vector((0, -0.18, 1.05))]
    names = []
    for i, (a, b) in enumerate(zip(points, points[1:])):
        name = f"seg{i}"
        upright = i >= len(path) - 1
        bone(name, a, b, previous if upright and i > len(path) - 1 else "root")
        previous = name
        names.append(name)
        d = b - a
        size = w * (0.55 + 0.45 * min(1, i / 3))
        o = part(name, (size, d.length + size * 0.7, size), (a + b) / 2, primary if i % 2 else secondary)
        o.rotation_euler = d.to_track_quat("Y", "Z").to_euler()
    bone("head", points[-1], points[-1] + Vector((0, -0.05, 0.3)), names[-1])
    face = points[-1] + Vector((0, -0.14, 0.1))
    part("head", (0.46, 0.6, 0.32), face, primary)
    eyes("head", 0.13, face.y - 0.3, face.z + 0.06, 0.13)
    tongue = material("tongue", "#d62839")
    part("head", (0.05, 0.25, 0.03), (0, face.y - 0.38, face.z - 0.08), tongue)


def bug():
    crab = is_kind("crab", "lobster")
    spider = is_kind("spider", "tarantula", "scorpion") or crab
    count = 4 if spider else 3
    z = 0.5
    bone("root", (0, 0, 0), (0, 0, z))
    bone("torso", (0, 0.2, z), (0, -0.3, z), "root")
    bone("head", (0, -0.3, z), (0, -0.7, z), "torso")
    if crab:
        part("torso", (1.3, 0.8, 0.42), (0, 0, z), primary)
        for s in (-1, 1):
            part("head", (0.08, 0.08, 0.25), (s * 0.18, -0.38, z + 0.3), primary)
        eyes("head", 0.18, -0.42, z + 0.45, 0.18)
    else:
        part("torso", (0.5, 0.5, 0.4), (0, 0, z), primary)
        part("torso", (0.8, 0.85, 0.65), (0, 0.62, z + 0.1), primary if spider else secondary, "ball" if style == "cartoon" else "box")
        part("torso", (0.5, 0.5, 0.08), (0, 0.6, z + 0.43), secondary if spider else dark)
        part("head", (0.55, 0.45, 0.45), (0, -0.42, z + 0.05), primary)
        eyes("head", 0.14, -0.65, z + 0.12, 0.17)
        if spider:
            eyes("head", 0.08, -0.65, z - 0.04, 0.08)
        else:
            for s in (-1, 1):
                part("head", (0.05, 0.05, 0.4), (s * 0.14, -0.5, z + 0.42), dark, "box", (25, s * 15, 0))
    for side, s in (("L", 1), ("R", -1)):
        for i in range(count):
            y = -0.22 + i * 0.44 / (count - 1)
            angle = math.radians(-35 + 70 * i / (count - 1))
            out = Vector((s * math.cos(angle), math.sin(angle), 0))
            start = Vector((s * (0.6 if crab else 0.22), y, z))
            knee = start + out * 0.5 + Vector((0, 0, 0.3))
            foot = start + out * 0.95 - Vector((0, 0, z))
            name = f"leg.{side}{i}"
            bone(name, start, knee, "root")
            for a, b in ((start, knee), (knee, foot)):
                o = part(name, (0.11, (b - a).length + 0.06, 0.11), (a + b) / 2, dark if not crab else primary)
                o.rotation_euler = (b - a).to_track_quat("Y", "Z").to_euler()
        if crab:
            bone(f"arm.{side}", (s * 0.6, -0.3, z), (s * 0.85, -0.7, z + 0.2), "torso")
            part(f"arm.{side}", (0.14, 0.5, 0.14), (s * 0.72, -0.5, z + 0.1), primary, "box", (0, 0, s * 30))
            part(f"arm.{side}", (0.34, 0.4, 0.3), (s * 0.88, -0.8, z + 0.2), secondary)
        elif is_kind("bee", "butterfly", "dragonfly", "wasp", "fly", "moth", "ladybug", "ladybird"):
            bone(f"arm.{side}", (s * 0.15, 0.1, z + 0.25), (s * 0.7, 0.3, z + 0.5), "torso")
            broad = 0.85 if is_kind("butterfly", "moth") else 0.45
            part(f"arm.{side}", (0.85, broad, 0.05), (s * 0.55, 0.25, z + 0.45), secondary if is_kind("butterfly", "moth") else white, "box", (0, -s * 25, 0))


def octopus():
    bone("root", (0, 0, 0), (0, 0, 0.4))
    bone("torso", (0, 0, 0.4), (0, 0, 1.0), "root")
    bone("head", (0, 0, 0.6), (0, 0, 1.6), "torso")
    squid = is_kind("squid", "jellyfish")
    part("head", (1.05, 0.95, 1.3 if squid else 1.1), (0, 0, 1.2), primary, "ball" if style == "cartoon" else "box")
    part("torso", (0.85, 0.8, 0.3), (0, 0, 0.58), primary)
    eyes("head", 0.25, -0.49, 1.1, 0.27)
    part("head", (0.26, 0.05, 0.06), (0, -0.47, 0.84), black)
    for i in range(8):
        a = math.tau * (i + 0.5) / 8
        out = Vector((math.cos(a), math.sin(a), 0))
        start = out * 0.34 + Vector((0, 0, 0.5))
        knee = out * (0.5 if squid else 0.8) + Vector((0, 0, 0.16))
        tip = out * (0.55 if squid else 1.2) + Vector((0, 0, -0.1 if squid else 0.14))
        bone(f"leg{i}", start, knee, "root")
        bone(f"tip{i}", knee, tip, f"leg{i}")
        for name, p, q, thick in ((f"leg{i}", start, knee, 0.24), (f"tip{i}", knee, tip, 0.17)):
            o = part(name, (thick, (q - p).length + thick * 0.6, thick), (p + q) / 2, primary if name.startswith("leg") else secondary)
            o.rotation_euler = (q - p).to_track_quat("Y", "Z").to_euler()


# ---- build --------------------------------------------------------------------
BODIES = {"person": person, "quadruped": quadruped, "bird": bird, "fish": fish, "snake": snake, "bug": bug, "octopus": octopus}
if body not in BODIES:
    raise ValueError(f"unknown body {body!r}; known: {', '.join(BODIES)}")
BODIES[body]()

bpy.ops.object.select_all(action="DESELECT")
for o in parts:
    o.select_set(True)
bpy.context.view_layer.objects.active = parts[0]
bpy.ops.object.join()
mesh = bpy.context.object
mesh.name = spec.get("kind", "character")
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
arm = bpy.context.object
arm.name = f"{spec.get('kind', 'character')}_rig"
eb = arm.data.edit_bones
eb.remove(eb[0])
for name, (head, tail, parent) in bones.items():
    b = eb.new(name)
    b.head, b.tail = head, tail
    if parent:
        b.parent = eb[parent]
bpy.ops.object.mode_set(mode="OBJECT")
mesh.parent = arm
mesh.modifiers.new("rig", "ARMATURE").object = arm

# ---- animation clips -------------------------------------------------------
FPS = 30
bpy.context.scene.render.fps = FPS
arm.animation_data_create()
pb = arm.pose.bones
for b in pb:
    b.rotation_mode = "QUATERNION"


def key(bone_name, frame, rot=None, loc=None):
    """Keys a bone. Turns (degrees) and moves are along the world's axes: X is the character's
    left, -Y its front, Z up. Turning a hanging leg by -X swings it forward."""
    if bone_name not in pb:
        return
    b = pb[bone_name]
    rest = b.bone.matrix_local.to_3x3()
    if rot is not None:
        turn = Euler([math.radians(a) for a in rot]).to_matrix()
        b.rotation_quaternion = (rest.inverted() @ turn @ rest).to_quaternion()
        b.keyframe_insert("rotation_quaternion", frame=frame)
    if loc is not None:
        b.location = rest.inverted() @ Vector(loc)
        b.keyframe_insert("location", frame=frame)


def clip(name, length, fn):
    act = bpy.data.actions.new(name)
    arm.animation_data.action = act
    for b in pb:
        b.rotation_quaternion = (1, 0, 0, 0)
        b.location = (0, 0, 0)
        # every clip keys every bone, so nothing is left over from the clip before it
        b.keyframe_insert("rotation_quaternion", frame=1)
        b.keyframe_insert("location", frame=1)
    fn(length)
    track = arm.animation_data.nla_tracks.new()
    track.name = name
    track.strips.new(name, 1, act)
    arm.animation_data.action = None


def cycle(n, steps=8):
    """(frame, phase) pairs for a loop that ends where it starts."""
    for i in range(steps + 1):
        yield 1 + round((n - 1) * i / steps), math.tau * i / steps


LEGS = [b for b in bones if b.startswith("leg")]


def legs(frame, phase, amount):
    """Walking: neighbouring legs, and the left and right ones, swing opposite ways."""
    for name in LEGS:
        right = name.endswith("R") or ".R" in name
        back = ".B" in name or name[-1] in "13"
        s = math.sin(phase + (math.pi if right != back else 0)) * amount
        if body == "bug":
            key(name, frame, rot=(0, max(0, -s) * (1 if right else -1), s))
        elif body == "octopus":
            key(name, frame, rot=(0, 0, s * 0.6))
        else:
            key(name, frame, rot=(s, 0, 0))


def sway(frame, phase, amount):
    """The parts that never quite stop: tail, tentacles, a snake's body."""
    key("tail", frame, rot=(0, 0, math.sin(phase) * amount))
    for i in range(8):
        key(f"tip{i}", frame, rot=(math.sin(phase + i) * amount * 0.5, math.cos(phase + i) * amount * 0.5, 0))
    if body == "snake":
        for i in range(6):
            key(f"seg{i}", frame, loc=(math.sin(phase - i * 0.9) * amount * 0.006, 0, 0))


def idle(n):
    for f, p in cycle(n):
        key("torso", f, loc=(0, 0, 0.015 - 0.015 * math.cos(p)))
        key("head", f, rot=(0, 0, 5 * math.sin(p)))
        sway(f, p, 14)


def walk(n):
    for f, p in cycle(n):
        legs(f, p, {"bug": 16, "octopus": 20, "bird": 32}.get(body, 30))
        for side, s in (("L", 1), ("R", -1)):
            key(f"arm.{side}", f, rot=(-28 * s * math.sin(p), 0, 0) if body == "person" else (0, -s * (8 + 8 * math.sin(p)), 0))
        key("root", f, loc=(0, 0, 0.03 - 0.03 * math.cos(2 * p)))
        if body != "person":
            key("head", f, rot=(4 * math.sin(2 * p), 0, 0))
        sway(f, p, 22)


def wave(n):
    """People and birds raise an arm or wing, four-legged animals a paw; the rest sway."""
    for f, p in cycle(n):
        k = 0.5 - 0.5 * math.cos(2 * p)
        if body in ("person", "bird"):
            key("arm.R", f, rot=(0, (130 if body == "person" else 85) + 30 * k, 0))
        elif "arm.R" in bones:
            key("arm.R", f, rot=(0, 25 * k, 0))
        key("leg.FR", f, rot=(-55 - 25 * k, 0, 0))
        key("leg.R0", f, rot=(0, 20 + 25 * k, 0))
        key("head", f, rot=(0, 6 * math.sin(p), 0))
        if body == "octopus":
            key("leg5", f, rot=(-50 - 30 * k, 0, 0))
        if body == "snake":
            key("seg7", f, rot=(0, 14 * math.sin(p), 0))
        sway(f, p, 25)


def jump(n):
    for f, p in cycle(n, 10):
        up = max(0.0, math.sin(p / 2)) ** 0.8 * 0.9
        key("root", f, loc=(0, 0, up))
        for name in LEGS:
            back = ".B" in name
            key(name, f, rot=((20 if back else -20) * up if body in ("person", "quadruped", "bird") else 0, 0, 0))
        for side, s in (("L", 1), ("R", -1)):
            key(f"arm.{side}", f, rot=(0, -s * 75 * up, 0))
        sway(f, p, 15)


def talk(n):
    for f, p in cycle(n, 16):
        key("head", f, rot=(4 * math.sin(3 * p), 0, 4 * math.sin(p)))
        if body == "person":
            key("arm.L", f, rot=(-30 - 14 * math.sin(2 * p), 0, 0))
            key("arm.R", f, rot=(-12 + 12 * math.sin(2 * p), 0, 0))
        sway(f, p, 16)


def swim(n):
    for f, p in cycle(n):
        # fish beat their tail sideways, whales and dolphins up and down
        flat = is_kind("whale", "dolphin", "orca", "porpoise", "narwhal")
        for name, amount, lag in (("torso", 5, 0), ("body2", 11, 1.0), ("tail", 18, 1.8)):
            a = amount * math.sin(p - lag)
            key(name, f, rot=(a, 0, 0) if flat else (0, 0, a))
        for side, s in (("L", 1), ("R", -1)):
            key(f"arm.{side}", f, rot=(0, s * 15 * math.sin(p), 0))


if body == "fish":
    clip("swim", 40, swim)
else:
    for name, length, fn in (("idle", 60, idle), ("walk", 30, walk), ("wave", 36, wave), ("jump", 30, jump), ("talk", 48, talk)):
        clip(name, length, fn)

bpy.ops.export_scene.gltf(filepath=spec["out"], export_format="GLB", export_animations=True, export_animation_mode="NLA_TRACKS")
print("exported", spec["out"])
