import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { NonRetryableError, type Agent, type AgentContext } from '../core/agent.js';
import type { AudioArtifact, Caption, ContentBrief, FinalVideo, Script, SpokenWord, VideoArtifact, VoiceArtifact } from '../core/types.js';
import { ffmpeg, probe, srtTime } from '../services/ffmpeg.js';
import { pickTrack } from '../services/musicLibrary.js';

interface Input {
  brief: ContentBrief;
  script: Script;
  video: VideoArtifact;
  voice: VoiceArtifact;
}

const CAPTION_WORDS = 5;

/** Short captions that appear when their first word is said and stay until the next one. */
export function captionsFor(words: SpokenWord[], offset: number): Caption[] {
  const out: Caption[] = [];
  for (let i = 0; i < words.length; i += CAPTION_WORDS) {
    const chunk = words.slice(i, i + CAPTION_WORDS);
    const end = words[i + CAPTION_WORDS]?.start ?? chunk[chunk.length - 1].end;
    out.push({ start: offset + chunk[0].start, end: offset + end, text: chunk.map((w) => w.text).join(' ') });
  }
  return out;
}

/**
 * The recorded narration + music + captions, placed on the rendered scenes,
 * normalised to -14 LUFS (the loudness both platforms normalise to), muxed onto the master.
 */
export class AudioGeneratorAgent implements Agent<Input, { audio: AudioArtifact; final: FinalVideo }> {
  readonly name = 'audio-generator';
  readonly description = 'Places the recorded narration on the scenes, adds a ducked music bed and captions, muxes the final master.';

  async run({ script, video, voice }: Input, ctx: AgentContext) {
    const dir = join(ctx.workdir, 'audio');
    const fitted: string[] = [];
    const captions: Caption[] = [];
    await mkdir(dir, { recursive: true });
    let cursor = 0;

    for (const rs of video.scenes) {
      const take = voice.scenes.find((v) => v.sceneId === rs.sceneId);
      if (!take) throw new NonRetryableError(`${rs.sceneId} has no recorded narration`);
      const slot = rs.durationSec;
      const out = join(dir, `${rs.sceneId}.fit.wav`);
      // delay by the lead-in, then pad to exactly the scene length (the scene was made to fit the speech)
      await ffmpeg(['-i', take.path, '-af', `adelay=${Math.round(take.leadInSec * 1000)}:all=1,apad=whole_dur=${slot.toFixed(3)}`, '-t', slot.toFixed(3), '-ar', '44100', '-ac', '2', out]);
      fitted.push(out);
      captions.push(...captionsFor(take.words, cursor));
      cursor += slot;
    }

    const voiceover = join(dir, 'voiceover.wav');
    const list = join(dir, 'vo.txt');
    await writeFile(list, fitted.map((f) => `file '${f}'`).join('\n'));
    await ffmpeg(['-f', 'concat', '-safe', '0', '-i', list, '-c', 'copy', voiceover]);

    // music bed with sidechain ducking under the voice
    const music = this.pickMusic(script, ctx);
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
      audio: { voiceoverPath: voiceover, mixPath: mix, durationSec: cursor, captions, musicPath: music },
      final: { path: finalPath, durationSec: info.durationSec, captionsPath: srt },
    };
  }

  /** Picks a track from the genre/mood the script-writer chose (see services/musicLibrary.ts). */
  private pickMusic(script: Script, ctx: AgentContext): string | undefined {
    const choice = script.music;
    const wanted = choice ? `${choice.genre}/${choice.mood}` : 'no genre/mood chosen';
    const track = pickTrack(ctx.config.tts.musicDir, choice);
    if (!track) {
      ctx.log(`no music for ${wanted}: video gets voice only`);
      return undefined;
    }
    if (track.match === 'same-mood') ctx.log(`no track in ${wanted}: using another genre with the same mood`);
    ctx.log('music picked', { wanted, match: track.match, track: track.path });
    return track.path;
  }
}
