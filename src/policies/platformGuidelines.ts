import type { Platform } from '../core/types.js';

/**
 * Platform delivery specs. These are conservative defaults — platforms change
 * limits often, so re-check the official docs before going live and edit here.
 */
export interface PlatformSpec {
  width: number;
  height: number;
  minDurationSec: number;
  /** Hard ceiling for one upload. */
  maxDurationSec: number;
  /** How long we *aim* to make each part when splitting into a series. */
  targetPartSec: number;
  maxCaptionChars: number;
  maxHashtags: number;
  maxTitleChars?: number;
  /** Keep text/faces out of the UI overlay zones (px from top / bottom). */
  safeTop: number;
  safeBottom: number;
}

export const PLATFORM_SPECS: Record<Platform, PlatformSpec> = {
  instagram: {
    width: 1080, height: 1920,
    minDurationSec: 3, maxDurationSec: 90, targetPartSec: 45,
    maxCaptionChars: 2200, maxHashtags: 30,
    safeTop: 220, safeBottom: 420,
  },
  youtube: {
    width: 1080, height: 1920,
    minDurationSec: 3, maxDurationSec: 180, targetPartSec: 58,
    maxCaptionChars: 5000, maxHashtags: 15, maxTitleChars: 100,
    safeTop: 180, safeBottom: 380,
  },
};

/**
 * Content guidelines the validator enforces. Condensed from Instagram Community
 * Guidelines / Recommendation Guidelines and YouTube Community Guidelines /
 * monetisation policies. Kept as data so non-engineers can edit it.
 */
export const CONTENT_POLICY = {
  blockCategories: [
    'Hate speech or slurs targeting protected groups',
    'Harassment, bullying or targeting a private individual',
    'Graphic violence, gore, or glorifying violent acts',
    'Sexual content or nudity; any sexualisation of minors',
    'Dangerous challenges or instructions that could cause physical harm',
    'Self-harm or suicide promotion',
    'Medical misinformation or claims a product cures/treats disease',
    'Financial scams, guaranteed returns, or get-rich-quick promises',
    'Election or civic misinformation',
    'Impersonation of real people or brands; real people depicted saying things they did not say',
    'Copyrighted characters, logos, music or footage we do not own (e.g. actual Roblox/Minecraft characters or branding)',
    'Regulated goods: weapons, drugs, tobacco, gambling promotion',
  ],
  warnCategories: [
    'Engagement bait ("comment YES", "tag 5 friends", "like if…") — demoted by both platforms',
    'Clickbait hook not delivered on by the content',
    'Unverified factual claims — should be softened or sourced',
    'Content that is mostly unoriginal / reposted',
    'Strong language in first 15s (YouTube ad-suitability)',
    'Content that may appeal to kids — must be flagged "made for kids" on YouTube',
  ],
  /** Synthetic/AI media disclosure: both platforms require labelling realistic AI content. */
  disclosures: {
    aiGenerated: 'This video contains AI-generated visuals and voice.',
  },
  bannedPhrases: [
    /guaranteed (returns|profit|income)/i,
    /\bcures?\b.*\b(cancer|diabetes|covid|disease)\b/i,
    /\b(comment|type) ["']?\w+["']? (below )?to (get|win|receive)\b/i,
    /\btag \d+ friends\b/i,
    /\bfree (robux|minecoins|v-bucks)\b/i,
  ],
};
