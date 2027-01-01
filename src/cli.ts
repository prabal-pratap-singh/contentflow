#!/usr/bin/env node
import { resolve } from 'node:path';
import { buildHarness } from './app.js';
import type { ContentBrief, Job, ModelGroup, Platform } from './core/types.js';
import { fileSha256 } from './services/assetStore.js';
import { readGlb } from './services/glb.js';
import { WishList } from './services/wishList.js';
import { MODEL_GROUPS } from './services/modelLibrary.js';
import { parseStyle } from './policies/videoStyles.js';

const HELP = `contentflow — multi-agent short-form video pipeline

  run --topic "..." [--style cartoon|roblox|minecraft] [--duration 45]
      [--platforms instagram,youtube] [--audience "..."] [--tone "..."] [--language English]
                        --style is the look of the whole video: people, animals and
                        surroundings (default: cartoon)
  status <jobId>        show state, artifacts and history
  list                  list jobs
  approve <jobId>       release a job waiting at AWAITING_APPROVAL and publish it
  retry <jobId>         re-run a FAILED job from the stage that failed
  resume <jobId>        continue a job interrupted mid-run
  models [group]        list the reusable 3D model library (animal, human, roblox, minecraft)
  wishes                effects and objects that scripts asked for and that don't exist yet
  import-model <file.glb> --group animal --kind fox [--tags "red,forest"]
                        add a downloaded model; videos use it for characters of that kind

env: DRY_RUN=1 runs fully offline (mock LLM / renderer / TTS / publishers).`;

function flags(argv: string[]) {
  const out: Record<string, string> = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith('--')) out[argv[i].slice(2)] = argv[i + 1]?.startsWith('--') ? 'true' : argv[++i] ?? 'true';
  }
  return out;
}

function summary(job: Job) {
  const a = job.artifacts;
  const lines = [
    `job      ${job.id}`,
    `state    ${job.state}${job.error ? `  — ${job.error}` : ''}`,
    `topic    ${job.brief.topic}`,
    a.script && `script   v${a.script.version} "${a.script.title}" (${a.script.scenes.length} scenes)`,
    a.validation && `review   ${a.validation.approved ? 'approved' : 'rejected'}; ${a.validation.issues.length} issue(s)`,
    a.casting && `casting  ${a.casting.style}: ${a.casting.cast.map((c) => `${c.character}${c.reused ? ' (reused)' : ' (new)'}`).join(', ')}`,
    a.voice && `voice    ${a.voice.scenes.length} scene(s) recorded`,
    a.final && `master   ${a.final.path} (${a.final.durationSec.toFixed(1)}s)`,
    a.qa && `qa       ${a.qa.passed ? 'passed' : 'failed'} — ${a.qa.checks.map((c) => `${c.passed ? '✓' : '✗'} ${c.name}`).join('  ')}`,
    ...Object.values(a.packages ?? {}).flatMap((p) => p!.parts.map((x) => `${p!.platform.padEnd(10)}part ${x.index}/${x.total} ${x.width}x${x.height} ${x.durationSec.toFixed(1)}s  ${x.path}`)),
    ...(a.publish ?? []).map((r) => `publish  ${r.platform} #${r.partIndex}: ${r.status} ${r.url ?? ''}`),
  ];
  return lines.filter(Boolean).join('\n');
}

async function main() {
  const [cmd, ...rest] = process.argv.slice(2);
  const { harness, store, models, config } = buildHarness();
  const f = flags(rest);
  const id = rest.find((x) => !x.startsWith('--'));

  switch (cmd) {
    case 'run': {
      if (!f.topic) throw new Error('--topic is required');
      const brief: ContentBrief = {
        topic: f.topic,
        style: parseStyle(f.style),
        targetDurationSec: Number(f.duration ?? 45),
        platforms: (f.platforms ?? 'instagram,youtube').split(',') as Platform[],
        audience: f.audience, tone: f.tone, language: f.language,
      };
      console.log(config.dryRun ? '⚙  DRY RUN — offline mocks, nothing is published\n' : '');
      const job = await harness.createJob(brief);
      harness.submit(job.id);
      await harness.queue.onIdle();
      console.log('\n' + summary((await store.get(job.id))!));
      break;
    }
    case 'status': {
      const job = await store.get(id!);
      if (!job) throw new Error('job not found');
      console.log(summary(job) + '\n\nhistory:');
      for (const e of job.history) console.log(`  ${e.at.slice(11, 19)} ${e.stage.padEnd(17)} ${(e.agent ?? '').padEnd(18)} ${e.message}`);
      break;
    }
    case 'list':
      for (const j of await store.list()) console.log(`${j.id.slice(0, 8)}  ${j.state.padEnd(17)} ${j.brief.topic}`);
      break;
    case 'approve':
    case 'retry':
    case 'resume': {
      const job = cmd === 'approve' ? await harness.approve(id!) : cmd === 'retry' ? await harness.retry(id!) : (await store.get(id!))!;
      harness.submit(job.id);
      await harness.queue.onIdle();
      console.log('\n' + summary((await store.get(job.id))!));
      break;
    }
    case 'models':
      await models.syncFolder(config.modelsDir, console.log);
      for (const m of (await models.active()).filter((m) => !id || m.style === id)) {
        console.log(`${m.style.padEnd(10)} ${m.kind.padEnd(16)} used ${String(m.timesUsed).padStart(3)}x  ${m.source.padEnd(10)} ${m.uri}`);
      }
      break;
    case 'wishes': {
      const wishes = new WishList(config.dataDir).all();
      if (!wishes.length) console.log('no wishes yet: scripts only asked for effects that exist');
      for (const w of wishes) {
        console.log(`${String(w.videos.length).padStart(3)} video(s)  ${w.kind.padEnd(7)} ${w.name.padEnd(20)} ${(w.instead ? `closest: ${w.instead}` : 'nothing like it').padEnd(26)} last: ${w.videos.at(-1)!.topic}`);
      }
      break;
    }
    case 'import-model': {
      const file = rest[0];
      if (!file || file.startsWith('--')) throw new Error('usage: import-model <file.glb> --group animal --kind fox [--tags "red,forest"]');
      const style = (f.group ?? f.style) as ModelGroup; // --style: its earlier name
      if (!MODEL_GROUPS.includes(style)) throw new Error(`--group must be one of: ${MODEL_GROUPS.join(', ')}`);
      const kind = f.kind?.toLowerCase().trim();
      if (!kind || kind === 'true') throw new Error('--kind is required, e.g. --kind fox');
      const path = resolve(file);
      const { animations, rigged } = await readGlb(path);

      const sha256 = await fileSha256(path);
      const existing = (await models.all()).find((m) => m.sha256 === sha256);
      if (existing) throw new Error(`this file is already in the library as ${existing.style}/${existing.kind}`);

      const tags = [...new Set([kind, ...(f.tags ?? '').split(',').map((t) => t.toLowerCase().trim())])].filter(Boolean);
      const asset = await models.register(path, { style, kind, tags, animations, source: 'library' });
      console.log(`imported ${style}/${kind}\nclips    ${animations.join(', ') || 'none'}\nstored   ${asset.uri}`);
      if (!rigged || !animations.length) console.log('note     no usable animation: the whole model will only bob and sway');
      break;
    }
    default:
      console.log(HELP);
  }
}

main().catch((e) => {
  console.error('✗', e instanceof Error ? e.message : e);
  process.exit(1);
});
