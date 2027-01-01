import type { CameraMove, Scene, SceneAction, Shot, SpokenWord } from '../core/types.js';
import { startOf } from './effects.js';

export const VIEWS: Shot['view'][] = ['wide', 'medium', 'close-up'];
export const CAMERA_MOVES: CameraMove[] = ['static', 'push-in', 'orbit', 'pan-left', 'pan-right'];

/** A shot shorter than this is over before the viewer has seen what's in it. */
const MIN_SHOT_SECONDS = 1.6;
const SPEAKING = /talk|speak|explain/;

/** A character's actions as a list, each with the word it starts on, if any; older scripts have a single verb. */
export function actionListOf(scene: Scene, character: string): { do: string; at?: string; to?: string; show?: string }[] {
  const list = [scene.actions?.[character] ?? []].flat() as SceneAction[];
  const all = list.map((a) => (typeof a === 'string' ? { do: a } : a)).filter((a) => typeof a?.do === 'string' && a.do.trim());
  return all.length ? all : [{ do: 'idle' }];
}

export const actionsOf = (scene: Scene, character: string): string[] => actionListOf(scene, character).map((a) => a.do);

/** When each action starts, in seconds; null for those that aren't tied to a word. */
export const startsOf = (actions: { at?: string }[], words: SpokenWord[]): (number | null)[] =>
  actions.map((a) => startOf(a.at, words) ?? null);

/**
 * The shots to film a scene with. Takes the script's own, without what can't be filmed (unknown views or
 * characters, more shots than there is time for); a scene without any gets a simple plan: first everybody,
 * then closer to who speaks.
 */
export function shotsOf(scene: Scene): Shot[] {
  const cast = scene.characters;
  const room = Math.max(1, Math.floor(scene.durationSec / MIN_SHOT_SECONDS));
  const first = scene.camera ?? 'push-in';
  if (!cast.length) return [{ view: 'wide', move: first }];
  const speaker = cast.find((c) => actionsOf(scene, c).some((a) => SPEAKING.test(a))) ?? cast[0];

  const own = (Array.isArray(scene.shots) ? scene.shots : [])
    .filter((s) => VIEWS.includes(s?.view))
    .map((s): Shot => {
      const move = CAMERA_MOVES.includes(s.move!) ? s.move! : 'static';
      return s.view === 'wide' ? { view: 'wide', move } : { view: s.view, on: s.on && cast.includes(s.on) ? s.on : speaker, move };
    });
  if (own.length) return own.slice(0, room);

  const listener = cast.find((c) => c !== speaker) ?? speaker;
  const plan: Shot[] = [
    { view: 'wide', move: first },
    { view: 'medium', on: speaker, move: 'push-in' },
    { view: 'close-up', on: listener, move: 'static' },
  ];
  return plan.slice(0, Math.min(room, scene.durationSec < 4 ? 1 : scene.durationSec < 6.5 ? 2 : 3));
}
