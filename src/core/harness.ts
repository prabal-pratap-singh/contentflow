import { randomUUID } from 'node:crypto';
import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import type { Config } from '../config.js';
import type { LLM } from '../llm/llm.js';
import { PLATFORM_SPECS } from '../policies/platformGuidelines.js';
import type { AssetStore } from '../services/assetStore.js';
import { probe, requireMediaTools } from '../services/ffmpeg.js';
import type { ModelLibrary } from '../services/modelLibrary.js';
import type { Publisher } from '../services/publishers/publisher.js';
import type { Agent, AgentContext } from './agent.js';
import { NonRetryableError } from './agent.js';
import type { JobStore } from './jobStore.js';
import { logger } from './logger.js';
import { JobQueue } from './queue.js';
import type {
  AudioArtifact, CastingPlan, ContentBrief, FinalVideo, Job, JobEvent, JobState, Platform,
  PlatformPackage, PublishResult, QACheck, QAReport, Script, ValidationReport, VideoArtifact, VoiceArtifact,
} from './types.js';

export interface HarnessDeps {
  config: Config;
  store: JobStore;
  llm: LLM;
  assets: AssetStore;
  models: ModelLibrary;
  agents: Agent<any, any>[];
  publishers: Record<Platform, Publisher>;
}

const TERMINAL: JobState[] = ['DONE', 'FAILED', 'AWAITING_APPROVAL'];
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/**
 * The orchestrator. Owns the job state machine, persistence, retries, the
 * feedback loops between agents, the final verification and publishing.
 *
 *  CREATED → SCRIPTING ⇄ VALIDATING → CASTING → VOICING → RENDERING → AUDIO → QA ─┬→ PACKAGING → FINAL_REVIEW → (AWAITING_APPROVAL) → PUBLISHING → DONE
 *                 ↑ rejected w/ feedback             ↑          ↑           │
 *                                                    │          └─ redo mix ┤
 *                                                    └─── rerender scenes ──┘
 */
export class Harness {
  private agents = new Map<string, Agent<any, any>>();
  readonly queue: JobQueue;

  constructor(private deps: HarnessDeps) {
    for (const a of deps.agents) this.agents.set(a.name, a);
    this.queue = new JobQueue(deps.config.harness.concurrency, (id) => this.run(id));
  }

  // ---------------- public API ----------------

  async createJob(brief: ContentBrief): Promise<Job> {
    const now = new Date().toISOString();
    const job: Job = {
      id: randomUUID(), brief, state: 'CREATED', createdAt: now, updatedAt: now,
      loops: {}, artifacts: {}, history: [],
    };
    this.event(job, { stage: 'CREATED', type: 'info', message: `job created: "${brief.topic}"` });
    await this.deps.store.save(job);
    return job;
  }

  submit(jobId: string) {
    this.queue.enqueue(jobId);
  }

  async approve(jobId: string, by = 'cli'): Promise<Job> {
    const job = await this.mustGet(jobId);
    if (job.state !== 'AWAITING_APPROVAL') throw new Error(`job is ${job.state}, not AWAITING_APPROVAL`);
    job.approvedBy = by;
    this.transition(job, 'PUBLISHING', `approved by ${by}`);
    await this.deps.store.save(job);
    return job;
  }

  /** Re-queue a FAILED job from the stage it failed in. */
  async retry(jobId: string): Promise<Job> {
    const job = await this.mustGet(jobId);
    if (job.state !== 'FAILED') return job;
    const failedAt = [...job.history].reverse().find((e) => e.type === 'error')?.stage as JobState | undefined;
    job.error = undefined;
    job.loops = {};
    this.transition(job, failedAt && !TERMINAL.includes(failedAt) ? failedAt : 'SCRIPTING', 'manual retry');
    await this.deps.store.save(job);
    return job;
  }

  /** Drive a job until it reaches a terminal / waiting state. Safe to call again after a crash. */
  async run(jobId: string): Promise<void> {
    const job = await this.mustGet(jobId);
    if (!TERMINAL.includes(job.state)) {
      // Check ffmpeg/ffprobe before any stage runs, so a missing tool fails in seconds,
      // not after minutes of LLM calls and Blender renders.
      try {
        await requireMediaTools();
      } catch (err) {
        this.fail(job, job.state, err);
        await this.deps.store.save(job);
      }
    }
    while (!TERMINAL.includes(job.state)) {
      const before = job.state;
      try {
        await this.step(job);
      } catch (err) {
        this.fail(job, before, err);
      }
      await this.deps.store.save(job); // checkpoint after every step
    }
    logger.info(`job stopped in ${job.state}`, { jobId: job.id });
  }

  private fail(job: Job, stage: JobState, err: unknown) {
    job.error = err instanceof Error ? err.message : String(err);
    this.event(job, { stage, type: 'error', message: job.error });
    this.transition(job, 'FAILED', job.error);
  }

  // ---------------- state machine ----------------

  private async step(job: Job) {
    const { config } = this.deps;
    const a = job.artifacts;

    switch (job.state) {
      case 'CREATED':
        return this.transition(job, 'SCRIPTING');

      case 'SCRIPTING': {
        const fb = job.pendingFeedback?.stage === 'SCRIPTING' ? job.pendingFeedback.feedback : undefined;
        a.script = await this.callAgent<unknown, Script>(job, 'script-writer', {
          brief: job.brief, previous: a.script, feedback: fb,
        });
        job.pendingFeedback = undefined;
        return this.transition(job, 'VALIDATING', `script v${a.script.version}: "${a.script.title}"`);
      }

      case 'VALIDATING': {
        a.validation = await this.callAgent<unknown, ValidationReport>(job, 'content-validator', {
          script: a.script, brief: job.brief,
        });
        if (a.validation.approved) return this.transition(job, 'CASTING', 'script approved');
        const n = this.bump(job, 'scriptRewrites');
        if (n > config.harness.maxScriptRewrites) {
          throw new NonRetryableError(`script rejected ${n} times: ${a.validation.feedback}`);
        }
        job.pendingFeedback = { stage: 'SCRIPTING', feedback: a.validation.feedback };
        this.event(job, { stage: 'VALIDATING', type: 'feedback', message: a.validation.feedback });
        return this.transition(job, 'SCRIPTING', `rejected (rewrite ${n}/${config.harness.maxScriptRewrites})`);
      }

      case 'CASTING': {
        // Its own checkpointed step: render retries and `retry <jobId>` reuse the saved cast
        // instead of asking the LLM (and the 3D generators) again.
        a.casting = await this.callAgent<unknown, CastingPlan>(job, 'model-director', {
          script: a.script, brief: job.brief,
        });
        return this.transition(job, 'VOICING', `cast ${a.casting.style}: ${a.casting.cast.length} character(s)`);
      }

      case 'VOICING': {
        // Before rendering: the speech decides how long the scenes are and when things happen in them.
        const out = await this.callAgent<unknown, { voice: VoiceArtifact; script: Script }>(job, 'voice-recorder', {
          brief: job.brief, script: a.script,
        });
        a.voice = out.voice;
        a.script = out.script;
        const seconds = out.script.scenes.reduce((t, s) => t + s.durationSec, 0);
        return this.transition(job, 'RENDERING', `narration recorded (${seconds.toFixed(1)}s)`);
      }

      case 'RENDERING': {
        // Jobs saved before CASTING existed can be sitting in RENDERING without a cast.
        if (!a.casting) return this.transition(job, 'CASTING', 'no saved cast');
        // Jobs from before VOICING: the lengths of all scenes change, so none of their clips can be kept.
        if (!a.voice) {
          job.pendingFeedback = undefined;
          return this.transition(job, 'VOICING', 'no recorded narration');
        }
        const rerender = job.pendingFeedback?.stage === 'RENDERING' ? job.pendingFeedback.rerenderScenes : undefined;
        const out = await this.callAgent<unknown, { video: VideoArtifact }>(job, 'video-generator', {
          brief: job.brief, script: a.script, previous: a.video, casting: a.casting, voice: a.voice, rerenderScenes: rerender,
        });
        a.video = out.video;
        job.pendingFeedback = undefined;
        return this.transition(job, 'AUDIO', `rendered ${out.video.scenes.length} scenes (${out.video.durationSec.toFixed(1)}s)`);
      }

      case 'AUDIO': {
        if (!a.voice) return this.transition(job, 'VOICING', 'no recorded narration');
        const out = await this.callAgent<unknown, { audio: AudioArtifact; final: FinalVideo }>(job, 'audio-generator', {
          brief: job.brief, script: a.script, video: a.video, voice: a.voice,
        });
        a.audio = out.audio;
        a.final = out.final;
        return this.transition(job, 'QA');
      }

      case 'QA': {
        a.qa = await this.callAgent<unknown, QAReport>(job, 'video-qa', {
          script: a.script, video: a.video, audio: a.audio, final: a.final,
        });
        if (a.qa.passed) return this.transition(job, 'PACKAGING', 'QA passed');
        const n = this.bump(job, 'rerenders');
        const failed = a.qa.checks.filter((c) => !c.passed).map((c) => `${c.name}: ${c.detail}`).join('; ');
        if (n > config.harness.maxRerenders) throw new NonRetryableError(`QA failed ${n} times: ${failed}`);
        if (a.qa.rerenderScenes.length) {
          job.pendingFeedback = { stage: 'RENDERING', feedback: failed, rerenderScenes: a.qa.rerenderScenes };
          return this.transition(job, 'RENDERING', `QA: re-render ${a.qa.rerenderScenes.join(',')}`);
        }
        return this.transition(job, a.qa.redoAudio ? 'AUDIO' : 'RENDERING', `QA failed: ${failed}`);
      }

      case 'PACKAGING': {
        // Platform agents run in parallel.
        const results = await Promise.all(
          job.brief.platforms.map((p) =>
            this.callAgent<unknown, PlatformPackage>(job, `${p}-packager`, {
              brief: job.brief, script: a.script, final: a.final, audio: a.audio, validation: a.validation,
            }),
          ),
        );
        a.packages = Object.fromEntries(results.map((r) => [r.platform, r]));
        return this.transition(job, 'FINAL_REVIEW');
      }

      case 'FINAL_REVIEW': {
        a.finalReview = await this.finalReview(job);
        const bad = a.finalReview.filter((c) => !c.passed);
        if (bad.length) throw new NonRetryableError(`final review failed: ${bad.map((c) => c.detail).join('; ')}`);
        if (config.harness.autoPublish) return this.transition(job, 'PUBLISHING', 'auto-publish enabled');
        return this.transition(job, 'AWAITING_APPROVAL', `ready — run: approve ${job.id.slice(0, 8)}`);
      }

      case 'PUBLISHING': {
        a.publish ??= [];
        for (const pkg of Object.values(a.packages ?? {})) {
          if (!pkg) continue;
          const publisher = this.deps.publishers[pkg.platform];
          for (const part of pkg.parts) {
            // idempotent: never double-post a part that already went out
            if (a.publish.some((r) => r.platform === pkg.platform && r.partIndex === part.index && r.status !== 'failed')) continue;
            const res: PublishResult = await this.withRetry(job, `publish:${pkg.platform}`, () =>
              publisher.publish(part, { job, disclosures: a.validation?.requiredDisclosures ?? [] }),
            ).catch((e) => ({ platform: pkg.platform, partIndex: part.index, remoteId: '', status: 'failed' as const, error: String(e) }));
            a.publish = a.publish.filter((r) => !(r.platform === pkg.platform && r.partIndex === part.index));
            a.publish.push(res);
            this.event(job, { stage: 'PUBLISHING', type: 'info', message: `${pkg.platform} part ${part.index}/${part.total}: ${res.status} ${res.url ?? ''}` });
            await this.deps.store.save(job);
          }
        }
        const failed = a.publish.filter((r) => r.status === 'failed');
        if (failed.length) throw new Error(`${failed.length} part(s) failed to publish: ${failed.map((f) => f.error).join('; ')}`);
        return this.transition(job, 'DONE');
      }
    }
  }

  /** Harness-level gate: independently re-check every deliverable before anything goes public. */
  private async finalReview(job: Job): Promise<QACheck[]> {
    const checks: QACheck[] = [];
    const a = job.artifacts;
    checks.push({ name: 'script-approved', passed: !!a.validation?.approved, detail: 'script must be validator-approved' });
    checks.push({ name: 'qa-passed', passed: !!a.qa?.passed, detail: 'video QA must pass' });
    for (const p of job.brief.platforms) {
      const pkg = a.packages?.[p];
      const spec = PLATFORM_SPECS[p];
      if (!pkg?.parts.length) {
        checks.push({ name: `${p}-package`, passed: false, detail: `no ${p} package produced` });
        continue;
      }
      for (const part of pkg.parts) {
        const id = `${p}#${part.index}`;
        try {
          const info = await probe(part.path);
          const okDims = info.width === spec.width && info.height === spec.height;
          const okDur = info.durationSec >= spec.minDurationSec && info.durationSec <= spec.maxDurationSec + 0.5;
          checks.push({ name: `${id}-dims`, passed: okDims, detail: `${id} is ${info.width}x${info.height}, want ${spec.width}x${spec.height}` });
          checks.push({ name: `${id}-duration`, passed: okDur, detail: `${id} is ${info.durationSec.toFixed(1)}s (allowed ${spec.minDurationSec}-${spec.maxDurationSec}s)` });
          checks.push({ name: `${id}-audio`, passed: info.hasAudio, detail: `${id} audio stream present: ${info.hasAudio}` });
        } catch (e) {
          checks.push({ name: `${id}-probe`, passed: false, detail: `${id} unreadable: ${e}` });
        }
        const captionLen = (part.caption + ' ' + part.hashtags.join(' ')).length;
        checks.push({ name: `${id}-caption`, passed: captionLen <= spec.maxCaptionChars, detail: `${id} caption ${captionLen}/${spec.maxCaptionChars} chars` });
        checks.push({ name: `${id}-hashtags`, passed: part.hashtags.length <= spec.maxHashtags, detail: `${id} ${part.hashtags.length}/${spec.maxHashtags} hashtags` });
        if (spec.maxTitleChars) {
          checks.push({ name: `${id}-title`, passed: part.title.length <= spec.maxTitleChars, detail: `${id} title ${part.title.length}/${spec.maxTitleChars} chars` });
        }
      }
    }
    return checks;
  }

  // ---------------- agent plumbing ----------------

  private async callAgent<I, O>(job: Job, name: string, input: I, depth = 0): Promise<O> {
    const agent = this.agents.get(name);
    if (!agent) throw new NonRetryableError(`no agent registered as "${name}"`);
    const ctx = await this.context(job, name, depth);
    this.event(job, { stage: job.state, agent: name, type: 'agent_start', message: depth ? `invoked by parent agent` : 'start' });
    const t0 = Date.now();
    const out = await this.withRetry(job, name, () => agent.run(input, ctx) as Promise<O>);
    this.event(job, { stage: job.state, agent: name, type: 'agent_end', message: `done in ${((Date.now() - t0) / 1000).toFixed(1)}s` });
    return out;
  }

  private async withRetry<T>(job: Job, label: string, fn: () => Promise<T>): Promise<T> {
    const max = this.deps.config.harness.stageRetries;
    for (let attempt = 1; ; attempt++) {
      try {
        return await fn();
      } catch (err) {
        if (err instanceof NonRetryableError || attempt >= max) throw err;
        const wait = Math.min(30_000, 1000 * 2 ** (attempt - 1));
        this.event(job, { stage: job.state, agent: label, type: 'retry', message: `attempt ${attempt} failed: ${err}; retrying in ${wait}ms` });
        await sleep(wait);
      }
    }
  }

  private async context(job: Job, agentName: string, depth: number): Promise<AgentContext> {
    const workdir = join(this.deps.config.dataDir, 'work', job.id);
    await mkdir(workdir, { recursive: true });
    return {
      job, workdir,
      config: this.deps.config,
      llm: this.deps.llm,
      assets: this.deps.assets,
      models: this.deps.models,
      log: (msg, data) => logger.info(msg, { jobId: job.id, agent: agentName, ...data }),
      invoke: <I2, O2>(name: string, input: I2) => {
        if (depth > 3) throw new NonRetryableError('agent invocation depth exceeded');
        return this.callAgent<I2, O2>(job, name, input, depth + 1);
      },
    };
  }

  // ---------------- helpers ----------------

  private transition(job: Job, to: JobState, message = '') {
    this.event(job, { stage: to, type: 'transition', message: `${job.state} → ${to}${message ? ` (${message})` : ''}` });
    job.state = to;
  }

  private event(job: Job, e: Omit<JobEvent, 'at'>) {
    job.history.push({ at: new Date().toISOString(), ...e });
    const lvl = e.type === 'error' ? 'error' : e.type === 'retry' || e.type === 'feedback' ? 'warn' : 'info';
    logger[lvl](e.message, { jobId: job.id, agent: e.agent ?? 'harness' });
  }

  private bump(job: Job, key: string) {
    job.loops[key] = (job.loops[key] ?? 0) + 1;
    return job.loops[key];
  }

  private async mustGet(id: string) {
    const job = await this.deps.store.get(id);
    if (!job) throw new Error(`job ${id} not found`);
    return job;
  }
}
