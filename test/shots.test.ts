import assert from 'node:assert/strict';
import test from 'node:test';
import type { Scene } from '../src/core/types.js';
import { actionsOf, shotsOf } from '../src/policies/shots.js';

const scene = (extra: Partial<Scene>): Scene => ({ id: 's1', durationSec: 8, narration: '', visual: '', characters: ['Ana', 'Bo'], ...extra });

test('reads one action (older scripts), several, or none', () => {
  const s = scene({ actions: { Ana: 'wave', Bo: ['walk', 'talk'] } });
  assert.deepEqual(actionsOf(s, 'Ana'), ['wave']);
  assert.deepEqual(actionsOf(s, 'Bo'), ['walk', 'talk']);
  assert.deepEqual(actionsOf(scene({ actions: { Ana: [] } }), 'Ana'), ['idle']);
  assert.deepEqual(actionsOf(scene({}), 'Ana'), ['idle']);
});

test('plans shots for a scene without any: everybody, who speaks, who listens', () => {
  const shots = shotsOf(scene({ actions: { Bo: ['walk', 'talk'] }, camera: 'orbit' }));
  assert.deepEqual(shots.map((s) => [s.view, s.on, s.move]), [['wide', undefined, 'orbit'], ['medium', 'Bo', 'push-in'], ['close-up', 'Ana', 'static']]);
  assert.equal(shotsOf(scene({ durationSec: 3 })).length, 1);
  assert.equal(shotsOf(scene({ characters: [] })).length, 1);
});

test('keeps what can be filmed of the script’s own shots', () => {
  const written = [{ view: 'close-up', on: 'Nobody', move: 'spin' }, { view: 'top' }, { view: 'wide', on: 'Ana' }, { view: 'medium', on: 'Ana', move: 'orbit' }];
  const shots = shotsOf(scene({ actions: { Bo: 'talk' }, shots: written as Scene['shots'] }));
  assert.deepEqual(shots, [{ view: 'close-up', on: 'Bo', move: 'static' }, { view: 'wide', move: 'static' }, { view: 'medium', on: 'Ana', move: 'orbit' }]);
  assert.equal(shotsOf(scene({ durationSec: 4, shots: written as Scene['shots'] })).length, 2);
});
