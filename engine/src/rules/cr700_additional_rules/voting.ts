/**
 * Holding a vote (CR 701.38). The game keeps who voted for what: the words,
 * or the ids of the objects voted for, by player (`match/votes.ts` reads it).
 */
import type { Effect } from "../../ir";
import { EventKind, event } from "../../kernel/events";
import { turnOrderFrom, type Game } from "../../kernel/game";
import type { ObjectId, PlayerId } from "../../kernel/ids";
import { characteristicsOf } from "../cr600_spells_and_abilities/layers";
import { emit } from "../emit";
import { flag, ir, list, num } from "../ir_read";
import { standingConditionHolds } from "../static_effects";

const EXTRA_VOTE: number = ir("EffectKind.EXTRA_VOTE");
const STATIC: number = ir("AbilityKind.STATIC");

/** An agent that says how its player votes; `controller` is the player whose spell or ability asks. */
export interface Voter {
  /** One of `options`, by index. */
  chooseVote?(game: Game, player: PlayerId, options: readonly string[], controller: PlayerId): number;
  /** One of the objects that may be voted for. */
  chooseObjectToVoteFor?(game: Game, player: PlayerId, candidates: readonly ObjectId[], controller: PlayerId): ObjectId;
}

/** One, and one more for each "While voting, you may vote an additional time" (CR 701.38d). */
function votesOf(game: Game, pid: PlayerId): number {
  let votes = 1;
  for (const id of game.battlefield) {
    const source = game.objects.get(id);
    if (source === undefined || source.phasedOut || source.controller !== pid) continue;
    for (const ability of characteristicsOf(game, source).abilities) {
      if (num(ability.kind) !== STATIC || flag(ability.unparsed) || !standingConditionHolds(game, source, ability)) continue;
      for (const effect of list(ability.effects) as Effect[]) {
        if (num(effect.kind) === EXTRA_VOTE) votes += Math.max(1, num(effect.amount?.constant));
      }
    }
  }
  return votes;
}

/** Each of the `voters` votes, in turn order from `controller` (CR 701.38a). */
export function holdVote(game: Game, controller: PlayerId, voters: ReadonlySet<PlayerId>, choose: (pid: PlayerId) => string | null): void {
  const cast = new Map<PlayerId, readonly string[]>();
  for (const pid of turnOrderFrom(game, controller)) {
    if (!voters.has(pid)) continue;
    const votes = Array.from({ length: votesOf(game, pid) }, () => choose(pid));
    cast.set(pid, votes.filter((vote): vote is string => vote !== null));
  }
  game.lastVote = cast;
  emit(game, event(EventKind.VOTED, { player: controller }));
}
