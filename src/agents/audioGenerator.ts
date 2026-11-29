import { existsSync, readdirSync } from 'node:fs';
import { writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import type { Agent, AgentContext } from '../core/agent.js';
import type { AudioArtifact, Caption, ContentBrief, FinalVideo, Script, VideoArtifact } from '../core/types.js';
import { ffmpeg, probe, srtTime } from '../services/ffmpeg.js';
import type { TTS } from '../services/tts/tts.js';

interface Input {
  brief: ContentBrief;
  script: Script;
  video: VideoArtifact;
}

const MAX_SPEEDUP = 1.2;
const LEAD_IN = 0.15; // breathing room at the start of each scene

/**
 * Voiceover + music + captions, fitted to the rendered scene timings,
 * normalised to -14 LUFS (the loudness both platforms normalise to), muxed onto the master.
 */
export class AudioGeneratorAgent implements Agent<Input, { audio: AudioArtifact; final: FinalVideo }> {
  readonly name = 'audio-generator';
  readonly description = 'Generates narration (TTS), fits it to each scene, adds a ducked music bed and captions, muxes the final master.';

  constructor(private tts: TTS) {}

  async run({ brief, script, video }: Input, ctx: AgentContext) {
    const dir = join(ctx.workdir, 'audio');
    const fitted: string[] = [];
    const captions: Caption[] = [];
    let cursor = 0;

    for (const rs of video.scenes) {
      const scene = script.scenes.find((s) => s.id === rs.sceneId)!;
      const slot = rs.durationSec;
      const raw = await this.tts.synth(scene.narration, join(dir, `${scene.id}.vo`), { language: brief.language });
      const spoken = (await probe(raw)).durationSec;
      const room = slot - LEAD_IN - 0.1;
      const tempo = spoken > room ? Math.min(MAX_SPEEDUP, spoken / room) : 1;
      if (spoken / tempo > room + 0.05) ctx.log(`${scene.id}: narration overruns scene by ${(spoken / tempo - room).toFixed(2)}s — trimmed`, {});

      const out = join(dir, `${scene.id}.fit.wav`);
      // speed up if needed, delay by lead-in, then pad/trim to exactly the scene length
      await ffmpeg(['-i', raw, '-af', `atempo=${tempo.toFixed(3)},adelay=${Math.round(LEAD_IN * 1000)}:all=1,apad=whole_dur=${slot.toFixed(3)}`, '-t', slot.toFixed(3), '-ar', '44100', '-ac', '2', out]);
      fitted.push(out);

      // captions: ~5-word chunks spread over the actual speech window
      const words = scene.narration.split(/\s+/).filter(Boolean);
      const speechDur = Math.min(room, spoken / tempo);
      const chunks: string[] = [];
      for (let i = 0; i < words.length; i += 5) chunks.push(words.slice(i, i + 5).join(' '));
      let t = cursor + LEAD_IN;
      for (const c of chunks) {
        const d = (c.split(' ').length / words.length) * speechDur;
        captions.push({ start: t, end: t + d, text: c });
        t += d;
      }
      cursor += slot;
    }

    const voiceover = join(dir, 'voiceover.wav');
    const list = join(dir, 'vo.txt');
    await writeFile(list, fitted.map((f) => `file '${f}'`).join('\n'));
    await ffmpeg(['-f', 'concat', '-safe', '0', '-i', list, '-c', 'copy', voiceover]);

    // music bed with sidechain ducking under the voice
    const music = this.pickMusic(ctx.config.tts.musicDir);
    const mix = join(dir, 'mix.wav');
    if (music) {
      await ffmpeg([
        '-i', voiceover, '-stream_loop', '-1', '-i', music,
        '-filter_complex',
        `[1:a]volume=0.35,atrim=0:${video.durationSec}[m];[0:a]asplit[v][sc];[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck];[v][duck]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[out]`,
        '-map', '[out]', '-ar', '44100', mix,
      ]);
    } else {
      await ffmpeg(['-i', voiceover, '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11', '-ar', '44100', mix]);
    }

    const srt = join(ctx.workdir, 'captions.srt');
    await writeFile(srt, captions.map((c, i) => `${i + 1}\n${srtTime(c.start)} --> ${srtTime(c.end)}\n${c.text}\n`).join('\n'));

    const finalPath = join(ctx.workdir, 'master_final.mp4');
    await ffmpeg(['-i', video.path, '-i', mix, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-shortest', finalPath]);
    const info = await probe(finalPath);
    ctx.log('final master muxed', { seconds: info.durationSec.toFixed(2), music: music ?? 'none' });

    return {
      audio: { voiceoverPath: voiceover, mixPath: mix, durationSec: cursor, captions },
      final: { path: finalPath, durationSec: info.durationSec, captionsPath: srt },
    };
  }

  private pickMusic(dir: string) {
    if (!existsSync(dir)) return undefined;
    // Only use tracks you own or that are licensed for social use.
    const tracks = readdirSync(dir).filter((f) => /\.(mp3|wav|m4a|ogg)$/i.test(f));
    return tracks.length ? join(dir, tracks[Math.floor(Math.random() * tracks.length)]) : undefined;
  }
}
