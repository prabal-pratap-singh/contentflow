import type { Scene, SceneAction, SceneEffect, Script } from '../core/types.js';
import { FOODS, FROM_PLATE, MAX_EFFECTS, SHAPES, type FoodName, type ShapeName } from './effects.js';
import { actionListOf } from './shots.js';

/**
 * Whether a scene shows what its narration says. Everything here is worked out from the words of the script, without
 * a model. `storyProblems` asks the model to fix it, once; `repairStory` then mends what can be mended safely, so
 * that no video is lost for it.
 */

/** What is said, as a list of plain words. */
export const wordsOf = (text?: string) => (text ?? '').toLowerCase().replace(/['’]s\b/g, '').replace(/['’]/g, '').split(/[^\p{L}\p{M}\p{N}]+/u).filter(Boolean);
/** "cherries" → "cherry", "chickens" → "chicken" */
const one = (word: string) => (/ies$/.test(word) ? word.replace(/ies$/, 'y') : /[^aeious]s$|[aeo]s$/.test(word) && word.length > 3 ? word.replace(/s$/, '') : word);

// ---- food ---------------------------------------------------------------------------------------
/** What is called what. Only the clear ones. */
const FOOD_WORDS: Record<FoodName, string> = {
  steak: 'steak meat beef', 'chicken-leg': 'drumstick poultry', cheese: 'cheese', milk: 'milk', bread: 'bread toast loaf',
  apple: 'apple', carrot: 'carrot', broccoli: 'broccoli', beans: 'bean lentil chickpea legume', 'frying-pan': 'pan skillet',
  meal: 'meal dinner lunch supper',
};
const foodIn = (word: string) => FOODS.find((f) => FOOD_WORDS[f].split(' ').includes(one(word)));

/** The food that the narration is about: the first it names, or undefined. */
export const foodOf = (narration: string): FoodName | undefined =>
  wordsOf(narration).map((w, i, all) => (/^(no|without|never|zero)$/.test(all[i - 1] ?? '') ? undefined : foodIn(w))).find(Boolean);

const ROOMS = ['kitchen', 'indoor-room', 'bedroom', 'office', 'spaceship'];

const COOKING = /^(stir|cook|fry|mix)/, LAYING = /^(set-|lay-|serve)/, EATING = /^(eat|taste|drink)/;
/** What can be eaten or cooked: not the pan. */
export const isFood = (show?: string): show is ShapeName => show === 'egg' || (show !== 'frying-pan' && (FOODS as readonly string[]).includes(show ?? ''));

/** Whether an action is about food, and may have `show`. */
export const withFood = (does: string) => [COOKING, LAYING, EATING].some((re) => re.test(does));

/** What somebody eats or cooks, also when the script doesn't say it. Other actions keep what they have. */
export function servingOf(action: { do: string; show?: string }, scene: Scene): ShapeName | undefined {
  if (isFood(action.show) || !withFood(action.do)) return action.show as ShapeName | undefined;
  const named = foodOf(scene.narration);
  if (COOKING.test(action.do)) return named && !['frying-pan', 'meal', 'milk', 'bread', 'apple'].includes(named) ? named : 'steak';
  if (LAYING.test(action.do)) return named && (FROM_PLATE as readonly string[]).includes(named) ? named : 'meal';
  return /^drink/.test(action.do) ? 'milk' : isFood(named) ? named : ROOMS.includes(scene.setting ?? '') ? 'meal' : 'apple';
}

// ---- what somebody does -----------------------------------------------------------------------------
/** What the narration says that somebody does → the action that shows it. */
const DOING: [RegExp, string][] = [
  [/^((stir|cook|grill)(s|ing|red|ed|ring)?|fry|fries|fried|frying)$/, 'stir'], [/^(eat|eats|eating|ate|bites?|biting|(chew|munch|devour)(s|es|ing|ed)?)$/, 'eat'],
  [/^(runs?|running|ran|races?|racing|raced|rush(es|ing|ed)?|sprint(s|ing|ed)?)$/, 'run'], [/^((jump|leap)(s|ing|ed)?|hops|hopping|hopped)$/, 'jump'], [/^wav(e|es|ing|ed)$/, 'wave'],
  [/^danc(e|es|ing|ed)$/, 'dance'], [/^point(s|ing|ed)?$/, 'point'], [/^(sits?|sitting|sat)$/, 'sit'], [/^(throw(s|ing)?|threw)$/, 'throw'], [/^push(es|ing|ed)?$/, 'push'],
  [/^(digs?|digging|dug|plants|planting|planted)$/, 'plant'], [/^harvest(s|ing|ed)?$/, 'harvest'], [/^sneak(s|ing|ed)?$/, 'sneak'], [/^nod(s|ding|ded)?$/, 'nod'], [/^(repair(s|ing|ed)?|fix(es|ing|ed)?)$/, 'fix'],
];
/** "runs out of energy", "runs into trouble": not what it looks like. */
const SAYING = /^(out|low|into|on|for|late|a|an)$/;
/** These words make it something else: what somebody wants, could or didn't do. */
const NOT_NOW = /^(can|cant|had|has|have|cannot|dont|doesnt|didnt|never|not|will|would|could|should|may|might|must|wants?|loves?|likes?|needs?|used|once|if|when)$/;

/** "Mia stirs the pan while Sam sets the table" → Mia stir (at "stirs"), Sam set-table (at "sets"). */
export function deedsIn(scene: Pick<Scene, 'narration' | 'characters' | 'setting'>): { who: string; do: string; at: string }[] {
  const said = scene.narration.split(/\s+/).filter(Boolean);
  const plain = said.map((w) => wordsOf(w).join(''));
  const out: { who: string; do: string; at: string }[] = [];
  for (const who of scene.characters) {
    const name = wordsOf(who).at(-1);
    plain.forEach((word, i) => {
      if (word !== name || /[.!?,:;]$/.test(said[i]) || /['’]s$/.test(said[i])) return;
      // the verb comes right after the name: "Mia stirs", "Mia quickly stirs", "Mia is stirring"
      for (let k = i + 1; k <= i + 2 && k < plain.length; k++) {
        if (NOT_NOW.test(plain[k])) return;
        const table = /^(set|sets|setting|lay|lays|laying)$/.test(plain[k]) && plain.slice(k + 1, k + 4).includes('table');
        if (/^(run|ran|race|racing|rush|jump|leap|throw|threw)/.test(plain[k]) && SAYING.test(plain[k + 1] ?? '')) return;
        const does = table || /^serv(e|es|ing)$/.test(plain[k]) ? 'set-table' : DOING.find(([re]) => re.test(plain[k]))?.[1];
        if (does) {
          if (['stir', 'set-table'].includes(does) && !['kitchen', 'indoor-room'].includes(scene.setting ?? '')) return; // no stove in a meadow
          out.push({ who, do: does, at: wordsOf(said[k]).join(' ') });
          return;
        }
        if (/[.!?,:;]$/.test(said[k])) return;
      }
    });
  }
  return out;
}

const SAME: Record<string, RegExp> = {
  stir: /^(stir|cook|fry|mix)/, 'set-table': /^(set-|lay-|serve)/, eat: /^(eat|drink|taste)/, plant: /^(plant|dig)/, sit: /^sit/, run: /^(run|jog)/, jump: /^(jump|hop)/, wave: /^wav/,
};
const shows = (scene: Scene, who: string, what: string) => actionListOf(scene, who).some((a) => (SAME[what] ?? new RegExp(`^${what}`)).test(a.do));
/** People do all of these; animals only what has to do with their legs and mouth. */
const ANIMALS_CAN = ['eat', 'run', 'jump'];

// ---- signs --------------------------------------------------------------------------------------------
/** What a picture may stand for, next to what it shows. */
const STANDS_FOR: Partial<Record<ShapeName, string>> = {
  raindrop: 'water rain drop wet humid sweat h2o drink', sun: 'sun summer heat hot warm solar light day energy vitamin d', moon: 'moon night lunar', planet: 'planet earth world global globe mercury venus mars jupiter saturn uranus neptune pluto orbit',
  star: 'star best top rating win winner', heart: 'heart love health healthy beat pulse blood like', cloud: 'cloud sky weather co2 air steam gas oxygen', lightning: 'lightning bolt power energy electric fast speed volt shock calorie kcal',
  flame: 'flame fire hot heat burn calorie kcal energy spicy fat', snowflake: 'snow ice cold winter freeze frozen', leaf: 'leaf plant green nature vegan eco fiber fibre', egg: 'egg protein hatch baby nest',
  coin: 'coin money cost price cash rich gold dollar', 'light-bulb': 'idea tip fact light bulb think invention brain secret', crystal: 'crystal gem diamond mineral salt', 'magnifying-glass': 'search clue find look evidence science detail why',
  atom: 'atom atomic nuclear physics proton electron', dna: 'dna gene genes genetic genome cell', clock: 'clock time hour hours minute minutes min second seconds sec year years day days age old', rocket: 'rocket space launch fast speed',
  battery: 'battery energy power charge', magnet: 'magnet magnetic attract pull', trophy: 'trophy win winner record best champion 1st first', 'music-note': 'music song sound note melody',
  'dinosaur-footprint': 'footprint foot step track dinosaur dino fossil rex trex sauropod raptor', steak: 'steak meat beef protein iron b12 heme', 'chicken-leg': 'chicken poultry meat protein', cheese: 'cheese calcium dairy protein', milk: 'milk calcium dairy protein',
  bread: 'bread carbs carb grain wheat toast', apple: 'apple fruit vitamin c fiber fibre sugar', carrot: 'carrot vitamin a veg vegetable veggies', broccoli: 'broccoli vegetable veggies veg vitamin k fiber fibre plants', beans: 'bean plant plants protein fiber fibre legume',
  'frying-pan': 'cook cooking fry pan heat', meal: 'meal food dinner lunch eat balanced diet',
};

/** They come with a number or count something, so they say nothing about the picture. */
const AMOUNTS = new Set('thousand million billion trillion percent kg g mg km m cm mm ton tons tonnes meters metres miles feet ft lb lbs kmh mph per x times no number fact reason step clue part ago old over about'.split(' '));

/** Whether a picture belongs to the words below it: a number or "#1" goes with everything. */
export function fits(show: string, label: string): boolean {
  const said = wordsOf(label).filter((w) => !/^\d/.test(w) && !AMOUNTS.has(w));
  if (!said.length) return true;
  const means = new Set([...wordsOf(show), ...(STANDS_FOR[show as ShapeName] ?? '').split(' ')]);
  return said.some((w) => w.length > 1 && (means.has(w) || means.has(one(w))));
}

// ---- animals ---------------------------------------------------------------------------------------------
/** Animals that the narration may name as if you can see them, with the kinds that play them. */
const ANIMALS: Record<string, string> = {
  cow: 'cow dairy-cow bull', cattle: 'cow dairy-cow bull', pig: 'pig', chicken: 'chicken hen chick', hen: 'chicken hen', sheep: 'sheep', horse: 'horse brown-horse white-horse', goat: 'goat', dog: 'dog husky pug shiba-inu', cat: 'cat',
  wolf: 'wolf', fox: 'fox', deer: 'deer stag', eagle: 'eagle', shark: 'shark goblin-shark', whale: 'whale', dolphin: 'dolphin', lion: 'lion', tiger: 'tiger', bear: 'bear', elephant: 'elephant',
};
/** "bigger than an elephant", "like a shark": only compared with. */
const COMPARED = /^(than|like|as|no|not|without)$/;

/** Animals that the narration names ("farms raising cattle, pigs and chickens") and that aren't there. */
function missingAnimals(script: Pick<Script, 'characters'>, scene: Scene): string[] {
  const there = scene.characters.map((name) => script.characters.find((c) => c.name === name)).map((c) => wordsOf(`${c?.kind} ${c?.description}`).map(one));
  const said = wordsOf(scene.narration);
  const named = [...new Set(said.filter((w, i) => Object.hasOwn(ANIMALS, one(w)) && !said.slice(Math.max(0, i - 3), i).some((b) => COMPARED.test(b))
    && !(w === 'bear' && !/^(a|an|the|this|polar|brown)$/.test(said[i - 1] ?? ''))).map(one))];
  return named.filter((w) => !there.some((words) => ANIMALS[w].split(' ').some((k) => k.split('-').every((part) => words.includes(part)))));
}

// ---- the opening ---------------------------------------------------------------------------------------------
/** The hook has to be seen as well as heard: within so many words. */
const OPENING_WORDS = 5;
const ROLES = new Set(['object', 'picture', 'shower']);

function wordAt(effect: { at?: string }, narration: string): number {
  if (!effect.at) return 0;
  const wanted = wordsOf(effect.at), said = wordsOf(narration);
  return Math.max(0, said.findIndex((_, i) => wanted.every((w, k) => said[i + k] === w)));
}

/** What the video is about that can be shown as an object: from its title, its hook and what the first scenes say. */
function topicShape(script: Pick<Script, 'title' | 'hook' | 'scenes'>): ShapeName | undefined {
  const texts = [script.title, script.hook, script.scenes[0]?.narration, script.scenes[1]?.narration].map((t) => t ?? '');
  const shape = (text: string) => wordsOf(text).map(one).map((w) => (w === 'earth' ? 'planet' : SHAPES.find((s) => s === w))).find(Boolean);
  return texts.map((t) => foodOf(t) ?? shape(t)).find(Boolean);
}

/** Actions that fill the picture by themselves. */
const STRIKING = /^(run|jump|dance|eat|stir|cook|shoot|throw|fly|flap|screech|get-up|stagger|push)/;

function opens(scene: Scene): boolean {
  if ((scene.effects ?? []).some((e) => e.effect !== 'question-mark' && wordAt(e, scene.narration) < OPENING_WORDS)) return true;
  return scene.characters.some((c) => STRIKING.test(actionListOf(scene, c)[0].do));
}

/** Whether the food of the narration is to be seen in the scene: as an effect, in a hand or on a table. */
function showsFood(scene: Scene): boolean {
  if ((scene.effects ?? []).some((e) => (FOODS as readonly string[]).includes(e.show ?? '') || e.show === 'egg')) return true;
  return scene.characters.some((c) => actionListOf(scene, c).some((a) => /^(eat|drink|taste|stir|cook|fry|mix|set-|lay-|serve|give)/.test(a.do)));
}

const samePlace = (a: Scene, b: Scene) => (a.setting ?? 'meadow') === (b.setting ?? 'meadow') && (a.timeOfDay ?? 'day') === (b.timeOfDay ?? 'day');
const leaves = (a: { do: string; to?: string }) => /^(walk|run|sneak|swim)/.test(a.do) && (a.to === 'left' || a.to === 'right');

/** Who walks out of a scene although the next one is in the same place with them in it. */
function leavesForNothing(scene: Scene, next?: Scene): string[] {
  if (!next || !samePlace(scene, next)) return [];
  return scene.characters.filter((c) => next.characters.includes(c) && actionListOf(scene, c).some(leaves));
}

/** The words above are English ("pan" is bread in Spanish); for other languages only what doesn't depend on words is checked. */
const isEnglish = (language: string) => /^en/i.test(language.trim());

/** What in a script doesn't show what it tells. */
export function storyProblems(script: Pick<Script, 'scenes' | 'characters' | 'title' | 'hook'>, language = 'English'): string[] {
  if (!Array.isArray(script?.scenes) || !Array.isArray(script.characters) || script.scenes.some((s) => typeof s?.narration !== 'string' || !Array.isArray(s.characters) || (s.effects && !Array.isArray(s.effects)))) return [];
  const out: string[] = [];
  const readable = isEnglish(language);
  const isAnimal = (c: string) => animalNames(script).has(c);
  script.scenes.forEach((scene, i) => {
    const gone = leavesForNothing(scene, script.scenes[i + 1]);
    if (gone.length) out.push(`${scene.id}: ${gone.join(' and ')} walk${gone.length > 1 ? '' : 's'} out of the picture, but the next scene is in the same place: let them stay and do something that fits the narration`);
    if (!readable) return;
    for (const d of deedsIn(scene)) {
      if (!shows(scene, d.who, d.do) && (!isAnimal(d.who) || ANIMALS_CAN.includes(d.do))) out.push(`${scene.id}: the narration says what ${d.who} does ("${d.at}"), so give ${d.who} the action { "do": "${d.do}", "at": "${d.at}" }`);
    }
    for (const e of scene.effects ?? []) {
      if (e.effect === 'picture' && e.show && e.label && !fits(e.show, e.label)) out.push(`${scene.id}: a ${e.show} on the card doesn't belong to the label "${e.label}": use an object that shows it, or only the label without "show"`);
    }
    const food = foodOf(scene.narration);
    if (food && !showsFood(scene)) out.push(`${scene.id}: the narration is about ${food}, but no food is to be seen: add an object (for example "show": "${food}") or let somebody cook or eat`);
    const missing = missingAnimals(script, scene);
    if (missing.length) out.push(`${scene.id}: the narration presents ${missing.join(', ')} that ${missing.length > 1 ? "aren't" : "isn't"} there: add ${missing.length > 1 ? 'them' : 'it'} as a character, or only name who is in the scene`);
  });
  const first = script.scenes[0];
  if (first && !opens(first)) out.push(`${first.id}: nothing happens in the first 2 seconds: show what the video is about at once, with an object or effect on one of the first ${OPENING_WORDS} words (not only a question mark), or an action such as eat, run or jump`);
  return out;
}

const ANIMAL_KINDS = new Set(Object.values(ANIMALS).join(' ').split(' '));
/** The characters that are animals, as far as their kind tells. */
export const animalNames = (script: Pick<Script, 'characters'>) => new Set(script.characters.filter((c) => wordsOf(c.kind).some((w) => ANIMAL_KINDS.has(one(w))) || /dino|saur|t-rex|raptor|ceratops|fish|octopus|squid|crab|owl|bird|parrot|penguin|duck|snake|lizard|turtle|crocodile|spider|insect|butterfly|\bbee\b|\bant\b|frog|panda|rabbit|bunny|squirrel|mouse|monkey|gorilla|giraffe|zebra|camel|mammoth|robot|dragon|animal/i.test(c.kind)).map((c) => c.name));

/** The same script, with everything mended that can be without changing what it says. */
export function repairStory<T extends Pick<Script, 'scenes' | 'characters' | 'title' | 'hook'>>(script: T, language = 'English'): { script: T; changes: string[] } {
  const changes: string[] = [];
  const animals = animalNames(script);
  const scenes = script.scenes.map((was, i): Scene => {
    let scene = was;
    const edit = (c: string, list: SceneAction[]) => (scene = { ...scene, actions: { ...scene.actions, [c]: list } });
    for (const c of leavesForNothing(scene, script.scenes[i + 1])) {
      const rest = actionListOf(scene, c).filter((a) => !leaves(a));
      edit(c, rest.length ? rest : ['idle']);
      changes.push(`${scene.id}: ${c} stays, because the next scene is in the same place`);
    }
    if (!isEnglish(language)) return scene;
    for (const d of deedsIn(scene)) {
      if (shows(scene, d.who, d.do) || (animals.has(d.who) && !ANIMALS_CAN.includes(d.do))) continue;
      const list = actionListOf(scene, d.who).filter((a) => a.do !== 'idle' && a.do !== 'look-around');
      const room = Math.max(1, Math.floor(scene.durationSec / 2.2));
      const stays = list.filter((a) => !leaves(a)).slice(0, room - 1), goes = list.find(leaves);
      // where its word is: before what comes on a later word, and first when it's said early
      const when = wordAt({ at: d.at }, scene.narration), early = when < wordsOf(scene.narration).length / 3;
      const later = stays.findIndex((a) => !/^get-up/.test(a.do) && (a.at ? wordAt(a, scene.narration) > when : early));
      stays.splice(later < 0 ? stays.length : later, 0, { do: d.do, at: d.at });
      edit(d.who, [...stays, ...(goes && room > stays.length ? [goes] : [])]);
      changes.push(`${scene.id}: ${d.who} now does what the narration says (${d.do})`);
    }
    const effects = (scene.effects ?? []).map((e) => {
      if (e.effect !== 'picture' || !e.show || !e.label || fits(e.show, e.label)) return e;
      changes.push(`${scene.id}: the card "${e.label}" without a ${e.show}`);
      const { show: _, ...rest } = e;
      return rest as SceneEffect;
    });
    const food = foodOf(scene.narration);
    const at = food && scene.narration.split(/\s+/).map((w) => wordsOf(w).join(' ')).find((w) => foodIn(w) === food);
    const hasObject = effects.some((e) => ROLES.has(e.effect));
    if (food && at && !showsFood(scene) && !hasObject && effects.length < MAX_EFFECTS) {
      effects.push({ effect: 'object', show: food, at });
      changes.push(`${scene.id}: shows a ${food}`);
    }
    if (i === 0 && !opens({ ...scene, effects })) {
      const shape = topicShape(script);
      const early = effects.find((e) => e.effect === 'object' && e.show === shape);
      if (shape && early) {
        effects[effects.indexOf(early)] = { effect: 'object', show: shape };
        changes.push(`${scene.id}: the ${shape} is there from the beginning`);
      } else if (shape && !hasObject && effects.length < MAX_EFFECTS) {
        effects.unshift({ effect: 'object', show: shape });
        changes.push(`${scene.id}: opens with a ${shape}`);
      }
    }
    if (effects.length || scene.effects) scene = JSON.stringify(effects) === JSON.stringify(scene.effects ?? []) ? scene : { ...scene, effects };
    return scene;
  });
  return { script: changes.length ? { ...script, scenes } : script, changes };
}

