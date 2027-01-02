import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import test from 'node:test';
import { captionsFor } from '../src/agents/audioGenerator.js';
import { sceneLength } from '../src/agents/voiceRecorder.js';
import type { Scene, SceneEffect, SpokenWord } from '../src/core/types.js';
import { EFFECT_NAMES, FOODS, NOT_IN, SHAPES, effectsProblem, startOf, timeOf, timedEffects } from '../src/policies/effects.js';
import { actionListOf, startsOf } from '../src/policies/shots.js';
import { spreadWords, wordsFrom } from '../src/services/tts/tts.js';

const words: SpokenWord[] = ['Look', 'up—there’s', 'a', 'Rainbow,', 'right', 'there!'].map((text, i) => ({ text, start: i, end: i + 0.8 }));
const scene = (extra: Partial<Scene> = {}): Scene => ({
  id: 's1', durationSec: 6, narration: words.map((w) => w.text).join(' '), visual: '', characters: ['Ana'], setting: 'meadow', ...extra,
});

test('finds when a word or phrase is said, whatever its spelling', () => {
  assert.equal(timeOf('rainbow', words)?.start, 3);
  assert.equal(timeOf("there's a", words)?.start, 1);
  assert.equal(timeOf('a rainbow', words)?.end, 3.8);
  assert.equal(timeOf('bow', words), undefined);
  assert.equal(timeOf('', words), undefined);
  assert.equal(startOf('look', words), 0); // never before the scene
});

test('joins timed characters into the words of the text', () => {
  const text = 'Hi  you!';
  const characters = [...text];
  const a = { characters, character_start_times_seconds: characters.map((_, i) => i), character_end_times_seconds: characters.map((_, i) => i + 1) };
  assert.deepEqual(wordsFrom(a, text), [{ text: 'Hi', start: 0, end: 2 }, { text: 'you!', start: 4, end: 8 }]);
  assert.equal(wordsFrom(a, 'Hello you!'), undefined);
  assert.equal(wordsFrom(null, text), undefined);
});

test('estimated word times fill the recording in order', () => {
  const spread = spreadWords('One, two three.', 3);
  assert.equal(spread.length, 3);
  assert.ok(spread.every((w, i) => w.end > w.start && (i === 0 || w.start >= spread[i - 1].end)));
  assert.ok(spread[2].end <= 3);
});

test('a scene is as long as its speech, in whole frames, with time to see a late effect', () => {
  assert.equal(sceneLength(scene(), 5.01, words, 30), Math.ceil(5.51 * 30) / 30);
  assert.equal(sceneLength(scene(), 0.5, words, 30), 2);
  const late = scene({ effects: [{ effect: 'sparkles', at: 'right there' }] });
  assert.ok(sceneLength(late, 4, words, 30) >= 4 - 0.15 + 1.5);
});

test('actions and effects start on their word', () => {
  const s = scene({ actions: { Ana: ['talk', { do: 'point', at: 'rainbow' }] }, effects: [{ effect: 'rain', until: 'a' }, { effect: 'rainbow', at: 'rainbow' }] });
  assert.deepEqual(startsOf(actionListOf(s, 'Ana'), words), [null, 2.85]);
  assert.deepEqual(timedEffects(s, words), [{ effect: 'rain', start: 0, end: 2.8 }, { effect: 'rainbow', start: 2.85, end: undefined }]);
});

test('reports every effect that cannot be shown', () => {
  assert.equal(effectsProblem(scene()), undefined);
  const effects = [{ effect: 'laser' }, { effect: 'object', at: 'rainbow' }, { effect: 'rainbow', at: 'thunder' }] as unknown as SceneEffect[];
  const problem = effectsProblem(scene({ effects }))!;
  assert.match(problem, /laser.*needs "show".*thunder/s);
  assert.match(effectsProblem(scene({ setting: 'office', effects: [{ effect: 'rain' }] }))!, /can't be rain/);
  assert.match(effectsProblem(scene({ effects: [{ effect: 'shower' }] }))!, /needs "show"/);
});

test('captions follow the words', () => {
  assert.deepEqual(captionsFor(words, 10), [
    { start: 10, end: 15, text: 'Look up—there’s a Rainbow, right' },
    { start: 15, end: 15.8, text: 'there!' },
  ]);
});

test('Blender knows every effect and object, and the same places where they cannot be', async () => {
  const [effects, weather, events, objects, sun, foods] = await Promise.all(['effects', 'weather', 'events', 'objects', 'giantsun', 'food'].map((f) => readFile(`blender/${f}.py`, 'utf8')));
  const makers = [effects, weather, events].map((text) => text.match(/^MAKERS = \{[^}]*\}/m)![0]).join();
  for (const name of EFFECT_NAMES) assert.ok(makers.includes(`"${name}":`), `no maker for ${name}`);
  const food = foods.match(/^NAMES = \(([^)]*)\)/m)![1].match(/[a-z-]+/g)!;
  assert.deepEqual(food, [...FOODS]);
  for (const list of ['REAL', 'PLAIN']) {
    const made = objects.match(new RegExp(`^${list} = \\{[^}]*\\}`, 'm'))![0];
    for (const name of SHAPES) assert.ok(made.includes(`"${name}":`) || (made.includes('food.') && food.includes(name)), `no ${name} in ${list}`);
  }
  const places = (text: string) => text.match(/^NOT_IN = \(([^)]*)\)/m)![1].match(/[a-z-]+/g)!.sort();
  assert.deepEqual(places(sun), [...NOT_IN['giant-sun']!].sort());
  const there = [weather, events, effects].map((text) => text.slice(text.indexOf('NOT_IN = '))).join();
  for (const name of Object.keys(NOT_IN)) assert.ok(there.includes(`"${name}"`), `${name} is missing in NOT_IN`);
});
