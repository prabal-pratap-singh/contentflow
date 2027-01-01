import type { Agent, AgentContext } from '../core/agent.js';
import type { AudioArtifact, FinalVideo, QACheck, QAReport, Script, VideoArtifact } from '../core/types.js';
import { detectBlack, detectSilence, measureLoudness, probe } from '../services/ffmpeg.js';

interface Input {
  script: Script;
  video: VideoArtifact;
  audio: AudioArtifact;
  final: FinalVideo;
}

/**
 * Technical + editorial QA on the finished master. Failures are routed back by the
 * harness: broken scenes → Video Generator (re-render only those), audio issues → Audio Generator.
 */
export class VideoQAAgent implements Agent<Input, QAReport> {
  readonly name = 'video-qa';
  readonly description = 'Verifies the final video: specs, duration, black frames, dead air, loudness, captions vs script.';

  async run({ script, video, audio, final }: Input, ctx: AgentContext): Promise<QAReport> {
    const checks: QACheck[] = [];
    const rerender = new Set<string>();
    let redoAudio = false;
    const add = (name: string, passed: boolean, detail: string) => checks.push({ name, passed, detail });

    const info = await probe(final.path);
    const { masterWidth: width, masterSize: height } = ctx.config.render;
    add('resolution', info.width === width && info.height === height, `${info.width}x${info.height} (want ${width}x${height})`);
    const expected = script.scenes.reduce((t, s) => t + s.durationSec, 0);
    const durOk = Math.abs(info.durationSec - expected) < 0.75;
    add('duration', durOk, `${info.durationSec.toFixed(2)}s vs script ${expected.toFixed(2)}s`);
    // silent master was the right length → the audio track is what came up short
    if (!durOk && Math.abs(video.durationSec - expected) < 0.75) redoAudio = true;
    add('audio-stream', info.hasAudio, info.hasAudio ? 'present' : 'missing');
    if (!info.hasAudio) redoAudio = true;
    add('scene-count', video.scenes.length === script.scenes.length, `${video.scenes.length}/${script.scenes.length} scenes`);

    // Per-scene: short or broken renders
    for (const s of video.scenes) {
      const want = script.scenes.find((x) => x.id === s.sceneId)?.durationSec ?? 0;
      if (Math.abs(s.durationSec - want) > 0.5) {
        add(`scene-${s.sceneId}-length`, false, `${s.durationSec.toFixed(2)}s, want ${want}s`);
        rerender.add(s.sceneId);
      }
      if (s.renderer === 'mock' && !ctx.config.dryRun) {
        add(`scene-${s.sceneId}-renderer`, false, 'placeholder render in a live run');
        rerender.add(s.sceneId);
      }
    }

    // Black frames → map back to the scene that contains them
    const black = await detectBlack(final.path, 0.5);
    const starts = cumulative(video.scenes.map((s) => s.durationSec));
    for (const [b0] of black) {
      const idx = starts.findIndex((st, i) => b0 >= st && b0 < st + video.scenes[i].durationSec);
      if (idx >= 0) rerender.add(video.scenes[idx].sceneId);
    }
    add('black-frames', black.length === 0, black.length ? `${black.length} black segment(s) at ${black.map((b) => b[0].toFixed(1)).join(', ')}s` : 'none');

    // Dead air (> 2s of silence) means TTS failed or was trimmed badly
    const silence = (await detectSilence(final.path, 2.0)).filter(([a, b]) => b - a >= 2.0);
    add('dead-air', silence.length === 0, silence.length ? `${silence.length} silent gap(s)` : 'none');
    if (silence.length) redoAudio = true;

    const lufs = await measureLoudness(final.path);
    const okLoud = lufs >= -17 && lufs <= -11;
    add('loudness', okLoud, `${lufs.toFixed(1)} LUFS (target -14)`);
    if (!okLoud) redoAudio = true;

    // Captions should cover the whole narration
    const capWords = audio.captions.map((c) => c.text).join(' ').split(/\s+/).length;
    const scriptWords = script.scenes.map((s) => s.narration).join(' ').split(/\s+/).length;
    add('captions', capWords === scriptWords, `${capWords}/${scriptWords} words captioned`);

    const passed = checks.every((c) => c.passed);
    ctx.log(passed ? 'QA passed' : 'QA failed', { failed: checks.filter((c) => !c.passed).map((c) => c.name) });
    return { passed, checks, rerenderScenes: [...rerender], redoAudio: redoAudio && rerender.size === 0 };
  }
}

const cumulative = (xs: number[]) => xs.reduce<number[]>((acc, x, i) => (acc.push(i ? acc[i - 1] + xs[i - 1] : 0), acc), []);
