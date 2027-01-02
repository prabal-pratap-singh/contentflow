import type { Mood } from '../core/types.js';

/** What a face can show, and other words for it. */
export const MOODS: Record<Mood, string> = {
  friendly: 'neutral calm curious kind normal relaxed', happy: 'excited joyful proud glad cheerful delighted laughing hungry', surprised: 'shocked amazed astonished confused',
  worried: 'scared afraid nervous anxious fearful concerned unsure', sad: 'disappointed upset lonely sorry tired', angry: 'mad furious annoyed grumpy evil', serious: 'focused determined thoughtful strict thinking',
};

/** The mood that is meant; undefined when a face can't show it. */
export function moodOf(asked: unknown): Mood | undefined {
  const name = String(asked ?? '').toLowerCase().trim();
  return (Object.keys(MOODS) as Mood[]).find((m) => m === name || MOODS[m].split(' ').includes(name));
}
