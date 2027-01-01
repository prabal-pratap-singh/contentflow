"""
Pack the models of the places in worlds.py: space.blend (moon base, alien planet, spaceship), farm.blend
and cave.blend, in assets/props.

    blender -b --factory-startup -P blender/build_worlds.py -- [space farm cave]

Sources, in assets/raw-models (by Quaternius): Ultimate Space Kit, Ultimate Modular Sci-Fi, Farm Buildings,
Nature Crops Pack, Cube World. Only needed again to change the models: rendering uses the packed files.
"""
import os
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_meadow import PACKS, add, base_name, write  # noqa: E402

KIT = os.path.join(PACKS, "Ultimate Space Kit - March 2023")
SCIFI = os.path.join(PACKS, "Ultimate Modular Sci-Fi - Feb 2021", "FBX")
FARM = os.path.join(PACKS, "Farm Buildings - Sept 2018", "FBX")
CROPS = os.path.join(PACKS, "Nature Crops Pack - Jan 2020", "FBX")
CUBES = os.path.join(PACKS, "Cube World - Aug 2023")

SPACE = {
    "Environment": [
        "Base_Large", "GeodesicDome", "House_Cylinder", "House_Long", "Connector", "Roof_Antenna", "Roof_Radar", "SolarPanel_Ground", "SolarPanel_Structure",
        *(f"Planet_{i}" for i in (1, 2, 3, 6, 7, 8, 9, 10)), *(f"Rock_{i}" for i in (1, 2, 3, 4)), *(f"Rock_Large_{i}" for i in (1, 2, 3)),
        "Bush_1", "Bush_2", "Bush_3", "Grass_1", "Grass_2", "Grass_3", "Plant_1", "Plant_2", "Plant_3",
        "Tree_Blob_1", "Tree_Blob_2", "Tree_Floating_2", "Tree_Floating_3", "Tree_Lava_1", "Tree_Lava_2", "Tree_Light_1", "Tree_Light_2",
        "Tree_Spikes_1", "Tree_Spiral_2", "Tree_Spiral_3", "Tree_Swirl_1", "Tree_Swirl_2",
    ],
    "Vehicles": ["Rover_1", "Rover_2", "Rover_Round", "Spaceship_BarbaraTheBee", "Spaceship_FinnTheFrog", "Spaceship_RaeTheRedPanda"],
    "Items": ["Pickup_Crate", "Pickup_Jar"],
}
SHIP = ["Column_3", "Column_Slim", "Door_Double", "FloorTile_Basic", "FloorTile_Basic2", "RoofTile_Plate", "RoofTile_Vents", "Props_Base", "Props_Capsule",
        "Props_Chest", "Props_Computer", "Props_ComputerSmall", "Props_Crate", "Props_CrateLong", "Props_Pod", "Props_Shelf_Tall", "Props_Teleporter_1",
        "Props_Vessel", "Props_Vessel_Short", "Props_Vessel_Tall", "Walls/Wall_1", "Walls/Wall_2", "Walls/Wall_3", "Walls/Wall_4", "Walls/Window_Wall_SideA",
        "Walls/DoorDouble_Wall_SideA", "Walls/LongWindow_Wall_SideA", "Details/Details_Vent_5", "Details/Details_Pipes_Medium"]
FARM_FILES = ["Barn", "BigBarn", "ChickenCoop", "Fence", "Fence2", "OpenBarn", "Silo", "Silo_House", "SmallBarn", "WaterTower", "Well"]
CROP_FILES = ["Apple_4", "Orange_4", "Corn_4", "Pumpkin_4", "Pumpkin_Crop", "Lettuce_3", "Tomato_4", "Carrot_4", "Wheat_4", "Wheat_Crop", "Watermelon_4", "Carrot_Crop", "Apple_Crop"]
CUBE_FILES = ["Crystal_Big", "Crystal_Small", "Cart", "Chest_Closed", "Chest_Open", "Rail_Straight", "Mushroom", "Rock1", "Rock2", "DeadTree_2", "Flowers_1", "Flowers_2", "Bamboo", "Bush"]
CUBE_BLOCKS = ["Block_Coal", "Block_Crystal", "Block_Diamond", "Block_Stone"]
PIXEL_BLOCKS = ["Coal", "Diamond", "Stone", "Wood", "WoodPlanks"]


def find(folder, file):
    path = os.path.join(folder, file + ".fbx")
    return path if os.path.exists(path) else next(os.path.join(at, file + ".fbx") for at, _, names in os.walk(folder) if file + ".fbx" in names)


def flat(path, name, prefix):
    """A model of plain colours, its materials named <prefix>_<colour>."""
    before = set(bpy.data.materials)
    mesh = add(path, name)
    for m in set(bpy.data.materials) - before:
        m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 1  # imported as transparent
        m.name = f"{prefix}_{base_name(m.name)}"
    return mesh


def turning(file, name):
    """A windmill as two models: the tower, and the blades with their axle at the origin."""
    before, looks = set(bpy.data.objects), set(bpy.data.materials)
    bpy.ops.import_scene.fbx(filepath=os.path.join(FARM, file + ".fbx"))
    bpy.context.view_layer.update()
    for m in set(bpy.data.materials) - looks:
        m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 1
        m.name = "Farm_" + base_name(m.name)
    parts = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    for o in parts:
        o.data.transform(o.matrix_world)
    size = lambda o, k: max(v.co[k] for v in o.data.vertices) - min(v.co[k] for v in o.data.vertices)
    blades = max(parts, key=lambda o: min(v.co.z for v in o.data.vertices))  # they don't reach the ground
    print(file, [(o.name, [round(size(o, k), 1) for k in range(3)]) for o in parts], "blades:", blades.name)
    tower = [o for o in parts if o != blades]
    for o in tower:
        o.matrix_world.identity()
    if len(tower) > 1:
        with bpy.context.temp_override(active_object=tower[0], object=tower[0], selected_editable_objects=tower, selected_objects=tower):
            bpy.ops.object.join()
    co = [v.co for v in blades.data.vertices]
    middle = Vector([(min(c[k] for c in co) + max(c[k] for c in co)) / 2 for k in range(3)])
    blades.data.transform(Matrix.Translation(-middle))
    tower[0].data.name, blades.data.name = name, name + "_Blades"
    blades.data["axle"] = list(middle)
    return {tower[0].data, blades.data}


def space():
    props = {add(os.path.join(KIT, folder, "GLTF", f + ".gltf"), f.split("The")[0]) for folder, files in SPACE.items() for f in files}
    for m in list(bpy.data.materials):
        m.name = m.name.replace("Atlas", "SpaceAtlas")
    for f in SHIP:
        props.add(flat(find(SCIFI, os.path.basename(f)), os.path.basename(f), "Ship"))
    write("space.blend", props)


def farm():
    props = {flat(os.path.join(FARM, f + ".fbx"), f, "Farm") for f in FARM_FILES} | turning("TowerWindmill", "TowerWindmill") | turning("Windmill", "WindPump")
    props |= {flat(os.path.join(CROPS, f + ".fbx"), "Crop_" + f, "Crop") for f in CROP_FILES}
    write("farm.blend", props)


def cave():
    props = {add(os.path.join(CUBES, "Environment", "glTF", f + ".gltf"), "Cube_" + f) for f in CUBE_FILES}
    props |= {add(os.path.join(CUBES, "Blocks", "glTF", f + ".gltf"), "Cube_" + f) for f in CUBE_BLOCKS}
    for m in list(bpy.data.materials):
        m.name = m.name.replace("Atlas", "CubeAtlas")
    props |= {add(os.path.join(CUBES, "Pixel Blocks", "glTF", f + ".gltf"), "Pixel_" + f) for f in PIXEL_BLOCKS}
    write("cave.blend", props)


for name in (sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []) or ("space", "farm", "cave"):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    {"space": space, "farm": farm, "cave": cave}[name]()
