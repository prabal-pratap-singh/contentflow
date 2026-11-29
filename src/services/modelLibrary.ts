import { randomUUID } from 'node:crypto';
import { join } from 'node:path';
import type { ModelAsset, ModelStyle } from '../core/types.js';
import { type AssetStore, fileSha256 } from './assetStore.js';

const INDEX_KEY = 'models/index.json';

/**
 * Reusable 3D model library backed by cloud storage.
 *
 *   s3://<bucket>/<prefix>models/<style>/<kind>/<sha256>.glb
 *   s3://<bucket>/<prefix>models/index.json       ← searchable catalogue
 *
 * Content-addressed by sha256, so the same model is never stored twice.
 * For many writers at once, move the index into Mongo/Postgres; the interface stays the same.
 */
export class ModelLibrary {
  private cache?: ModelAsset[];

  constructor(private store: AssetStore, private opts: { excludePlaceholders: boolean }) {}

  async all(): Promise<ModelAsset[]> {
    if (!this.cache) this.cache = (await this.store.getJson<ModelAsset[]>(INDEX_KEY)) ?? [];
    return this.opts.excludePlaceholders ? this.cache.filter((m) => !m.tags.includes('placeholder')) : this.cache;
  }

  async get(id: string) {
    return (await this.all()).find((m) => m.id === id);
  }

  /** Best match by style + kind + tag overlap. Returns undefined if nothing is close enough. */
  async find(style: ModelStyle, kind: string, tags: string[] = []): Promise<ModelAsset | undefined> {
    const norm = (s: string) => s.toLowerCase().trim();
    const want = new Set([norm(kind), ...tags.map(norm)]);
    let best: { m: ModelAsset; score: number } | undefined;
    for (const m of await this.all()) {
      if (m.style !== style) continue;
      let score = norm(m.kind) === norm(kind) ? 10 : 0;
      for (const t of m.tags) if (want.has(norm(t))) score += 2;
      score += Math.min(m.timesUsed, 5) * 0.1; // prefer proven assets for character consistency
      if (score >= 10 && (!best || score > best.score)) best = { m, score };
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
