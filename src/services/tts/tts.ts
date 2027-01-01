import { mkdir, writeFile } from 'node:fs/promises';
import { dirname } from 'node:path';
import { NonRetryableError } from '../../core/agent.js';
import type { SpokenWord } from '../../core/types.js';
import { ffmpeg } from '../ffmpeg.js';

export interface Speech {
  path: string;
  /** When each word of the text is said, in seconds. Missing when the provider can't tell. */
  words?: SpokenWord[];
}

export interface TTS {
  readonly name: string;
  /** Write speech for `text` next to outBase (extension chosen by provider). */
  synth(text: string, outBase: string, opts?: { voice?: string; language?: string }): Promise<Speech>;
}

interface Alignment {
  characters: string[];
  character_start_times_seconds: number[];
  character_end_times_seconds: number[];
}

const wordsOf = (text: string) => text.split(/\s+/).filter(Boolean);

/** Joins timed characters into timed words. Undefined when they aren't the words of the text. */
export function wordsFrom(a: Alignment | null | undefined, text: string): SpokenWord[] | undefined {
  if (!a?.characters?.length) return undefined;
  const words: SpokenWord[] = [];
  let open = false;
  a.characters.forEach((c, i) => {
    if (!c.trim()) {
      open = false;
      return;
    }
    const end = a.character_end_times_seconds[i];
    if (open) {
      const word = words[words.length - 1];
      word.text += c;
      word.end = end;
    } else {
      words.push({ text: c, start: a.character_start_times_seconds[i], end });
      open = true;
    }
  });
  const same = words.map((w) => w.text).join(' ') === wordsOf(text).join(' ');
  return same && words.every((w) => Number.isFinite(w.start) && Number.isFinite(w.end)) ? words : undefined;
}

/** An estimate: long words take longer, and there's a pause after punctuation. */
export function spreadWords(text: string, seconds: number): SpokenWord[] {
  const words = wordsOf(text);
  const weight = (w: string) => w.length + 2 + (/[.!?…,;:—]$/.test(w) ? 4 : 0);
  const k = seconds / words.reduce((t, w) => t + weight(w), 0);
  let at = 0;
  return words.map((w) => {
    const start = at;
    at += weight(w) * k;
    return { text: w, start, end: Math.min(at, start + (w.length + 2) * k) };
  });
}

export class ElevenLabsTTS implements TTS {
  readonly name = 'elevenlabs';
  constructor(private o: { apiKey: string; voiceId: string; modelId: string }) {}
  async synth(text: string, outBase: string, opts: { voice?: string } = {}) {
    const outPath = outBase + '.mp3';
    const voice = opts.voice || this.o.voiceId;
    if (!this.o.apiKey || !voice) throw new NonRetryableError('ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID are required');
    const res = await fetch(`https://api.elevenlabs.io/v1/text-to-speech/${voice}/with-timestamps?output_format=mp3_44100_128`, {
      method: 'POST',
      headers: { 'xi-api-key': this.o.apiKey, 'content-type': 'application/json' },
      body: JSON.stringify({ text, model_id: this.o.modelId, voice_settings: { stability: 0.45, similarity_boost: 0.8 } }),
    });
    if (res.status === 401 || res.status === 422) throw new NonRetryableError(`ElevenLabs ${res.status}: ${await res.text()}`);
    if (!res.ok) throw new Error(`ElevenLabs ${res.status}: ${await res.text()}`);
    const reply = (await res.json()) as { audio_base64?: string; alignment?: Alignment | null };
    if (!reply.audio_base64) throw new Error('ElevenLabs: the reply has no audio');
    await mkdir(dirname(outPath), { recursive: true });
    await writeFile(outPath, Buffer.from(reply.audio_base64, 'base64'));
    return { path: outPath, words: wordsFrom(reply.alignment, text) };
  }
}

/** Offline stand-in: a soft tone whose length matches natural speaking pace (~2.6 words/s). */
export class MockTTS implements TTS {
  readonly name = 'mock';
  async synth(text: string, outBase: string) {
    const outPath = outBase + '.wav';
    const dur = Math.max(1, wordsOf(text).length / 2.6);
    await mkdir(dirname(outPath), { recursive: true });
    await ffmpeg(['-f', 'lavfi', '-i', `sine=frequency=220:sample_rate=44100:duration=${dur.toFixed(2)}`, '-af', 'volume=0.3,tremolo=f=4:d=0.5', outPath]);
    return { path: outPath, words: spreadWords(text, dur) };
  }
}
