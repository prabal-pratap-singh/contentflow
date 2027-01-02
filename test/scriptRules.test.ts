import assert from 'node:assert/strict';
import test from 'node:test';
import { ContentValidatorAgent } from '../src/agents/contentValidator.js';
import { ScriptWriterAgent, directionProblem, withInvitation } from '../src/agents/scriptWriter.js';
import { MockLLM } from '../src/llm/llm.js';
import type { AgentContext } from '../src/core/agent.js';
import type { Scene, Script, ValidationIssue } from '../src/core/types.js';
import { timedEffects } from '../src/policies/effects.js';
import { repairEffects } from '../src/policies/effectRepair.js';

const scene = (id: string, extra: Partial<Scene> = {}): Scene => ({
  id, durationSec: 4, narration: 'It was huge.', visual: '', characters: ['Dot'], setting: 'meadow', timeOfDay: 'day',
  actions: { Dot: ['eat'] }, shots: [{ view: 'close-up', on: 'Dot' }], ...extra,
});
const script = (scenes: Scene[], cta = 'Follow for more!'): Script => ({
  version: 1, title: 'T', hook: '', characters: [{ name: 'Dot', kind: 'apatosaurus', description: '' }], scenes, cta, hashtags: [], description: '',
});

test('the video ends with the invitation to follow, whether the model wrote it or not', () => {
  const without = script([scene('s1'), scene('s2', { narration: 'And now you know' })]);
  assert.match(directionProblem(without)!, /s2: .*Follow for more!/);
  const fixed = withInvitation(without);
  assert.equal(fixed.scenes[1].narration, 'And now you know. Follow for more!');
  assert.equal(fixed.scenes[1].durationSec, 5.2);
  assert.equal(without.scenes[1].narration, 'And now you know');
  assert.equal(directionProblem(fixed), undefined);
  assert.equal(withInvitation(fixed), fixed); // not twice
  assert.match(directionProblem(script([scene('s1')], ''))!, /"cta" is missing/);
});

test('who is in many scenes does something and is seen from near', () => {
  const end = { narration: 'Follow for more!' };
  const dull = { actions: { Dot: ['idle', 'look-around'] }, shots: [{ view: 'wide' as const }] };
  assert.match(directionProblem(script([scene('s1', dull), scene('s2', dull), scene('s3', { ...dull, ...end })]))!, /only stands there.*close-up/s);
  assert.equal(directionProblem(script([scene('s1', dull), scene('s2', dull), scene('s3', end)])), undefined);
  assert.equal(directionProblem(script([scene('s1', dull), scene('s2', { ...dull, ...end })])), undefined); // too short to matter
});

test('a wrong fact is sent back, but does not cost the video', async () => {
  const issue: ValidationIssue = { severity: 'fix', rule: 'fact', platform: 'all', sceneId: 's1', detail: 'The blue whale is bigger.' };
  const review = (version: number, issues: ValidationIssue[]) => new ContentValidatorAgent().run(
    { script: { ...script([scene('s1')]), version }, brief: { topic: 'T', platforms: ['youtube'] } as never },
    { llm: { json: async () => ({ issues }) }, log: () => {} } as unknown as AgentContext,
  );
  const first = await review(1, [issue]);
  assert.equal(first.approved, false);
  assert.match(first.feedback, /fact @s1\] The blue whale/);
  assert.equal((await review(3, [issue])).approved, true);
  assert.equal((await review(3, [{ ...issue, severity: 'block' }])).approved, false);
  assert.equal((await review(1, [{ ...issue, severity: 'warn' }])).approved, true);
});

test('confetti starts early enough to be seen, and a footprint can be shown', () => {
  const words = [{ text: 'party', start: 3.5, end: 4 }];
  const starts = timedEffects(scene('s1', { effects: [{ effect: 'confetti', at: 'party' }, { effect: 'sparkles', at: 'party' }] }), words).map((e) => e.start);
  assert.deepEqual(starts, [1, 2.5]);
  const asked = scene('s1', { effects: [{ effect: 'object', show: 'giant footprint' as never }] });
  assert.deepEqual(repairEffects(asked).scene.effects, [{ effect: 'object', show: 'dinosaur-footprint' }]);
});

test('a dry run follows the rules at every length', async () => {
  for (const style of ['cartoon', 'roblox']) {
    for (const targetDurationSec of [15, 20, 30, 45, 60, 90, 120]) {
      const ctx = { job: { id: 'j' }, config: { dataDir: '/nowhere', tts: { musicDir: '/nowhere' } }, llm: new MockLLM(), log: () => {} } as unknown as AgentContext;
      const s = await new ScriptWriterAgent().run({ brief: { topic: 'Dinosaurs', platforms: [], style, targetDurationSec } } as never, ctx);
      assert.ok(s.scenes.at(-1)!.narration.endsWith(s.cta));
    }
  }
});
