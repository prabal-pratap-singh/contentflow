import assert from 'node:assert/strict';
import test from 'node:test';
import type { Scene, Script } from '../src/core/types.js';
import { stage, targetsProblem } from '../src/policies/continuity.js';

const scene = (id: string, extra: Partial<Scene> = {}): Scene => ({
  id, durationSec: 7, narration: '', visual: '', characters: ['Ana', 'Bo'], setting: 'meadow', timeOfDay: 'day', shots: [{ view: 'wide' }, { view: 'medium', on: 'Ana' }], ...extra,
});
const staged = (...scenes: Scene[]) => [...stage({ title: 'T', scenes } as Script).values()];

test('who leaves on the right comes into the next place from the left', () => {
  const [, next] = staged(scene('s1', { actions: { Ana: ['talk', { do: 'walk', to: 'right' }] } }), scene('s2', { setting: 'forest', actions: { Ana: ['talk'], Bo: ['walk'] } }));
  assert.equal(next.enter.Ana, 'left');
  assert.deepEqual(next.actions.Ana.map((a) => a.do), ['walk', 'talk']);
  assert.equal(next.enter.Bo, undefined);
});

test('in the same place everybody stays where they were, and newcomers walk in', () => {
  const [a, b] = staged(scene('s1', { characters: ['Ana'] }), scene('s2', { characters: ['Bo', 'Ana'], actions: { Bo: ['run'] } }));
  assert.equal(a.place, b.place);
  assert.deepEqual(b.order, ['Ana', 'Bo']); // Ana keeps her side
  assert.deepEqual(b.enter, { Ana: 'here', Bo: 'right' });
  assert.deepEqual(b.actions.Bo.map((x) => x.do), ['run']); // no second walk
});

test('a short scene has no time to walk in', () => {
  const [, b] = staged(scene('s1', { characters: ['Ana'] }), scene('s2', { durationSec: 2.5, actions: { Bo: ['talk'] } }));
  assert.equal(b.enter.Bo, undefined);
  assert.deepEqual(b.actions.Bo.map((x) => x.do), ['talk']);
});

test('no cut between two wide views of the same place', () => {
  const wide = { shots: [{ view: 'wide' as const }] };
  const [, same, elsewhere] = staged(scene('s1', wide), scene('s2', { ...wide, actions: { Bo: ['talk'] } }), scene('s3', { ...wide, setting: 'forest' }));
  assert.deepEqual(same.shots.map((s) => [s.view, s.on]), [['medium', 'Bo']]);
  assert.equal(elsewhere.shots[0].view, 'wide');
});

test('a rainbow lasts while the place stays the same', () => {
  const all = staged(scene('s1', { effects: [{ effect: 'rainbow' }, { effect: 'rain', until: 'x' }] }), scene('s2'), scene('s3'), scene('s4', { setting: 'forest' }));
  assert.deepEqual(all.map((s) => s.lasting.map((e) => e.effect)), [[], ['rainbow'], ['rainbow'], []]);
});

test('reports actions that are aimed at nothing', () => {
  assert.equal(targetsProblem(scene('s1', { actions: { Ana: [{ do: 'talk', to: 'Bo' }, { do: 'run', to: 'left' }] } })), undefined);
  const problem = targetsProblem(scene('s1', { actions: { Ana: [{ do: 'walk', to: 'right' }, { do: 'talk', to: 'Cy' }], Bo: [{ do: 'give', to: 'Ana' }] } }))!;
  assert.match(problem, /must be the last action.*"to" must be.*needs "show"/s);
});

test('shooting with the bow needs time, and somebody or a side to aim at', () => {
  const shoot = (to: string, durationSec: number) => targetsProblem(scene('s1', { durationSec, actions: { Ana: [{ do: 'shoot', to }] } }));
  assert.equal(shoot('Bo', 6), undefined);
  assert.equal(shoot('right', 6), undefined);
  assert.match(shoot('effect', 6)!, /can't be aimed at an effect/);
  assert.match(shoot('Bo', 2)!, /at least 4 s/);
});
