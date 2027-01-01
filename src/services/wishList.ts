import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { exists, type Wish } from '../policies/effectRepair.js';

/** An effect or object that scripts asked for and that doesn't exist yet, with the videos that wanted it. */
export interface WishedFor extends Wish {
  lastAsked: string;
  videos: { job: string; topic: string }[];
}

/**
 * What to build next: everything the script-writer asked for in vain, in <dataDir>/effect-wishes.json.
 * Read and written in one go, so two jobs in the same process can't lose each other's wishes.
 */
export class WishList {
  constructor(private dataDir: string) {}

  get path() {
    return join(this.dataDir, 'effect-wishes.json');
  }

  /** What is still missing, the most wanted first. */
  all(): WishedFor[] {
    if (!existsSync(this.path)) return [];
    const list = JSON.parse(readFileSync(this.path, 'utf8')) as WishedFor[];
    return list.filter((w) => !exists(w)).sort((a, b) => b.videos.length - a.videos.length || b.lastAsked.localeCompare(a.lastAsked));
  }

  /** A video counts once for a wish, however often its script is written again. */
  add(wishes: Wish[], job: { id: string; brief: { topic: string } }) {
    if (!wishes.length) return;
    const list = this.all();
    for (const { kind, name, instead } of wishes) {
      let entry = list.find((w) => w.kind === kind && w.name === name);
      if (!entry) list.push((entry = { kind, name, lastAsked: '', videos: [] }));
      Object.assign(entry, { instead, lastAsked: new Date().toISOString() });
      if (!entry.videos.some((v) => v.job === job.id)) entry.videos.push({ job: job.id, topic: job.brief.topic });
    }
    mkdirSync(dirname(this.path), { recursive: true });
    writeFileSync(`${this.path}.tmp`, JSON.stringify(list, null, 2));
    renameSync(`${this.path}.tmp`, this.path);
  }
}
