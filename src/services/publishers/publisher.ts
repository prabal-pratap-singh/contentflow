import type { ClipPart, Job, Platform, PublishResult } from '../../core/types.js';

export interface PublishContext {
  job: Readonly<Job>;
  /** Disclosures required by the validator (e.g. AI-generated content). */
  disclosures: string[];
}

export interface Publisher {
  readonly platform: Platform;
  publish(part: ClipPart, ctx: PublishContext): Promise<PublishResult>;
}

export class DryRunPublisher implements Publisher {
  constructor(readonly platform: Platform) {}
  async publish(part: ClipPart): Promise<PublishResult> {
    return { platform: this.platform, partIndex: part.index, remoteId: `dry-${this.platform}-${part.index}`, url: `file://${part.path}`, status: 'dry-run' };
  }
}
