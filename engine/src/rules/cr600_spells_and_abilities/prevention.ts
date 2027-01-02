/**
 * What a prevention effect does besides preventing damage (CR 615.5): "If
 * damage would be dealt to this creature, prevent that damage *and put that
 * many +1/+1 counters on it*". The damage is prevented when it would have
 * been dealt; the rest happens immediately afterward - after all of the
 * damage dealt at the same time, which is one event, however many times the
 * engine deals some of it.
 */

import type { Effect } from "../../ir";
import { event, EventKind, type GameEvent } from "../../kernel/events";
import type { Game } from "../../kernel/game";
import type { ObjectId, PlayerId } from "../../kernel/ids";
import { matchHooks } from "../../kernel/hooks";
import { ir, list, num } from "../ir_read";
import { replacementHooks } from "./replacement_hooks";

/** The words the parser marks such an effect with (`parser/prevention.py`). */
export const NEXT_TIME = "next time";
export const SOURCE_OF_YOUR_CHOICE = "source of your choice";
export const EACH_SOURCE = "each source";
export const ONLY_IF_PREVENTED = "prevented this way";

/** Who prevents it, and what that does besides. */
export interface Preventer {
  source: ObjectId;
  controller: PlayerId;
  besides: readonly Effect[];
  /** "If *a source* would deal damage": each source's damage is an event of its own. */
  eachSource: boolean;
  used: boolean;
}

interface Waiting {
  by: Preventer;
  e: GameEvent;
}
interface Dealing {
  deep: number;
  waiting: Waiting[];
  spent: Preventer[];
  carrying: number;
}

const dealing = new WeakMap<Game, Dealing>();
const stateOf = (game: Game): Dealing => {
  let state = dealing.get(game);
  if (state === undefined) dealing.set(game, (state = { deep: 0, waiting: [], spent: [], carrying: 0 }));
  return state;
};

/** Two players' effects may answer each other's damage forever; this many times, no more. */
const MOST_ANSWERS = 50;

/** Damage dealt by `deal` is dealt all at once; what prevention effects do besides comes after it. */
export function allAtOnce<T>(game: Game, deal: () => T): T {
  const state = stateOf(game);
  state.deep++;
  try {
    return deal();
  } finally {
    if (--state.deep === 0 && (state.waiting.length > 0 || state.spent.length > 0)) afterwards(game, state);
  }
}

/** CR 615.8: "the next time": spent by this instance of damage, all of it. */
export function spend(game: Game, by: Preventer): void {
  const state = stateOf(game);
  if (state.deep === 0) by.used = true;
  else state.spent.push(by);
}

/** `amount` of `e` was prevented (or couldn't be, CR 615.12): what else it does waits for the damage dealt with it. */
export function besides(game: Game, by: Preventer, e: GameEvent, amount: number): void {
  if (by.besides.length === 0) return;
  const state = stateOf(game);
  const perSource = by.eachSource || asksTheSource(by.besides);
  const same = state.waiting.find(
    (w) => w.by.besides[0] === by.besides[0] && w.by.source === by.source && w.by.controller === by.controller &&
      w.e.objectId === e.objectId && w.e.player === e.player && (!perSource || w.e.source === e.source),
  );
  if (same !== undefined) {
    same.e = { ...same.e, amount: same.e.amount + amount };
    return;
  }
  state.waiting.push({
    by,
    e: event(EventKind.DAMAGE_PREVENTED, { objectId: e.objectId, player: e.player, source: e.source, sourceController: e.sourceController, amount }),
  });
}

const SEQUENCE: number = ir("EffectKind.SEQUENCE");
const SOURCES_CONTROLLER: number = ir("PlayerScope.TRIGGER_SOURCE_CONTROLLER");

/** Whether what it does is about the source of the damage, so each source's is its own. */
function asksTheSource(effects: readonly Effect[]): boolean {
  return effects.some(
    (e) => e.targets?.trigger_source === true || num(e.players?.scope) === SOURCES_CONTROLLER ||
      (num(e.kind) === SEQUENCE && e.damage_source != null) || asksTheSource(list(e.children)),
  );
}

function afterwards(game: Game, state: Dealing): void {
  const { waiting, spent } = state;
  state.waiting = [];
  state.spent = [];
  for (const by of spent) by.used = true;
  if (state.carrying >= MOST_ANSWERS) return;
  state.carrying++;
  try {
    for (const { by, e } of waiting) {
      const about = e.objectId > 0 ? [e.objectId] : [];
      for (const effect of by.besides) {
        if (num(effect.kind) === SEQUENCE && effect.damage_source != null) {
          // "If damage from a red source is prevented this way": as it last existed (CR 609.7b).
          const from = game.objects.get(e.source);
          if (from === undefined || !matchHooks().matches(game, from, effect.damage_source, { source: by.source, controller: by.controller, allowStale: true })) continue;
          replacementHooks().carryOut(game, { id: by.source, controller: by.controller }, list(effect.children), about, e);
        } else replacementHooks().carryOut(game, { id: by.source, controller: by.controller }, [effect], about, e);
      }
    }
  } finally {
    state.carrying--;
  }
}
