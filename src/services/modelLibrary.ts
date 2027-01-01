import { randomUUID } from 'node:crypto';
import { existsSync } from 'node:fs';
import { readFile, readdir } from 'node:fs/promises';
import { join, parse } from 'node:path';
import type { ModelAsset, ModelGroup, RealSize } from '../core/types.js';
import { type AssetStore, fileSha256 } from './assetStore.js';
import { readGlb } from './glb.js';

const INDEX_KEY = 'models/index.json';
export const MODEL_GROUPS: ModelGroup[] = ['animal', 'human', 'blocky', 'roblox', 'minecraft'];

/**
 * Reusable 3D model library backed by cloud storage.
 *
 *   s3://<bucket>/<prefix>models/<group>/<kind>/<sha256>.glb
 *   s3://<bucket>/<prefix>models/index.json       ← searchable catalogue
 *
 * Content-addressed by sha256, so the same model is never stored twice.
 * For many writers at once, move the index into Mongo/Postgres; the interface stays the same.
 */
export class ModelLibrary {
  private cache?: ModelAsset[];
  private syncing: Promise<unknown> = Promise.resolve();

  constructor(private store: AssetStore, private opts: { excludePlaceholders: boolean }) {}

  async all(): Promise<ModelAsset[]> {
    if (!this.cache) this.cache = (await this.store.getJson<ModelAsset[]>(INDEX_KEY)) ?? [];
    return this.opts.excludePlaceholders ? this.cache.filter((m) => !m.tags.includes('placeholder')) : this.cache;
  }

  /** Models that can be cast in a new video. */
  async active() {
    return (await this.all()).filter((m) => !m.retired);
  }

  async get(id: string) {
    return (await this.all()).find((m) => m.id === id);
  }

  /**
   * Best match within `groups` by kind, or by another name for it. Undefined when nothing fits,
   * so an octopus is never played by a fox.
   * Imported models beat generated ones of the same kind: someone picked them on purpose.
   */
  async find(groups: ModelGroup[], kind: string, tags: string[] = []): Promise<ModelAsset | undefined> {
    const norm = (s: string) => s.toLowerCase().trim().replace(/[\s_-]+/g, ' ');
    const kindName = (s: string) => norm(s.split('/').at(-1) ?? s);
    const wantedKind = kindName(kind);
    const want = new Set([wantedKind, ...tags.map(norm)]);
    let best: { m: ModelAsset; score: number } | undefined;
    for (const m of await this.active()) {
      if (!groups.includes(m.style)) continue;
      let score = 0;
      if (kindName(m.kind) === wantedKind) score = m.source === 'library' ? 110 : 10;
      else if (m.source === 'library') {
        if (m.tags.some((t) => norm(t) === wantedKind)) score = 50; // an alias, e.g. dog → husky
        else if (want.has(kindName(m.kind))) score = 30; // arctic-fox tagged "fox" → fox
      }
      if (!score) continue;
      for (const t of m.tags) if (want.has(norm(t))) score += 2;
      score += Math.min(m.timesUsed, 5) * 0.1; // prefer proven assets for character consistency
      if (!best || score > best.score) best = { m, score };
    }
    return best?.m;
  }

  async register(localGlb: string, meta: Omit<ModelAsset, 'id' | 'uri' | 'sha256' | 'createdAt' | 'timesUsed' | 'format'>): Promise<ModelAsset> {
    const sha256 = await fileSha256(localGlb);
    const existing = (await this.all()).find((m) => m.sha256 === sha256);
    if (existing) return existing;
    const slug = meta.kind.toLowerCase().replace(/[^a-z0-9]+/g, '-');
    const uri = await this.store.put(`models/${meta.style}/${slug}/${sha256.slice(0, 16)}.glb`, localGlb, 'model/gltf-binary');
    const asset: ModelAsset = { ...meta, id: randomUUID(), uri, sha256, format: 'glb', createdAt: new Date().toISOString(), timesUsed: 0 };
    this.cache = [...(this.cache ?? []), asset];
    await this.store.putJson(INDEX_KEY, this.cache);
    return asset;
  }

  /**
   * Brings the library in line with a folder of `<group>/<kind>.glb` files, e.g. animal/fox.glb.
   * New files are added; replaced or removed ones stop being cast. A bad file is reported and
   * skipped. Other names for a model go in aliases.json: { "animal/husky": ["dog"] },
   * and its real size in metres in sizes.json: { "animal/fox": { "height": 0.6 } }.
   * Runs one at a time, because jobs share the library.
   */
  syncFolder(dir: string, log: (msg: string) => void): Promise<void> {
    const next = this.syncing.then(() => this.readFolder(dir, log));
    this.syncing = next.catch(() => {});
    return next;
  }

  private async readFolder(dir: string, log: (msg: string) => void) {
    await this.all();
    const before = JSON.stringify(this.cache);
    const present = new Map<string, string>(); // folderFile → sha256
    const aliases = await this.readNotes<string[]>(dir, 'aliases.json', log);
    const sizes = await this.readNotes<RealSize>(dir, 'sizes.json', log);
    for (const style of MODEL_GROUPS) {
      const folder = join(dir, style);
      if (!existsSync(folder)) continue;
      for (const file of (await readdir(folder)).sort()) {
        if (file.startsWith('.')) continue;
        const folderFile = `${style}/${file}`;
        const path = join(folder, file);
        try {
          const { animations } = await readGlb(path);
          const sha256 = await fileSha256(path);
          present.set(folderFile, sha256);
          const known = this.cache!.find((m) => m.sha256 === sha256);
          const kind = parse(file).name.toLowerCase().trim();
          const tags = [kind, ...(aliases[`${style}/${kind}`] ?? [])];
          const size = sizes[`${style}/${kind}`];
          if (known) {
            if (known.folderFile && known.folderFile !== folderFile) {
              if (existsSync(join(dir, known.folderFile))) {
                log(`skipped model ${folderFile}: same model as ${known.folderFile}`);
                continue;
              }
              log(`renamed model ${known.folderFile} to ${folderFile}`);
              Object.assign(known, { style, kind, folderFile });
            }
            if (known.folderFile) Object.assign(known, { tags, size, retired: undefined });
            continue;
          }
          await this.register(path, { style, kind, tags, size, animations, source: 'library', folderFile });
          log(`added model ${folderFile} (clips: ${animations.join(', ') || 'none'})`);
        } catch (e) {
          log(`skipped model ${folderFile}: ${e instanceof Error ? e.message : e}`);
        }
      }
    }
    const shas = new Set(present.values());
    for (const m of this.cache!) {
      if (m.folderFile && !m.retired && !shas.has(m.sha256)) {
        m.retired = true;
        log(`no longer using ${m.folderFile}: the file was replaced or removed`);
      }
    }
    if (JSON.stringify(this.cache) !== before) await this.store.putJson(INDEX_KEY, this.cache);
  }

  /** A JSON file next to the models that says something about some of them, by "<group>/<kind>". */
  private async readNotes<T>(dir: string, file: string, log: (msg: string) => void): Promise<Record<string, T>> {
    const path = join(dir, file);
    if (!existsSync(path)) return {};
    try {
      return JSON.parse(await readFile(path, 'utf8')) as Record<string, T>;
    } catch (e) {
      log(`ignored ${path}: ${e instanceof Error ? e.message : e}`);
      return {};
    }
  }

  async markUsed(ids: string[]) {
    await this.all();
    for (const m of this.cache!) if (ids.includes(m.id)) m.timesUsed++;
    await this.store.putJson(INDEX_KEY, this.cache);
  }

  /** Download (or reuse the local cache of) a model for rendering. */
  async localPath(asset: ModelAsset, cacheDir: string) {
    return this.store.download(asset.uri, join(cacheDir, `${asset.sha256.slice(0, 16)}.glb`));
  }
}
