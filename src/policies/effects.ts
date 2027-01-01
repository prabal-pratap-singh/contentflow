import type { Scene, SceneEffect, SpokenWord } from '../core/types.js';
import type { SceneSetting } from './sceneSettings.js';

/**
 * Things that happen in a scene besides the characters' actions. The script-writer picks from these; the
 * description is what it reads. Blender builds them in blender/effects.py: keep the names in sync (the smoke
 * test renders every effect and shape).
 */
export const EFFECTS = {
  rain: 'rain starts falling (outdoors only)',
  rainbow: 'a rainbow grows across the sky, or a small one above the characters indoors',
  'light-beam': 'a beam of light shoots in from the left and hits the object that is there; "split": true makes it leave on the right as a fan of rainbow colours',
  sparkles: 'twinkling stars around a character or object: magic, success, something clean or new',
  arrow: 'a bouncing arrow that points down at a character or object',
  'question-mark': 'a question mark pops up above a character who wonders',
  object: 'one big object ("show") grows in the air above the characters',
  picture: 'a floating card with an object ("show"), a short "label" such as a number or a name, or both',
} as const;
export type EffectName = keyof typeof EFFECTS;
export const EFFECT_NAMES = Object.keys(EFFECTS) as EffectName[];

/** What `object` and `picture` can show. */
export const SHAPES = [
  'raindrop', 'sun', 'moon', 'planet', 'star', 'heart', 'cloud', 'lightning', 'flame', 'snowflake',
  'leaf', 'egg', 'coin', 'light-bulb', 'crystal', 'magnifying-glass',
] as const;
export type ShapeName = (typeof SHAPES)[number];

export const MAX_EFFECTS = 3;
export const MAX_LABEL = 12;
const SIDES = ['left', 'center', 'right'];
const DRY: SceneSetting[] = ['underwater', 'cave', 'indoor-room', 'kitchen', 'bedroom', 'office', 'space', 'spaceship'];
/** Something has to be seen for this long, or it's over before the viewer has noticed it. */
export const MIN_EFFECT_SECONDS = 1.5;
/** Movements start slightly before the word they belong to, like people's gestures do. */
const ANTICIPATION = 0.15;

/** "Sky—they're" → ["sky", "theyre"]: what two spellings of the same words have in common. */
const plain = (text: string) => text.toLowerCase().replace(/['’]/g, '').split(/[^\p{L}\p{M}\p{N}]+/u).filter(Boolean);

/** When a word (or a few words in a row) is said, in seconds from the start of the scene. */
export function timeOf(phrase: string | undefined, words: SpokenWord[]): SpokenWord | undefined {
  const wanted = plain(phrase ?? '');
  if (!wanted.length) return undefined;
  const said = words.flatMap((w) => plain(w.text).map((text) => ({ text, start: w.start, end: w.end })));
  const i = said.findIndex((_, k) => wanted.every((w, j) => said[k + j]?.text === w));
  return i < 0 ? undefined : { text: phrase!, start: said[i].start, end: said[i + wanted.length - 1].end };
}

/** The narration without real timings, to check whether it has a word. */
const untimed = (narration: string): SpokenWord[] => narration.split(/\s+/).filter(Boolean).map((text) => ({ text, start: 0, end: 0 }));

/** When something tied to a word starts; undefined when it isn't tied to one that is said. */
export function startOf(phrase: string | undefined, words: SpokenWord[]): number | undefined {
  const word = timeOf(phrase, words);
  return word && Math.max(0, word.start - ANTICIPATION);
}

/** An effect with its times filled in, as Blender gets it. */
export interface TimedEffect extends Omit<SceneEffect, 'at' | 'until'> {
  start: number;
  end?: number;
  /** It was there before the scene began, so it doesn't appear again. */
  already?: boolean;
}

export function timedEffects(scene: Scene, words: SpokenWord[]): TimedEffect[] {
  return (scene.effects ?? []).map(({ at, until, ...effect }) => {
    const start = Math.min(startOf(at, words) ?? 0, Math.max(0, scene.durationSec - MIN_EFFECT_SECONDS));
    const last = timeOf(until, words)?.end;
    return { ...effect, start, end: last !== undefined && last >= start + MIN_EFFECT_SECONDS ? last : undefined };
  });
}

/** Returning a message asks the model to fix it. */
export function effectsProblem(scene: Omit<Scene, 'effects'> & { effects?: unknown }): string | undefined {
  if (scene.effects === undefined || scene.effects === null) return undefined;
  if (!Array.isArray(scene.effects)) return `${scene.id}: effects must be an array`;
  const effects = scene.effects as SceneEffect[];
  if (effects.length > MAX_EFFECTS) return `${scene.id}: at most ${MAX_EFFECTS} effects per scene`;
  const words = untimed(scene.narration);
  // all of them at once: the model gets one chance to correct its answer
  const problems = effects.map((e) => effectProblem(scene, e, words)).filter(Boolean);
  return problems.length ? problems.join('; ') : undefined;
}

function effectProblem(scene: Omit<Scene, 'effects'>, e: SceneEffect, words: SpokenWord[]): string | undefined {
  const where = `${scene.id}: effect "${e?.effect}"`;
  if (!EFFECT_NAMES.includes(e?.effect)) return `${where} must be one of: ${EFFECT_NAMES.join(', ')}`;
  for (const key of ['at', 'until'] as const) {
    if (e[key] && !timeOf(e[key], words)) return `${where}: "${key}" is "${e[key]}", which must be a word copied from this scene's narration`;
  }
  if (e.on && !SIDES.includes(e.on) && !scene.characters.includes(e.on)) return `${where}: "on" must be left, center, right or a character of this scene`;
  if (e.show && !SHAPES.includes(e.show)) return `${where}: "show" must be one of: ${SHAPES.join(', ')}`;
  if (e.effect === 'object' && !e.show) return `${where} needs "show"`;
  if (e.effect === 'picture' && !e.show && !e.label) return `${where} needs "show" or "label"`;
  if (e.label && e.label.length > MAX_LABEL) return `${where}: label "${e.label}" is longer than ${MAX_LABEL} characters`;
  if (e.effect === 'rain' && DRY.includes(scene.setting!)) return `${where}: it can't rain in the setting ${scene.setting}`;
  return undefined;
}
