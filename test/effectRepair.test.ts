import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import assert from 'node:assert/strict';
import test from 'node:test';
import { ScriptWriterAgent } from '../src/agents/scriptWriter.js';
import type { AgentContext } from '../src/core/agent.js';
import type { Scene, SceneEffect, Script } from '../src/core/types.js';
import { askForJson, type JsonRequest } from '../src/llm/llm.js';
import { targetsProblem } from '../src/policies/continuity.js';
import { repairEffects, wishesIn } from '../src/policies/effectRepair.js';
import { effectsProblem } from '../src/policies/effects.js';
import { WishList } from '../src/services/wishList.js';

const scene = (effects: unknown, extra: Partial<Scene> = {}): Scene => ({
  id: 's1', durationSec: 6, narration: 'Look up there is a rainbow', visual: '', characters: ['Ana', 'Pip'], setting: 'meadow', effects: effects as SceneEffect[], ...extra,
});
const repaired = (effects: unknown, extra: Partial<Scene> = {}) => {
  const s = scene(effects, extra);
  const out = repairEffects(s).scene;
  assert.equal(effectsProblem(out), undefined);
  return (out.effects ?? []).map((e) => [e.effect, e.show].filter(Boolean).join(' '));
};

test('an effect that does not exist becomes the closest one, or none', () => {
  assert.deepEqual(repaired([{ effect: 'laser', at: 'rainbow' }, { effect: 'Heavy Rain' }, { effect: 'snow-storm' }]), ['light-beam', 'rain', 'snow']);
  assert.deepEqual(repaired([{ effect: 'firework' }, { effect: 'rocket' }, { effect: 'hearts' }]), ['fireworks', 'object rocket', 'shower heart']);
  assert.deepEqual(repaired([{ effect: 'object', show: 'earth' }, { effect: 'object', show: 'dinosaur' }, { effect: 'picture', show: 'dinosaur', label: 'T-Rex' }]), ['object planet', 'picture']);
  assert.deepEqual(repaired([{ effect: 'hologram' }, { effect: '' }, null]), []);
  assert.deepEqual(repaired('rain'), []);
});

test('the rest of a wrong effect is mended too', () => {
  const [e] = repairEffects(scene([{ effect: 'rainbow', at: 'thunder', until: 'up', on: 'Nobody' }])).scene.effects!;
  assert.deepEqual(e, { effect: 'rainbow', until: 'up' });
  assert.deepEqual(repaired([{ effect: 'twister' }], { setting: 'kitchen' }), []); // not under a roof
  assert.deepEqual(repaired([{ effect: 'laser' }, { effect: 'spotlight' }]), ['light-beam']); // not twice
  assert.equal(repaired([{ effect: 'rain' }, { effect: 'fog' }, { effect: 'leaves' }, { effect: 'bubbles' }]).length, 3);
  const given = repairEffects(scene([], { actions: { Ana: [{ do: 'give', to: 'Pip', show: 'diamond' as never }], Pip: [{ do: 'give', to: 'Ana', show: 'pizza' as never }] } })).scene;
  assert.deepEqual(given.actions, { Ana: [{ do: 'give', to: 'Pip', show: 'crystal' }], Pip: [{ do: 'talk', to: 'Ana' }] });
  assert.equal(targetsProblem(given), undefined);
});

test('what is right stays exactly as it is', () => {
  const good = scene([{ effect: 'rain' }, { effect: 'object', show: 'atom', at: 'up' }], { actions: { Ana: ['talk'] } });
  assert.equal(repairEffects(good).scene, good);
  assert.deepEqual(wishesIn([good, scene([{ effect: 'Sun Rays' }])]), []);
});

test('a script with an effect that does not exist still becomes a video, and the wish is kept', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'wishes-'));
  try {
    const log: string[] = [];
    let asked = 0;
    const llm = {
      json: <T>(req: JsonRequest<T>) => askForJson(req, async () => { // a model that doesn't listen
        asked++;
        const s = req.mock() as Omit<Script, 'version'>;
        s.scenes[0].effects = [{ effect: 'laser' }, { effect: 'hologram' }] as unknown as SceneEffect[];
        return JSON.stringify(s);
      }),
    };
    const ctx = { job: { id: 'j1', brief: { topic: 'Lasers' } }, config: { dataDir: dir, tts: { musicDir: join(dir, 'none') } }, llm, log: (m: string) => log.push(m) } as unknown as AgentContext;
    const brief = { topic: 'Lasers', targetDurationSec: 30, platforms: [], style: 'cartoon' } as never;
    const script = await new ScriptWriterAgent().run({ brief, previous: undefined, feedback: undefined } as never, ctx);
    assert.equal(asked, 2); // it did get its chance
    assert.deepEqual(script.scenes[0].effects, [{ effect: 'light-beam' }]);
    assert.match(log.join('\n'), /laser → light-beam.*left out hologram/s);

    await new ScriptWriterAgent().run({ brief } as never, ctx); // the same video again
    const list = new WishList(dir);
    assert.deepEqual(list.all().map((w) => [w.name, w.instead, w.videos.length]).sort(), [['hologram', undefined, 1], ['laser', 'light-beam', 1]]);
    list.add([{ kind: 'effect', name: 'laser' }], { id: 'j2', brief: { topic: 'More' } });
    assert.equal(list.all()[0].videos.length, 2);
    list.add([{ kind: 'effect', name: 'rain' }], { id: 'j2', brief: { topic: 'More' } });
    assert.ok(!list.all().some((w) => w.name === 'rain')); // exists by now
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('other mistakes are still an error', async () => {
  const req = { task: 't', system: '', prompt: '', mock: () => 0, validate: () => 'too short', repair: (v: number) => v };
  await assert.rejects(askForJson(req, async () => '{}'), /too short/);
});

test('the giant sun needs a sunset and a free view', () => {
  const at = (setting: Scene['setting'], timeOfDay: Scene['timeOfDay'], effect = 'giant-sun') =>
    ({ id: 's1', durationSec: 5, narration: 'It was huge.', visual: '', characters: ['Dot'], setting, timeOfDay, effects: [{ effect }] }) as unknown as Scene;
  assert.equal(effectsProblem(at('cliff', 'sunset')), undefined);
  assert.match(effectsProblem(at('cliff', 'day'))!, /sunset/);
  const repaired = repairEffects(at('desert', 'night', 'big sun'));
  assert.equal(repaired.scene.timeOfDay, 'sunset');
  assert.deepEqual(repaired.scene.effects, [{ effect: 'giant-sun' }]);
  const forest = repairEffects(at('forest', 'day'));
  assert.equal(forest.scene.timeOfDay, 'day');
  assert.deepEqual(forest.scene.effects, []);
});
