"""
Pack the models of the outdoor places: assets/props/meadow.blend for the green ones (meadow.py,
green_places.py) and open_places.blend for the sea, desert, snow and sky (open_places.py).

    blender -b --factory-startup -P blender/build_meadow.py

Sources, in assets/raw-models (CC0, by Quaternius unless noted): Ultimate Stylized Nature, Stylized
Nature MegaKit, Ultimate Nature Pack (the flat-coloured ones, for the blocky styles), the fence from
Medieval Village MegaKit and the butterfly from the Animals pack. Only needed again to change the
models: rendering uses the packed file.
"""
import math
import os

import bpy
import numpy as np
from mathutils import Matrix

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = os.path.join(ROOT, "assets", "raw-models")
STYLIZED = os.path.join(PACKS, "Ultimate Stylized Nature - May 2022")
MEGAKIT = os.path.join(PACKS, "Stylized Nature MegaKit[Standard]", "glTF")
FLAT = os.path.join(PACKS, "Ultimate Nature Pack - Jun 2019", "FBX")
FENCE = os.path.join(PACKS, "Medieval Village MegaKit[Standard]", "glTF")
ANIMALS = os.path.join(PACKS, "Animals.undefined-glb")
PROPS = os.path.join(ROOT, "assets", "props")
TEXTURE_SIZE = 1024

# file: name in meadow.blend
STYLIZED_FILES = {
    **{f"NormalTree_{i}": f"Tree_{i}" for i in range(1, 6)}, **{f"BirchTree_{i}": f"Birch_{i}" for i in (1, 3, 5)},
    "Bush": "Bush", "Bush_Flowers": "Bush_Flowers", "Grass_Large": "Grass_Large", "Grass_Small": "Grass_Small",
    "Flower_1_Clump": "Flower_Blue_Tall", "Flower_2_Clump": "Flower_Yellow", "Flower_3_Clump": "Flower_Blue",
    "Flower_4_Clump": "Flower_Pink", "Flower_5_Clump": "Flower_Purple", "Plant_2": "Plant",
}
MEGAKIT_FILES = {
    "Flower_3_Group": "Tulips", "Flower_4_Group": "Bells", "Clover_1": "Clover", "Fern_1": "Fern",
    **{f"RockPath_Round_Small_{i}": f"Path_{i}" for i in (1, 2, 3)}, **{f"Rock_Medium_{i}": f"Rock_{i}" for i in (1, 2, 3)},
}
FLAT_FILES = [
    *(f"CommonTree_{i}" for i in (1, 2, 4, 5)), *(f"BirchTree_{i}" for i in (1, 2, 4)), "PineTree_1", "PineTree_3",
    "Bush_1", "Bush_2", "BushBerries_1", "BushBerries_2", "Flowers", "Grass_Short", "Plant_3", "TreeStump", "WoodLog", "Lilypad",
    "Rock_3", "Rock_4", "Rock_6", "Rock_7",
]

# the second file
OPEN_STYLIZED = {"DeadTree_1": "DeadTree_1", "DeadTree_3": "DeadTree_2"}
OPEN_FLAT = [
    "PalmTree_1", "PalmTree_2", "PalmTree_3", "Cactus_1", "Cactus_3", "CactusFlowers_2", "CactusFlowers_3", "PineTree_Snow_1",
    "PineTree_Snow_3", "CommonTree_Snow_1", "Bush_Snow_1", "Rock_Snow_3", "Rock_Snow_5", "TreeStump_Snow", "WoodLog_Snow",
    "CommonTree_Dead_1", "CommonTree_Dead_Snow_2",
]
OPEN_THINGS = {  # name: file, and the prefix of its materials
    "Crab": "Animals.undefined-glb/Crab.glb", "Starfish": "Animals.undefined-glb/Starfish.glb",
    "Parasol": "Low Poly Outdoor Decorations-glb/Parasol.glb", "Ball": "Ultimate Interior Props Pack-glb/Volleyball Ball.glb",
    "Boat": "Cute Fish Pack - Feb 2020/FBX/Boat.fbx", "Crate": "Medieval Village MegaKit[Standard]/glTF/Prop_Crate.gltf",
}


def base_name(name):
    return name[:-4] if name[-4:-3] == "." and name[-3:].isdigit() else name


def add(path, name):
    """Imports one file and returns its mesh, standing on z = 0 with its transform applied."""
    before = set(bpy.data.objects)
    (bpy.ops.import_scene.fbx if path.endswith(".fbx") else bpy.ops.import_scene.gltf)(filepath=path)
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o not in before and o.type == "MESH" and not o.name.startswith("Icosphere")]
    o = meshes[0]
    if len(meshes) > 1:
        with bpy.context.temp_override(active_object=o, object=o, selected_editable_objects=meshes, selected_objects=meshes):
            bpy.ops.object.join()
    o.data.transform(o.matrix_world)
    o.data.name = name
    return o.data


def height_attribute(mesh):
    """Stores how high each point is (0 at the ground, 1 at the top), for the grass's shading."""
    low, high = (f(v.co.z for v in mesh.vertices) for f in (min, max))
    tip = mesh.attributes.new("tip", "FLOAT", "POINT")
    tip.data.foreach_set("value", [(v.co.z - low) / (high - low) for v in mesh.vertices])


def split_bird(mesh):
    """Body and wings of a gliding bird, laid flat: it flies towards +x, 1 wide from tip to tip."""
    mesh.transform(Matrix.Rotation(math.radians(-90), 4, "X"))
    low, high = ([f(v.co[k] for v in mesh.vertices) for k in range(3)] for f in (min, max))
    size = high[1] - low[1]
    mesh.transform(Matrix.Scale(1 / size, 4) @ Matrix.Translation([-(a + b) / 2 for a, b in zip(low, high)]))
    out = set()
    for name, keep in (("Body", lambda y: abs(y) <= 0.09), ("WingL", lambda y: y > 0.09), ("WingR", lambda y: y < -0.09)):
        index, faces = {}, []
        for p in mesh.polygons:
            if keep(p.center.y):
                faces.append([index.setdefault(v, len(index)) for v in p.vertices])
        new = bpy.data.meshes.new("Bird_" + name)
        new.from_pydata([mesh.vertices[v].co[:] for v in index], [], faces)
        out.add(new)
    return out


def split_butterfly(mesh):
    """Body and both wings as separate meshes, so the wings can flap. Body axis = y, 1 unit wide."""
    size = max(v.co.x for v in mesh.vertices) - min(v.co.x for v in mesh.vertices)
    parts = {"Body": [], "WingL": [], "WingR": []}
    for p in mesh.polygons:
        x = p.center.x / size
        wing = abs(x) > 0.06 and p.area > 0 and "lambert3" not in mesh.materials[p.material_index].name
        parts[("WingL" if x > 0 else "WingR") if wing else "Body"].append(p)
    out = set()
    low = min(v.co.z for v in mesh.vertices)
    for name, polygons in parts.items():
        index, faces = {}, []
        for p in polygons:
            faces.append([index.setdefault(v, len(index)) for v in p.vertices])
        new = bpy.data.meshes.new("Butterfly_" + name)
        new.from_pydata([((mesh.vertices[v].co.x) / size, mesh.vertices[v].co.y / size, (mesh.vertices[v].co.z - low) / size) for v in index], [], faces)
        for m in mesh.materials:
            new.materials.append(m)
        new.polygons.foreach_set("material_index", [p.material_index for p in polygons])
        out.add(new)
        print(new.name, len(faces), {mesh.materials[p.material_index].name for p in polygons})
    return out


def link_textures():
    """For the Ultimate Stylized Nature files, which don't link theirs."""
    for m in list(bpy.data.materials):
        path = os.path.join(STYLIZED, "Textures", base_name(m.name) + ".png")
        m.use_nodes = True
        nt = m.node_tree
        bsdf = nt.nodes["Principled BSDF"]
        bsdf.inputs["Roughness"].default_value = 0.85
        bsdf.inputs["Specular IOR Level"].default_value = 0.2
        if not os.path.exists(path):
            raise RuntimeError(f"no texture for {m.name}")
        for link in list(nt.links):
            if link.to_node == bsdf:
                nt.links.remove(link)
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(path, check_existing=True)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if "Leaves" in m.name or m.name.startswith("Flowers"):
            nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        else:
            bsdf.inputs["Alpha"].default_value = 1
        m.name = "S_" + m.name


def add_flat(files, props):
    for file in files:
        before = set(bpy.data.materials)
        props.add(add(os.path.join(FLAT, file + ".fbx"), "Flat_" + file))
        for m in set(bpy.data.materials) - before:
            m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 1  # imported as transparent
            m.name = "Flat_" + base_name(m.name)


def write(file, props):
    for collection in (bpy.data.images, bpy.data.materials):  # one copy of what the files share
        for item in list(collection):
            original = collection.get(base_name(item.name))
            if original and original != item:
                item.user_remap(original)
                collection.remove(item)
    for m in bpy.data.materials:
        if m.use_nodes:  # bumps and gloss don't show at this distance
            for n in [n for n in m.node_tree.nodes if n.type == "NORMAL_MAP"]:
                m.node_tree.nodes.remove(n)
            for link in [l for l in m.node_tree.links if l.to_socket.name in ("Roughness", "Metallic")]:
                m.node_tree.links.remove(link)
            for n in [n for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and not any(s.is_linked for s in n.outputs)]:
                m.node_tree.nodes.remove(n)
    for img in list(bpy.data.images):
        if not img.users or not img.size[0]:
            continue
        if max(img.size) > TEXTURE_SIZE:
            k = TEXTURE_SIZE / max(img.size)
            img.scale(round(img.size[0] * k), round(img.size[1] * k))
        if img.is_float:  # 16-bit files would be packed as 16 MB each
            small = bpy.data.images.new(img.name + "_8bit", *img.size, alpha=True)
            linear = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)  # float images are linear, 8-bit ones sRGB
            c = linear[:, :3].clip(0, 1)
            linear[:, :3] = np.where(c < 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
            small.pixels.foreach_set(linear.ravel())
            img.user_remap(small)
            img = small
        img.pack()
    out = os.path.join(PROPS, file)
    bpy.data.libraries.write(out, props, compress=True)
    print("wrote", out, len(props), sorted(m.name for m in bpy.data.materials if m.users))


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    props = set()
    for file, name in STYLIZED_FILES.items():
        mesh = add(os.path.join(STYLIZED, "FBX", file + ".fbx"), name)
        if not mesh.materials or not mesh.materials[0]:
            mesh.materials.clear()
            mesh.materials.append(bpy.data.materials.new("Grass"))
        if name.startswith("Grass"):
            height_attribute(mesh)
        props.add(mesh)
    link_textures()
    for file, name in MEGAKIT_FILES.items():
        props.add(add(os.path.join(MEGAKIT, file + ".gltf"), name))
    for file in ("Single", "Extension1", "Extension2"):
        props.add(add(os.path.join(FENCE, f"Prop_WoodenFence_{file}.gltf"), "Fence_" + file))
    props |= split_butterfly(add(os.path.join(ANIMALS, "Butterfly.glb"), "Butterfly"))

    add_flat(FLAT_FILES, props)
    write("meadow.blend", props)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    props = {add(os.path.join(STYLIZED, "FBX", file + ".fbx"), name) for file, name in OPEN_STYLIZED.items()}
    link_textures()
    for name, file in OPEN_THINGS.items():
        before = set(bpy.data.materials)
        props.add(add(os.path.join(PACKS, file), name))
        for m in set(bpy.data.materials) - before:
            m.name = f"{name}_{base_name(m.name)}"
            if file.endswith(".fbx"):
                m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 1
    props |= split_bird(add(os.path.join(ANIMALS, "Bird.glb"), "Bird"))
    add_flat(OPEN_FLAT, props)
    write("open_places.blend", props)


if __name__ == "__main__":  # build_worlds.py borrows the functions
    main()
