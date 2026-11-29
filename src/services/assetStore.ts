import { createHash, createHmac } from 'node:crypto';
import { copyFile, mkdir, readFile, stat, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';

/** Cloud blob storage for reusable 3D models, renders and final videos. */
export interface AssetStore {
  /** Upload a local file; returns a stable URI (s3://… or file://…). */
  put(key: string, localPath: string, contentType?: string): Promise<string>;
  putJson(key: string, value: unknown): Promise<string>;
  getJson<T>(key: string): Promise<T | undefined>;
  /** Download to a local path (cached if already there). */
  download(uri: string, destPath: string): Promise<string>;
  /** Time-limited public URL — Instagram's API must be able to fetch the video. */
  publicUrl(uri: string, ttlSec?: number): Promise<string>;
  uriFor(key: string): string;
}

// ---------------------------------------------------------------------------

export class LocalAssetStore implements AssetStore {
  constructor(private root: string) {
    this.root = resolve(root);
  }
  uriFor(key: string) {
    return pathToFileURL(join(this.root, key)).href;
  }
  async put(key: string, localPath: string) {
    const dest = join(this.root, key);
    await mkdir(dirname(dest), { recursive: true });
    if (resolve(localPath) !== dest) await copyFile(localPath, dest);
    return this.uriFor(key);
  }
  async putJson(key: string, value: unknown) {
    const dest = join(this.root, key);
    await mkdir(dirname(dest), { recursive: true });
    await writeFile(dest, JSON.stringify(value, null, 2));
    return this.uriFor(key);
  }
  async getJson<T>(key: string) {
    const p = join(this.root, key);
    return existsSync(p) ? (JSON.parse(await readFile(p, 'utf8')) as T) : undefined;
  }
  async download(uri: string, destPath: string) {
    const src = fileURLToPath(uri);
    if (resolve(src) === resolve(destPath)) return destPath;
    await mkdir(dirname(destPath), { recursive: true });
    await copyFile(src, destPath);
    return destPath;
  }
  async publicUrl(uri: string) {
    return uri; // not actually public — only valid in dry-run
  }
}

// ---------------------------------------------------------------------------
// S3 (or any S3-compatible store: Cloudflare R2, MinIO, Wasabi) with a
// dependency-free AWS Signature V4 implementation. Swap for @aws-sdk/client-s3
// if you prefer — only this class changes.

const sha256hex = (d: string | Buffer) => createHash('sha256').update(d).digest('hex');
const hmac = (k: string | Buffer, d: string) => createHmac('sha256', k).update(d).digest();
const rfc3986 = (s: string) => encodeURIComponent(s).replace(/[!'()*]/g, (c) => '%' + c.charCodeAt(0).toString(16).toUpperCase());

export interface S3Options {
  bucket: string;
  region: string;
  accessKeyId: string;
  secretAccessKey: string;
  endpoint?: string; // e.g. https://<account>.r2.cloudflarestorage.com
  prefix?: string;
}

export class S3AssetStore implements AssetStore {
  constructor(private o: S3Options) {
    if (!o.bucket || !o.accessKeyId || !o.secretAccessKey) throw new Error('S3 storage needs S3_BUCKET + AWS credentials');
  }

  uriFor(key: string) {
    return `s3://${this.o.bucket}/${(this.o.prefix ?? '') + key}`;
  }

  private parse(uri: string) {
    const m = uri.match(/^s3:\/\/([^/]+)\/(.+)$/);
    if (!m) throw new Error(`not an s3 uri: ${uri}`);
    return { bucket: m[1], key: m[2] };
  }

  /** Path-style for custom endpoints, virtual-hosted for AWS. */
  private target(bucket: string, key: string) {
    const encKey = key.split('/').map(rfc3986).join('/');
    if (this.o.endpoint) {
      const u = new URL(this.o.endpoint);
      return { host: u.host, path: `/${bucket}/${encKey}`, origin: u.origin };
    }
    const host = `${bucket}.s3.${this.o.region}.amazonaws.com`;
    return { host, path: `/${encKey}`, origin: `https://${host}` };
  }

  private signingKey(date: string) {
    const kDate = hmac('AWS4' + this.o.secretAccessKey, date);
    return hmac(hmac(hmac(kDate, this.o.region), 's3'), 'aws4_request');
  }

  private async request(method: 'GET' | 'PUT', bucket: string, key: string, body?: Buffer, contentType?: string) {
    const { host, path, origin } = this.target(bucket, key);
    const amzDate = new Date().toISOString().replace(/[:-]|\.\d{3}/g, '');
    const date = amzDate.slice(0, 8);
    const payloadHash = body ? sha256hex(body) : sha256hex('');
    const headers: Record<string, string> = { host, 'x-amz-content-sha256': payloadHash, 'x-amz-date': amzDate };
    if (contentType) headers['content-type'] = contentType;
    const names = Object.keys(headers).sort();
    const canonical = [method, path, '', names.map((h) => `${h}:${headers[h]}\n`).join(''), names.join(';'), payloadHash].join('\n');
    const scope = `${date}/${this.o.region}/s3/aws4_request`;
    const toSign = ['AWS4-HMAC-SHA256', amzDate, scope, sha256hex(canonical)].join('\n');
    const sig = createHmac('sha256', this.signingKey(date)).update(toSign).digest('hex');
    headers.authorization = `AWS4-HMAC-SHA256 Credential=${this.o.accessKeyId}/${scope}, SignedHeaders=${names.join(';')}, Signature=${sig}`;
    const { host: _h, ...sendHeaders } = headers;
    const res = await fetch(origin + path, { method, headers: sendHeaders, body: body ? new Uint8Array(body) : undefined });
    return res;
  }

  async put(key: string, localPath: string, contentType = 'application/octet-stream') {
    const uri = this.uriFor(key);
    const { bucket, key: k } = this.parse(uri);
    // Single PUT is fine up to 5 GB; short-form videos are far below that.
    const body = await readFile(localPath);
    const res = await this.request('PUT', bucket, k, body, contentType);
    if (!res.ok) throw new Error(`S3 PUT ${k} failed: ${res.status} ${await res.text()}`);
    return uri;
  }

  async putJson(key: string, value: unknown) {
    const uri = this.uriFor(key);
    const { bucket, key: k } = this.parse(uri);
    const res = await this.request('PUT', bucket, k, Buffer.from(JSON.stringify(value, null, 2)), 'application/json');
    if (!res.ok) throw new Error(`S3 PUT ${k} failed: ${res.status}`);
    return uri;
  }

  async getJson<T>(key: string) {
    const { bucket, key: k } = this.parse(this.uriFor(key));
    const res = await this.request('GET', bucket, k);
    if (res.status === 404 || res.status === 403) return undefined; // 403 = missing key without ListBucket
    if (!res.ok) throw new Error(`S3 GET ${k} failed: ${res.status}`);
    return (await res.json()) as T;
  }

  async download(uri: string, destPath: string) {
    if (existsSync(destPath) && (await stat(destPath)).size > 0) return destPath; // local cache
    const { bucket, key } = this.parse(uri);
    const res = await this.request('GET', bucket, key);
    if (!res.ok) throw new Error(`S3 GET ${key} failed: ${res.status}`);
    await mkdir(dirname(destPath), { recursive: true });
    await writeFile(destPath, Buffer.from(await res.arrayBuffer()));
    return destPath;
  }

  /** Presigned GET URL (query-string SigV4). */
  async publicUrl(uri: string, ttlSec = 3600) {
    const { bucket, key } = this.parse(uri);
    const { host, path, origin } = this.target(bucket, key);
    const amzDate = new Date().toISOString().replace(/[:-]|\.\d{3}/g, '');
    const date = amzDate.slice(0, 8);
    const scope = `${date}/${this.o.region}/s3/aws4_request`;
    const q: Record<string, string> = {
      'X-Amz-Algorithm': 'AWS4-HMAC-SHA256',
      'X-Amz-Credential': `${this.o.accessKeyId}/${scope}`,
      'X-Amz-Date': amzDate,
      'X-Amz-Expires': String(ttlSec),
      'X-Amz-SignedHeaders': 'host',
    };
    const qs = Object.keys(q).sort().map((k) => `${rfc3986(k)}=${rfc3986(q[k])}`).join('&');
    const canonical = ['GET', path, qs, `host:${host}\n`, 'host', 'UNSIGNED-PAYLOAD'].join('\n');
    const toSign = ['AWS4-HMAC-SHA256', amzDate, scope, sha256hex(canonical)].join('\n');
    const sig = createHmac('sha256', this.signingKey(date)).update(toSign).digest('hex');
    return `${origin}${path}?${qs}&X-Amz-Signature=${sig}`;
  }
}

export async function fileSha256(path: string) {
  return sha256hex(await readFile(path));
}
