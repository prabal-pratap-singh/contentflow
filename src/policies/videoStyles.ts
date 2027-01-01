// A style is the look of a whole video: its people, its animals and its surroundings.
// What a character IS (a person, a dog, a fish) is not a style; see BODIES.
// The surroundings of each style are built in blender/sets.py, its generated characters in
// blender/make_character.py.

import type { ModelGroup, RealSize, VideoStyle } from '../core/types.js';

export const DEFAULT_STYLE: VideoStyle = 'cartoon';

interface StyleInfo {
  /** For the LLM and AI video prompts. */
  look: string;
  /** Folders of assets/models whose models have this look. Others are never cast, so the look stays whole. */
  models: ModelGroup[];
}

export const VIDEO_STYLES: Record<VideoStyle, StyleInfo> = {
  cartoon: {
    look: 'stylised low-poly cartoon people and animals in a soft, colourful cartoon world',
    models: ['animal', 'human'],
  },
  roblox: {
    look: 'toy-like world of smooth, bright plastic blocks with studs; people and animals are built from simple rounded blocks',
    models: ['roblox', 'blocky'],
  },
  minecraft: {
    look: 'voxel world made of cubes; people, animals, plants and furniture are all built from cubes',
    models: ['minecraft', 'blocky'],
  },
};

export const STYLE_NAMES = Object.keys(VIDEO_STYLES) as VideoStyle[];

/** Body shapes the character generator can build, with what each is for. */
export const BODIES = {
  person: 'people, robots, aliens and anything else that stands upright on two legs',
  quadruped: 'four-legged animals: dog, cow, lion, elephant, rabbit',
  bird: 'birds, and two-legged dinosaurs',
  fish: 'fish, sharks, whales, dolphins',
  snake: 'snakes, worms, eels',
  bug: 'spiders, insects, crabs',
  octopus: 'octopus, squid, jellyfish',
} as const;
export type Body = keyof typeof BODIES;
export const BODY_NAMES = Object.keys(BODIES) as Body[];

/** Bodies measured by their length; the others by their height. */
const LONG_BODIES: Body[] = ['fish', 'snake', 'bug', 'octopus'];

/**
 * The real size of a character. `metres` is the LLM's answer, which knows that this one is a baby or a
 * giant; for a model whose usual size is known, it can't be far off that.
 */
export function realSize(metres: number, body: Body, usual?: RealSize): RealSize {
  if (!usual) return LONG_BODIES.includes(body) ? { length: metres } : { height: metres };
  const [[dimension, typical]] = Object.entries(usual) as ['height' | 'length', number][];
  return { [dimension]: Math.min(typical * 2.5, Math.max(typical * 0.4, metres)) } as RealSize;
}

/** Checks a style someone typed. */
export function parseStyle(value: string | undefined): VideoStyle {
  if (value === undefined) return DEFAULT_STYLE;
  const style = value.toLowerCase().trim();
  if (STYLE_NAMES.includes(style as VideoStyle)) return style as VideoStyle;
  const hint = style === 'animal' || style === 'human'
    ? `"${style}" is a kind of character, not a style: every style can have both people and animals. Leave --style out, or use`
    : `unknown --style "${value === 'true' ? '' : value}". Use`;
  throw new Error(`${hint} one of: ${STYLE_NAMES.join(', ')}`);
}

/** The style of a saved job. Older jobs could have "animal" or "human", which looked like cartoon. */
export function savedStyle(value: unknown): VideoStyle {
  return STYLE_NAMES.includes(value as VideoStyle) ? (value as VideoStyle) : DEFAULT_STYLE;
}
