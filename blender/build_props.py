"""
Pack the scenery that sets.py uses into assets/props/nature.blend.

    blender -b --factory-startup -P blender/build_props.py

Source: assets/raw-models/Stylized Nature MegaKit[Standard] (CC0, by Quaternius). Only needed
again to add or change props: the packed file is all that rendering uses.
"""
import os

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "assets", "raw-models", "Stylized Nature MegaKit[Standard]")
OUT = os.path.join(ROOT, "assets", "props", "nature.blend")

PROPS = [
    *(f"CommonTree_{i}" for i in (1, 2, 3, 5)),
    *(f"Pine_{i}" for i in range(1, 6)),
    *(f"Rock_Medium_{i}" for i in range(1, 4)),
    "Bush_Common_Flowers", "Mushroom_Common",
]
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


bpy.ops.wm.read_factory_settings(use_empty=True)
props = set()
for name in PROPS:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW, "glTF", name + ".gltf"))
    meshes = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if len(meshes) != 1:
        raise RuntimeError(f"{name}: expected one mesh, got {len(meshes)}")
    o = meshes[0]
    o.data.transform(o.matrix_world)
    o.data.name = name
    props.add(o.data)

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
