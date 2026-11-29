#!/usr/bin/env node
import { buildHarness } from './app.js';
import type { ContentBrief, Job, ModelStyle, Platform } from './core/types.js';

const HELP = `contentflow — multi-agent short-form video pipeline

  run --topic "..." [--style roblox|minecraft|animal|human] [--duration 45]
      [--platforms instagram,youtube] [--audience "..."] [--tone "..."] [--language English]
  status <jobId>        show state, artifacts and history
  list                  list jobs
  approve <jobId>       release a job waiting at AWAITING_APPROVAL and publish it
  retry <jobId>         re-run a FAILED job from the stage that failed
  resume <jobId>        continue a job interrupted mid-run
  models [style]        list the reusable 3D model library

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
        styleHint: f.style as ModelStyle | undefined,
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
      for (const m of (await models.all()).filter((m) => !id || m.style === id)) {
        console.log(`${m.style.padEnd(10)} ${m.kind.padEnd(16)} used ${String(m.timesUsed).padStart(3)}x  ${m.source.padEnd(10)} ${m.uri}`);
      }
      break;
    default:
      console.log(HELP);
  }
}

main().catch((e) => {
  console.error('✗', e instanceof Error ? e.message : e);
  process.exit(1);
});
