import { readFile, stat } from 'node:fs/promises';
import { NonRetryableError } from '../../core/agent.js';
import type { ClipPart, PublishResult } from '../../core/types.js';
import type { PublishContext, Publisher } from './publisher.js';

/**
 * YouTube Data API v3 resumable upload. Vertical videos ≤ 3 min are classified as Shorts.
 * Auth: OAuth2 refresh token for the channel (scope youtube.upload).
 * Note: uploads from unverified API projects are locked to private until the project passes Google's audit.
 */
export class YouTubePublisher implements Publisher {
  readonly platform = 'youtube' as const;

  constructor(private o: { clientId: string; clientSecret: string; refreshToken: string; privacyStatus: string; categoryId: string }) {}

  private async accessToken() {
    const res = await fetch('https://oauth2.googleapis.com/token', {
      method: 'POST',
      headers: { 'content-type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ client_id: this.o.clientId, client_secret: this.o.clientSecret, refresh_token: this.o.refreshToken, grant_type: 'refresh_token' }),
    });
    if (!res.ok) throw new NonRetryableError(`YouTube OAuth failed: ${res.status} ${await res.text()}`);
    return ((await res.json()) as { access_token: string }).access_token;
  }

  async publish(part: ClipPart, ctx: PublishContext): Promise<PublishResult> {
    if (!this.o.refreshToken) throw new NonRetryableError('YT_REFRESH_TOKEN not configured');
    const token = await this.accessToken();
    const size = (await stat(part.path)).size;
    const description = [part.caption, ...ctx.disclosures, part.hashtags.map((h) => `#${h}`).join(' ')].filter(Boolean).join('\n\n');

    const init = await fetch('https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status', {
      method: 'POST',
      headers: {
        authorization: `Bearer ${token}`,
        'content-type': 'application/json; charset=UTF-8',
        'x-upload-content-length': String(size),
        'x-upload-content-type': 'video/mp4',
      },
      body: JSON.stringify({
        snippet: { title: part.title, description, tags: part.hashtags, categoryId: this.o.categoryId },
        status: {
          privacyStatus: this.o.privacyStatus,
          selfDeclaredMadeForKids: false,
          // "altered or synthetic content" disclosure
          containsSyntheticMedia: ctx.disclosures.length > 0,
        },
      }),
    });
    if (init.status === 401 || init.status === 403) throw new NonRetryableError(`YouTube init ${init.status}: ${await init.text()}`);
    if (!init.ok) throw new Error(`YouTube init ${init.status}: ${await init.text()}`);
    const location = init.headers.get('location');
    if (!location) throw new Error('YouTube did not return an upload URL');

    const up = await fetch(location, { method: 'PUT', headers: { 'content-type': 'video/mp4', 'content-length': String(size) }, body: new Uint8Array(await readFile(part.path)) });
    if (!up.ok) throw new Error(`YouTube upload ${up.status}: ${await up.text()}`);
    const video = (await up.json()) as { id: string };
    return { platform: 'youtube', partIndex: part.index, remoteId: video.id, url: `https://youtube.com/shorts/${video.id}`, status: 'published' };
  }
}
