import { logger } from './logger.js';

/**
 * Minimal in-process work queue with bounded concurrency.
 * For multiple worker machines, replace with BullMQ (Redis) or SQS — the harness only
 * needs `enqueue(jobId)` and a handler, so the swap is local to this file.
 */
export class JobQueue {
  private pending: string[] = [];
  private running = new Set<string>();
  private idleWaiters: (() => void)[] = [];

  constructor(private concurrency: number, private handler: (jobId: string) => Promise<void>) {}

  enqueue(jobId: string) {
    if (this.running.has(jobId) || this.pending.includes(jobId)) return;
    this.pending.push(jobId);
    this.pump();
  }

  private pump() {
    while (this.running.size < this.concurrency && this.pending.length) {
      const id = this.pending.shift()!;
      this.running.add(id);
      this.handler(id)
        .catch((err) => logger.error('queue handler crashed', { jobId: id, err: String(err) }))
        .finally(() => {
          this.running.delete(id);
          this.pump();
          if (!this.running.size && !this.pending.length) this.idleWaiters.splice(0).forEach((r) => r());
        });
    }
  }

  onIdle(): Promise<void> {
    if (!this.running.size && !this.pending.length) return Promise.resolve();
    return new Promise((r) => this.idleWaiters.push(r));
  }
}
