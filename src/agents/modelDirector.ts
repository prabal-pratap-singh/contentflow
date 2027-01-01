import { join } from 'node:path';
import { NonRetryableError, type Agent, type AgentContext } from '../core/agent.js';
import type { CastingPlan, ContentBrief, ModelGroup, Script, VideoStyle } from '../core/types.js';
import { BODIES, BODY_NAMES, VIDEO_STYLES, realSize, type Body } from '../policies/videoStyles.js';
import type { ModelGenerator } from '../services/modelGenerators.js';

interface Input {
  script: Script;
  brief: ContentBrief;
}

interface Decision {
  rationale: string;
  environment: string;
  characters: { name: string; kind: string; body: Body; metres: number; tags: string[]; colors: string[]; description: string }[];
}

/** The animals of the dry-run script; everyone else in it is a person. */
const MOCK_BODIES: Record<string, Body> = { octopus: 'octopus', owl: 'bird' };

/**
 * Casts every character with a 3D model in the video's style, people and animals alike —
 * reusing a library model when one fits (keeps recurring characters on-model
 * across videos) and generating + uploading a new one only when needed.
 */
export class ModelDirectorAgent implements Agent<Input, CastingPlan> {
  readonly name = 'model-director';
  readonly description = 'Casts people and animals in the style of the video (cartoon / roblox / minecraft), reuses or creates models, stores them in the cloud library.';

  constructor(private generators: ModelGenerator[]) {}

  async run({ script, brief }: Input, ctx: AgentContext): Promise<CastingPlan> {
    await ctx.models.syncFolder(ctx.config.modelsDir, (msg) => ctx.log(msg));
    const { style } = brief;
    const { look, models: groups } = VIDEO_STYLES[style];
    const library = (await ctx.models.active()).filter((m) => groups.includes(m.style));
    const catalogue = library.map((m) => `${m.style}/${m.kind} [${m.tags.join(',')}]${m.size ? ` ${JSON.stringify(m.size)}` : ''} used ${m.timesUsed}x`).slice(0, 200);

    const d = await ctx.llm.json<Decision>({
      task: 'casting.decide',
      reasoning: 'low',
      system: `You are the art director for a 3D animated short-form channel. Cast each character of the script. The whole video has one look, ${style}: ${look}.
People and animals can appear together in any video.
Designs must be original (inspired by the art style, never copying a game's characters or branding).
Library models look better than newly generated ones. When one reasonably fits a character, return its exact "kind" from the library list; give different characters different kinds. Never use a different species: if the library has no match, name the kind yourself and a new model is made.
"body" is the shape to build for a new model, one of:
${Object.entries(BODIES).map(([k, v]) => `- ${k}: ${v}`).join('\n')}
"metres" is how big this character is in real life, so that they're shown in proportion to each other: height to the top of the head, but length for fish, snakes, insects and octopuses. The library gives the usual size of an adult; only differ from it for a child, a baby or a giant.`,
      prompt: `Script characters: ${JSON.stringify(script.characters)}\nScenes: ${script.scenes.map((s) => s.visual).join(' | ')}\n\nExisting library (${library.length}):\n${catalogue.join('\n') || '(empty)'}\n
Return {"rationale":string, "environment":string, "characters":[{"name":string,"kind":string,"body":string,"metres":number,"tags":string[],"colors":["#hex"],"description":string}]} with one entry per script character.`,
      validate: (x) => {
        if (x?.characters?.length !== script.characters.length) return 'need one entry per script character';
        const bad = x.characters.find((c) => !BODY_NAMES.includes(c.body));
        if (bad) return `${bad.name}: body "${bad.body}" must be one of: ${BODY_NAMES.join(', ')}`;
        const unsized = x.characters.find((c) => !(c.metres > 0 && c.metres <= 50));
        return unsized && `${unsized.name}: metres must be a number above 0 and at most 50`;
      },
      mock: () => ({
        rationale: 'dry-run',
        environment: 'bright stylised outdoor set with soft sky gradient',
        characters: script.characters.map((c) => ({ name: c.name, kind: c.kind, body: MOCK_BODIES[c.kind] ?? 'person', metres: { octopus: 0.6, owl: 0.35 }[c.kind] ?? 1.4, tags: [c.kind, 'mascot'], colors: ['#ff8a00', '#ffffff'], description: c.description })),
      }),
    });

    const cacheDir = join(ctx.config.dataDir, 'model-cache');
    const cast: CastingPlan['cast'] = [];
    for (const c of d.characters) {
      const hit = await ctx.models.find(groups, c.kind, c.tags);
      if (hit) {
        cast.push({ character: c.name, assetId: hit.id, reused: true, size: realSize(c.metres, c.body, hit.size) });
        ctx.log(`reusing model ${hit.style}/${hit.kind} for ${c.name}`);
        continue;
      }
      const group: ModelGroup = style === 'cartoon' ? (c.body === 'person' ? 'human' : 'animal') : style;
      // the ready-made models know the usual size of a cow, whatever style this one is made in
      const size = realSize(c.metres, c.body, (await ctx.models.find(['animal', 'human'], c.kind, c.tags))?.size);
      const gen = await this.pickGenerator(style, ctx);
      const out = join(cacheDir, 'new', `${group}-${c.kind.replace(/\W+/g, '-')}-${Date.now()}.glb`);
      ctx.log(`generating ${group}/${c.kind} (${c.body}) with ${gen.name}`);
      const { animations } = await gen.generate({ style, body: c.body, kind: c.kind, description: c.description, colors: c.colors }, out);
      const asset = await ctx.models.register(out, {
        style: group, kind: c.kind, size, tags: gen.name === 'placeholder' ? [...c.tags, 'placeholder'] : c.tags,
        animations, source: gen.name === 'text-to-3d' ? 'generated' : 'procedural',
      });
      cast.push({ character: c.name, assetId: asset.id, reused: false, size });
    }
    await ctx.models.markUsed(cast.map((c) => c.assetId));
    return { style, rationale: d.rationale, cast, environment: { description: d.environment } };
  }

  private async pickGenerator(style: VideoStyle, ctx: AgentContext) {
    for (const g of this.generators) {
      if (g.name === 'placeholder' && !ctx.config.dryRun) continue;
      if (g.supports(style) && (await g.available())) return g;
    }
    throw new NonRetryableError(`no 3D model generator available for style "${style}" (install Blender or configure TEXT_TO_3D_*)`);
  }
}
