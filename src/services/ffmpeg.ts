import { spawn } from 'node:child_process';
import { writeFile } from 'node:fs/promises';
import { config } from '../config.js';
import { NonRetryableError } from '../core/agent.js';

const FFMPEG = () => config.render.ffmpegBin;
const FFPROBE = () => config.render.ffprobeBin;

export function run(bin: string, args: string[], opts: { timeoutMs?: number } = {}): Promise<{ stdout: string; stderr: string }> {
  return new Promise((resolve, reject) => {
    const p = spawn(bin, args, { stdio: ['ignore', 'pipe', 'pipe'] });
    let stdout = '';
    let stderr = '';
    p.stdout.on('data', (d) => (stdout += d));
    p.stderr.on('data', (d) => (stderr += d));
    let timedOut = false;
    const t = opts.timeoutMs ? setTimeout(() => ((timedOut = true), p.kill('SIGKILL')), opts.timeoutMs) : undefined;
    p.on('error', (err: NodeJS.ErrnoException) => {
      if (t) clearTimeout(t);
      // A missing program won't appear on a retry, so don't let the harness retry it.
      reject(err.code === 'ENOENT' ? new NonRetryableError(`${bin} not found (is it installed and on PATH?)`) : err);
    });
    p.on('close', (code) => {
      if (t) clearTimeout(t);
      if (code === 0) resolve({ stdout, stderr });
      else if (timedOut) reject(new Error(`${bin} timed out after ${opts.timeoutMs}ms`));
      else reject(new Error(`${bin} exited ${code}: ${stderr.split('\n').slice(-8).join('\n')}`));
    });
  });
}

export const ffmpeg = (args: string[], timeoutMs = 15 * 60_000) =>
  run(FFMPEG(), ['-hide_banner', '-loglevel', 'error', '-y', ...args], { timeoutMs });

export async function hasBinary(bin: string, versionArg = '--version') {
  try {
    await run(bin, [versionArg], { timeoutMs: 20_000 });
    return true;
  } catch {
    return false;
  }
}

let toolCheck: Promise<void> | undefined;

/**
 * Fails fast when ffmpeg or ffprobe can't be run, before any slow work (Blender renders,
 * LLM calls) starts. The result is cached for the life of the process.
 */
export function requireMediaTools(): Promise<void> {
  toolCheck ??= (async () => {
    const tools = [
      { bin: FFMPEG(), setting: 'FFMPEG_BIN' },
      { bin: FFPROBE(), setting: 'FFPROBE_BIN' },
    ];
    const problems: string[] = [];
    for (const t of tools) {
      try {
        // Generous timeout: macOS can take a while to start a freshly installed binary the first time.
        await run(t.bin, ['-version'], { timeoutMs: 60_000 });
      } catch (e) {
        problems.push(`${t.setting}=${t.bin}: ${e instanceof Error ? e.message.split('\n')[0] : e}`);
      }
    }
    if (problems.length) {
      throw new NonRetryableError(
        `ffmpeg/ffprobe check failed (${problems.join('; ')}). Install ffmpeg (e.g. \`brew install ffmpeg-full\`) ` +
          'and put it on PATH, or set FFMPEG_BIN / FFPROBE_BIN in .env to absolute paths.',
      );
    }
  })();
  // Don't cache a failure: the tools may be installed while a long-lived process is running.
  toolCheck.catch(() => (toolCheck = undefined));
  return toolCheck;
}

let filterList: Promise<Set<string>> | undefined;

/**
 * Whether the local ffmpeg build ships a given filter. Text filters depend on optional
 * libraries: `drawtext` needs libfreetype, `subtitles` needs libass (stock Homebrew
 * ffmpeg has neither).
 */
export async function hasFilter(name: string): Promise<boolean> {
  filterList ??= run(FFMPEG(), ['-hide_banner', '-filters'], { timeoutMs: 20_000 })
    .then(({ stdout }) => new Set(stdout.split('\n').map((l) => l.trim().split(/\s+/)[1]).filter(Boolean)))
    .catch(() => new Set<string>());
  return (await filterList).has(name);
}

/** Encode for files that get re-encoded later: big, but loses almost nothing. */
export const INTERMEDIATE_X264 = ['-c:v', 'libx264', '-preset', 'fast', '-crf', '14', '-pix_fmt', 'yuv420p'];
/** Encode for the uploaded parts. Platforms compress again, so give them a clean source. */
export const DELIVERY_X264 = ['-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-pix_fmt', 'yuv420p'];

export interface ProbeInfo {
  width: number;
  height: number;
  fps: number;
  durationSec: number;
  hasAudio: boolean;
}

export async function probe(path: string): Promise<ProbeInfo> {
  const { stdout } = await run(FFPROBE(), ['-v', 'error', '-print_format', 'json', '-show_streams', '-show_format', path]);
  const j = JSON.parse(stdout) as { streams: any[]; format: { duration?: string } };
  const v = j.streams.find((s) => s.codec_type === 'video');
  const [n, d] = String(v?.r_frame_rate ?? '0/1').split('/').map(Number);
  return {
    width: v?.width ?? 0,
    height: v?.height ?? 0,
    fps: d ? n / d : 0,
    durationSec: Number(j.format.duration ?? v?.duration ?? 0),
    hasAudio: j.streams.some((s) => s.codec_type === 'audio'),
  };
}

export async function concatVideos(files: string[], out: string, listPath: string) {
  await writeFile(listPath, files.map((f) => `file '${f.replace(/'/g, "'\\''")}'`).join('\n'));
  // Re-encode so scenes from different renderers (Blender / AI / mock) join cleanly.
  await ffmpeg(['-f', 'concat', '-safe', '0', '-i', listPath, ...INTERMEDIATE_X264, '-an', out]);
}

/** Returns [start, end] intervals where the picture is (almost) black. */
export async function detectBlack(path: string, minSec = 0.5): Promise<[number, number][]> {
  const { stderr } = await run(FFMPEG(), ['-hide_banner', '-i', path, '-vf', `blackdetect=d=${minSec}:pix_th=0.10`, '-an', '-f', 'null', '-']);
  return [...stderr.matchAll(/black_start:([\d.]+) black_end:([\d.]+)/g)].map((m) => [Number(m[1]), Number(m[2])]);
}

export async function detectSilence(path: string, minSec = 1.5, noiseDb = -45): Promise<[number, number][]> {
  const { stderr } = await run(FFMPEG(), ['-hide_banner', '-i', path, '-af', `silencedetect=n=${noiseDb}dB:d=${minSec}`, '-vn', '-f', 'null', '-']);
  const starts = [...stderr.matchAll(/silence_start: ([\d.]+)/g)].map((m) => Number(m[1]));
  const ends = [...stderr.matchAll(/silence_end: ([\d.]+)/g)].map((m) => Number(m[1]));
  return starts.map((s, i) => [s, ends[i] ?? Infinity]);
}

/** Integrated loudness in LUFS. */
export async function measureLoudness(path: string): Promise<number> {
  const { stderr } = await run(FFMPEG(), ['-hide_banner', '-i', path, '-af', 'ebur128=framelog=quiet', '-vn', '-f', 'null', '-']);
  const m = [...stderr.matchAll(/I:\s+(-?[\d.]+) LUFS/g)].pop();
  return m ? Number(m[1]) : NaN;
}

export function srtTime(t: number) {
  const ms = Math.round(t * 1000);
  const h = Math.floor(ms / 3_600_000);
  const m = Math.floor((ms % 3_600_000) / 60_000);
  const s = Math.floor((ms % 60_000) / 1000);
  const pad = (n: number, w = 2) => String(n).padStart(w, '0');
  return `${pad(h)}:${pad(m)}:${pad(s)},${pad(ms % 1000, 3)}`;
}

/** Escape a path for use inside an ffmpeg filtergraph (subtitles=..., etc). */
export const filterPath = (p: string) => p.replace(/\\/g, '/').replace(/:/g, '\\:').replace(/'/g, "\\'");
