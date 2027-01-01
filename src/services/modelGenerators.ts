import { writeFile, mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import type { VideoStyle } from '../core/types.js';
import type { Body } from '../policies/videoStyles.js';
import { hasBinary, run } from './ffmpeg.js';
import { readGlb } from './glb.js';

export interface ModelRequest {
  style: VideoStyle;
  /** The shape to build: a person, a four-legged animal, a fish… */
  body: Body;
  kind: string;
  description: string;
  /** Palette suggested by the Model Director, e.g. ["#ff8800", "#ffffff"]. */
  colors?: string[];
}

export interface ModelGenerator {
  readonly name: string;
  supports(style: VideoStyle): boolean;
  available(): Promise<boolean>;
  /** Writes a .glb to outPath and returns the animation clip names it contains. */
  generate(req: ModelRequest, outPath: string): Promise<{ animations: string[] }>;
}

/**
 * Builds rigged people and animals procedurally inside Blender — ideal for
 * "Roblox-style" and "Minecraft-style" looks (our own original designs, not the
 * games' IP) and simple cartoon ones. Free and deterministic.
 */
export class BlenderProceduralGenerator implements ModelGenerator {
  readonly name = 'blender-procedural';
  constructor(private blenderBin: string) {}
  supports() {
    return true;
  }
  available() {
    return hasBinary(this.blenderBin);
  }
  async generate(req: ModelRequest, outPath: string) {
    await mkdir(dirname(outPath), { recursive: true });
    const specPath = outPath.replace(/\.glb$/, '.spec.json');
    await writeFile(specPath, JSON.stringify({ ...req, out: resolve(outPath) }));
    await run(this.blenderBin, ['-b', '--factory-startup', '-P', resolve('blender/make_character.py'), '--', resolve(specPath)], { timeoutMs: 5 * 60_000 });
    return { animations: (await readGlb(outPath)).animations };
  }
}

/**
 * Text-to-3D service (Meshy, Tripo, Rodin, etc.) for detailed animals/humans.
 * Providers differ in API shape; this implements the common
 * "submit task → poll → download GLB" pattern. Adjust the field names to your provider.
 */
export class TextTo3DGenerator implements ModelGenerator {
  readonly name = 'text-to-3d';
  constructor(private opts: { endpoint: string; apiKey: string }) {}
  supports(style: VideoStyle) {
    return style === 'cartoon'; // the blocky styles are built exactly by the procedural generator
  }
  async available() {
    return !!(this.opts.endpoint && this.opts.apiKey);
  }
  async generate(req: ModelRequest, outPath: string) {
    const headers = { authorization: `Bearer ${this.opts.apiKey}`, 'content-type': 'application/json' };
    const submit = await fetch(this.opts.endpoint, {
      method: 'POST', headers,
      body: JSON.stringify({ prompt: `${req.description}, stylised low-poly 3D character, T-pose, game-ready`, format: 'glb', rig: true }),
    });
    if (!submit.ok) throw new Error(`text-to-3d submit ${submit.status}: ${await submit.text()}`);
    const { id } = (await submit.json()) as { id: string };
    for (let i = 0; i < 120; i++) {
      await new Promise((r) => setTimeout(r, 5000));
      const s = (await (await fetch(`${this.opts.endpoint}/${id}`, { headers })).json()) as { status: string; model_url?: string; error?: string };
      if (s.status === 'failed') throw new Error(`text-to-3d failed: ${s.error}`);
      if (s.model_url) {
        const glb = await fetch(s.model_url);
        await mkdir(dirname(outPath), { recursive: true });
        await writeFile(outPath, Buffer.from(await glb.arrayBuffer()));
        return { animations: [] }; // rig present, clips come from the shared animation library
      }
    }
    throw new Error('text-to-3d timed out');
  }
}

/** Dry-run only: writes a placeholder so the library/reuse logic can be exercised offline. */
export class PlaceholderGenerator implements ModelGenerator {
  readonly name = 'placeholder';
  supports() {
    return true;
  }
  async available() {
    return true;
  }
  async generate(req: ModelRequest, outPath: string) {
    await mkdir(dirname(outPath), { recursive: true });
    await writeFile(outPath, `PLACEHOLDER GLB ${req.style}/${req.kind}: ${req.description}\n`);
    return { animations: ['idle', 'talk'] };
  }
}
