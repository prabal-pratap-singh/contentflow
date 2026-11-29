import { existsSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * Background music, organised as folders:
 *
 *   assets/music/<genre>/<mood>/<track>.mp3     e.g. children/happy/toysareus.mp3
 *
 * The folder names are the choices: add a folder and it becomes available to the script-writer.
 * Only use tracks you own or that are licensed for social use.
 */

export interface MusicChoice {
  genre: string;
  mood: string;
}

/** The track that was picked, and how it was found. */
export interface PickedTrack {
  path: string;
  /** "exact" = the chosen genre/mood folder, "same-mood" = the same mood in another genre, "any" = no genre/mood was chosen. */
  match: 'exact' | 'same-mood' | 'any';
}

const isAudio = (file: string) => /\.(mp3|wav|m4a|ogg)$/i.test(file);
const pickRandom = <T>(items: T[]) => items[Math.floor(Math.random() * items.length)];

function folders(dir: string): string[] {
  if (!existsSync(dir)) return [];
  return readdirSync(dir, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && !entry.name.startsWith('.'))
    .map((entry) => entry.name)
    .sort();
}

function tracks(dir: string): string[] {
  if (!existsSync(dir)) return [];
  return readdirSync(dir)
    .filter(isAudio)
    .map((file) => join(dir, file));
}

/** One genre folder and the mood folders inside it that have at least one track. */
export interface GenreMoods {
  genre: string;
  moods: string[];
}

/** Every genre with its moods, read from the folder names. Empty folders are left out. */
export function listMusicChoices(musicDir: string): GenreMoods[] {
  return folders(musicDir)
    .map((genre) => ({
      genre,
      moods: folders(join(musicDir, genre)).filter((mood) => tracks(join(musicDir, genre, mood)).length > 0),
    }))
    .filter((g) => g.moods.length > 0);
}

/**
 * Picks a track for a genre and mood:
 *   1. a random track from <genre>/<mood>/
 *   2. if that folder is empty or missing: a random track with the same mood from any genre
 *   3. if nothing has that mood: undefined (the video gets voice only, no mismatched music)
 *
 * Without a choice (scripts written before music was chosen), it uses a random track
 * from the top of the music folder, like the original behaviour.
 */
export function pickTrack(musicDir: string, choice?: MusicChoice): PickedTrack | undefined {
  if (!choice) {
    const loose = tracks(musicDir);
    return loose.length ? { path: pickRandom(loose), match: 'any' } : undefined;
  }

  const exact = tracks(join(musicDir, choice.genre, choice.mood));
  if (exact.length) return { path: pickRandom(exact), match: 'exact' };

  const sameMood = folders(musicDir).flatMap((genre) => tracks(join(musicDir, genre, choice.mood)));
  if (sameMood.length) return { path: pickRandom(sameMood), match: 'same-mood' };

  return undefined;
}
