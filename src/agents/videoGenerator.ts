import { join } from 'node:path';
import { NonRetryableError, type Agent, type AgentContext } from '../core/agent.js';
import type { CastingPlan, ContentBrief, RenderedScene, Scene, Script, SpokenWord, VideoArtifact, VoiceArtifact } from '../core/types.js';
import { concatVideos, probe, type ProbeInfo } from '../services/ffmpeg.js';
import type { SceneActor, SceneRenderer, SceneSpec } from '../services/renderers/renderer.js';
import { SCENE_SETTINGS } from '../policies/sceneSettings.js';
import { EFFECTS, timedEffects, type TimedEffect } from '../policies/effects.js';
import { stage, type StagedScene } from '../policies/continuity.js';
import { moodOf } from '../policies/moods.js';
import { servingOf } from '../policies/story.js';
import { startsOf } from '../policies/shots.js';
import { VIDEO_STYLES } from '../policies/videoStyles.js';

/** Seconds. */
const LONGEST_WIDE = 5;

interface Input {
  brief: ContentBrief;
  script: Script;
  previous?: VideoArtifact;
  /** Chosen by the Model Director in the CASTING step; kept on re-renders so characters stay consistent. */
  casting: CastingPlan;
  /** The recorded narration: actions and effects start on its words. */
  voice: VoiceArtifact;
  /** From QA: only re-render these scenes, keep the rest. */
  rerenderScenes?: string[];
}

interface Output {
  video: VideoArtifact;
}

async function mapLimit<T, R>(items: T[], limit: number, fn: (t: T) => Promise<R>): Promise<R[]> {
  const out: R[] = new Array(items.length);
  let i = 0;
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (i < items.length) {
      const idx = i++;
      out[idx] = await fn(items[idx]);
    }
  }));
  return out;
}

/**
 * Turns an approved script into a silent master video.
 * Uses the cast chosen in the CASTING step, then renders
 * each scene with the best available renderer, falling back down the chain.
 */
export class VideoGeneratorAgent implements Agent<Input, Output> {
  readonly name = 'video-generator';
  readonly description = 'Renders every scene in 3D using models from the Model Director and stitches the master video.';

  constructor(private renderers: SceneRenderer[]) {}

  async run(input: Input, ctx: AgentContext): Promise<Output> {
    const { script, casting, voice } = input;
    const wordsOf = (sceneId: string) => voice.scenes.find((v) => v.sceneId === sceneId)?.words ?? [];

    const cacheDir = join(ctx.config.dataDir, 'model-cache');
    const modelPaths = new Map<string, string>();
    for (const c of casting.cast) {
      const asset = await ctx.models.get(c.assetId);
      if (!asset) throw new NonRetryableError(`model ${c.assetId} missing from library`);
      modelPaths.set(c.character, await ctx.models.localPath(asset, cacheDir));
    }

    const staged = stage(script);
    const renderers = await this.availableRenderers(ctx);
    ctx.log(`renderers: ${renderers.map((r) => r.name).join(' → ')}`);

    const { fps, masterSize, masterWidth } = ctx.config.render;
    const redo = new Set(input.rerenderScenes ?? []);
    const prev = new Map((input.previous?.scenes ?? []).map((s) => [s.sceneId, s]));

    const scenes = await mapLimit(script.scenes, 2, async (scene): Promise<RenderedScene> => {
      const kept = prev.get(scene.id);
      const spec = { ...this.sceneSpec(scene, staged.get(scene.id)!, script, casting, wordsOf(scene.id), modelPaths, fps, masterSize), width: masterWidth };
      if (kept && !redo.has(scene.id) && input.rerenderScenes) {
        // clips of another size (the settings changed since) can't be joined with the new ones
        const old = await probe(kept.path).catch(() => undefined);
        if (old?.width === masterWidth && old.height === masterSize) return kept;
      }
      const out = join(ctx.workdir, 'scenes', `${scene.id}.${Date.now().toString(36)}.mp4`);
      let lastErr: unknown;
      // On QA re-render, skip the renderer that produced the bad take if there's an alternative.
      const chain = kept && renderers.length > 1 ? [...renderers.filter((r) => r.name !== kept.renderer), ...renderers.filter((r) => r.name === kept.renderer)] : renderers;
      for (const r of chain) {
        try {
          await r.render(spec, out);
        } catch (e) {
          lastErr = e;
          ctx.log(`${scene.id}: ${r.name} failed, trying next`, { error: String(e).slice(0, 300) });
          continue;
        }
        // Probing is not part of rendering: a broken output file falls back to the next
        // renderer, but a missing ffprobe (NonRetryableError) stops the job at once.
        let info: ProbeInfo;
        try {
          info = await probe(out);
        } catch (e) {
          if (e instanceof NonRetryableError) throw e;
          lastErr = e;
          ctx.log(`${scene.id}: ${r.name} output is unreadable, trying next`, { error: String(e).slice(0, 300) });
          continue;
        }
        ctx.log(`${scene.id} rendered`, { renderer: r.name, seconds: info.durationSec.toFixed(2) });
        return { sceneId: scene.id, path: out, durationSec: info.durationSec, renderer: r.name };
      }
      throw new Error(`all renderers failed for ${scene.id}: ${lastErr}`);
    });

    const master = join(ctx.workdir, 'master_silent.mp4');
    await concatVideos(scenes.map((s) => s.path), master, join(ctx.workdir, 'concat.txt'));
    const info = await probe(master);
    return {
      video: { path: master, width: info.width, height: info.height, fps, durationSec: info.durationSec, scenes },
    };
  }

  private async availableRenderers(ctx: AgentContext) {
    const ok: SceneRenderer[] = [];
    for (const r of this.renderers) {
      // dry runs use only the mock, live runs never do
      if ((r.name === 'mock') !== ctx.config.dryRun) continue;
      if (await r.available()) ok.push(r);
    }
    const pref = ctx.config.render.preferred;
    ok.sort((a, b) => (a.name === pref ? -1 : b.name === pref ? 1 : 0));
    if (!ok.length) throw new NonRetryableError('no renderer available: install Blender (BLENDER_BIN) or configure AI_VIDEO_*');
    return ok;
  }

  private sceneSpec(scene: Scene, staged: StagedScene, script: Script, casting: CastingPlan, words: SpokenWord[], models: Map<string, string>, fps: number, size: number): SceneSpec {
    const { order, shots } = staged;
    const n = order.length;
    // Keep actors inside the centre 9:16 band (|x| ≤ 0.5) so platform crops never cut them.
    const actors: SceneActor[] = order.map((name, i) => ({
      name,
      modelPath: models.get(name)!,
      size: casting.cast.find((c) => c.character === name)?.size,
      actions: staged.actions[name].map((a) => a.do),
      starts: startsOf(staged.actions[name], words),
      targets: staged.actions[name].map((a) => a.to ?? null),
      shows: staged.actions[name].map((a) => servingOf(a, scene) ?? null),
      mood: moodOf(scene.moods?.[name]),
      enter: staged.enter[name],
      position: { x: n === 1 ? 0 : -0.35 + (0.7 * i) / (n - 1), z: 0.5 },
    }));
    const does = (c: string) => staged.actions[c].map((a) => `${a.do}${a.show ? ` a ${a.show}` : ''}${a.to ? ` to ${a.to}` : ''}`).join(', then ');
    const who = order
      .map((c) => `${c} (${script.characters.find((x) => x.name === c)?.description ?? c}) doing "${does(c)}"`)
      .join(', ');
    const filmed = shots.map((s) => `${s.view}${s.on ? ` of ${s.on}` : ''} (${s.move ?? 'static'})`).join(', then ');
    const effects = [
      ...staged.lasting.map(({ effect, on }) => ({ effect, on, start: 0, already: true })),
      ...timedEffects(scene, words),
    ] as TimedEffect[];
    const happens = effects.map((e) => [EFFECTS[e.effect], e.show, e.label].filter(Boolean).join(', ')).join('; ');
    const setting = scene.setting ?? 'meadow';
    const timeOfDay = scene.timeOfDay ?? 'day';
    const where = `${SCENE_SETTINGS[setting] ?? setting} (${timeOfDay}); ${casting.environment.description}`;
    return {
      sceneId: scene.id, style: casting.style, durationSec: scene.durationSec, fps, size, actors,
      environment: casting.environment.description, setting, place: staged.place, timeOfDay,
      camera: scene.camera ?? 'static', shots, longestWide: LONGEST_WIDE, effects, words, onScreenText: scene.onScreenText,
      prompt: `3D animation: ${VIDEO_STYLES[casting.style].look}. ${scene.visual}. Characters: ${who}. Setting: ${where}. ${happens ? `Effects: ${happens}. ` : ''}Camera: ${filmed}. Keep subjects centred. No text, no logos.`,
    };
  }
}
