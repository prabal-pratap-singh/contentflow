import { readFile } from 'node:fs/promises';
import { extname } from 'node:path';

export interface GlbInfo {
  /** Animation clip names, e.g. ["Idle", "Walk"]. */
  animations: string[];
  /** True when the model has a skeleton, which the clips need. */
  rigged: boolean;
}

const GLB_MAGIC = 0x46546c67; // "glTF"
const JSON_CHUNK = 0x4e4f534a; // "JSON"

/** Reads a .glb's clip names from its header, without Blender. Throws if it isn't a usable model. */
export async function readGlb(path: string): Promise<GlbInfo> {
  if (extname(path).toLowerCase() !== '.glb') {
    throw new Error(`${path} is not a .glb file. Open it in Blender and use File → Export → glTF 2.0 (format: GLB, animations on).`);
  }
  const buf = await readFile(path);
  if (buf.length < 20 || buf.readUInt32LE(0) !== GLB_MAGIC || buf.readUInt32LE(4) !== 2 || buf.readUInt32LE(16) !== JSON_CHUNK) {
    throw new Error(`${path} is not a valid GLB (glTF 2.0) file`);
  }
  if (buf.readUInt32LE(8) > buf.length) throw new Error(`${path} is incomplete: download it again`);
  const gltf = JSON.parse(buf.toString('utf8', 20, 20 + buf.readUInt32LE(12))) as {
    meshes?: unknown[];
    skins?: unknown[];
    animations?: { name?: string }[];
  };
  if (!gltf.meshes?.length) throw new Error(`${path} contains no 3D mesh`);
  return {
    animations: (gltf.animations ?? []).map((a, i) => a.name ?? `animation_${i}`),
    rigged: !!gltf.skins?.length,
  };
}
