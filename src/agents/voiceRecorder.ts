import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import type { Agent, AgentContext } from '../core/agent.js';
import type { ContentBrief, Scene, SceneVoice, Script, SpokenWord, VoiceArtifact } from '../core/types.js';
import { MIN_EFFECT_SECONDS, startOf } from '../policies/effects.js';
import { detectSilence, probe } from '../services/ffmpeg.js';
import { spreadWords, type TTS } from '../services/tts/tts.js';

interface Input {
  brief: ContentBrief;
  script: Script;
}

interface Output {
  voice: VoiceArtifact;
  /** The script with every scene as long as its narration takes. */
  script: Script;
}

const LEAD_IN = 0.15; // breathing room at the start of each scene
const TAIL = 0.35; // and after the last word
const SHORTEST_SCENE = 2;
const LONGEST_PAUSE = 2; // a longer one within a take means that something went wrong

/**
 * Records the narration before anything is rendered: the speech decides how long each scene is, and the
 * time of every word lets actions and effects start on the word they belong to.
 */
export class VoiceRecorderAgent implements Agent<Input, Output> {
  readonly name = 'voice-recorder';
  readonly description = 'Records the narration (TTS) with the time of every word and sets the scene lengths to match.';

  constructor(private tts: TTS) {}

  async run({ brief, script }: Input, ctx: AgentContext): Promise<Output> {
    const dir = join(ctx.workdir, 'voice');
    await mkdir(dir, { recursive: true });
    const voices: SceneVoice[] = [];
    const scenes: Scene[] = [];
    for (const scene of script.scenes) {
      const take = await this.record(scene, brief, dir, ctx);
      const words = take.words.map((w) => ({ ...w, start: w.start + LEAD_IN, end: w.end + LEAD_IN }));
      const durationSec = sceneLength(scene, take.spokenSec, words, ctx.config.render.fps);
      voices.push({ sceneId: scene.id, path: take.path, leadInSec: LEAD_IN, words });
      scenes.push({ ...scene, durationSec });
    }
    const total = scenes.reduce((t, s) => t + s.durationSec, 0);
    ctx.log('narration recorded', { voice: this.tts.name, seconds: total.toFixed(1), target: brief.targetDurationSec });
    return { voice: { scenes: voices }, script: { ...script, scenes } };
  }

  /** One scene's speech. Takes are kept by their text, so a retry doesn't pay for the same one twice. */
  private async record(scene: Scene, brief: ContentBrief, dir: string, ctx: AgentContext) {
    const { voiceId, modelId } = ctx.config.tts;
    const key = createHash('sha256').update(JSON.stringify([this.tts.name, voiceId, modelId, brief.language ?? '', scene.narration])).digest('hex').slice(0, 12);
    const base = join(dir, `${scene.id}.${key}`);
    const saved = `${base}.json`;
    if (existsSync(saved)) {
      const take = JSON.parse(await readFile(saved, 'utf8')) as { path: string; spokenSec: number; words: SpokenWord[] };
      if (existsSync(take.path)) return take;
    }
    const { path, words } = await this.tts.synth(scene.narration, base, { language: brief.language });
    const spokenSec = (await probe(path)).durationSec;
    const pauses = (await detectSilence(path, LONGEST_PAUSE)).length;
    if (!(spokenSec > 0.3) || pauses) throw new Error(`${scene.id}: the recorded narration is ${spokenSec > 0.3 ? 'partly silent' : 'empty'}`);
    if (!words) ctx.log(`${scene.id}: no word times from ${this.tts.name}, estimating them`);
    const take = { path, spokenSec, words: words ?? spreadWords(scene.narration, spokenSec) };
    await writeFile(saved, JSON.stringify(take));
    return take;
  }
}

/** Long enough for the speech and for effects that start on one of the last words; whole frames only. */
export function sceneLength(scene: Scene, spokenSec: number, words: SpokenWord[], fps: number): number {
  const shown = (scene.effects ?? []).map((e) => (startOf(e.at, words) ?? 0) + MIN_EFFECT_SECONDS);
  const seconds = Math.max(SHORTEST_SCENE, LEAD_IN + spokenSec + TAIL, ...shown);
  return Math.ceil(seconds * fps - 1e-6) / fps;
}
