import { mkdir, writeFile } from 'node:fs/promises';
import { dirname } from 'node:path';
import { NonRetryableError } from '../../core/agent.js';
import { ffmpeg } from '../ffmpeg.js';

export interface TTS {
  readonly name: string;
  /** Write speech for `text` next to outBase (extension chosen by provider); returns the file path. */
  synth(text: string, outBase: string, opts?: { voice?: string; language?: string }): Promise<string>;
}

export class ElevenLabsTTS implements TTS {
  readonly name = 'elevenlabs';
  constructor(private o: { apiKey: string; voiceId: string; modelId: string }) {}
  async synth(text: string, outBase: string, opts: { voice?: string } = {}) {
    const outPath = outBase + '.mp3';
    const voice = opts.voice || this.o.voiceId;
    if (!this.o.apiKey || !voice) throw new NonRetryableError('ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID are required');
    const res = await fetch(`https://api.elevenlabs.io/v1/text-to-speech/${voice}?output_format=mp3_44100_128`, {
      method: 'POST',
      headers: { 'xi-api-key': this.o.apiKey, 'content-type': 'application/json', accept: 'audio/mpeg' },
      body: JSON.stringify({ text, model_id: this.o.modelId, voice_settings: { stability: 0.45, similarity_boost: 0.8 } }),
    });
    if (res.status === 401 || res.status === 422) throw new NonRetryableError(`ElevenLabs ${res.status}: ${await res.text()}`);
    if (!res.ok) throw new Error(`ElevenLabs ${res.status}: ${await res.text()}`);
    await mkdir(dirname(outPath), { recursive: true });
    await writeFile(outPath, Buffer.from(await res.arrayBuffer()));
    return outPath;
  }
}

/** Offline stand-in: a soft tone whose length matches natural speaking pace (~2.6 words/s). */
export class MockTTS implements TTS {
  readonly name = 'mock';
  async synth(text: string, outBase: string) {
    const outPath = outBase + '.wav';
    const words = text.split(/\s+/).filter(Boolean).length;
    const dur = Math.max(1, words / 2.6).toFixed(2);
    await mkdir(dirname(outPath), { recursive: true });
    await ffmpeg(['-f', 'lavfi', '-i', `sine=frequency=220:sample_rate=44100:duration=${dur}`, '-af', 'volume=0.3,tremolo=f=4:d=0.5', outPath]);
    return outPath;
  }
}
