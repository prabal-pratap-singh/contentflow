"""
Convert the downloaded packs in assets/raw-models into assets/models/<style>/<kind>.glb.

    blender -b --factory-startup -P blender/convert_models.py -- [pack ...]

Packs: animals, men, women, dinosaurs, farm, fish, sea, crawlers (default: all). The raw files are only read.
Drops weapons and violent clips, so no video shows them by accident.
"""
import os
import re
import sys

import bpy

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
}

UNWANTED_CLIPS = re.compile(r"death|attack|gun|shoot|sword|punch|kick|hit|roll|jump_toidle|out_of_water", re.I)
WEAPONS = re.compile(r"pistol|sword(?!fish)|gun|rifle", re.I)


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
