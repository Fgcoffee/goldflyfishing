/**
 * What the static abilities of permanents say right now (CR 604.1-2, 611.3a):
 * read afresh each time, never carried out. For the parts of the game that
 * ask a question outside the layer system - how many lands may be played, is
 * this step skipped - so that every one of them checks the ability's
 * condition and looks inside "X and Y" the same way.
 */

import type { Ability, Effect } from "../ir";
import { Zone } from "../kernel/enums";
import { permanents, type Game } from "../kernel/game";
import type { GameObject } from "../kernel/gameobject";
import { matchHooks } from "../kernel/hooks";
import { characteristicsOf } from "./cr600_spells_and_abilities/layers";
import { flag, ir, list, num, numSet } from "./ir_read";

const STATIC: number = ir("AbilityKind.STATIC");
const SEQUENCE: number = ir("EffectKind.SEQUENCE");

export interface StandingEffect {
  readonly source: GameObject;
  readonly ability: Ability;
  readonly effect: Effect;
}

/** An ability's effects with "X and Y" opened into X, Y. */
export function* openedEffects(effects: readonly Effect[]): Generator<Effect> {
  for (const effect of effects) {
    if (num(effect.kind) === SEQUENCE) yield* openedEffects(list(effect.children));
    else yield effect;
  }
}

/** Whether a static ability is one, works where `obj` is (CR 113.6), and could be read. */
export function functionsHere(obj: GameObject, ability: Ability): boolean {
  return num(ability.kind) === STATIC && !flag(ability.unparsed) && numSet(ability.functions_in, [Zone.BATTLEFIELD]).has(obj.zone);
}

/** "As long as ...": whether a static ability's condition is true now (CR 611.3a). */
export function standingConditionHolds(game: Game, obj: GameObject, ability: Ability): boolean {
  const condition = ability.static_condition;
  if (condition == null || num(condition.kind) === 0) return true;
  return matchHooks().holds(game, condition, { source: obj.id, controller: obj.controller });
}

/** Every effect of one kind that the permanents' static abilities are applying now. */
export function* staticEffects(game: Game, kind: number): Generator<StandingEffect> {
  for (const source of permanents(game)) {
    for (const ability of characteristicsOf(game, source).abilities as readonly Ability[]) {
      if (!functionsHere(source, ability)) continue;
      for (const effect of openedEffects(list(ability.effects) as readonly Effect[])) {
        if (num(effect.kind) !== kind || !standingConditionHolds(game, source, ability)) continue;
        yield { source, ability, effect };
      }
    }
  }
}

/** Whether a static effect is about this player: the source's controller unless it names others. */
export function isAbout(game: Game, { source, effect }: StandingEffect, playerId: number): boolean {
  if (effect.players == null) return source.controller === playerId;
  return matchHooks().resolvePlayers(game, effect.players, { controller: source.controller }).includes(playerId);
}
