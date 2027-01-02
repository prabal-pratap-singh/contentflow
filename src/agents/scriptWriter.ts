import type { Agent, AgentContext } from '../core/agent.js';
import type { ContentBrief, Scene, SceneEffect, Script } from '../core/types.js';
import { CONTENT_POLICY } from '../policies/platformGuidelines.js';
import { VIDEO_STYLES } from '../policies/videoStyles.js';
import { repairEffects, wishesIn, type Wish } from '../policies/effectRepair.js';
import { EFFECTS, FOODS, MAX_EFFECTS, MAX_LABEL, SHAPES, effectsProblem } from '../policies/effects.js';
import { targetsProblem } from '../policies/continuity.js';
import { actionsOf } from '../policies/shots.js';
import { MOODS, moodOf } from '../policies/moods.js';
import { repairStory, storyProblems } from '../policies/story.js';
import { SCENE_SETTINGS, SETTING_NAMES, TIMES_OF_DAY } from '../policies/sceneSettings.js';
import { WishList } from '../services/wishList.js';
import { listMusicChoices, type GenreMoods } from '../services/musicLibrary.js';

interface Input {
  brief: ContentBrief;
  previous?: Script;
  feedback?: string;
}

const SYSTEM = `You are a short-form video scriptwriter for Instagram Reels and YouTube Shorts.
You write scripts that will be rendered as stylised 3D animation with an AI voiceover.
The characters can be people, animals or both; pick whoever tells the story best.

Rules:
- Hook in the first 2 seconds: a surprising claim, question or visual. No "Hey guys". The topic is also SEEN in those
  2 seconds: an object or effect on one of the first words, or an action that shows it. A question mark alone isn't enough.
- One idea per scene; scenes 3–8 s; narration ≈ 2.5 words per second of scene duration.
- Characters must be ORIGINAL. Never use real game characters, mascots, brands or real people.
- Every visual must be achievable with a few 3D characters, a simple environment and basic actions
  (idle, walk, run, wave, talk, jump, point, dance, sit, look-around; people can also nod, shake-head,
  fold-arms, crouch, sneak, push, pick-up, throw, give, eat, stir, set-table, phone, plant, harvest, fix, get-up, shoot; an eagle can also fly, flap and screech).
- Give each character 1–3 actions per scene, in the order they happen; about one per 2–3 seconds
  (e.g. walk, look-around, talk). They follow the narration: who speaks or explains ends with talk. They share the
  scene's time, so a 3 s scene has room for one or two. get-up starts lying down, so it can only come first.
- An action that belongs to a word starts on it: { "do": "point", "at": "rainbow" }, with "at" copied from that
  scene's narration. Use it for gestures and reactions (point, jump, nod, throw), not for every action.
- Characters do things WITH each other. Aim an action with "to": { "do": "talk", "to": "<name>" } looks at that character,
  { "do": "point", "to": "effect" } points at the effect, { "do": "walk", "to": "<name>" } goes up to them,
  { "do": "give", "to": "<name>", "show": "<object>" } hands something over,
  { "do": "shoot", "to": "<name>"|"left"|"right" } shoots an arrow with a bow. Who explains something to the viewer
  talks without "to". Others look at the speaker and at new effects by themselves.
- Food is real: { "do": "eat", "show": "<food>" } eats it (a meal, steak, beans or broccoli from a plate at a table,
  the rest out of the hand), { "do": "stir", "show": "<food>" } cooks it in a pan on a stove, and
  { "do": "set-table", "show": "<food>" } puts plates with it on a table. Foods: ${FOODS.filter((f) => f !== 'frying-pan').join(', ')}, egg.
  Stove, table, pan and plates appear by themselves. Give cooking, laying the table and eating at least 4 s.
- What the narration says that somebody does is what they do in that scene, on that word: "Mia stirs the pan while Sam
  sets the table" needs stir for Mia and set-table for Sam. Animals and food that it names are on screen; name only the
  animals that are characters of the scene.
- shoot is archery: bow, quiver and arrow appear by themselves. It takes 4–5 s, so give it a scene of at least 5 s with at most
  one other action of that character, in a wide shot, outdoors. The arrow always misses a character and sticks in the
  ground beside it; never say or show that somebody is hit or hurt.
- Connect the scenes: each one follows from what happened before, with one goal or question running through the video.
  To go somewhere else, end the scene with { "do": "walk", "to": "right" }: the character leaves and walks into the next
  scene from the other side by itself. Never let them leave when the next scene is in the same place. Stay in one setting for at least two scenes unless the story moves, and give the
  characters a reason to move. Weather, a fire, a rainbow, a volcano or a tornado last as long as the place stays the same. So does the giant-sun: use it in at most one place per video.
- Show what the narration is about with effects from the list below, 0–${MAX_EFFECTS} per scene and in most scenes at least one.
  Each starts "at" the word that names it, so the viewer sees it when they hear it. Introduce an object before a
  light-beam, arrow or sparkles that belong to it. Weather, light and fire set the mood: use them when the story
  has them, and let the characters react, for example look up, point at it or run. Big events (explosion, volcano,
  tornado, meteor, earthquake) only when the narration is about them, at most one per scene, on the word that names them. Effects above the characters are only seen in a wide shot.
- "visual" describes only what the characters, setting, actions and effects of the scene can show. Nothing else
  appears on screen, so don't promise more. The narration follows the same rule: a thing it names as if the viewer can
  see it (a footprint, an egg, a tree that is eaten) is in the scene as an effect, an action or part of the setting.
  If there is no way to show it, tell it differently. This matters most for the hook: show what it is about at once.
- A picture shows what its label says: "Iron" with a steak, never with a planet. When no object fits the words, leave out
  "show" and only use the label.
- "moods" is how each character of the scene feels, which shows in their face: ${Object.keys(MOODS).join(', ')}. Let it change with
  the story (surprised by the hook, worried by a problem, happy at the end). Leave out who is just friendly.
- Film each scene in 1–3 shots of at least 2 s. "wide" shows everybody, "medium" one character from the waist up,
  "close-up" its face; "on" names that character. Start a new place with a wide shot, show feelings and punchlines
  in close-up, and use wide for actions of the whole body (jump, dance, run, throw). A wide shot lasts at most 5 s, so a longer scene
  also has a nearer one. Vary the shots between scenes.
- Who the video is about does something in every scene, not only idle. Huge animals, dinosaurs and robots can walk, eat
  (they lower their head to the plants), look-around, run and nod. Give them a close-up or medium shot at least every
  third scene, and a wide shot with a person or something of known size when the narration is about how big they are.
- Facts must be accurate; soften anything uncertain ("scientists think…"). Check every size, weight, age, number and
  record: say what it is compared with (the largest LAND animal, not the largest animal: that is the blue whale), don't
  exaggerate with comparisons ("bigger than a car") unless they are true, and avoid "always", "never" and "nonstop".
- A name must not suggest the wrong species, for example "Rex" only for a T. rex.
- Every scene happens in ONE setting from the list below; pick the one that matches where it takes place
  (e.g. anything in water → underwater or riverbank). Change setting between scenes only when the story moves.
- The video always ends with the CTA, spoken: the narration of the last scene ends with the exact text of "cta", and
  that scene is long enough for it. It is one short, natural invitation to follow that fits the topic ("Follow for more
  giant mysteries.") — no engagement bait.
- Avoid everything in this list: ${CONTENT_POLICY.blockCategories.join('; ')}.`;

/** The JSON shape we ask for. `music` is only asked for when there are music folders to choose from. */
function schema(withMusic: boolean) {
  return `{
  "title": string,
  "hook": string,
  "characters": [{ "name": string, "description": string, "kind": string }],
  "scenes": [{ "id": "s1", "durationSec": number, "narration": string, "visual": string,
               "characters": string[], "actions": { "<character name>": ["<action>" | { "do": "<action>", "at"?: "<word>", "to"?: "<character name>"|"effect"|"left"|"right", "show"?: string }, ...] },
               "moods"?: { "<character name>": string },
               "effects": [{ "effect": string, "at": "<word of the narration>", "until"?: "<word>",
                             "on"?: "left"|"center"|"right"|"<character name>", "show"?: string, "label"?: string, "split"?: boolean }],
               "shots": [{ "view": "wide"|"medium"|"close-up", "on": "<character name, not for wide>",
                           "move": "static"|"push-in"|"orbit"|"pan-left"|"pan-right" }], "onScreenText": string,
               "setting": string, "timeOfDay": "day"|"sunset"|"night" }],
  "cta": string,
  "hashtags": string[],      // without '#'
  "description": string${withMusic ? ',\n  "music": { "genre": string, "mood": string }' : ''}
}`;
}

/** The sets the renderer can build, with what each is for. */
const SETTINGS_LIST = [
  `\nSettings (scene.setting must be one of these names):`,
  ...Object.entries(SCENE_SETTINGS).map(([name, about]) => `- ${name}: ${about}`),
  `timeOfDay changes the light outdoors (day, sunset, night); underwater, cave, space and spaceship have their own light.`,
].join('\n');

/** The effects the renderer can show, with what each is for. */
const EFFECTS_LIST = [
  `\nEffects (effect.effect must be one of these names):`,
  ...Object.entries(EFFECTS).map(([name, about]) => `- ${name}: ${about}`),
  `"show" must be one of: ${SHAPES.join(', ')}. "label" has at most ${MAX_LABEL} characters.`,
  `They stay until the end of the scene unless "until" names the word after which they go.`,
].join('\n');

/** Tells the model which music folders exist, e.g. "- children: bright, calm, happy". */
function musicInstructions(choices: GenreMoods[]) {
  return [
    `\nBackground music: pick ONE genre and ONE mood that fit the topic, tone and audience.`,
    `Use only these (genre: moods):`,
    ...choices.map((c) => `- ${c.genre}: ${c.moods.join(', ')}`),
  ].join('\n');
}

export class ScriptWriterAgent implements Agent<Input, Script> {
  readonly name = 'script-writer';
  readonly description = 'Writes a scene-by-scene short-form script from a brief; revises it from validator feedback.';

  async run({ brief, previous, feedback }: Input, ctx: AgentContext): Promise<Script> {
    const version = (previous?.version ?? 0) + 1;
    const language = brief.language ?? 'English';
    // The music folders are read on every run, so a new genre or mood folder is picked up automatically.
    const musicChoices = listMusicChoices(ctx.config.tts.musicDir);
    const withMusic = musicChoices.length > 0;
    const prompt = [
      `Topic: ${brief.topic}`,
      `Audience: ${brief.audience ?? 'general, 13+'}`,
      `Tone: ${brief.tone ?? 'curious, upbeat, fast-paced'}`,
      `Language: ${language}`,
      `Target total duration: ${brief.targetDurationSec}s (±15%)`,
      `Visual style of the whole video: ${VIDEO_STYLES[brief.style].look}`,
      previous && feedback ? `\nThe previous draft was REJECTED by content review.\nPrevious draft:\n${JSON.stringify(previous)}\n\nReviewer feedback (fix ALL of it):\n${feedback}` : '',
      SETTINGS_LIST,
      EFFECTS_LIST,
      withMusic ? musicInstructions(musicChoices) : '',
      `\nReturn JSON matching:\n${schema(withMusic)}`,
    ].filter(Boolean).join('\n');

    const wishes = new Map<string, Wish>(); // of every answer, also of one that is corrected later
    let first = true; // what only makes it better is asked for once; a script isn't lost for it
    const written = withInvitation(await ctx.llm.json<Omit<Script, 'version'>>({
      task: 'script.write',
      system: SYSTEM,
      prompt,
      maxTokens: 8000,
      reasoning: 'medium',
      validate: (s) => {
        for (const w of wishesIn(s?.scenes)) wishes.set(`${w.kind} ${w.name}`, w);
        const problems = [validateScript(s, brief) ?? validateMusic(s, musicChoices), ...(first ? [directionProblem(s), ...storyProblems(s, language)] : [])].filter(Boolean);
        first = false;
        return problems.length ? problems.join('; ') : undefined;
      },
      // one effect that doesn't exist isn't worth losing the script
      repair: (s) => {
        if (!Array.isArray(s?.scenes)) return s;
        const fixed = s.scenes.map(repairEffects);
        const changes = fixed.flatMap((f) => f.changes);
        if (changes.length) ctx.log(`effects adjusted: ${changes.join('; ')}`);
        return { ...s, scenes: fixed.map((f) => f.scene) };
      },
      mock: () => mockScript(brief, version, musicChoices),
    }).finally(() => rememberWishes([...wishes.values()], ctx)));
    const { script: draft, changes } = repairStory({ ...written, scenes: written.scenes.map(withKnownMoods) }, language);
    if (changes.length) ctx.log(`scenes adjusted: ${changes.join('; ')}`);
    const script: Script = { ...draft, version };
    ctx.log(`script v${version} written`, {
      scenes: script.scenes.length,
      seconds: totalDuration(script),
      music: script.music ? `${script.music.genre}/${script.music.mood}` : 'none',
    });
    return script;
  }
}

/** Only the faces there are, of who is in the scene. */
function withKnownMoods(scene: Scene): Scene {
  if (!scene.moods) return scene;
  const moods = scene.characters.flatMap((c) => {
    const mood = moodOf(scene.moods?.[c]);
    return mood ? [[c, mood] as const] : [];
  });
  return { ...scene, moods: Object.fromEntries(moods) };
}

/** Keeps what doesn't exist yet for `contentflow wishes`. A list that can't be written must not stop a video. */
function rememberWishes(wishes: Wish[], ctx: AgentContext) {
  if (!wishes.length) return;
  ctx.log(`asked for what doesn't exist yet: ${wishes.map((w) => w.name).join(', ')}`);
  try {
    new WishList(ctx.config.dataDir).add(wishes, ctx.job);
  } catch (e) {
    ctx.log(`could not save the wish list: ${e}`);
  }
}

export const totalDuration = (s: Pick<Script, 'scenes'>) => s.scenes.reduce((t, x) => t + x.durationSec, 0);

function validateScript(s: Omit<Script, 'version'>, brief: ContentBrief): string | undefined {
  if (!s?.scenes?.length) return 'scenes[] is empty';
  if (!s.characters?.length) return 'characters[] is empty';
  const names = new Set(s.characters.map((c) => c.name));
  for (const sc of s.scenes) {
    if (!(sc.durationSec >= 2 && sc.durationSec <= LONGEST_SCENE)) return `${sc.id}: durationSec must be 2–12`;
    const unknown = sc.characters.filter((c) => !names.has(c));
    if (unknown.length) return `${sc.id}: unknown characters ${unknown.join(', ')}`;
    if (!SETTING_NAMES.includes(sc.setting!)) return `${sc.id}: setting "${sc.setting}" is not one of: ${SETTING_NAMES.join(', ')}`;
    if (!TIMES_OF_DAY.includes(sc.timeOfDay!)) return `${sc.id}: timeOfDay "${sc.timeOfDay}" must be one of: ${TIMES_OF_DAY.join(', ')}`;
    const wps = sc.narration.split(/\s+/).length / sc.durationSec;
    if (wps < 1.6 || wps > 3.4) return `${sc.id}: narration pace ${wps.toFixed(1)} words/s — keep it between 1.6 and 3.4 (adjust durationSec or the line)`;
  }
  const details = s.scenes.flatMap((sc) => [effectsProblem(sc), targetsProblem(sc)]).filter(Boolean);
  if (details.length) return details.join('; ');
  const total = totalDuration(s);
  if (Math.abs(total - brief.targetDurationSec) > brief.targetDurationSec * 0.25) {
    return `total duration ${total}s is too far from target ${brief.targetDurationSec}s`;
  }
  return undefined;
}

const plainWords = (text?: string) => (text ?? '').toLowerCase().replace(/['’]/g, '').split(/[^\p{L}\p{M}\p{N}]+/u).filter(Boolean).join(' ');

/** Whether the video ends with the invitation to follow. */
const invites = (s: Pick<Script, 'scenes' | 'cta'>) => !plainWords(s.cta) || ` ${plainWords(s.scenes.at(-1)?.narration)}`.endsWith(` ${plainWords(s.cta)}`);

/** Only idles, or stands and talks: fine for a scene, dull for a whole video. */
const STANDING = /^(idle|talk|look-around)$/;
const NEAR_EVERY = 3;

/** What makes a correct script dull or unfinished. Returning a message asks the model to improve it. */
export function directionProblem(s: Pick<Script, 'scenes' | 'cta' | 'characters'>): string | undefined {
  if (!Array.isArray(s?.scenes) || !Array.isArray(s.characters)) return undefined;
  const problems: string[] = [];
  if (!s.cta) problems.push('"cta" is missing: one short invitation to follow');
  else if (!invites(s)) problems.push(`${s.scenes.at(-1)?.id}: the narration of the last scene must end with the exact text of "cta": "${s.cta}"`);
  for (const { name } of s.characters) {
    const seen = s.scenes.filter((sc) => sc.characters?.includes(name));
    if (seen.length < NEAR_EVERY) continue;
    if (seen.every((sc) => actionsOf(sc, name).every((a) => STANDING.test(a)))) problems.push(`${name} is in ${seen.length} scenes and only stands there: give it something to do that fits the story (walk, eat, point, jump…)`);
    if (!seen.some((sc) => sc.shots?.some?.((shot) => shot?.view !== 'wide' && shot?.on === name))) problems.push(`${name} is in ${seen.length} scenes but never seen from near: add a medium or close-up shot "on" ${name}`);
  }
  return problems.length ? problems.join('; ') : undefined;
}

const LONGEST_SCENE = 12;

/** Makes sure the invitation is spoken, also when the model forgot it twice. */
export function withInvitation<T extends Pick<Script, 'scenes' | 'cta'>>(s: T): T {
  if (invites(s)) return s;
  const last = s.scenes.at(-1)!;
  const narration = `${last.narration.trim().replace(/([^.!?…。！？।])$/, '$1.')} ${s.cta.trim()}`;
  const durationSec = Math.min(LONGEST_SCENE, Math.round((last.durationSec + s.cta.trim().split(/\s+/).length / 2.5) * 10) / 10);
  return { ...s, scenes: [...s.scenes.slice(0, -1), { ...last, narration, durationSec }] };
}

/** The chosen genre and mood must be real folder names. Returning a message asks the model to fix it. */
function validateMusic(s: Omit<Script, 'version'>, choices: GenreMoods[]): string | undefined {
  if (!choices.length) return undefined; // no music folders, nothing to choose
  const genres = choices.map((c) => c.genre);
  const moods = [...new Set(choices.flatMap((c) => c.moods))];
  if (!s.music) return `music is missing: add "music": { "genre": one of ${genres.join(', ')}, "mood": one of ${moods.join(', ')} }`;
  if (!genres.includes(s.music.genre)) return `music.genre "${s.music.genre}" is not one of: ${genres.join(', ')}`;
  if (!moods.includes(s.music.mood)) return `music.mood "${s.music.mood}" is not one of: ${moods.join(', ')}`;
  return undefined;
}

// --------------------------------------------------------------------------
// Dry-run content. v1 deliberately contains engagement bait so you can watch the
// validator reject it and the writer fix it on v2.
function mockScript(brief: ContentBrief, version: number, musicChoices: GenreMoods[]): Omit<Script, 'version'> {
  const t = brief.topic;
  // the octopus story goes underwater, the blocky kid's stays on land
  const cartoon = brief.style === 'cartoon';
  const hero = cartoon ? { name: 'Ollie', kind: 'octopus', description: 'a curious orange octopus with big friendly eyes' }
    : { name: 'Bix', kind: 'blocky-kid', description: 'a cheerful blocky kid with a red cap and backpack' };
  const sidekick = { name: 'Professor Pip', kind: 'owl', description: 'a tiny wise owl wearing round glasses' };
  const home = cartoon ? 'underwater' : 'meadow';
  const beats: { narration: string; visual: string; act: string; cam: string; text: string; fx?: SceneEffect[] }[] = [
    { narration: `Wait — did you know this about ${t.toLowerCase()}? Most people get it wrong.`, visual: `${hero.name} freezes mid-step and stares at camera`, act: 'look-around', cam: 'push-in', text: 'Wait… what?', fx: [{ effect: 'sparkles', on: hero.name }, { effect: 'question-mark', at: 'wrong', on: hero.name }] },
    { narration: `${sidekick.name} explains the first big reason, and it is stranger than you think.`, visual: `${sidekick.name} lands on a branch and points at a floating diagram`, act: 'point', cam: 'orbit', text: 'Reason #1', fx: [{ effect: 'picture', at: 'first', show: 'light-bulb', label: '#1' }] },
    { narration: `Here is the second clue. It changes everything about how we see it.`, visual: `${hero.name} walks through a glowing tunnel of facts`, act: 'walk', cam: 'pan-left', text: 'Reason #2', fx: [{ effect: 'object', at: 'clue', show: 'magnifying-glass' }, { effect: 'sparkles', at: 'changes' }] },
    { narration: `Scientists think this helped them survive for millions of years.`, visual: `Both characters watch a timeline animate across the sky`, act: 'idle', cam: 'static', text: 'Millions of years' },
    { narration: `So next time someone asks, you will know the real answer.`, visual: `${hero.name} high-fives ${sidekick.name}`, act: 'wave', cam: 'push-in', text: 'Now you know', fx: [{ effect: 'rainbow', at: 'know' }] },
    { narration: `There is even more to this story, and it gets weirder.`, visual: `Camera pulls back to reveal a huge world`, act: 'jump', cam: 'orbit', text: 'Part 2 soon' },
  ];
  const cta = version === 1 ? 'Comment "MORE" to get part 2!' : 'Follow so you catch part 2.';
  // pace each scene to its narration (~2.5 words/s) and repeat beats until the target length
  const scenes: Script['scenes'] = [];
  for (let i = 0, total = 0; total < brief.targetDurationSec - 2 - cta.split(' ').length / 2.5; i++) {
    const b = beats[i % beats.length];
    const chars = i % 2 ? [hero.name, sidekick.name] : [hero.name];
    const durationSec = Math.round((b.narration.split(/\s+/).length / 2.5 + 0.6) * 10) / 10;
    total += durationSec;
    scenes.push({
      id: `s${i + 1}`, durationSec, narration: b.narration, visual: b.visual, characters: chars,
      actions: Object.fromEntries(chars.map((c) => [c, c === hero.name ? [b.act === 'point' ? { do: 'point', to: 'effect' } : b.act, 'talk'] : [i % 4 === 1 ? 'jump' : 'idle', { do: 'talk', to: hero.name }]])),
      shots: [{ view: 'wide', move: b.cam as 'static' }, { view: i % 3 ? 'medium' : 'close-up', on: chars[chars.length - 1], move: 'push-in' }], onScreenText: b.text,
      effects: b.fx,
      moods: i === 0 ? { [hero.name]: 'surprised' } : i % 3 ? undefined : { [hero.name]: 'happy' },
      setting: i === 3 ? 'beach' : home, timeOfDay: i === 4 ? 'sunset' : 'day',
    });
  }
  return {
    title: `${t}, explained`,
    hook: beats[0].narration,
    characters: [hero, sidekick],
    ...withInvitation({ scenes, cta }),
    hashtags: ['science', 'didyouknow', 'learnsomething', 'animation', '3danimation', 'facts'],
    description: `A quick animated explainer: ${t}.`,
    music: mockMusic(musicChoices),
  };
}

/** Dry run: prefer children/happy (fits the upbeat mock script), otherwise the first folder there is. */
function mockMusic(choices: GenreMoods[]): Script['music'] {
  if (!choices.length) return undefined;
  const children = choices.find((c) => c.genre === 'children' && c.moods.includes('happy'));
  if (children) return { genre: 'children', mood: 'happy' };
  return { genre: choices[0].genre, mood: choices[0].moods[0] };
}
