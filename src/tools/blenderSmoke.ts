/**
 * Blender smoke test: renders a short clip for every set in every video style, with people and animals,
 * then saves a contact sheet (one still per case) and a timing report.
 *
 *   npm run blender:smoke                        quick check of every cartoon set and a few of the
 *                                                other styles: 640px high, 1 second
 *   npm run blender:smoke -- --style roblox      every set in one style (cartoon, roblox, minecraft)
 *   npm run blender:smoke -- --timing            full-size timing: seconds per frame and the
 *                                                estimated render time of a 45 s video vs the budget
 *   npm run blender:smoke -- --only sky,beach    run only the cases whose name is listed
 *
 * Output: data/smoke/<timestamp>/  (contact.png, report.md, report.json, one folder per case)
 * Run it after every change to the Blender scripts.
 */
import { existsSync } from 'node:fs';
import { mkdir, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { config } from '../config.js';
import type { RealSize, Shot, VideoStyle, SpokenWord } from '../core/types.js';
import { BODY_NAMES, parseStyle, type Body } from '../policies/videoStyles.js';
import { SHAPES, type TimedEffect } from '../policies/effects.js';
import { SETTING_NAMES, type SceneSetting, type TimeOfDay } from '../policies/sceneSettings.js';
import { ffmpeg, hasBinary, hasFilter, run } from '../services/ffmpeg.js';
import type { SceneActor, SceneSpec } from '../services/renderers/renderer.js';

/** One character per body shape. */
const CHARACTERS: Record<Body, { kind: string; description: string; size: RealSize; colors: string[] }> = {
  person: { kind: 'teen-girl', size: { height: 1.65 }, description: 'a science-club student in a yellow hoodie', colors: ['#e9c46a', '#264653', '#5a3a22'] },
  quadruped: { kind: 'fox', size: { height: 0.6 }, description: 'a curious fox', colors: ['#f47128', '#ffffff', '#3a2a20'] },
  bird: { kind: 'owl', size: { height: 0.4 }, description: 'a wise owl', colors: ['#8a5a34', '#e8cfa6', '#5b3a20'] },
  fish: { kind: 'clownfish', size: { length: 0.11 }, description: 'a cheerful clownfish', colors: ['#ff7a1a', '#ffffff', '#2b2b2b'] },
  snake: { kind: 'snake', size: { length: 1.5 }, description: 'a green snake', colors: ['#5aa845', '#e6d84a'] },
  bug: { kind: 'spider', size: { length: 0.05 }, description: 'a friendly spider', colors: ['#4a3a52', '#c0392b', '#2b2230'] },
  octopus: { kind: 'octopus', size: { length: 0.6 }, description: 'an orange octopus', colors: ['#ff8a3c', '#ffc48a'] },
};

/** Characters from the model library, for what the made ones can't do: the archer needs fingers, and the dinosaurs' skeletons have a size of their own. */
const FROM_LIBRARY = {
  archer: { file: 'human/medieval-woman.glb', size: { height: 1.7 } },
  eagle: { file: 'animal/eagle.glb', size: { height: 0.9 } },
  apatosaurus: { file: 'animal/apatosaurus.glb', size: { height: 7 } },
  't-rex': { file: 'animal/t-rex.glb', size: { height: 4.8 } },
} satisfies Record<string, { file: string; size: RealSize }>;
type Member = Body | keyof typeof FROM_LIBRARY;
const sizeOf = (m: Member): RealSize => (m in FROM_LIBRARY ? FROM_LIBRARY[m as keyof typeof FROM_LIBRARY] : CHARACTERS[m as Body]).size;

interface Case {
  name: string;
  style: VideoStyle;
  setting: SceneSetting;
  timeOfDay: TimeOfDay;
  /** Who is in it, from left to right. */
  cast: Member[];
  /** Several actions and shots, in a clip long enough to show them all. */
  story?: { seconds: number; /** Fewer frames for a case that only has to show what things look like. */ fps?: number; actions: string[][]; starts?: (number | null)[][]; targets?: (string | null)[][]; shows?: (string | null)[][]; enter?: SceneActor['enter'][]; moods?: SceneActor['mood'][]; longestWide?: number; shots: Shot[]; effects?: TimedEffect[]; words?: SpokenWord[] };
}

const PAIR: Body[] = ['person', 'quadruped'];

/** Actions that follow each other, filmed in several shots. */
const STORIES: Case[] = [
  {
    name: 'story-walk-talk', style: 'cartoon', setting: 'park', timeOfDay: 'day', cast: PAIR,
    story: { seconds: 6, actions: [['walk', 'look-around', 'talk'], ['idle', 'walk']], shots: [{ view: 'wide', move: 'push-in' }, { view: 'medium', on: 'A' }, { view: 'close-up', on: 'B', move: 'orbit' }] },
  },
  {
    name: 'story-sit', style: 'cartoon', setting: 'kitchen', timeOfDay: 'day', cast: ['person'],
    story: { seconds: 6, actions: [['walk', 'sit', 'sit-talk']], shots: [{ view: 'wide' }, { view: 'close-up', on: 'A', move: 'push-in' }] },
  },
  {
    name: 'story-underwater', style: 'cartoon', setting: 'underwater', timeOfDay: 'day', cast: ['octopus', 'fish'],
    story: { seconds: 5, actions: [['talk', 'wave'], ['swim', 'jump']], shots: [{ view: 'wide', move: 'pan-right' }, { view: 'close-up', on: 'A' }, { view: 'medium', on: 'B' }] },
  },
  {
    name: 'story-blocky', style: 'roblox', setting: 'meadow', timeOfDay: 'day', cast: PAIR,
    story: { seconds: 6, actions: [['run', 'jump', 'dance'], ['run', 'idle']], shots: [{ view: 'wide', move: 'pan-left' }, { view: 'medium', on: 'B' }, { view: 'close-up', on: 'A' }] },
  },
];

/** Characters that do something with each other, come in and leave. */
const TOGETHER: Case[] = [
  {
    name: 'together-give', style: 'cartoon', setting: 'park', timeOfDay: 'day', cast: ['person', 'person'],
    story: {
      seconds: 8, fps: 15, actions: [['walk', 'talk', 'give'], ['idle']], targets: [['B', 'B', 'B']], shows: [[null, null, 'heart']], enter: ['left', 'here'], shots: [{ view: 'wide' }],
    },
  },
  {
    name: 'together-point', style: 'cartoon', setting: 'meadow', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 8, fps: 15, actions: [['talk', 'point', 'walk'], ['idle']], targets: [['B', 'effect', 'right']], starts: [[null, 2.5, 5.5]], shots: [{ view: 'wide' }],
      effects: [{ effect: 'object', show: 'sun', on: 'right', start: 2.5 }],
    },
  },
  {
    name: 'together-blocky', style: 'minecraft', setting: 'farm', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 7, fps: 15, actions: [['give', 'point'], ['idle', 'walk']], targets: [['B', 'B'], [null, 'left']], starts: [[], [null, 5]], shows: [['leaf', null]], enter: ['here', 'here'], shots: [{ view: 'wide' }],
    },
  },
  {
    name: 'together-underwater', style: 'cartoon', setting: 'underwater', timeOfDay: 'day', cast: ['octopus', 'fish'],
    story: { seconds: 6, fps: 15, actions: [['talk'], ['swim', 'idle', 'swim']], targets: [['B'], ['A', null, 'right']], enter: ['here', 'right'], shots: [{ view: 'wide' }] },
  },
];

/** The bow: a person with fingers to both sides, a cube person, and the eagle's own movements. */
const WITH_BOW: Case[] = [
  {
    name: 'bow-eagle', style: 'cartoon', setting: 'desert', timeOfDay: 'sunset', cast: ['archer', 'eagle'],
    story: { seconds: 9, fps: 15, actions: [['walk', 'shoot'], ['idle', 'look-around']], targets: [[null, 'B']], shots: [{ view: 'wide' }] },
  },
  {
    name: 'bow-left', style: 'cartoon', setting: 'forest', timeOfDay: 'day', cast: ['eagle', 'archer'],
    story: { seconds: 9.4, fps: 15, actions: [['idle', 'flap'], ['shoot']], targets: [[], ['A']], shots: [{ view: 'wide' }, { view: 'medium', on: 'B' }] },
  },
  {
    name: 'bow-away', style: 'cartoon', setting: 'meadow', timeOfDay: 'day', cast: ['archer', 'eagle'],
    story: { seconds: 7, fps: 15, actions: [['shoot', 'talk'], ['fly']], targets: [['right', null]], shots: [{ view: 'wide' }] },
  },
  {
    name: 'bow-blocky', style: 'minecraft', setting: 'farm', timeOfDay: 'day', cast: ['person', 'quadruped'],
    story: { seconds: 5, fps: 15, actions: [['shoot'], ['idle']], targets: [['B']], shots: [{ view: 'wide' }] },
  },
];

/** Much bigger than the stage: they stand behind it at their real size, and have to keep it when they walk. */
const WITH_GIANTS: Case[] = [
  {
    name: 'giant-arrives', style: 'cartoon', setting: 'meadow', timeOfDay: 'day', cast: ['person', 'apatosaurus'],
    story: {
      seconds: 8, fps: 12, actions: [['idle', 'point', 'talk'], ['walk', 'idle']], targets: [[null, 'B', null]], enter: ['here', 'right'],
      shots: [{ view: 'wide' }, { view: 'close-up', on: 'B' }, { view: 'medium', on: 'A' }], effects: [{ effect: 'arrow', on: 'B', start: 1.5 }],
    },
  },
  {
    name: 'giant-leaves', style: 'roblox', setting: 'city-street', timeOfDay: 'day', cast: ['person', 't-rex'],
    story: { seconds: 6, fps: 12, actions: [['look-around'], ['idle', 'walk']], targets: [[], [null, 'left']], shots: [{ view: 'medium', on: 'B' }, { view: 'wide' }] },
  },
  {
    name: 'giant-pair', style: 'cartoon', setting: 'desert', timeOfDay: 'sunset', cast: ['t-rex', 'apatosaurus'],
    story: { seconds: 4, fps: 12, actions: [['walk'], ['idle']], shots: [{ view: 'wide', move: 'push-in' }] },
  },
  { // grazes, and effects that are on it
    name: 'giant-eats', style: 'cartoon', setting: 'farm', timeOfDay: 'day', cast: ['person', 'apatosaurus'],
    story: {
      seconds: 9, fps: 12, actions: [['talk'], ['eat', 'look-around']], shots: [{ view: 'wide' }, { view: 'medium', on: 'B' }, { view: 'close-up', on: 'B' }],
      effects: [{ effect: 'sparkles', on: 'B', start: 1 }, { effect: 'light-beam', on: 'B', start: 2 }, { effect: 'confetti', start: 3 }],
    },
  },
];

/** Blinking, and a mouth that follows the words (A) or stays closed (B). */
const SPOKEN: SpokenWord[] = ['Oh', 'wow,', 'look', 'at', 'all', 'those', 'beautiful', 'colours!'].map((text, i) => ({ text, start: 0.2 + i * 0.35, end: 0.5 + i * 0.35 }));
const WITH_FACES: Case[] = (['cartoon', 'roblox', 'minecraft'] as const).map((style) => ({
  name: `faces-${style}`, style, setting: 'meadow', timeOfDay: 'day', cast: PAIR,
  story: { seconds: 4, fps: 15, actions: [['talk'], ['idle']], shots: [{ view: 'close-up', on: 'A' }, { view: 'close-up', on: 'B' }], words: SPOKEN },
}));

/** Every effect, in the open and under a roof, and everything an object can show. */
const WITH_EFFECTS: Case[] = [
  {
    name: 'effects-rainbow', style: 'cartoon', setting: 'meadow', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 6, actions: [['idle', 'point'], ['idle', 'jump']], starts: [[null, 2.5], [null, 3.5]], shots: [{ view: 'wide' }, { view: 'close-up', on: 'B' }],
      effects: [{ effect: 'rain', start: 0, end: 2.2 }, { effect: 'rainbow', start: 2.5 }, { effect: 'sparkles', on: 'B', start: 3.5 }],
    },
  },
  {
    name: 'effects-light', style: 'cartoon', setting: 'sky', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 6, actions: [['talk', 'point'], ['look-around']], starts: [[null, 2]], shots: [{ view: 'wide', move: 'push-in' }],
      effects: [{ effect: 'object', show: 'raindrop', start: 0.5 }, { effect: 'light-beam', split: true, start: 2 }, { effect: 'arrow', start: 4 }],
    },
  },
  {
    name: 'effects-roblox', style: 'roblox', setting: 'office', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 5, actions: [['talk']], shots: [{ view: 'medium', on: 'A' }, { view: 'wide', move: 'orbit' }],
      effects: [{ effect: 'question-mark', on: 'A', start: 0.5 }, { effect: 'picture', show: 'coin', label: '50%', on: 'right', start: 2.5 }],
    },
  },
  {
    name: 'effects-minecraft', style: 'minecraft', setting: 'cave', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 4, actions: [['walk', 'talk']], shots: [{ view: 'wide' }],
      effects: [{ effect: 'rainbow', start: 0.5 }, { effect: 'arrow', on: 'B', start: 1.5 }, { effect: 'sparkles', start: 2 }],
    },
  },
  {
    name: 'effects-storm', style: 'cartoon', setting: 'city-street', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 5, actions: [['idle', 'run'], ['look-around']], starts: [[null, 2.5]], shots: [{ view: 'wide' }],
      effects: [{ effect: 'rain', start: 0.3 }, { effect: 'lightning', start: 1 }],
    },
  },
  {
    name: 'effects-camp', style: 'cartoon', setting: 'forest', timeOfDay: 'night', cast: PAIR,
    story: {
      seconds: 5, actions: [['idle', 'talk'], ['idle']], shots: [{ view: 'wide', move: 'push-in' }],
      effects: [{ effect: 'fire', start: 0.5 }, { effect: 'fireflies', start: 0 }, { effect: 'shooting-star', start: 2 }],
    },
  },
  {
    name: 'effects-winter', style: 'roblox', setting: 'farm', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 4, actions: [['walk', 'talk']], shots: [{ view: 'wide' }],
      effects: [{ effect: 'snow', start: 0 }, { effect: 'fog', start: 1 }],
    },
  },
  {
    name: 'effects-party', style: 'minecraft', setting: 'park', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 5, actions: [['dance'], ['jump']], shots: [{ view: 'wide' }],
      effects: [{ effect: 'confetti', start: 0.5 }, { effect: 'bubbles', start: 0 }, { effect: 'leaves', start: 1 }],
    },
  },
  {
    name: 'effects-disaster', style: 'cartoon', setting: 'desert', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 6, actions: [['look-around', 'run'], ['idle']], starts: [[null, 2]], shots: [{ view: 'wide' }, { view: 'medium', on: 'B' }],
      effects: [{ effect: 'meteor', start: 0 }, { effect: 'explosion', start: 2 }, { effect: 'earthquake', start: 4 }],
    },
  },
  {
    name: 'effects-nature', style: 'minecraft', setting: 'meadow', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 5, actions: [['idle', 'point'], ['look-around']], starts: [[null, 2]], shots: [{ view: 'wide' }],
      effects: [{ effect: 'volcano', on: 'left', start: 0.5 }, { effect: 'tornado', on: 'right', start: 2 }, { effect: 'sun-rays', start: 0 }],
    },
  },
  {
    name: 'effects-sky', style: 'roblox', setting: 'beach', timeOfDay: 'night', cast: PAIR,
    story: {
      seconds: 5, actions: [['dance'], ['jump']], shots: [{ view: 'wide' }],
      effects: [{ effect: 'aurora', start: 0 }, { effect: 'fireworks', start: 1.5 }, { effect: 'splash', on: 'B', start: 2 }],
    },
  },
  {
    name: 'effects-magic', style: 'cartoon', setting: 'forest', timeOfDay: 'night', cast: PAIR,
    story: {
      seconds: 5, actions: [['idle', 'walk'], ['talk']], starts: [[null, 1]], shots: [{ view: 'wide' }],
      effects: [{ effect: 'portal', start: 0.3 }, { effect: 'electricity', on: 'A', start: 1 }, { effect: 'smoke-puff', on: 'B', start: 2.5 }],
    },
  },
  {
    name: 'effects-show', style: 'cartoon', setting: 'office', timeOfDay: 'day', cast: PAIR,
    story: {
      seconds: 5, actions: [['talk'], ['dance']], shots: [{ view: 'wide' }],
      effects: [{ effect: 'sound-waves', on: 'A', start: 0 }, { effect: 'shower', show: 'coin', start: 1 }, { effect: 'shower', show: 'music-note', start: 2.5 }],
    },
  },
  {
    name: 'effects-shapes', style: 'cartoon', setting: 'beach', timeOfDay: 'sunset', cast: ['person'],
    story: {
      seconds: SHAPES.length, fps: 4, actions: [['talk']], shots: [{ view: 'wide' }],
      effects: SHAPES.map((show, i) => ({ effect: 'object', show, start: i, end: i + 1 })),
    },
  },
];

/** Cooking, laying the table and eating, with faces that fit, and a long wide shot that gets a nearer one. */
const AT_TABLE: Case[] = (['cartoon', 'roblox', 'minecraft'] as const).flatMap((style): Case[] => [
  {
    name: `cook-${style}`, style, setting: 'kitchen', timeOfDay: 'day', cast: ['person', 'person'],
    story: {
      seconds: 9, fps: 12, actions: [['stir', 'talk'], ['set-table']], shows: [['steak'], ['meal']], enter: ['here', 'here'], moods: ['happy', 'serious'], longestWide: 5, shots: [{ view: 'wide' }],
      effects: [{ effect: 'question-mark', on: 'B', start: 0.5 }, { effect: 'picture', show: 'steak', label: 'Protein', start: 5.5 }],
    },
  },
  {
    name: `eat-${style}`, style, setting: 'farm', timeOfDay: 'day', cast: ['person', 'person'],
    story: { seconds: 7, fps: 12, actions: [['sit', 'eat'], ['eat']], shows: [[null, 'meal'], ['apple']], moods: ['worried', 'surprised'], shots: [{ view: 'wide' }, { view: 'medium', on: 'A' }, { view: 'close-up', on: 'B' }] },
  },
]);

/** The ledge has to be under everybody's feet: narrow for one who stays, wide for who walks or comes in. The giant sun also hangs behind other places. */
const SUN: TimedEffect[] = [{ effect: 'giant-sun', start: 0 }];
const WITH_CLIFF: Case[] = [
  ...(['cartoon', 'roblox', 'minecraft'] as const).map((style): Case => ({
    name: `cliff-eagle-${style}`, style, setting: 'cliff', timeOfDay: 'sunset', cast: ['eagle'],
    story: { seconds: 6, fps: 12, actions: [['idle', style === 'cartoon' ? 'look-around' : 'screech', 'flap']], shots: [{ view: 'wide', move: 'push-in' }], effects: SUN },
  })),
  {
    name: 'cliff-arrive', style: 'cartoon', setting: 'cliff', timeOfDay: 'day', cast: PAIR,
    story: { seconds: 7, fps: 12, actions: [['walk', 'talk'], ['idle']], targets: [['B', 'B']], enter: ['left', 'here'], shots: [{ view: 'wide' }, { view: 'medium', on: 'A' }] },
  },
  {
    name: 'cliff-night', style: 'minecraft', setting: 'cliff', timeOfDay: 'night', cast: ['person'],
    story: { seconds: 5, fps: 12, actions: [['look-around', 'sit']], shots: [{ view: 'wide' }], effects: [{ effect: 'shooting-star', start: 1 }] },
  },
  {
    name: 'cliff-camp', style: 'roblox', setting: 'cliff', timeOfDay: 'sunset', cast: PAIR,
    story: { seconds: 5, fps: 12, actions: [['talk'], ['idle']], shots: [{ view: 'wide', move: 'orbit' }], effects: [{ effect: 'fire', start: 0 }, { effect: 'fog', start: 1 }] },
  },
  ...(['desert', 'beach', 'ocean', 'meadow', 'snow', 'sky', 'lake', 'park', 'riverbank'] as const).map((setting, i): Case => ({
    name: `giant-sun-${setting}`, style: (['cartoon', 'roblox', 'minecraft'] as const)[i % 3], setting, timeOfDay: 'sunset', cast: PAIR,
    story: { seconds: 2, fps: 12, actions: [['idle'], ['idle']], shots: [{ view: 'wide' }], effects: SUN },
  })),
];

/** Every set by day in one style, with a person and an animal (sea animals underwater). */
function setsIn(style: VideoStyle): Case[] {
  return SETTING_NAMES.map((setting) => ({
    name: style === 'cartoon' ? setting : `${style}-${setting}`,
    style, setting, timeOfDay: 'day', cast: setting === 'underwater' ? ['octopus', 'fish'] : PAIR,
  }));
}

/** The normal run: every cartoon set, the other light, and a sample of the blocky styles. */
function allCases(): Case[] {
  return [
    ...setsIn('cartoon'),
    ...STORIES,
    ...WITH_EFFECTS,
    ...AT_TABLE,
    ...TOGETHER,
    ...WITH_BOW,
    ...WITH_GIANTS,
    ...WITH_FACES,
    ...WITH_CLIFF,
    { name: 'meadow-sunset', style: 'cartoon', setting: 'meadow', timeOfDay: 'sunset', cast: ['bird', 'bug'] },
    { name: 'forest-night', style: 'cartoon', setting: 'forest', timeOfDay: 'night', cast: ['snake', 'bird'] },
    { name: 'roblox-meadow', style: 'roblox', setting: 'meadow', timeOfDay: 'day', cast: PAIR },
    { name: 'roblox-indoor-room', style: 'roblox', setting: 'indoor-room', timeOfDay: 'day', cast: PAIR },
    { name: 'minecraft-meadow', style: 'minecraft', setting: 'meadow', timeOfDay: 'day', cast: PAIR },
    { name: 'minecraft-snow', style: 'minecraft', setting: 'snow', timeOfDay: 'day', cast: ['bird', 'snake'] },
    { name: 'minecraft-indoor-room', style: 'minecraft', setting: 'indoor-room', timeOfDay: 'day', cast: PAIR },
    { name: 'minecraft-underwater', style: 'minecraft', setting: 'underwater', timeOfDay: 'day', cast: ['octopus', 'fish'] },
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
  const s = argv.indexOf('--style');
  const cases = s >= 0 ? setsIn(parseStyle(argv[s + 1])) : allCases();
  if (only) {
    const unknown = only.filter((n) => !cases.some((c) => c.name === n));
    if (unknown.length) throw new Error(`unknown case(s): ${unknown.join(', ')}. Cases: ${cases.map((c) => c.name).join(', ')}`);
  }
  return { cases: only ? cases.filter((c) => only.includes(c.name)) : cases, timing: argv.includes('--timing') };
}

const seconds = (start: number) => (Date.now() - start) / 1000;

async function blender(script: string, specPath: string) {
  await run(config.render.blenderBin, ['-b', '--factory-startup', '-P', resolve(script), '--', resolve(specPath)], { timeoutMs: 60 * 60_000 });
}

/** Builds each character once per run; every case that has it reuses it. Keys: "<style>-<body>". */
async function buildCharacters(cases: Case[], dir: string) {
  const models = new Map<string, string>();
  for (const key of new Set(cases.flatMap((c) => c.cast.map((b) => `${c.style}-${b}`)))) {
    const own = Object.entries(FROM_LIBRARY).find(([name]) => key.endsWith(`-${name}`));
    if (own) {
      const ofStyle = resolve(config.modelsDir, `${key}.glb`.replace('-', '/')); // roblox/eagle.glb
      models.set(key, existsSync(ofStyle) ? ofStyle : resolve(config.modelsDir, own[1].file));
      continue;
    }
    const body = BODY_NAMES.find((b) => key.endsWith(`-${b}`))!;
    const out = join(dir, `${key}.glb`);
    const specPath = join(dir, `${key}.character.json`);
    await writeFile(specPath, JSON.stringify({ style: key.slice(0, -body.length - 1), body, ...CHARACTERS[body], out: resolve(out) }));
    await blender('blender/make_character.py', specPath);
    models.set(key, out);
  }
  return models;
}

/** The same kind of scene the pipeline renders: two actors and a camera move. */
function sceneSpec(c: Case, models: Map<string, string>, size: number, frames: number, fps: number): SceneSpec {
  const walkAndTalk = [['walk'], ['talk']];
  return {
    sceneId: `smoke-${c.name}`,
    style: c.style,
    durationSec: frames / fps,
    fps,
    size,
    width: Math.round((size * config.render.masterWidth) / config.render.masterSize / 2) * 2,
    actors: c.cast.map((body, i) => ({
      name: 'AB'[i], modelPath: models.get(`${c.style}-${body}`)!, size: sizeOf(body),
      actions: (c.story?.actions ?? walkAndTalk)[i] ?? ['idle'], starts: c.story?.starts?.[i], targets: c.story?.targets?.[i], shows: c.story?.shows?.[i], enter: c.story?.enter?.[i], mood: c.story?.moods?.[i], position: { x: c.cast.length === 1 ? 0 : i ? 0.35 : -0.35, z: 0.5 },
    })),
    environment: c.setting,
    setting: c.setting,
    timeOfDay: c.timeOfDay,
    camera: 'orbit',
    shots: c.story?.shots,
    longestWide: c.story?.longestWide,
    effects: c.story?.effects,
    words: c.story?.words,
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
  await ffmpeg(['-sseof', '-0.3', '-i', video, '-frames:v', '1', '-vf', `scale=${CELL_W}:${CELL_H}:force_original_aspect_ratio=decrease,pad=${CELL_W}:${CELL_H}:-1:-1`, png]);
  return png;
}

async function runCase(c: Case, models: Map<string, string>, root: string, opts: Options): Promise<CaseResult> {
  const dir = join(root, c.name);
  await mkdir(dir, { recursive: true });
  const result: CaseResult = { name: c.name, ok: false };
  try {
    const { fps, masterSize } = config.render;
    if (opts.timing) {
      // Render 1 frame and 11 frames: the difference is pure per-frame cost,
      // the rest is Blender start-up and set building.
      const one = await renderScene(sceneSpec(c, models, masterSize, 1, fps), join(dir, 'frames-1.mp4'));
      const many = await renderScene(sceneSpec(c, models, masterSize, 11, fps), join(dir, 'frames-11.mp4'));
      result.secondsPerFrame = Math.max(0, (many - one) / 10);
      result.startupSeconds = Math.max(0, one - result.secondsPerFrame);
      result.renderSeconds = many;
      // A video renders scene by scene, each with its own start-up.
      const frames = TYPICAL_VIDEO_SECONDS * fps;
      result.estimatedVideoMinutes = (frames * result.secondsPerFrame + SCENES_PER_VIDEO * result.startupSeconds) / 60;
      result.still = await grabStill(join(dir, 'frames-11.mp4'), join(dir, 'still.png'));
    } else {
      const video = join(dir, 'scene.mp4');
      result.renderSeconds = await renderScene(sceneSpec(c, models, CELL_H, Math.round((c.story?.seconds ?? 1) * (c.story?.fps ?? fps)), c.story?.fps ?? fps), video);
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
    lines.push('| Case | OK | Render (1 s clip, stories 4–16 s) |', '|---|---|---|');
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

  const models = await buildCharacters(opts.cases, root);
  const results: CaseResult[] = [];
  for (const c of opts.cases) {
    process.stdout.write(`  ${c.name} … `);
    const r = await runCase(c, models, root, opts);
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
