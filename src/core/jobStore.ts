import { mkdir, readFile, readdir, rename, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import type { Job } from './types.js';

/** Persistence for job state. Implement with Mongo/Postgres for multi-node setups. */
export interface JobStore {
  save(job: Job): Promise<void>;
  get(id: string): Promise<Job | undefined>;
  list(): Promise<Job[]>;
}

/** Atomic-rename JSON files. Good enough for a single worker box. */
export class FileJobStore implements JobStore {
  constructor(private dir: string) {}

  private path(id: string) {
    return join(this.dir, `${id}.json`);
  }

  async save(job: Job) {
    await mkdir(this.dir, { recursive: true });
    job.updatedAt = new Date().toISOString();
    const tmp = this.path(job.id) + '.tmp';
    await writeFile(tmp, JSON.stringify(job, null, 2));
    await rename(tmp, this.path(job.id));
  }

  async get(id: string) {
    // allow short-id prefixes from the CLI
    if (!existsSync(this.path(id))) {
      const match = (await this.ids()).find((x) => x.startsWith(id));
      if (!match) return undefined;
      id = match;
    }
    return JSON.parse(await readFile(this.path(id), 'utf8')) as Job;
  }

  private async ids() {
    if (!existsSync(this.dir)) return [];
    return (await readdir(this.dir)).filter((f) => f.endsWith('.json')).map((f) => f.slice(0, -5));
  }

  async list() {
    const jobs = await Promise.all((await this.ids()).map((id) => this.get(id)));
    return (jobs.filter(Boolean) as Job[]).sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  }
}
