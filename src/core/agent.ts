import type { Config } from '../config.js';
import type { LLM } from '../llm/llm.js';
import type { AssetStore } from '../services/assetStore.js';
import type { ModelLibrary } from '../services/modelLibrary.js';
import type { Job } from './types.js';

/**
 * Everything an agent is allowed to touch. Agents never mutate the Job directly —
 * they return output and the harness decides what happens next.
 */
export interface AgentContext {
  job: Readonly<Job>;
  config: Config;
  llm: LLM;
  assets: AssetStore;
  models: ModelLibrary;
  /** Per-job scratch dir for media files. */
  workdir: string;
  log(msg: string, data?: Record<string, unknown>): void;
  /** Agent-to-agent coordination (e.g. Video Generator → Model Director), traced in job history. */
  invoke<I, O>(agentName: string, input: I): Promise<O>;
}

export interface Agent<I = unknown, O = unknown> {
  readonly name: string;
  readonly description: string;
  run(input: I, ctx: AgentContext): Promise<O>;
}

/** Thrown by an agent when retrying the same input is pointless. */
export class NonRetryableError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'NonRetryableError';
  }
}
