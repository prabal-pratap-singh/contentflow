/**
 * Blender smoke test: renders a short clip for every set (and every character style),
 * then saves a contact sheet (one still per case) and a timing report.
 *
 *   npm run blender:smoke                        quick check of every case: 640px high, 1 second
 *   npm run blender:smoke -- --timing            full-size timing: seconds per frame and the
 *                                                estimated render time of a 45 s video vs the budget
 *   npm run blender:smoke -- --only sky,beach    run only the cases whose name is listed
 *
 * Output: data/smoke/<timestamp>/  (contact.png, report.md, report.json, one folder per case)
 * Run it after every change to the Blender scripts.
 */
import { mkdir, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { config } from '../config.js';
import type { ModelStyle } from '../core/types.js';
import { SETTING_NAMES, type SceneSetting, type TimeOfDay } from '../policies/sceneSettings.js';
import { ffmpeg, hasBinary, hasFilter, run } from '../services/ffmpeg.js';
import type { SceneSpec } from '../services/renderers/renderer.js';

/** One character per style, so the sheet shows every body shape. */
const CHARACTERS: Record<ModelStyle, { kind: string; description: string; colors: string[] }> = {
  roblox: { kind: 'blocky-kid', description: 'a cheerful blocky kid with a red cap', colors: ['#e63946', '#1d3557', '#2b2b2b'] },
  minecraft: { kind: 'voxel-explorer', description: 'a voxel explorer with a green shirt', colors: ['#2a9d8f', '#264653', '#2b2b2b'] },
  animal: { kind: 'fox', description: 'a curious cartoon fox', colors: ['#f47128', '#ffffff', '#2f3e46'] },
  human: { kind: 'teen-girl', description: 'a science-club student in a yellow hoodie', colors: ['#e9c46a', '#264653', '#2b2b2b'] },
};

interface Case {
  name: string;
  style: ModelStyle;
  setting: SceneSetting;
  timeOfDay: TimeOfDay;
}

/**
 * Every set with the animal character in daylight, plus the other styles (minecraft has its
 * own blocky set variants) and the sunset/night lighting.
 */
function allCases(): Case[] {
  const sets: Case[] = SETTING_NAMES.map((setting) => ({ name: setting, style: 'animal', setting, timeOfDay: 'day' }));
  return [
    ...sets,
    { name: 'meadow-sunset', style: 'animal', setting: 'meadow', timeOfDay: 'sunset' },
    { name: 'forest-night', style: 'animal', setting: 'forest', timeOfDay: 'night' },
    { name: 'roblox-meadow', style: 'roblox', setting: 'meadow', timeOfDay: 'day' },
    { name: 'minecraft-meadow', style: 'minecraft', setting: 'meadow', timeOfDay: 'day' },
    { name: 'minecraft-snow', style: 'minecraft', setting: 'snow', timeOfDay: 'day' },
    { name: 'human-indoor', style: 'human', setting: 'indoor-room', timeOfDay: 'day' },
  ];
}

/** A 45 s video at 30 fps: what the budget is measured against. */
const TYPICAL_VIDEO_SECONDS = 45;
const SCENES_PER_VIDEO = 6;
/** Contact sheet cells; also the size of a quick render. */
const CELL_W = 360;
const CELL_H = 640;

interface Options {
  cases: Case[];
  timing: boolean;
}

interface CaseResult {
  name: string;
  ok: boolean;
  error?: string;
  renderSeconds?: number;
  /** Timing mode only: render time per frame at full size, without Blender's start-up time. */
  secondsPerFrame?: number;
  startupSeconds?: number;
  estimatedVideoMinutes?: number;
  still?: string;
}

function parseArgs(argv: string[]): Options {
  const i = argv.indexOf('--only');
  const only = i >= 0 ? argv[i + 1]?.split(',') : undefined;
  const cases = allCases();
  if (only) {
    const unknown = only.filter((n) => !cases.some((c) => c.name === n));
    if (unknown.length) throw new Error(`unknown case(s): ${unknown.join(', ')}. Cases: ${cases.map((c) => c.name).join(', ')}`);
  }
  return { cases: only ? cases.filter((c) => only.includes(c.name)) : cases, timing: argv.includes('--timing') };
}

const seconds = (start: number) => (Date.now() - start) / 1000;

async function blender(script: string, specPath: string) {
  await run(config.render.blenderBin, ['-b', '--factory-startup', '-P', resolve(script), '--', resolve(specPath)], { timeoutMs: 30 * 60_000 });
}

/** Builds each style's character once per run; every case of that style reuses it. */
async function buildCharacters(styles: ModelStyle[], dir: string) {
  const models = new Map<ModelStyle, string>();
  for (const style of styles) {
    const out = join(dir, `${style}.glb`);
    const specPath = join(dir, `${style}.character.json`);
    await writeFile(specPath, JSON.stringify({ style, ...CHARACTERS[style], out: resolve(out) }));
    await blender('blender/make_character.py', specPath);
    models.set(style, out);
  }
  return models;
}

/** The same kind of scene the pipeline renders: two actors and a camera move. */
function sceneSpec(c: Case, modelPath: string, size: number, frames: number, fps: number): SceneSpec {
  return {
    sceneId: `smoke-${c.name}`,
    style: c.style,
    durationSec: frames / fps,
    fps,
    size,
    width: Math.round((size * config.render.masterWidth) / config.render.masterSize / 2) * 2,
    actors: [
      { name: 'A', modelPath, action: 'walk', position: { x: -0.35, z: 0.5 } },
      { name: 'B', modelPath, action: 'talk', position: { x: 0.35, z: 0.5 } },
    ],
    environment: c.setting,
    setting: c.setting,
    timeOfDay: c.timeOfDay,
    camera: 'orbit',
    prompt: '',
  };
}

async function renderScene(spec: SceneSpec, out: string) {
  const specPath = out.replace(/\.mp4$/, '.scene.json');
  await writeFile(specPath, JSON.stringify({ ...spec, out: resolve(out) }, null, 2));
  const start = Date.now();
  await blender('blender/render_scene.py', specPath);
  return seconds(start);
}

async function grabStill(video: string, png: string) {
  await ffmpeg(['-sseof', '-0.2', '-i', video, '-frames:v', '1', '-vf', `scale=${CELL_W}:${CELL_H}:force_original_aspect_ratio=decrease,pad=${CELL_W}:${CELL_H}:-1:-1`, png]);
  return png;
}

async function runCase(c: Case, model: string, root: string, opts: Options): Promise<CaseResult> {
  const dir = join(root, c.name);
  await mkdir(dir, { recursive: true });
  const result: CaseResult = { name: c.name, ok: false };
  try {
    const { fps, masterSize } = config.render;
    if (opts.timing) {
      // Render 1 frame and 11 frames: the difference is pure per-frame cost,
      // the rest is Blender start-up and set building.
      const one = await renderScene(sceneSpec(c, model, masterSize, 1, fps), join(dir, 'frames-1.mp4'));
      const many = await renderScene(sceneSpec(c, model, masterSize, 11, fps), join(dir, 'frames-11.mp4'));
      result.secondsPerFrame = Math.max(0, (many - one) / 10);
      result.startupSeconds = Math.max(0, one - result.secondsPerFrame);
      result.renderSeconds = many;
      // A video renders scene by scene, each with its own start-up.
      const frames = TYPICAL_VIDEO_SECONDS * fps;
      result.estimatedVideoMinutes = (frames * result.secondsPerFrame + SCENES_PER_VIDEO * result.startupSeconds) / 60;
      result.still = await grabStill(join(dir, 'frames-11.mp4'), join(dir, 'still.png'));
    } else {
      const video = join(dir, 'scene.mp4');
      result.renderSeconds = await renderScene(sceneSpec(c, model, CELL_H, fps, fps), video);
      result.still = await grabStill(video, join(dir, 'still.png'));
    }
    result.ok = true;
  } catch (e) {
    result.error = String(e instanceof Error ? e.message : e).slice(0, 800);
  }
  return result;
}

/** A grid of labelled stills, 8 per row. */
async function contactSheet(results: CaseResult[], root: string) {
  const stills = results.filter((r) => r.still);
  if (!stills.length) return undefined;
  const perRow = Math.min(8, stills.length);
  const labels = await hasFilter('drawtext');
  const inputs = stills.flatMap((r) => ['-i', r.still!]);
  const cells = stills.map((r, i) => {
    const label = labels ? `,drawtext=text='${r.name}':fontcolor=white:fontsize=26:box=1:boxcolor=black@0.55:x=10:y=10` : '';
    return `[${i}:v]scale=${CELL_W}:${CELL_H}${label}[c${i}]`;
  });
  // pad the last row with black cells so xstack gets a full grid
  const rows = Math.ceil(stills.length / perRow);
  const total = rows * perRow;
  const pads = Array.from({ length: total - stills.length }, (_, k) => `color=c=black:s=${CELL_W}x${CELL_H}:d=1[p${k}]`);
  const labelsIn = [...stills.map((_, i) => `[c${i}]`), ...pads.map((_, k) => `[p${k}]`)];
  const layout = labelsIn.map((_, i) => `${(i % perRow) * CELL_W}_${Math.floor(i / perRow) * CELL_H}`).join('|');
  const grid = total === 1 ? `[c0]copy[out]` : `${labelsIn.join('')}xstack=inputs=${total}:layout=${layout}[out]`;
  const out = join(root, 'contact.png');
  await ffmpeg([...inputs, '-filter_complex', [...cells, ...pads, grid].join(';'), '-map', '[out]', '-frames:v', '1', out]);
  return out;
}

function report(results: CaseResult[], opts: Options, sheet: string | undefined) {
  const budget = config.render.budgetMinutes;
  const lines = [
    `# Blender smoke test (${opts.timing ? `timing at ${config.render.masterWidth}x${config.render.masterSize}` : `quick, ${CELL_H}px high`})`,
    '',
    `Blender: ${config.render.blenderBin}`,
    sheet ? `Contact sheet: ${sheet}` : 'Contact sheet: none (no case rendered)',
    '',
  ];
  if (opts.timing) {
    lines.push(`| Case | OK | Start-up | Per frame | Est. ${TYPICAL_VIDEO_SECONDS}s video | Budget ${budget} min |`, '|---|---|---|---|---|---|');
    for (const r of results) {
      const est = r.estimatedVideoMinutes;
      lines.push(`| ${r.name} | ${r.ok ? 'yes' : 'NO'} | ${r.startupSeconds?.toFixed(1) ?? '-'}s | ${r.secondsPerFrame?.toFixed(2) ?? '-'}s | ${est ? `${est.toFixed(1)} min` : '-'} | ${est === undefined ? '-' : est <= budget ? 'within' : 'OVER'} |`);
    }
  } else {
    lines.push('| Case | OK | Render (1 s clip) |', '|---|---|---|');
    for (const r of results) lines.push(`| ${r.name} | ${r.ok ? 'yes' : 'NO'} | ${r.renderSeconds?.toFixed(1) ?? '-'}s |`);
  }
  for (const r of results.filter((x) => !x.ok)) lines.push('', `**${r.name} failed:**`, '```', r.error ?? '', '```');
  return lines.join('\n');
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (!(await hasBinary(config.render.blenderBin))) throw new Error(`Blender not found at BLENDER_BIN=${config.render.blenderBin}`);

  const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
  const root = join(config.dataDir, 'smoke', stamp);
  await mkdir(root, { recursive: true });
  console.log(`smoke test → ${root} (${opts.timing ? 'timing' : 'quick'}; ${opts.cases.length} cases)`);

  const models = await buildCharacters([...new Set(opts.cases.map((c) => c.style))], root);
  const results: CaseResult[] = [];
  for (const c of opts.cases) {
    process.stdout.write(`  ${c.name} … `);
    const r = await runCase(c, models.get(c.style)!, root, opts);
    results.push(r);
    console.log(r.ok ? `ok (${(r.renderSeconds ?? 0).toFixed(1)}s${r.secondsPerFrame !== undefined ? `, ${r.secondsPerFrame.toFixed(2)}s/frame` : ''})` : `FAILED: ${r.error?.split('\n')[0]}`);
  }

  const sheet = await contactSheet(results, root);
  const md = report(results, opts, sheet);
  await writeFile(join(root, 'report.md'), md);
  await writeFile(join(root, 'report.json'), JSON.stringify({ timing: opts.timing, budgetMinutes: config.render.budgetMinutes, results }, null, 2));
  console.log('\n' + md);
  if (results.some((r) => !r.ok)) process.exitCode = 1;
}

main().catch((e) => {
  console.error(e instanceof Error ? e.message : e);
  process.exitCode = 1;
});
