import type { Scene, SceneEffect, SpokenWord } from '../core/types.js';
import type { SceneSetting } from './sceneSettings.js';

/**
 * Things that happen in a scene besides the characters' actions. The script-writer picks from these; the
 * description is what it reads. Blender builds them in blender/effects.py: keep the names in sync (the smoke
 * test renders every effect and shape), and NOT_IN with the ones in blender/weather.py and blender/events.py.
 */
export const EFFECTS = {
  rain: 'rain starts falling, with drops that splash on the ground, and the sky turns grey (outdoors only)',
  snow: 'snow falls and the light gets wintery (outdoors only)',
  lightning: 'the sky darkens and lightning strikes again and again, lighting up the whole scene; goes well with rain (outdoors only)',
  leaves: 'wind blows colourful leaves through the scene: autumn, a storm, change (outdoors only)',
  fog: 'mist creeps over the ground: morning, mystery, something spooky (not in rooms)',
  fire: 'a camp fire burns on the ground between the characters, with sparks and smoke, and lights them up (outdoors or in a cave)',
  bubbles: 'bubbles rise through the scene: soap, water, breathing, gas',
  confetti: 'confetti shoots up from both sides and flutters down: a party, a record, success',
  fireflies: 'fireflies glow in the air; for scenes at night',
  'shooting-star': 'a shooting star crosses the sky; for scenes at night (outdoors only)',
  explosion: 'something blows up behind the characters: a ball of fire, sparks, flying stones and black smoke, and the camera shakes (outdoors only)',
  fireworks: 'rockets burst into colourful stars in the sky: a celebration; best at night (outdoors only)',
  volcano: 'a volcano rises on the horizon and erupts with lava and ash (outdoors, not in a city)',
  meteor: 'a burning meteor falls from the sky and hits the ground on the horizon: space, dinosaurs, danger (outdoors only)',
  earthquake: 'the ground shakes, stones jump and dust rises; ends by itself',
  tornado: 'a tornado whirls across the land and the sky turns dark (outdoors only)',
  aurora: 'northern lights wave over the sky; for scenes at night (outdoors only)',
  'sun-rays': 'beams of sunlight with floating dust fall in from above: morning, hope, calm, a holy or quiet place',
  'giant-sun': 'a huge glowing sun fills the sky behind the characters, which turns purple and orange, for the whole scene: epic, hope, a big decision, an ending. Needs timeOfDay sunset and an open place; most dramatic on the cliff',
  portal: 'a round door of swirling blue light opens: magic, time travel, another world',
  electricity: 'electric arcs jump around a character or the object that is there: energy, a shock, a machine',
  'smoke-puff': 'poof: a cloud of white smoke and stars around a character or object: magic, a surprise, something changes',
  splash: 'water splashes up around the feet of a character, with a puddle: jumping into water, rain, something falls in',
  'sound-waves': 'rings of sound come out of a character or object: speaking, music, noise, a signal',
  shower: 'many small ones of an object ("show") fall from above, or float up (hearts, stars, music notes): raining coins for money, rising hearts for love',
  rainbow: 'a rainbow grows across the sky, or a small one above the characters indoors',
  'light-beam': 'a beam of light with dust in it shoots in from the left and hits the object that is there, or the character in "on"; "split": true makes it leave on the right as a fan of rainbow colours',
  sparkles: 'twinkling points of light around a character or object: magic, success, something clean or new',
  arrow: 'a bouncing arrow that points down at a character or object',
  'question-mark': 'a question mark pops up above a character who wonders',
  object: 'one big object ("show") grows in the air above the characters',
  picture: 'a floating card with an object ("show"), a short "label" such as a number or a name, or both; the object has to show what the label says',
} as const;
export type EffectName = keyof typeof EFFECTS;
export const EFFECT_NAMES = Object.keys(EFFECTS) as EffectName[];

/** What `object` and `picture` can show. They move by themselves: a heart beats, the earth turns, a bulb lights up, a clock runs. */
export const SHAPES = [
  'raindrop', 'sun', 'moon', 'planet', 'star', 'heart', 'cloud', 'lightning', 'flame', 'snowflake',
  'leaf', 'egg', 'coin', 'light-bulb', 'crystal', 'magnifying-glass',
  'atom', 'dna', 'clock', 'rocket', 'battery', 'magnet', 'trophy', 'music-note', 'dinosaur-footprint',
  'steak', 'chicken-leg', 'cheese', 'milk', 'bread', 'apple', 'carrot', 'broccoli', 'beans', 'frying-pan', 'meal',
] as const;
/** Those of them that can be eaten (blender/food.py); `meal` is a plate with steak, potatoes and vegetables. */
export const FOODS = ['steak', 'chicken-leg', 'cheese', 'milk', 'bread', 'apple', 'carrot', 'broccoli', 'beans', 'frying-pan', 'meal'] as const;
export type FoodName = (typeof FOODS)[number];
/** These are eaten with a fork at a table, the others out of the hand (blender/tables.py). */
export const FROM_PLATE = ['meal', 'steak', 'beans', 'broccoli'] as const;
export type ShapeName = (typeof SHAPES)[number];

export const MAX_EFFECTS = 3;
export const MAX_LABEL = 12;
const SIDES = ['left', 'center', 'right'];
const ROOMS: SceneSetting[] = ['indoor-room', 'kitchen', 'bedroom', 'office'];
const ROOFED: SceneSetting[] = ['underwater', 'cave', ...ROOMS, 'space', 'spaceship'];
/** Where an effect can't be: there is a roof, or water. */
export const NOT_IN: Partial<Record<EffectName, SceneSetting[]>> = {
  rain: ROOFED, snow: ROOFED, lightning: ROOFED, leaves: ROOFED, 'shooting-star': ROOFED,
  fire: ROOFED.filter((s) => s !== 'cave'), fog: ROOMS, fireflies: ['underwater'],
  explosion: ROOFED, fireworks: ROOFED, meteor: [...ROOFED, 'cliff'], tornado: [...ROOFED, 'cliff'], aurora: ROOFED, volcano: [...ROOFED, 'city-street', 'cliff'],
  'giant-sun': [...ROOFED, 'forest', 'city-street', 'farm', 'alien-planet'],
  earthquake: ['underwater', 'space', 'spaceship'], splash: ['underwater', 'space'], 'sun-rays': ['space'],
};
/** Once they're there they stay while the place doesn't change (continuity.ts). */
export const LASTING: EffectName[] = ['rain', 'rainbow', 'snow', 'leaves', 'fog', 'fire', 'fireflies', 'volcano', 'tornado', 'aurora', 'sun-rays', 'giant-sun', 'portal'];
/** Something has to be seen for this long, or it's over before the viewer has noticed it. */
export const MIN_EFFECT_SECONDS = 1.5;
/** These take longer: confetti is still on its way up after 1.5 s. They rather start a bit before their word. */
const MIN_SECONDS: Partial<Record<EffectName, number>> = { confetti: 3, fireworks: 2.5 };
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
    const start = Math.min(startOf(at, words) ?? 0, Math.max(0, scene.durationSec - (MIN_SECONDS[effect.effect] ?? MIN_EFFECT_SECONDS)));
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
  if ((e.effect === 'object' || e.effect === 'shower') && !e.show) return `${where} needs "show"`;
  if (e.effect === 'picture' && !e.show && !e.label) return `${where} needs "show" or "label"`;
  if (e.label && e.label.length > MAX_LABEL) return `${where}: label "${e.label}" is longer than ${MAX_LABEL} characters`;
  if (scene.setting && NOT_IN[e.effect]?.includes(scene.setting)) return `${where}: there can't be ${e.effect} in the setting ${scene.setting}`;
  if (e.effect === 'giant-sun' && scene.timeOfDay !== 'sunset') return `${where} needs "timeOfDay": "sunset"`;
  return undefined;
}
