"""
Convert the downloaded packs in assets/raw-models into assets/models/<style>/<kind>.glb.

    blender -b --factory-startup -P blender/convert_models.py -- [pack ...]

Packs: animals, men, women, dinosaurs, farm, fish, sea, crawlers, cube-people, cube-animals, cube-creatures,
astronauts, aliens, robots (default: all). The cube packs go to "blocky", which roblox and minecraft share. The raw files are only read.
Drops weapons and violent clips, so no video shows them by accident.
"""
import os
import re
import sys

import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "assets", "raw-models")
OUT = os.path.join(ROOT, "assets", "models")

# pack: (folder of source files, extension, style, {source file: kind})
PACKS = {
    "animals": ("Ultimate Animated Animals - July 2021/glTF", ".gltf", "animal", {
        "Alpaca": "alpaca", "Bull": "bull", "Cow": "cow", "Deer": "deer", "Donkey": "donkey", "Fox": "fox",
        "Horse": "horse", "Horse_White": "white-horse", "Husky": "husky", "ShibaInu": "shiba-inu",
        "Stag": "stag", "Wolf": "wolf",
    }),
    "men": ("Ultimate Modular Men- Feb 2022/Individual Characters/glTF", ".gltf", "human", {
        "Adventurer": "adventurer", "Beach": "beach-man", "Casual_2": "man", "Casual_Hoodie": "teenager",
        "Farmer": "farmer", "King": "king", "Punk": "punk-man", "Spacesuit": "astronaut", "Suit": "businessman",
        "Swat": "police-officer", "Worker": "construction-worker",
    }),
    "women": ("Ultimate Modular Women - April 2022/Individual Characters/glTF", ".gltf", "human", {
        "Adventurer": "explorer", "Casual": "woman", "Formal": "elegant-woman", "Medieval": "medieval-woman",
        "Punk": "punk-woman", "SciFi": "futuristic-woman", "Soldier": "soldier", "Suit": "businesswoman",
        "Witch": "witch", "Worker": "engineer",
    }),
    "dinosaurs": ("Dinosaur Animated Pack - Dec 2018/FBX", ".fbx", "animal", {
        "Apatosaurus": "apatosaurus", "Parasaurolophus": "parasaurolophus", "Stegosaurus": "stegosaurus",
        "Trex": "t-rex", "Triceratops": "triceratops", "Velociraptor": "velociraptor",
    }),
    "farm": ("Farm Animals by @Quaternius/FBX", ".fbx", "animal", {
        "Cow": "dairy-cow", "Horse": "brown-horse", "Llama": "llama", "Pig": "pig", "Pug": "pug",
        "Sheep": "sheep", "Zebra": "zebra",
    }),
    "fish": ("Cute Fish Pack - Feb 2020/FBX", ".fbx", "animal", {
        "Anglerfish": "anglerfish", "ArmoredCatfish": "catfish", "Betta": "betta-fish",
        "BlackLionFish": "black-lionfish", "Blobfish": "blobfish", "BlueGoldfish": "blue-goldfish",
        "BlueTang": "blue-tang", "ButterflyFish": "butterflyfish", "CardinalFish": "cardinalfish",
        "Clownfish": "clownfish", "CoralGrouper": "grouper", "Cowfish": "cowfish", "Flatfish": "flatfish",
        "FlowerHorn": "flowerhorn", "GoblinShark": "goblin-shark", "Goldfish": "goldfish",
        "Humphead": "humphead-wrasse", "Koi": "koi", "Lionfish": "lionfish", "MandarinFish": "mandarinfish",
        "MoorishIdol": "moorish-idol", "ParrotFish": "parrotfish", "Piranha": "piranha", "Puffer": "pufferfish",
        "RedSnapper": "red-snapper", "RoyalGramma": "royal-gramma", "Shark": "shark", "Sunfish": "sunfish",
        "Swordfish": "swordfish", "Tang": "tang", "Tetra": "tetra", "Tuna": "tuna", "Turbot": "turbot",
        "YellowTang": "yellow-tang", "ZebraClownFish": "zebra-clownfish",
    }),
    "sea": ("Animated Fish Pack by @Quaternius/FBX", ".fbx", "animal", {
        "Dolphin": "dolphin", "Manta ray": "manta-ray", "Whale": "whale",
    }),
    # the rest of this pack has no skeleton, so it can't be animated
    "crawlers": ("Animals.undefined-glb", ".glb", "animal", {"Snake": "snake", "Spider": "spider"}),
    "cube-people": ("Cube World - Aug 2023/Characters/glTF", ".gltf", "blocky", {
        "Character_Female_1": "girl", "Character_Female_2": "woman", "Character_Male_1": "boy", "Character_Male_2": "man",
    }),
    "cube-animals": ("Cube World - Aug 2023/Animals/glTF", ".gltf", "blocky", {
        "Cat": "cat", "Chick": "chick", "Chicken": "chicken", "Dog": "dog", "Horse": "horse", "Pig": "pig",
        "Raccoon": "raccoon", "Sheep": "sheep", "Wolf": "wolf",
    }),
    "cube-creatures": ("Cube World - Aug 2023/Enemies/glTF", ".gltf", "blocky", {
        "Demon": "monster", "Giant": "ogre", "Goblin": "goblin", "Hedgehog": "hedgehog", "Skeleton": "skeleton",
        "Wizard": "wizard", "Yeti": "yeti", "Zombie": "zombie",
    }),
    # the same pack's Mech_* models are left out: their guns are part of the body
    "astronauts": ("Ultimate Space Kit - March 2023/Characters/GLTF", ".gltf", "animal", {
        "Astronaut_BarbaraTheBee": "bee-astronaut", "Astronaut_FernandoTheFlamingo": "flamingo-astronaut",
        "Astronaut_FinnTheFrog": "frog-astronaut", "Astronaut_RaeTheRedPanda": "red-panda-astronaut",
    }),
    "aliens": ("Ultimate Space Kit - March 2023/Characters/GLTF", ".gltf", "human", {
        "Enemy_Large": "alien", "Enemy_Small": "little-alien", "Enemy_Flying": "two-headed-alien",
    }),
    "robots": ("Animated Mech Pack - March 2021/Textured/glTF", ".gltf", "human", {
        "George": "giant-robot", "Leela": "walker-robot", "Mike": "blue-robot", "Stan": "robot",
    }),
}

# Parts of a model that get another colour: {source file: (from, to)}, both colours of its palette image.
# A teal shirt on this one would look like a well-known game's hero.
RECOLOUR = {"Character_Male_2": ("#2fa8a0", "#e0912f")}

UNWANTED_CLIPS = re.compile(r"death|attack|gun|shoot|sword|punch|kick|headbutt|weapon|hit|roll|jump_toidle|out_of_water", re.I)
WEAPONS = re.compile(r"pistol|sword(?!fish)|gun|rifle", re.I)


def recolour(name, old, new):
    """These models take every colour from a spot of a shared palette image: moves the faces that use a
    spot like `old` to the spot closest to `new`."""
    image = next(i for i in bpy.data.images if i.size[0])
    w, h = image.size
    px = np.array(image.pixels[:], dtype=np.float32).reshape(h, w, -1)[:, :, :3]
    rgb = lambda c: np.array([int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)])
    away = np.abs(px[4::8, 4::8] - rgb(new)).sum(axis=2)
    row, column = np.unravel_index(int(away.argmin()), away.shape)
    spot = ((column * 8 + 4.5) / w, (row * 8 + 4.5) / h)
    moved = 0
    for o in bpy.data.objects:
        if o.type != "MESH" or not o.data.uv_layers:
            continue
        uv = o.data.uv_layers.active.data
        for p in o.data.polygons:
            u, v = (sum(uv[l].uv[k] for l in p.loop_indices) / p.loop_total for k in (0, 1))
            if np.abs(px[int(v % 1 * h) % h, int(u % 1 * w) % w] - rgb(old)).sum() < 0.35:
                moved += 1
                for l in p.loop_indices:
                    uv[l].uv = spot
    if not moved:
        raise RuntimeError(f"no {old} found in {name}")
    print(f"recoloured {moved} faces of {name}")


def convert(source, target):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 30
    if source.endswith(".fbx"):
        bpy.ops.import_scene.fbx(filepath=source)
        for m in bpy.data.materials:  # these old files import as fully transparent
            if m.use_nodes and "Principled BSDF" in m.node_tree.nodes:
                m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 1.0
    else:
        bpy.ops.import_scene.gltf(filepath=source, disable_bone_shape=True)
    for o in list(bpy.data.objects):
        if (o.type == "MESH" and WEAPONS.search(o.name)) or o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o)
    name = os.path.splitext(os.path.basename(source))[0]
    if name in RECOLOUR:
        recolour(name, *RECOLOUR[name])
    for o in bpy.data.objects:
        if o.animation_data:
            for track in list(o.animation_data.nla_tracks):
                if UNWANTED_CLIPS.search(track.name):
                    o.animation_data.nla_tracks.remove(track)
    for action in list(bpy.data.actions):
        action.name = action.name.split("|")[-1]
        if UNWANTED_CLIPS.search(action.name):
            bpy.data.actions.remove(action)
    if not any(o.type == "MESH" and o.data.polygons for o in bpy.data.objects):
        raise RuntimeError("nothing left to export")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=target, export_format="GLB", export_animations=True,
                              export_animation_mode="ACTIONS", export_cameras=False, export_lights=False)


args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
failed = 0
for pack in args or PACKS:
    folder, ext, style, files = PACKS[pack]
    for name, kind in files.items():
        try:
            convert(os.path.join(RAW, folder, name + ext), os.path.join(OUT, style, kind + ".glb"))
            print(f"converted {style}/{kind}")
        except Exception as e:  # keep going: one bad file shouldn't stop the rest
            failed += 1
            print(f"FAILED {style}/{kind}: {e}")
print(f"done, {failed} failed")
sys.exit(1 if failed else 0)
