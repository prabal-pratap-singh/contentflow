"""
Pack the scenery that sets.py uses into assets/props: nature.blend, city.blend and
furniture.blend.

    blender -b --factory-startup -P blender/build_props.py

Sources, in assets/raw-models (all CC0, by Quaternius): Stylized Nature MegaKit, Ultimate
Stylized Nature (palms), Ultimate Nature Pack (cacti), Ultimate Textured Building Pack and
Realistic Car Pack. The
furniture packs are listed under FURNITURE. Only needed again to add or change props: the packed files are all that
rendering uses.
"""
import hashlib
import math
import os

import bpy
import numpy as np
from mathutils import Matrix

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = os.path.join(ROOT, "assets", "raw-models")
RAW = os.path.join(PACKS, "Stylized Nature MegaKit[Standard]")
PALMS = os.path.join(PACKS, "Ultimate Stylized Nature - May 2022")
CACTI = os.path.join(PACKS, "Ultimate Nature Pack - Jun 2019", "FBX")
BUILDINGS = os.path.join(PACKS, "Ultimate Textured Building Pack - Dec 2019", "Models with Materials", "FBX")
CARS = os.path.join(PACKS, "Realistic Car Pack - Nov 2018", "FBX")
OUT = os.path.join(ROOT, "assets", "props", "nature.blend")
CITY_OUT = os.path.join(ROOT, "assets", "props", "city.blend")
FURNITURE_OUT = os.path.join(ROOT, "assets", "props", "furniture.blend")

PROPS = [
    *(f"CommonTree_{i}" for i in (1, 2, 3, 5)),
    *(f"Pine_{i}" for i in range(1, 6)),
    *(f"Rock_Medium_{i}" for i in range(1, 4)),
    "Bush_Common_Flowers", "Mushroom_Common",
]
# source file: name in nature.blend
PALM_FILES = {f"PalmTree_{i}": f"Palm_{i}" for i in range(1, 6)}
CACTUS_FILES = {
    "Cactus_1": "Cactus_1", "Cactus_2": "Cactus_2", "Cactus_3": "Cactus_3", "Cactus_4": "Cactus_4",
    "CactusFlowers_2": "Cactus_5", "CactusFlowers_3": "Cactus_6", "CactusFlowers_4": "Cactus_7",
}
BUILDING_FILES = [
    "2Story", "2Story_Balcony", "2Story_Columns", "2Story_Double", "3Story_Balcony",
    "3Story_Small", "6Story_Stack",
]
CAR_FILES = ["Cop", "NormalCar1", "NormalCar2", "SUV", "SportsCar", "SportsCar2", "Taxi"]
TEXTURE_SIZE = 1024  # plenty for scenery; the originals are up to 2048


def base_name(name):
    return name[:-4] if name[-4:-3] == "." and name[-3:].isdigit() else name


def share(collection):
    """Each file brings its own copy of the same materials and images: keep one of each."""
    for item in list(collection):
        original = collection.get(base_name(item.name))
        if original and original != item:
            item.user_remap(original)
            collection.remove(item)


def add(path, name):
    """Imports one file and returns its mesh, with the object's own transform applied."""
    before = set(bpy.data.objects)
    if path.endswith(".fbx"):
        bpy.ops.import_scene.fbx(filepath=path)
    else:
        bpy.ops.import_scene.gltf(filepath=path)
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"{name}: no mesh in {path}")
    o = meshes[0]
    if len(meshes) > 1:  # a car's wheels are separate objects
        with bpy.context.temp_override(active_object=o, object=o, selected_editable_objects=meshes, selected_objects=meshes):
            bpy.ops.object.join()
    o.data.transform(o.matrix_world)
    o.data.name = name
    return o.data


def small_bark(path):
    """The palm bark is a 16-bit image, which packs to 16 MB, and so dark that it renders almost
    black: returns a small 8-bit copy, slightly lighter."""
    src = bpy.data.images.load(path)
    src.scale(TEXTURE_SIZE, TEXTURE_SIZE)
    pixels = np.empty(len(src.pixels), dtype=np.float32)
    src.pixels.foreach_get(pixels)
    bpy.data.images.remove(src)
    out = bpy.data.images.new("PalmTree_Bark", TEXTURE_SIZE, TEXTURE_SIZE)
    out.pixels.foreach_set(np.clip(pixels, 0, 1) ** 0.75)
    out.update()
    return out


def set_colour(m, hex_color):
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (r ** 2.2, g ** 2.2, b ** 2.2, 1)
    bsdf.inputs["Alpha"].default_value = 1  # these old files import as fully transparent
    bsdf.inputs["Roughness"].default_value = 0.8


bpy.ops.wm.read_factory_settings(use_empty=True)
props = {add(os.path.join(RAW, "glTF", name + ".gltf"), name) for name in PROPS}

palms = {add(os.path.join(PALMS, "FBX", file + ".fbx"), name) for file, name in PALM_FILES.items()}
bark = small_bark(os.path.join(PALMS, "Textures", "PalmTree_Trunk.png"))
for m in {m for mesh in palms for m in mesh.materials}:
    # the files don't link their textures
    leaves = "Leaves" in m.name
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.8
    tex = nt.nodes.new("ShaderNodeTexImage")
    path = os.path.join(PALMS, "Textures", base_name(m.name) + ".png")
    tex.image = bpy.data.images.load(path, check_existing=True) if leaves else bark
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if leaves:
        nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])

cacti = {add(os.path.join(CACTI, file + ".fbx"), name) for file, name in CACTUS_FILES.items()}
CACTUS_COLOURS = {"Green": "#4f9d5a", "Pink": "#ff6fa8", "LightOrange": "#f2c078"}
for m in {m for mesh in cacti for m in mesh.materials}:
    colour = base_name(m.name)
    set_colour(m, CACTUS_COLOURS[colour])
    m.name = "Cactus_" + colour
props |= palms | cacti

share(bpy.data.images)
share(bpy.data.materials)

for m in bpy.data.materials:
    if not m.use_nodes:
        continue
    # normal maps cost memory and time and don't show at this distance
    for n in [n for n in m.node_tree.nodes if n.type == "NORMAL_MAP"]:
        m.node_tree.nodes.remove(n)
    for n in [n for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and not any(s.is_linked for s in n.outputs)]:
        m.node_tree.nodes.remove(n)

# the pack has a sand-coloured version of the rock texture
desert = bpy.data.materials["Rocks"].copy()
desert.name = "Rocks_Desert"
desert.use_fake_user = True
image = bpy.data.images.load(os.path.join(RAW, "Textures", "Rocks_Desert_Diffuse.png"))
for n in desert.node_tree.nodes:
    if n.type == "TEX_IMAGE":
        n.image = image

for img in bpy.data.images:
    if img.users and max(img.size) > TEXTURE_SIZE:
        k = TEXTURE_SIZE / max(img.size)
        img.scale(round(img.size[0] * k), round(img.size[1] * k))
    if img.users and img.size[0]:
        img.pack()

os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.data.libraries.write(OUT, props | {desert}, compress=True)
print("wrote", OUT, sorted(m.name for m in props))

# ---- city -------------------------------------------------------------------
# Flat colours only, no textures. sets.py finds the parts it recolours or lights up by
# material name (City_Main, City_Glass, Car_Headlights...).
bpy.ops.wm.read_factory_settings(use_empty=True)


def add_group(folder, files, prefix, suffix=""):
    before = set(bpy.data.materials)
    meshes = {add(os.path.join(folder, f + suffix + ".fbx"), prefix + f) for f in files}
    share(bpy.data.materials)
    for m in set(bpy.data.materials) - before:
        bsdf = m.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Alpha"].default_value = 1  # these old files import as fully transparent
        bsdf.inputs["Roughness"].default_value = 0.15 if m.name.startswith(("Glass", "Windows")) else 0.7
        m.name = prefix + base_name(m.name)
    return meshes


city = add_group(BUILDINGS, BUILDING_FILES, "City_", "_Mat") | add_group(CARS, CAR_FILES, "Car_")
bpy.data.libraries.write(CITY_OUT, city, compress=True)
print("wrote", CITY_OUT, sorted(m.name for m in city), sorted(m.name for m in bpy.data.materials))

# ---- furniture and park -------------------------------------------------------
# pack folder: {source file: name in furniture.blend}, or (name, degrees to turn it so its
# front faces -y, towards the camera)
FURNITURE = {
    "Charming Kitchen set.undefined-glb": {
        "Wall Tiles Kitchen-kmZKEPYWVf": "Kitchen_Wall", "Wall Tiles Kitchen W": "Kitchen_WallWindow",
        "Countertop Sink": "Kitchen_Sink", "Countertop Straight": "Kitchen_Counter", "Stove": "Kitchen_Stove",
        "Extractor Hood": "Kitchen_Hood", "Fridge": "Kitchen_Fridge", "Wall Cabinet Straight": "Kitchen_Cabinet",
        "Wall Shelf Kitchen-j8D5pqHUKm": "Kitchen_MugShelf", "Kettle": "Kitchen_Kettle", "Pot": "Kitchen_Pot",
        "Toaster": "Kitchen_Toaster", "Utensils Cup": "Kitchen_Utensils", "Dishrack Plates": "Kitchen_Plates",
        "Container Kitchen A-RmXOsLpzXc": "Kitchen_JarRed", "Container Kitchen B-EKO6vOLQZd": "Kitchen_JarBlue",
    },
    "Ultimate House Interior Pack-glb": {
        "Couch Medium-mWgQ94zhDZ": "Home_Sofa", "Curtains Double": "Home_Curtains", "Window Large": "Home_Window",
        "Houseplant-bfLOqIV5uP": "Home_Monstera", "Houseplant-VtJh4Irl4w": "Home_SnakePlant",
        "Houseplant-dveIJ0xNpX": "Home_PottedPalm", "Round Rug": "Home_RoundRug", "Rug": "Home_Rug",
        "Night Stand-7cobkfclNv": "Home_NightStand", "Light Ceiling Single": "Home_CeilingLamp",
        "Drawer-8xZQEZL2w3": "Home_Drawers", "Table Round Small": "Home_RoundTable", "Chair": "Home_Chair",
    },
    "Ultimate Interior Props Pack-glb": {
        "Double Bed": "Home_Bed", "Medium Wardrobe": "Home_Wardrobe", "Fireplace": "Home_Fireplace",
        "Floor Lamp": "Home_FloorLamp", "Bedside Lamp": "Home_BedsideLamp", "Club Arm Chair": "Home_ArmChair",
        "Guitar": "Home_Guitar", "Football": "Home_Football", "Small Bookshelf": "Home_Bookshelf",
        "Wide Dresser": "Home_Dresser", "Notebook": "Office_Laptop",
    },
    "Office Pack-glb": {
        "Desk-V86Go2rlnq": "Office_Desk", "Office Chair": "Office_Chair", "File Cabinet": "Office_FileCabinet",
        "Water Cooler": "Office_WaterCooler", "Whiteboard": "Office_Whiteboard", "Analog clock": ("Office_Clock", -90),
        "Message board": ("Office_MessageBoard", -90), "Monitor": ("Office_Monitor", -90), "Printer": "Office_Printer",
        "Light Desk": "Office_DeskLamp", "Book Stack": "Office_Books", "Medium Book Shelf": "Office_Bookshelf",
        "Window Blinds": "Office_Blinds", "Trashcan": "Office_Bin", "Keyboard": "Office_Keyboard",
    },
    "Low Poly Outdoor Decorations-glb": {
        "Bench": "Park_Bench", "Bird House": "Park_BirdHouse", "Water Fountain": "Park_Fountain", "Gazebo": "Park_Gazebo",
        "Garden Lamp": "Park_Lamp", "Flowers": "Park_Flowers", "Flower Bed-eUCvK3Oq9z": "Park_RoundBed",
        "Table-wAaFESADdd": "Park_Table", "Flower Pot": "Park_OrangeTree",
    },
}
bpy.ops.wm.read_factory_settings(use_empty=True)


def look_of(m):
    """What a material looks like, so copies of the same one can be merged across files."""
    bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if m.node_tree else None
    if not bsdf:
        return m.name
    images = [hashlib.sha1(n.image.packed_file.data).hexdigest() for n in m.node_tree.nodes
              if n.type == "TEX_IMAGE" and n.image and n.image.packed_file]
    values = [tuple(round(c, 3) for c in bsdf.inputs["Base Color"].default_value),
              tuple(round(c, 3) for c in bsdf.inputs["Emission Color"].default_value),
              round(bsdf.inputs["Alpha"].default_value, 3), round(bsdf.inputs["Roughness"].default_value, 2)]
    return base_name(m.name), str(values), tuple(images), len(m.node_tree.nodes)


furniture, seen = set(), {}
for pack, files in FURNITURE.items():
    for file, spec in files.items():
        name, turn = spec if isinstance(spec, tuple) else (spec, 0)
        materials_before = set(bpy.data.materials)
        mesh = add(os.path.join(PACKS, pack, file + ".glb"), name)
        mesh.transform(Matrix.Rotation(math.radians(turn), 4, "Z"))
        # origin at the middle of the bottom, so everything stands on the floor
        lo = [min(v.co[k] for v in mesh.vertices) for k in range(3)]
        hi = [max(v.co[k] for v in mesh.vertices) for k in range(3)]
        mesh.transform(Matrix.Translation((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2])))
        furniture.add(mesh)
        for m in set(bpy.data.materials) - materials_before:
            bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf and not bsdf.inputs["Metallic"].is_linked:
                bsdf.inputs["Metallic"].default_value = 0  # metal looks dull grey without reflections
            same = seen.setdefault(look_of(m), m)
            if same != m:
                m.user_remap(same)
                bpy.data.materials.remove(m)
print("furniture materials", {o.name: [m.name for m in o.materials if m] for o in sorted(furniture, key=lambda o: o.name)})
print("furniture images", [(i.name, tuple(i.size), i.users) for i in bpy.data.images if i.users])
bpy.data.libraries.write(FURNITURE_OUT, furniture, compress=True)
print("wrote", FURNITURE_OUT, len(furniture))
