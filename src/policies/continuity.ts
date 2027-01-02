import type { Scene, SceneAction, SceneEffect, Script, Shot } from '../core/types.js';
import { FOODS, LASTING, SHAPES } from './effects.js';
import { actionListOf, shotsOf } from './shots.js';
import { isFood, withFood } from './story.js';

/** How scenes follow each other, and what characters do with each other. Worked out from the script alone. */

export type Side = 'left' | 'right';
/** Ways to get somewhere (blender/interact.py, TRAVEL). */
const ON_THE_WAY = /^(walk|run|sneak|swim)/;
const other = (side: Side): Side => (side === 'left' ? 'right' : 'left');
const isSide = (to?: string): to is Side => to === 'left' || to === 'right';
/** An action shorter than this can't be recognised (blender/acting.py, SHORTEST). */
const SHORTEST_ACTION = 1.3;
/** Taking an arrow, drawing the bow and shooting can't be seen in less (blender/acting.py, LEAST). */
const SHOOT_SECONDS = 4;

export interface StagedScene {
  /** Everybody in the scene from left to right; a character keeps its side in the whole video. */
  order: string[];
  actions: Record<string, { do: string; at?: string; to?: string; show?: string }[]>;
  /** From where somebody comes in, or "here" when they were already there when the scene before ended. */
  enter: Record<string, Side | 'here'>;
  /** The same for every scene in the same surroundings, so that they look the same. */
  place: string;
  shots: Shot[];
  /** Rain, a rainbow, a fire… that was there already. */
  lasting: SceneEffect[];
}

const placeOf = (s: Scene) => `${s.setting ?? 'meadow'}:${s.timeOfDay ?? 'day'}`;

/** The side on which a character leaves a scene, if it does. */
function exitOf(scene: Scene, character: string): Side | undefined {
  const last = actionListOf(scene, character).at(-1);
  return last && ON_THE_WAY.test(last.do) && isSide(last.to) ? last.to : undefined;
}

export function stage(script: Script): Map<string, StagedScene> {
  const everybody = [...new Set(script.scenes.flatMap((s) => s.characters))];
  const out = new Map<string, StagedScene>();
  let before: { scene: Scene; staged: StagedScene } | undefined;
  for (const scene of script.scenes) {
    const order = everybody.filter((c) => scene.characters.includes(c));
    const samePlace = !!before && placeOf(before.scene) === placeOf(scene);
    const actions: StagedScene['actions'] = {};
    const enter: StagedScene['enter'] = {};
    order.forEach((c, i) => {
      const list = actionListOf(scene, c).map((a) => ({ ...a }));
      actions[c] = list;
      if (!before) return;
      const wasThere = before.scene.characters.includes(c);
      const left = wasThere ? exitOf(before.scene, c) : undefined;
      let from: Side | undefined;
      if (left) from = samePlace ? left : other(left); // keeps going in the same direction
      else if (wasThere && samePlace) {
        enter[c] = 'here';
        return;
      } else if (!wasThere && samePlace) from = i < order.length / 2 && order.length > 1 ? 'left' : 'right';
      if (!from) return;
      const walks = ON_THE_WAY.test(list[0].do) && !list[0].to;
      if (!walks) {
        if (scene.durationSec < SHORTEST_ACTION * (list.length + 1)) return; // no time to walk in
        list.unshift({ do: 'walk' });
      }
      enter[c] = from;
    });

    let shots = shotsOf(scene);
    const arrives = Object.values(enter).some(isSide);
    if (samePlace && !arrives && before!.staged.shots.at(-1)?.view === 'wide' && shots[0].view === 'wide' && order.length) {
      // from one view to the same one would look like a jump
      const speaker = order.find((c) => actions[c].some((a) => /talk|speak|explain/.test(a.do))) ?? order[0];
      shots = shots.length > 1 ? shots.slice(1) : [{ view: 'medium', on: speaker, move: shots[0].move }];
    } else if (arrives && shots[0].view !== 'wide') {
      shots = [{ view: 'wide', move: 'static' }, ...shots].slice(0, Math.max(1, Math.floor(scene.durationSec / 1.6))) as Shot[];
    }

    const own = new Set((scene.effects ?? []).map((e) => e.effect));
    const lasting = !samePlace ? [] : [...before!.staged.lasting, ...(before!.scene.effects ?? [])]
      .filter((e) => LASTING.includes(e.effect) && !e.until && !own.has(e.effect))
      .filter((e, i, all) => all.findIndex((x) => x.effect === e.effect) === i);

    const staged: StagedScene = { order, actions, enter, place: `${script.title}:${placeOf(scene)}`, shots, lasting };
    out.set(scene.id, staged);
    before = { scene, staged };
  }
  return out;
}

/** What's wrong with the targets of a scene's actions; the message asks the model to fix it. */
export function targetsProblem(scene: Scene): string | undefined {
  const problems: string[] = [];
  for (const c of scene.characters) {
    const list = actionListOf(scene, c);
    list.forEach((a: Exclude<SceneAction, string>, i) => {
      const where = `${scene.id}: ${c}'s action "${a.do}"`;
      const travels = ON_THE_WAY.test(a.do);
      if (a.to === c) problems.push(`${where} can't be aimed at ${c} itself`);
      else if (a.to && !isSide(a.to) && a.to !== 'effect' && !scene.characters.includes(a.to)) problems.push(`${where}: "to" must be left, right, effect or another character of this scene`);
      if (travels && isSide(a.to) && i < list.length - 1) problems.push(`${where} to the ${a.to} leaves the scene, so it must be the last action`);
      if (/^shoot/.test(a.do)) {
        if (a.to === 'effect') problems.push(`${where} can't be aimed at an effect: "to" must be left, right or another character`);
        if (scene.durationSec < SHOOT_SECONDS) problems.push(`${where} needs a scene of at least ${SHOOT_SECONDS} s`);
      }
      if (withFood(a.do) && a.show && !isFood(a.show)) problems.push(`${where}: "show" must be one of: ${FOODS.filter((f) => f !== 'frying-pan').join(', ')}, egg`);
      if (/^give/.test(a.do)) {
        if (!a.to || !scene.characters.includes(a.to)) problems.push(`${where} needs "to": the character who gets it`);
        if (!a.show || !(SHAPES as readonly string[]).includes(a.show)) problems.push(`${where} needs "show", one of: ${SHAPES.join(', ')}`);
      }
    });
  }
  return problems.length ? problems.join('; ') : undefined;
}
