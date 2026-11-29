import { NonRetryableError } from '../../core/agent.js';
import type { ClipPart, PublishResult } from '../../core/types.js';
import type { AssetStore } from '../assetStore.js';
import type { PublishContext, Publisher } from './publisher.js';

/**
 * Instagram Reels via the Graph API content-publishing flow:
 *   1. POST /{ig-user-id}/media  (media_type=REELS, video_url=<public URL>)  → container id
 *   2. poll GET /{container-id}?fields=status_code until FINISHED
 *   3. POST /{ig-user-id}/media_publish (creation_id)                        → media id
 * Requires a Business/Creator account and the instagram_content_publish permission.
 * Instagram downloads the file itself, so we hand it a presigned S3 URL.
 */
export class InstagramPublisher implements Publisher {
  readonly platform = 'instagram' as const;

  constructor(private o: { igUserId: string; accessToken: string; graphVersion: string; host?: string }, private assets: AssetStore) {}

  private url(path: string, params: Record<string, string>) {
    const u = new URL(`https://${this.o.host ?? 'graph.facebook.com'}/${this.o.graphVersion}/${path}`);
    for (const [k, v] of Object.entries({ ...params, access_token: this.o.accessToken })) u.searchParams.set(k, v);
    return u;
  }

  private async call<T>(method: 'GET' | 'POST', path: string, params: Record<string, string>): Promise<T> {
    const res = await fetch(this.url(path, params), { method });
    const body = (await res.json()) as T & { error?: { message: string; code: number } };
    if (body.error) {
      const msg = `Instagram API: ${body.error.message} (code ${body.error.code})`;
      // 190 = bad token, 10/200 = permissions → retrying won't help
      if ([10, 190, 200].includes(body.error.code)) throw new NonRetryableError(msg);
      throw new Error(msg);
    }
    return body;
  }

  async publish(part: ClipPart, ctx: PublishContext): Promise<PublishResult> {
    if (!this.o.igUserId || !this.o.accessToken) throw new NonRetryableError('IG_USER_ID / IG_ACCESS_TOKEN not configured');
    const key = `published/${ctx.job.id}/instagram-part${part.index}.mp4`;
    const uri = await this.assets.put(key, part.path, 'video/mp4');
    const videoUrl = await this.assets.publicUrl(uri, 6 * 3600);

    const caption = [part.caption, ...ctx.disclosures, part.hashtags.map((h) => `#${h}`).join(' ')].filter(Boolean).join('\n\n');
    const { id: containerId } = await this.call<{ id: string }>('POST', `${this.o.igUserId}/media`, {
      media_type: 'REELS', video_url: videoUrl, caption, share_to_feed: 'true',
    });

    for (let i = 0; i < 60; i++) {
      const s = await this.call<{ status_code: string; status?: string }>('GET', containerId, { fields: 'status_code,status' });
      if (s.status_code === 'FINISHED') break;
      if (s.status_code === 'ERROR' || s.status_code === 'EXPIRED') throw new Error(`IG container ${s.status_code}: ${s.status}`);
      if (i === 59) throw new Error('IG container processing timed out');
      await new Promise((r) => setTimeout(r, 10_000));
    }

    const { id } = await this.call<{ id: string }>('POST', `${this.o.igUserId}/media_publish`, { creation_id: containerId });
    const { permalink } = await this.call<{ permalink?: string }>('GET', id, { fields: 'permalink' }).catch(() => ({ permalink: undefined }));
    return { platform: 'instagram', partIndex: part.index, remoteId: id, url: permalink, status: 'published' };
  }
}
