import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import type { Mood, RealSize, Shot, SpokenWord, VideoStyle } from '../../core/types.js';
import type { TimedEffect } from '../../policies/effects.js';
import type { SceneSetting, TimeOfDay } from '../../policies/sceneSettings.js';
import { INTERMEDIATE_X264, ffmpeg, hasBinary, hasFilter, run } from '../ffmpeg.js';

export interface SceneActor {
  name: string;
  modelPath: string; // local .glb
  /** Real size: actors are shown in proportion to each other. Missing → an adult's height. */
  size?: RealSize;
  actions: string[]; // one after the other: idle | walk | wave | talk | jump | ...
  /** When each action starts, in seconds; null → they share the time there is. */
  starts?: (number | null)[];
  /** Whom or what each action is aimed at: a character, "effect", "left", "right" or null (blender/interact.py). */
  targets?: (string | null)[];
  /** What is handed over, eaten or cooked, for each action. */
  shows?: (string | null)[];
  /** How they feel (blender/faces.py). */
  mood?: Mood;
  /** From where the actor comes in; "here" → was already there when the scene before ended. */
  enter?: 'left' | 'right' | 'here';
  /** Normalised stage position, x in [-1,1] (left→right), z depth in [0,1]. */
  position: { x: number; z: number };
}

export interface SceneSpec {
  sceneId: string;
  style: VideoStyle;
  durationSec: number;
  fps: number;
  size: number; // height in px
  /** Width in px. Missing → square. */
  width?: number;
  actors: SceneActor[];
  environment: string;
  /** Which Blender set to build (src/policies/sceneSettings.ts). Missing → meadow. */
  setting?: SceneSetting;
  /** Scenes with the same place get exactly the same set. Missing → a set of its own. */
  place?: string;
  timeOfDay?: TimeOfDay;
  /** EEVEE samples per frame (quality vs time). Missing → depends on the setting (render_scene.py). */
  samples?: number;
  /** Camera move when there are no `shots`. */
  camera: string;
  /** The shots of the scene, in order; they share its time (blender/shots.py). */
  shots?: Shot[];
  /** A wide shot with more seconds than this gets a nearer one in between, if nothing is missed by it (blender/shots.py). */
  longestWide?: number;
  /** Rain, a rainbow, floating objects… (blender/effects.py). */
  effects?: TimedEffect[];
  /** The narration: whoever talks moves their mouth with it (blender/faces.py). */
  words?: SpokenWord[];
  onScreenText?: string;
  /** Full natural-language shot description — used by AI video renderers. */
  prompt: string;
  /** Reference stills for AI renderers to keep characters on-model. */
  referenceImages?: string[];
}

export interface SceneRenderer {
  readonly name: string;
  available(): Promise<boolean>;
  render(spec: SceneSpec, outPath: string): Promise<void>;
}

/** Headless Blender + EEVEE. Uses the reusable GLB models directly → consistent characters. */
export class BlenderRenderer implements SceneRenderer {
  readonly name = 'blender';
  constructor(private bin: string) {}
  available() {
    return hasBinary(this.bin);
  }
  async render(spec: SceneSpec, outPath: string) {
    await mkdir(dirname(outPath), { recursive: true });
    const specPath = outPath.replace(/\.mp4$/, '.scene.json');
    await writeFile(specPath, JSON.stringify({ ...spec, out: resolve(outPath) }, null, 2));
    await run(this.bin, ['-b', '--factory-startup', '-P', resolve('blender/render_scene.py'), '--', resolve(specPath)], {
      timeoutMs: 60 * 60_000, // one scene; two render at the same time
    });
  }
}

/**
 * Generic hosted text/image-to-video API (Veo, Runway, Kling, Luma…).
 * Contract assumed: POST {prompt, duration, aspect_ratio, reference_images} → {id};
 * GET /{id} → {status, video_url}. Adapt to your provider — only this class changes.
 */
export class AIVideoRenderer implements SceneRenderer {
  readonly name = 'ai-video';
  constructor(private opts: { endpoint: string; apiKey: string }) {}
  async available() {
    return !!(this.opts.endpoint && this.opts.apiKey);
  }
  async render(spec: SceneSpec, outPath: string) {
    const headers = { authorization: `Bearer ${this.opts.apiKey}`, 'content-type': 'application/json' };
    const res = await fetch(this.opts.endpoint, {
      method: 'POST', headers,
      body: JSON.stringify({ prompt: spec.prompt, duration: Math.ceil(spec.durationSec), aspect_ratio: (spec.width ?? spec.size) < spec.size ? '9:16' : '1:1', reference_images: spec.referenceImages ?? [] }),
    });
    if (!res.ok) throw new Error(`ai-video submit ${res.status}: ${await res.text()}`);
    const { id } = (await res.json()) as { id: string };
    for (let i = 0; i < 180; i++) {
      await new Promise((r) => setTimeout(r, 5000));
      const s = (await (await fetch(`${this.opts.endpoint}/${id}`, { headers })).json()) as { status: string; video_url?: string; error?: string };
      if (s.status === 'failed') throw new Error(`ai-video failed: ${s.error}`);
      if (s.video_url) {
        const raw = outPath.replace(/\.mp4$/, '.raw.mp4');
        await mkdir(dirname(outPath), { recursive: true });
        await writeFile(raw, Buffer.from(await (await fetch(s.video_url)).arrayBuffer()));
        // normalise to master size / fps / exact duration
        await ffmpeg(['-i', raw, '-vf', `scale=${spec.width ?? spec.size}:${spec.size}:force_original_aspect_ratio=increase,crop=${spec.width ?? spec.size}:${spec.size},fps=${spec.fps},tpad=stop_mode=clone:stop_duration=${spec.durationSec}`, '-t', String(spec.durationSec), '-an', ...INTERMEDIATE_X264, outPath]);
        return;
      }
    }
    throw new Error('ai-video timed out');
  }
}

const STYLE_COLORS: Record<VideoStyle, [string, string]> = {
  cartoon: ['0xc76b1e', '0xffd29a'],
  roblox: ['0x2b6cff', '0x9ad0ff'],
  minecraft: ['0x3f7d20', '0x8bc34a'],
};

/** Offline stand-in: styled title-card per scene so the full pipeline can be exercised without GPUs. */
export class MockRenderer implements SceneRenderer {
  readonly name = 'mock';
  async available() {
    return true;
  }
  async render(spec: SceneSpec, outPath: string) {
    await mkdir(dirname(outPath), { recursive: true });
    const [a, b] = STYLE_COLORS[spec.style];
    const esc = (s: string) => s.replace(/\\/g, '\\\\').replace(/'/g, '’').replace(/:/g, '\\:').replace(/%/g, '\\%').replace(/,/g, '\\,');
    const cast = spec.actors.map((x) => `${x.name} (${x.actions.join(', ')})`).join('  ·  ') || 'no characters';
    const text = Math.min(spec.size, (spec.width ?? spec.size) * 1.4); // so long lines fit a narrow frame
    const lines = [
      `drawtext=text='${esc(`${spec.style.toUpperCase()} · ${spec.sceneId}`)}':fontcolor=white:fontsize=${text / 18}:x=(w-tw)/2:y=h*0.30`,
      `drawtext=text='${esc(cast)}':fontcolor=white:fontsize=${text / 34}:x=(w-tw)/2:y=h*0.45`,
      `drawtext=text='${esc((spec.onScreenText ?? spec.camera).slice(0, 40))}':fontcolor=yellow:fontsize=${text / 26}:x=(w-tw)/2:y=h*0.58`,
    ];
    // moving box = "camera motion" so frame-diff / black checks behave like real footage.
    // overlay (not drawbox) because only overlay re-evaluates x/y per frame with t = time.
    const width = spec.width ?? spec.size;
    const box = Math.round(width / 6);
    const src = [
      `color=c=${a}:s=${width}x${spec.size}:r=${spec.fps}:d=${spec.durationSec}[bg]`,
      `color=c=${b}:s=${box}x${box}:r=${spec.fps}:d=${spec.durationSec}[box]`,
      `[bg][box]overlay=x='(W-w)/2+(W/6)*sin(t)':y='H*0.70':shortest=1`,
    ].join(';');
    // Title text needs drawtext (libfreetype); without it the card is colour + moving box only.
    const vf = (await hasFilter('drawtext')) ? ['-vf', lines.join(',')] : [];
    await ffmpeg([
      '-f', 'lavfi', '-i', src,
      ...vf, '-t', String(spec.durationSec), '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', outPath,
    ]);
  }
}
