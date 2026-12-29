import { join } from 'node:path';
import { NonRetryableError, type Agent, type AgentContext } from '../core/agent.js';
import type { CastingPlan, ContentBrief, ModelStyle, Script } from '../core/types.js';
import type { ModelGenerator } from '../services/modelGenerators.js';

interface Input {
  script: Script;
  brief: ContentBrief;
}

interface Decision {
  style: ModelStyle;
  rationale: string;
  environment: string;
  characters: { name: string; kind: string; tags: string[]; colors: string[]; description: string }[];
}

const STYLES: Record<ModelStyle, string> = {
  roblox: 'blocky, toy-like characters with cylindrical heads and simple limbs; bright plastic colours; playful, game-y',
  minecraft: 'voxel / cube-based characters and worlds; pixel textures; great for building, survival, "how it works" topics',
  animal: 'stylised cartoon animals; great for nature, science, kids-friendly and emotional stories',
  human: 'stylised (not photoreal) human characters; best for real-life advice, history, careers, relationships',
};

/**
 * Decides the visual style and casts every character with a 3D model —
 * reusing a library model when one fits (keeps recurring characters on-model
 * across videos) and generating + uploading a new one only when needed.
 */
export class ModelDirectorAgent implements Agent<Input, CastingPlan> {
  readonly name = 'model-director';
  readonly description = 'Chooses the 3D style (roblox / minecraft / animal / human), reuses or creates models, stores them in the cloud library.';

  constructor(private generators: ModelGenerator[]) {}

  async run({ script, brief }: Input, ctx: AgentContext): Promise<CastingPlan> {
    await ctx.models.syncFolder(ctx.config.modelsDir, (msg) => ctx.log(msg));
    const library = await ctx.models.active();
    const catalogue = library.map((m) => `${m.style}/${m.kind} [${m.tags.join(',')}] used ${m.timesUsed}x`).slice(0, 200);

    const d = await ctx.llm.json<Decision>({
      task: 'casting.decide',
      reasoning: 'low',
      system: `You are the art director for a 3D animated short-form channel. Pick ONE style for the whole video:\n${Object.entries(STYLES).map(([k, v]) => `- ${k}: ${v}`).join('\n')}
Designs must be original (inspired by the art style, never copying a game's characters or branding).
Library models look better than newly generated ones. When one reasonably fits a character, return its exact "kind" from the library list; give different characters different kinds. Pick a style the library covers well unless the brief asks for another.`,
      prompt: `Brief style hint: ${brief.styleHint ?? 'none'}\nScript characters: ${JSON.stringify(script.characters)}\nScenes: ${script.scenes.map((s) => s.visual).join(' | ')}\n\nExisting library (${library.length}):\n${catalogue.join('\n') || '(empty)'}\n
Return {"style":..., "rationale":string, "environment":string, "characters":[{"name":string,"kind":string,"tags":string[],"colors":["#hex"],"description":string}]} with one entry per script character.`,
      validate: (x) => (!STYLES[x?.style] ? 'invalid style' : x.characters?.length !== script.characters.length ? 'need one entry per script character' : undefined),
      mock: () => ({
        style: brief.styleHint ?? 'roblox',
        rationale: 'dry-run: using the brief style hint',
        environment: 'bright stylised outdoor set with soft sky gradient',
        characters: script.characters.map((c) => ({ name: c.name, kind: c.kind, tags: [c.kind, 'mascot'], colors: ['#ff8a00', '#ffffff'], description: c.description })),
      }),
    });

    const cacheDir = join(ctx.config.dataDir, 'model-cache');
    const cast: CastingPlan['cast'] = [];
    for (const c of d.characters) {
      const hit = await ctx.models.find(d.style, c.kind, c.tags);
      if (hit) {
        cast.push({ character: c.name, assetId: hit.id, reused: true });
        ctx.log(`reusing model ${d.style}/${hit.kind} for ${c.name}`);
        continue;
      }
      const gen = await this.pickGenerator(d.style, ctx);
      const out = join(cacheDir, 'new', `${d.style}-${c.kind.replace(/\W+/g, '-')}-${Date.now()}.glb`);
      ctx.log(`generating ${d.style}/${c.kind} with ${gen.name}`);
      const { animations } = await gen.generate({ style: d.style, kind: c.kind, description: c.description, colors: c.colors }, out);
      const asset = await ctx.models.register(out, {
        style: d.style, kind: c.kind, tags: gen.name === 'placeholder' ? [...c.tags, 'placeholder'] : c.tags,
        animations, source: gen.name === 'text-to-3d' ? 'generated' : 'procedural',
      });
      cast.push({ character: c.name, assetId: asset.id, reused: false });
    }
    await ctx.models.markUsed(cast.map((c) => c.assetId));
    return { style: d.style, rationale: d.rationale, cast, environment: { description: d.environment } };
  }

  private async pickGenerator(style: ModelStyle, ctx: AgentContext) {
    for (const g of this.generators) {
      if (g.name === 'placeholder' && !ctx.config.dryRun) continue;
      if (g.supports(style) && (await g.available())) return g;
    }
    throw new NonRetryableError(`no 3D model generator available for style "${style}" (install Blender or configure TEXT_TO_3D_*)`);
  }
}
