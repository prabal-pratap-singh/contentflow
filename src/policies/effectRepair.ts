import type { Scene, SceneAction, SceneEffect } from '../core/types.js';
import { EFFECT_NAMES, MAX_EFFECTS, MAX_LABEL, NOT_IN, SHAPES, effectsProblem, timeOf, type EffectName, type ShapeName } from './effects.js';
import { actionListOf } from './shots.js';
import { isFood, withFood } from './story.js';

/**
 * A script isn't thrown away for an effect that doesn't exist or doesn't fit: it gets the nearest one that does,
 * or goes without. The model is asked to fix it first (effectsProblem); this is for when it still hasn't.
 */

/** Other words for what there is. Only the clear ones: no effect is better than a wrong one. */
const EFFECT_WORDS: Partial<Record<EffectName, string>> = {
  rain: 'drizzle downpour rainfall', snow: 'blizzard snowfall snowstorm snowing', lightning: 'thunder thunderstorm storm', leaves: 'foliage falling-leaves wind',
  fog: 'mist haze', fire: 'flame campfire bonfire burning', bubbles: 'soap-bubble', confetti: 'streamer party-popper',
  fireflies: 'glow-worm firefly', 'shooting-star': 'falling-star comet', rainbow: 'color-arc colour-arc',
  'light-beam': 'laser beam spotlight flashlight searchlight', sparkles: 'glitter sparkle twinkle shimmer', arrow: 'pointer',
  explosion: 'blast bomb boom detonation shock-wave', fireworks: 'firecracker', volcano: 'eruption lava', meteor: 'asteroid meteorite meteor-shower',
  earthquake: 'quake tremor', tornado: 'hurricane cyclone twister whirlwind', aurora: 'northern-light polar-light',
  'sun-rays': 'sunlight sunbeam sunshine sun-beam god-ray', 'giant-sun': 'big-sun huge-sun sunset setting-sun',
  portal: 'wormhole vortex teleport time-machine', electricity: 'spark electric-shock shock electric-arc',
  'smoke-puff': 'smoke poof smoke-cloud', splash: 'water-splash puddle', 'sound-waves': 'echo sound soundwave sound-ring',
  'question-mark': 'confusion',
};
const SHAPE_WORDS: Partial<Record<ShapeName, string>> = {
  raindrop: 'water-drop droplet drop teardrop', planet: 'earth globe world', star: 'gold-star', heart: 'love', lightning: 'bolt thunderbolt', flame: 'fire',
  leaf: 'leaves', coin: 'money gold cash dollar', 'light-bulb': 'bulb lamp idea', crystal: 'gem diamond jewel ruby', 'magnifying-glass': 'magnifier loupe',
  atom: 'molecule', dna: 'gene helix double-helix', clock: 'watch time timer stopwatch', rocket: 'spaceship rocketship spacecraft', trophy: 'award prize medal cup',
  'music-note': 'note music melody', snowflake: 'ice-crystal', 'dinosaur-footprint': 'footprint dino-footprint dinosaur-track fossil-footprint',
  steak: 'meat beef t-bone raw-meat red-meat', 'chicken-leg': 'drumstick chicken roast-chicken', milk: 'glass-of-milk', bread: 'toast loaf slice-of-bread', apple: 'fruit',
  carrot: 'vegetable', broccoli: 'veggie', beans: 'bean bowl-of-beans lentil legume', 'frying-pan': 'pan skillet', meal: 'plate dinner dish food lunch plate-of-food',
};

/** "Heavy Rain" → "heavy-rain" */
const tidy = (name: unknown) => String(name ?? '').toLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, '-').replace(/^-|-$/g, '');
/** The same for "snow-storm" and "snowstorm", "firework" and "fireworks". */
const squash = (name: string) => name.replace(/-/g, '').replace(/s$/, '');

/** The name that is meant: itself in another spelling, another word for it, or what its last word says ("heavy rain"). */
function nearest<T extends string>(asked: unknown, names: readonly T[], words: Partial<Record<T, string>>): T | undefined {
  const name = tidy(asked);
  const find = (x: string) => {
    const wanted = squash(x);
    return wanted ? names.find((n) => squash(n) === wanted) ?? names.find((n) => words[n]?.split(' ').some((w) => squash(w) === wanted)) : undefined;
  };
  return find(name) ?? find(name.split('-').at(-1)!);
}
const known = (asked: unknown, names: readonly string[]) => names.some((n) => squash(n) === squash(tidy(asked)));

/** Something a script asked for that doesn't exist. */
export interface Wish {
  kind: 'effect' | 'object';
  name: string;
  /** What is shown instead. Missing → nothing. */
  instead?: string;
}

/** Whether it has been made in the meantime. */
export const exists = (w: Wish) => known(w.name, w.kind === 'effect' ? EFFECT_NAMES : SHAPES);

/** An effect that exists for one that doesn't; a name that is an object becomes that object. */
function effectFor(asked: unknown, show: unknown): Pick<SceneEffect, 'effect' | 'show'> | undefined {
  const shape = () => nearest(show, SHAPES, SHAPE_WORDS);
  const effect = nearest(asked, EFFECT_NAMES, EFFECT_WORDS);
  if (effect) return { effect, show: shape() };
  const object = nearest(asked, SHAPES, SHAPE_WORDS);
  if (object) return { effect: /s$/.test(tidy(asked)) && !known(asked, ['dna', 'cloud']) ? 'shower' : 'object', show: object };
  return undefined;
}

const describe = (e?: Pick<SceneEffect, 'effect' | 'show'>) => e && (e.effect === 'object' || e.effect === 'shower' ? `${e.effect} ${e.show}` : e.effect);

/** Everything in a script that doesn't exist, whatever becomes of it. */
export function wishesIn(scenes: Scene[] | undefined): Wish[] {
  const out = new Map<string, Wish>();
  const add = (kind: Wish['kind'], asked: unknown, instead?: string) => {
    const name = tidy(asked).slice(0, 40);
    if (name) out.set(`${kind} ${name}`, { kind, name, instead });
  };
  for (const scene of Array.isArray(scenes) ? scenes : []) {
    for (const e of Array.isArray(scene?.effects) ? scene.effects : []) {
      if (e?.effect && !known(e.effect, EFFECT_NAMES)) add('effect', e.effect, describe(effectFor(e.effect, e.show)));
      if (e?.show && !known(e.show, SHAPES)) add('object', e.show, nearest(e.show, SHAPES, SHAPE_WORDS));
    }
    for (const a of Object.values(scene?.actions ?? {}).flat() as SceneAction[]) {
      if (typeof a === 'object' && a?.show && !known(a.show, SHAPES)) add('object', a.show, nearest(a.show, SHAPES, SHAPE_WORDS));
    }
  }
  return [...out.values()];
}

/** The same scene with only effects that can be shown. `changes` says what was done. */
export function repairEffects(scene: Scene): { scene: Scene; changes: string[] } {
  const changes: string[] = [];
  const effects: SceneEffect[] = [];
  const sun = Array.isArray(scene.effects) && scene.effects.some((e) => effectFor(e?.effect, e?.show)?.effect === 'giant-sun');
  if (sun && scene.timeOfDay !== 'sunset' && !NOT_IN['giant-sun']!.includes(scene.setting!)) {
    changes.push(`${scene.id}: sunset instead of ${scene.timeOfDay ?? 'day'}, for the giant-sun`);
    scene = { ...scene, timeOfDay: 'sunset' };
  }
  const words = scene.narration.split(/\s+/).filter(Boolean).map((text) => ({ text, start: 0, end: 0 }));
  if (scene.effects && !Array.isArray(scene.effects)) changes.push(`${scene.id}: left out its effects (not a list)`);
  for (const asked of Array.isArray(scene.effects) ? scene.effects : []) {
    if (!effectsProblem({ ...scene, effects: [asked] })) {
      effects.push(asked);
      continue;
    }
    const was = [asked?.effect, asked?.show].filter(Boolean).join(' ') || 'an effect without a name';
    const found = effectFor(asked?.effect, asked?.show);
    const drop = (why: string) => changes.push(`${scene.id}: left out ${was} (${why})`);
    if (!found) {
      drop('there is no such effect');
      continue;
    }
    const e: SceneEffect = { ...asked, ...found };
    if (!e.show) delete e.show;
    for (const key of ['at', 'until'] as const) if (e[key] && !timeOf(String(e[key]), words)) delete e[key];
    if (e.on && !['left', 'center', 'right', ...scene.characters].includes(e.on)) delete e.on;
    if (e.label && String(e.label).length > MAX_LABEL) delete e.label;
    const problem = effectsProblem({ ...scene, effects: [e] });
    if (problem) drop(scene.setting && NOT_IN[e.effect]?.includes(scene.setting) ? `it can't be in the setting ${scene.setting}` : asked?.show && !found.show ? 'there is no such object' : 'it is incomplete');
    else {
      effects.push(e);
      changes.push(`${scene.id}: ${was} → ${describe(e)}`);
    }
  }
  // what was swapped may now be there twice
  const different = effects.filter((e, i) => effects.findIndex((x) => JSON.stringify([x.effect, x.show, x.label, x.on]) === JSON.stringify([e.effect, e.show, e.label, e.on])) === i);
  if (different.length > MAX_EFFECTS) changes.push(`${scene.id}: only the first ${MAX_EFFECTS} effects`);

  const actions = { ...scene.actions };
  for (const c of Object.keys(actions)) {
    const list = actionListOf(scene, c);
    if (!list.some((a) => (/^give/.test(a.do) && !(SHAPES as readonly string[]).includes(a.show ?? '')) || (withFood(a.do) && a.show && !isFood(a.show)))) continue;
    actions[c] = list.map((a) => {
      if (withFood(a.do) && a.show && !isFood(a.show)) {
        const show = nearest(a.show, SHAPES, SHAPE_WORDS);
        const { show: asked, ...rest } = a; // without it, it gets what the narration is about (servingOf)
        changes.push(`${scene.id}: ${c} ${a.do}: ${isFood(show) ? show : 'something else'} instead of ${asked}`);
        return isFood(show) ? { ...rest, show } : rest;
      }
      if (!/^give/.test(a.do) || (SHAPES as readonly string[]).includes(a.show ?? '')) return a;
      const show = nearest(a.show, SHAPES, SHAPE_WORDS);
      changes.push(`${scene.id}: ${c} ${show ? `gives ${show} instead of ${a.show}` : `talks instead of giving ${a.show ?? 'nothing'}`}`);
      return show ? { ...a, show } : { do: 'talk', ...(a.at && { at: a.at }), ...(a.to && { to: a.to }) };
    });
  }
  return { scene: changes.length ? { ...scene, effects: different.slice(0, MAX_EFFECTS), ...(scene.actions && { actions }) } : scene, changes };
}
