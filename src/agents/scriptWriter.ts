import type { Agent, AgentContext } from '../core/agent.js';
import type { ContentBrief, Script } from '../core/types.js';
import { CONTENT_POLICY } from '../policies/platformGuidelines.js';

interface Input {
  brief: ContentBrief;
  previous?: Script;
  feedback?: string;
}

const SYSTEM = `You are a short-form video scriptwriter for Instagram Reels and YouTube Shorts.
You write scripts that will be rendered as stylised 3D animation (Roblox-like blocky, Minecraft-like voxel,
cartoon animals, or stylised humans) with an AI voiceover.

Rules:
- Hook in the first 2 seconds: a surprising claim, question or visual. No "Hey guys".
- One idea per scene; scenes 3–8 s; narration ≈ 2.5 words per second of scene duration.
- Characters must be ORIGINAL. Never use real game characters, mascots, brands or real people.
- Every visual must be achievable with a few 3D characters, a simple environment and basic actions
  (idle, walk, run, wave, talk, jump, point, dance, sit, look-around).
- Facts must be accurate; soften anything uncertain ("scientists think…").
- CTA must be a natural invitation (follow / watch next part) — no engagement bait.
- Avoid everything in this list: ${CONTENT_POLICY.blockCategories.join('; ')}.`;

const SCHEMA = `{
  "title": string,
  "hook": string,
  "characters": [{ "name": string, "description": string, "kind": string }],
  "scenes": [{ "id": "s1", "durationSec": number, "narration": string, "visual": string,
               "characters": string[], "actions": { "<character name>": "<action>" },
               "camera": "static"|"push-in"|"orbit"|"pan-left"|"pan-right", "onScreenText": string }],
  "cta": string,
  "hashtags": string[],      // without '#'
  "description": string
}`;

export class ScriptWriterAgent implements Agent<Input, Script> {
  readonly name = 'script-writer';
  readonly description = 'Writes a scene-by-scene short-form script from a brief; revises it from validator feedback.';

  async run({ brief, previous, feedback }: Input, ctx: AgentContext): Promise<Script> {
    const version = (previous?.version ?? 0) + 1;
    const prompt = [
      `Topic: ${brief.topic}`,
      `Audience: ${brief.audience ?? 'general, 13+'}`,
      `Tone: ${brief.tone ?? 'curious, upbeat, fast-paced'}`,
      `Language: ${brief.language ?? 'English'}`,
      `Target total duration: ${brief.targetDurationSec}s (±15%)`,
      brief.styleHint ? `Preferred visual style: ${brief.styleHint}` : '',
      previous && feedback ? `\nThe previous draft was REJECTED by content review.\nPrevious draft:\n${JSON.stringify(previous)}\n\nReviewer feedback (fix ALL of it):\n${feedback}` : '',
      `\nReturn JSON matching:\n${SCHEMA}`,
    ].filter(Boolean).join('\n');

    const draft = await ctx.llm.json<Omit<Script, 'version'>>({
      task: 'script.write',
      system: SYSTEM,
      prompt,
      maxTokens: 4000,
      reasoning: 'medium',
      validate: (s) => validateScript(s, brief),
      mock: () => mockScript(brief, version),
    });
    const script: Script = { ...draft, version };
    ctx.log(`script v${version} written`, { scenes: script.scenes.length, seconds: totalDuration(script) });
    return script;
  }
}

export const totalDuration = (s: Pick<Script, 'scenes'>) => s.scenes.reduce((t, x) => t + x.durationSec, 0);

function validateScript(s: Omit<Script, 'version'>, brief: ContentBrief): string | undefined {
  if (!s?.scenes?.length) return 'scenes[] is empty';
  if (!s.characters?.length) return 'characters[] is empty';
  const names = new Set(s.characters.map((c) => c.name));
  for (const sc of s.scenes) {
    if (!(sc.durationSec >= 2 && sc.durationSec <= 12)) return `${sc.id}: durationSec must be 2–12`;
    const unknown = sc.characters.filter((c) => !names.has(c));
    if (unknown.length) return `${sc.id}: unknown characters ${unknown.join(', ')}`;
    const wps = sc.narration.split(/\s+/).length / sc.durationSec;
    if (wps < 1.6 || wps > 3.4) return `${sc.id}: narration pace ${wps.toFixed(1)} words/s — keep it between 1.6 and 3.4 (adjust durationSec or the line)`;
  }
  const total = totalDuration(s);
  if (Math.abs(total - brief.targetDurationSec) > brief.targetDurationSec * 0.25) {
    return `total duration ${total}s is too far from target ${brief.targetDurationSec}s`;
  }
  return undefined;
}

// --------------------------------------------------------------------------
// Dry-run content. v1 deliberately contains engagement bait so you can watch the
// validator reject it and the writer fix it on v2.
function mockScript(brief: ContentBrief, version: number): Omit<Script, 'version'> {
  const t = brief.topic;
  const hero = brief.styleHint === 'animal' ? { name: 'Ollie', kind: 'octopus', description: 'a curious orange octopus with big friendly eyes' }
    : brief.styleHint === 'human' ? { name: 'Maya', kind: 'teen-girl', description: 'an energetic science-club student with a yellow hoodie' }
    : { name: 'Bix', kind: 'blocky-kid', description: 'a cheerful blocky kid with a red cap and backpack' };
  const sidekick = { name: 'Professor Pip', kind: 'owl', description: 'a tiny wise owl wearing round glasses' };
  const beats = [
    { narration: `Wait — did you know this about ${t.toLowerCase()}? Most people get it wrong.`, visual: `${hero.name} freezes mid-step and stares at camera`, act: 'look-around', cam: 'push-in', text: 'Wait… what?' },
    { narration: `${sidekick.name} explains the first big reason, and it is stranger than you think.`, visual: `${sidekick.name} lands on a branch and points at a floating diagram`, act: 'point', cam: 'orbit', text: 'Reason #1' },
    { narration: `Here is the second clue. It changes everything about how we see it.`, visual: `${hero.name} walks through a glowing tunnel of facts`, act: 'walk', cam: 'pan-left', text: 'Reason #2' },
    { narration: `Scientists think this helped them survive for millions of years.`, visual: `Both characters watch a timeline animate across the sky`, act: 'idle', cam: 'static', text: 'Millions of years' },
    { narration: `So next time someone asks, you will know the real answer.`, visual: `${hero.name} high-fives ${sidekick.name}`, act: 'wave', cam: 'push-in', text: 'Now you know' },
    { narration: `There is even more to this story, and it gets weirder.`, visual: `Camera pulls back to reveal a huge world`, act: 'jump', cam: 'orbit', text: 'Part 2 soon' },
  ];
  // pace each scene to its narration (~2.5 words/s) and repeat beats until the target length
  const scenes: Script['scenes'] = [];
  for (let i = 0, total = 0; total < brief.targetDurationSec - 2; i++) {
    const b = beats[i % beats.length];
    const chars = i % 2 ? [hero.name, sidekick.name] : [hero.name];
    const durationSec = Math.round((b.narration.split(/\s+/).length / 2.5 + 0.6) * 10) / 10;
    total += durationSec;
    scenes.push({
      id: `s${i + 1}`, durationSec, narration: b.narration, visual: b.visual, characters: chars,
      actions: Object.fromEntries(chars.map((c) => [c, c === hero.name ? b.act : 'talk'])),
      camera: b.cam as 'static', onScreenText: b.text,
    });
  }
  return {
    title: `${t}, explained`,
    hook: beats[0].narration,
    characters: [hero, sidekick],
    scenes,
    cta: version === 1 ? 'Comment "MORE" to get part 2!' : 'Follow so you catch part 2.',
    hashtags: ['science', 'didyouknow', 'learnsomething', 'animation', '3danimation', 'facts'],
    description: `A quick animated explainer: ${t}.`,
  };
}
