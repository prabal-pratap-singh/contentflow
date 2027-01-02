import assert from 'node:assert/strict';
import test from 'node:test';
import { effectsProblem } from '../src/policies/effects.js';
import { repairEffects } from '../src/policies/effectRepair.js';
import { stage, targetsProblem } from '../src/policies/continuity.js';
import { moodOf } from '../src/policies/moods.js';
import { actionsOf } from '../src/policies/shots.js';
import { deedsIn, fits, foodOf, repairStory, servingOf, storyProblems } from '../src/policies/story.js';
import type { Scene, Script } from '../src/core/types.js';

const scene = (id: string, narration: string, extra: Partial<Scene> = {}): Scene => ({
  id, durationSec: 5, narration, visual: '', characters: ['Mia', 'Sam'], setting: 'kitchen', timeOfDay: 'day', actions: { Mia: ['talk'], Sam: ['idle'] }, ...extra,
});
const script = (...scenes: Scene[]): Script => ({
  version: 1, title: 'Why we need protein', hook: '', characters: [{ name: 'Mia', kind: 'woman', description: '' }, { name: 'Sam', kind: 'man', description: '' }, { name: 'Daisy', kind: 'dairy-cow', description: '' }],
  scenes, cta: '', hashtags: [], description: '',
});
/** A first scene with which nothing is wrong, so that only the others count. */
const opening = scene('s0', 'Steak again tonight?', { effects: [{ effect: 'object', show: 'steak', at: 'steak' }], setting: 'office' });

test('nobody leaves when the next scene is in the same place', () => {
  const goes = { Mia: ['talk', { do: 'walk', to: 'right' }], Sam: [{ do: 'walk', to: 'right' }] };
  const s = script(opening, scene('s1', 'Come along.', { actions: goes }), scene('s2', 'Here we are.'));
  assert.match(storyProblems(s).join(), /s1: Mia and Sam walk out of the picture/);
  const fixed = repairStory(s).script;
  assert.deepEqual(fixed.scenes[1].actions, { Mia: [{ do: 'talk' }], Sam: ['idle'] });
  assert.deepEqual(storyProblems(fixed), []);
  assert.equal(stage(fixed).get('s2')!.enter.Mia, 'here');
  const moves = script(opening, scene('s1', 'Come along.', { actions: goes }), scene('s2', 'Here we are.', { setting: 'farm' }));
  assert.equal(repairStory(moves).script, moves); // they go somewhere else
});

test('what the narration says that somebody does is done, on that word', () => {
  const line = scene('s1', 'Mia stirs the pan while Sam sets the table.');
  assert.deepEqual(deedsIn(line), [{ who: 'Mia', do: 'stir', at: 'stirs' }, { who: 'Sam', do: 'set-table', at: 'sets' }]);
  const s = script(opening, line);
  assert.match(storyProblems(s).join(), /give Mia the action \{ "do": "stir", "at": "stirs" \}/);
  const fixed = repairStory(s).script;
  assert.deepEqual(actionsOf(fixed.scenes[1], 'Mia'), ['stir', 'talk']);
  assert.deepEqual(actionsOf(fixed.scenes[1], 'Sam'), ['set-table']);
  assert.deepEqual(storyProblems(fixed), []);
  assert.deepEqual(deedsIn(scene('x', 'Sam quickly runs to the cow.')), [{ who: 'Sam', do: 'run', at: 'runs' }]);
  for (const other of ['Mia runs out of time.', 'Sam hopes for more.', 'Mia can jump.', 'Sam never runs.', "Mia's friend Sam, running late.", 'Ask Mia. Running helps.', 'Sam friend']) assert.deepEqual(deedsIn(scene('x', other)), [], other);
  assert.deepEqual(deedsIn(scene('x', 'Mia stirs.', { setting: 'meadow' })), []); // no stove there
});

test('a sign shows what its words say', () => {
  for (const [show, label] of [['steak', 'Iron + B12'], ['clock', '5 million'], ['star', '#1'], ['planet', 'Mars'], ['flame', '300 kcal'], ['milk', 'Calcium'], ['dinosaur-footprint', 'T. rex']]) assert.ok(fits(show, label), `${show} ${label}`);
  for (const [show, label] of [['raindrop', 'Amino Acids'], ['planet', 'Iron'], ['rocket', 'Protein']]) assert.ok(!fits(show, label), `${show} ${label}`);
  const s = script(opening, scene('s1', 'They build you.', { effects: [{ effect: 'picture', show: 'raindrop', label: 'Amino Acids', at: 'build' }] }));
  assert.match(storyProblems(s).join(), /raindrop on the card doesn't belong/);
  assert.deepEqual(repairStory(s).script.scenes[1].effects, [{ effect: 'picture', label: 'Amino Acids', at: 'build' }]);
  assert.equal(repairStory(s, 'Spanish').script, s); // the words are only known in English
});

test('food and animals that are named are there', () => {
  const s = script(opening, scene('s1', 'But beans have protein too.'), scene('s2', 'Farms raise cattle and pigs.', { characters: ['Mia', 'Daisy'] }), scene('s3', 'It is bigger than an elephant.'));
  const problems = storyProblems(s).join('\n');
  assert.match(problems, /s1: the narration is about beans/);
  assert.match(problems, /s2: the narration presents pig that isn't there/);
  assert.doesNotMatch(problems, /s3/);
  const fixed = repairStory(s).script.scenes[1];
  assert.deepEqual(fixed.effects, [{ effect: 'object', show: 'beans', at: 'beans' }]);
  assert.equal(effectsProblem(fixed), undefined);
  assert.equal(foodOf('A life without meat'), undefined);
  assert.equal(foodOf('The tectonic plates move'), undefined);
});

test('the topic is seen in the first two seconds', () => {
  const s = script(scene('s1', 'Have you ever wondered why people eat so much meat?', { effects: [{ effect: 'question-mark', at: 'wondered' }] }));
  assert.match(storyProblems(s).join(), /s1: nothing happens in the first 2 seconds/);
  const fixed = repairStory(s).script;
  assert.ok(fixed.scenes[0].effects!.some((e) => e.show === 'steak' && !e.at));
  assert.deepEqual(storyProblems(fixed), []);
  const late = script(scene('s1', 'Have you ever wondered about all that meat?', { effects: [{ effect: 'object', show: 'steak', at: 'meat' }] }));
  assert.deepEqual(repairStory(late).script.scenes[0].effects, [{ effect: 'object', show: 'steak' }]);
  assert.equal(late.scenes[0].effects![0].at, 'meat'); // the original stays as it was
  assert.doesNotMatch(storyProblems(script(scene('s1', 'Wow.', { actions: { Mia: ['run'], Sam: ['idle'] } }))).join(), /first 2 seconds/);
});

test('who eats or cooks has something to eat or cook', () => {
  const at = (narration: string, setting: Scene['setting'] = 'kitchen') => scene('s', narration, { setting });
  assert.equal(servingOf({ do: 'eat' }, at('So good.')), 'meal');
  assert.equal(servingOf({ do: 'eat' }, at('So good.', 'farm')), 'apple');
  assert.equal(servingOf({ do: 'eat' }, at('Cheese is milk.')), 'cheese');
  assert.equal(servingOf({ do: 'eat', show: 'frying-pan' }, at('So good.')), 'meal');
  assert.equal(servingOf({ do: 'stir' }, at('Dinner time.')), 'steak');
  assert.equal(servingOf({ do: 'talk' }, at('Cheese.')), undefined);
  assert.equal(servingOf({ do: 'give', show: 'heart' }, at('Cheese.')), 'heart');
  const asked = scene('s', 'So good.', { actions: { Mia: [{ do: 'eat', show: 'pasta' }], Sam: [{ do: 'stir', show: 'red meat' }] } });
  assert.match(targetsProblem(asked)!, /"show" must be one of: steak/);
  const fixed = repairEffects(asked).scene;
  assert.deepEqual(fixed.actions, { Mia: [{ do: 'eat' }], Sam: [{ do: 'stir', show: 'steak' }] });
  assert.equal(targetsProblem(fixed), undefined);
});

test('moods have other names too, and a broken script does not stop the check', () => {
  assert.deepEqual(['happy', 'Excited', 'scared', 'blue', undefined].map(moodOf), ['happy', 'happy', 'worried', undefined, undefined]);
  for (const broken of [{}, { scenes: [{}], characters: [] }, { scenes: [scene('s1', 'Hi', { effects: {} as never })], characters: [] }]) assert.deepEqual(storyProblems(broken as never), []);
});
