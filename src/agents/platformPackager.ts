import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { NonRetryableError, type Agent, type AgentContext } from '../core/agent.js';
import type { AudioArtifact, Caption, ClipPart, ContentBrief, FinalVideo, Platform, PlatformPackage, Script, ValidationReport } from '../core/types.js';
import { PLATFORM_SPECS, type PlatformSpec } from '../policies/platformGuidelines.js';
import { ffmpeg, filterPath, hasFilter, probe, srtTime } from '../services/ffmpeg.js';

interface Input {
  brief: ContentBrief;
  script: Script;
  final: FinalVideo;
  audio: AudioArtifact;
  validation: ValidationReport;
}

interface Meta {
  parts: { title: string; caption: string; hashtags: string[] }[];
}

const VOICE: Record<Platform, string> = {
  instagram: 'Instagram Reels: caption opens with a 1-line hook, 1–3 short lines, emojis OK, 3–8 niche hashtags. The video title is not shown, keep it short.',
  youtube: 'YouTube Shorts: title ≤ 70 chars, curiosity-driven but accurate, ends with " #Shorts"; description 1–2 sentences; 3–6 tags. Series parts say "(Part N)" in the title.',
};

/**
 * One instance per platform. Splits the master into a series of parts at scene
 * boundaries, reframes to the platform's aspect ratio, burns in captions inside the
 * safe area, adds "Part i/n" badges and writes platform-native metadata.
 */
export class PlatformPackagerAgent implements Agent<Input, PlatformPackage> {
  readonly name: string;
  readonly description: string;
  private spec: PlatformSpec;

  constructor(readonly platform: Platform) {
    this.name = `${platform}-packager`;
    this.description = `Clips, frames, captions and writes metadata for ${platform}.`;
    this.spec = PLATFORM_SPECS[platform];
  }

  async run({ script, final, audio }: Input, ctx: AgentContext): Promise<PlatformPackage> {
    const ranges = this.planParts(script);
    const total = ranges.length;
    ctx.log(`${total} part(s)`, { lengths: ranges.map((r) => +(r.end - r.start).toFixed(1)) });

    const meta = await ctx.llm.json<Meta>({
      task: `package.${this.platform}`,
      fast: true,
      reasoning: 'low',
      system: `You write platform-native post metadata. ${VOICE[this.platform]} Never use engagement bait. Hashtags without '#'.`,
      prompt: `Video title: ${script.title}\nDescription: ${script.description}\nCTA: ${script.cta}\nBase hashtags: ${script.hashtags.join(', ')}\nThe video is split into ${total} part(s):\n${ranges.map((r, i) => `Part ${i + 1}: ${r.narration}`).join('\n')}\n
Return {"parts":[{"title":string,"caption":string,"hashtags":string[]}]} with exactly ${total} entries.`,
      validate: (m) => (m?.parts?.length !== total ? `need exactly ${total} parts` : undefined),
      mock: () => ({
        parts: ranges.map((_, i) => ({
          title: this.platform === 'youtube' ? `${script.title.slice(0, 55)}${total > 1 ? ` (Part ${i + 1})` : ''} #Shorts` : script.title,
          caption: `${i === 0 ? script.hook : `Part ${i + 1} of ${total}`}\n${script.cta}`,
          hashtags: script.hashtags,
        })),
      }),
    });

    const text = await this.textFilters(ctx, total);

    await mkdir(join(ctx.workdir, this.platform), { recursive: true });
    const parts: ClipPart[] = [];
    for (const [i, r] of ranges.entries()) {
      const m = meta.parts[i];
      const out = join(ctx.workdir, this.platform, `part${i + 1}.mp4`);
      const srt = join(ctx.workdir, this.platform, `part${i + 1}.srt`);
      await writeFile(srt, this.shiftCaptions(audio.captions, r.start, r.end));
      await ffmpeg(['-ss', r.start.toFixed(3), '-t', (r.end - r.start).toFixed(3), '-i', final.path,
        '-vf', this.filter(srt, i + 1, total, text),
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-r', String(ctx.config.render.fps),
        '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', out]);
      const info = await probe(out);
      parts.push({
        index: i + 1, total, path: out, durationSec: info.durationSec, width: info.width, height: info.height,
        title: m.title.slice(0, this.spec.maxTitleChars ?? 2200),
        caption: m.caption,
        hashtags: m.hashtags.map((h) => h.replace(/^#/, '').replace(/\s+/g, '')).slice(0, this.spec.maxHashtags),
      });
    }
    return { platform: this.platform, parts };
  }

  /** Greedy grouping of whole scenes into parts near targetPartSec, never above maxDurationSec. */
  private planParts(script: Script) {
    const ranges: { start: number; end: number; narration: string }[] = [];
    const total = script.scenes.reduce((t, s) => t + s.durationSec, 0);
    if (total <= this.spec.targetPartSec * 1.3 && total <= this.spec.maxDurationSec) {
      return [{ start: 0, end: total, narration: script.scenes.map((s) => s.narration).join(' ') }];
    }
    let t = 0;
    let cur: { start: number; end: number; narration: string } | undefined;
    for (const s of script.scenes) {
      if (!cur) cur = { start: t, end: t, narration: '' };
      const next = cur.end + s.durationSec - cur.start;
      if (next > this.spec.targetPartSec && cur.end > cur.start) {
        ranges.push(cur);
        cur = { start: t, end: t, narration: '' };
      }
      cur.end += s.durationSec;
      cur.narration += (cur.narration ? ' ' : '') + s.narration;
      t += s.durationSec;
    }
    if (cur) ranges.push(cur);
    return ranges;
  }

  private shiftCaptions(caps: Caption[], start: number, end: number) {
    return caps
      .filter((c) => c.end > start && c.start < end)
      .map((c, i) => `${i + 1}\n${srtTime(Math.max(0, c.start - start))} --> ${srtTime(Math.min(end, c.end) - start)}\n${c.text}\n`)
      .join('\n');
  }

  /**
   * Captions need ffmpeg's `subtitles` filter (libass) and part badges need `drawtext`
   * (libfreetype). A dry run skips whichever is missing; a live run refuses to publish without them.
   */
  private async textFilters(ctx: AgentContext, total: number) {
    const subtitles = await hasFilter('subtitles');
    const drawtext = await hasFilter('drawtext');
    const missing = [!subtitles && 'subtitles (libass)', total > 1 && !drawtext && 'drawtext (libfreetype)'].filter(Boolean);
    if (missing.length) {
      const msg = `ffmpeg on PATH lacks filter(s): ${missing.join(', ')}`;
      if (!ctx.config.dryRun) throw new NonRetryableError(`${msg}. Install an ffmpeg build with libass and libfreetype.`);
      ctx.log(`${msg}; dry run continues without burned-in captions/badges`);
    }
    return { subtitles, drawtext };
  }

  private filter(srt: string, index: number, total: number, text: { subtitles: boolean; drawtext: boolean }) {
    const { width: W, height: H, safeBottom, safeTop } = this.spec;
    // square master → scale to output height → centre-crop to the platform width
    const chain = [`scale=${H}:${H}`, `crop=${W}:${H}`];
    // libass MarginV is in script units (PlayResY 288 by default) → convert from px
    const marginV = Math.round((safeBottom / H) * 288);
    if (text.subtitles) chain.push(`subtitles='${filterPath(srt)}':force_style='Fontname=DejaVu Sans,Bold=1,Fontsize=16,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=${marginV}'`);
    if (total > 1 && text.drawtext) {
      chain.push(`drawtext=text='Part ${index}/${total}':fontcolor=white:fontsize=56:box=1:boxcolor=black@0.55:boxborderw=18:x=(w-tw)/2:y=${safeTop}`);
    }
    return chain.join(',');
  }
}
