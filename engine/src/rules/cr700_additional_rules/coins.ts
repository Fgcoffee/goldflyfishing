/**
 * Flipping coins (CR 705). Heads is a win and tails a loss wherever the coin
 * is called (CR 705.2): the call is a guess, so either way it is even.
 */

import { EventKind, event } from "../../kernel/events";
import { logRecord, player, type Game } from "../../kernel/game";
import { randint } from "../../kernel/random";
import type { ObjectId, PlayerId } from "../../kernel/ids";
import { staticDummies } from "../dummies";
import { emit } from "../emit";

/** What came of one flip instruction. */
export interface Coins {
  readonly won: number;
  readonly lost: number;
  readonly heads: number;
  readonly tails: number;
}
export const NO_COINS: Coins = { won: 0, lost: 0, heads: 0, tails: 0 };

/** Which coin Krark's Thumb leaves: true is heads (a win, if called). */
export interface CoinChooser {
  chooseCoin?(game: Game, playerId: PlayerId, coins: readonly boolean[]): boolean | null | undefined;
}

/** A flip that keeps being won stops here (CR 107.1 wants a number); no real game gets near it. */
const MOST_FLIPS = 1000;

const flippedKey = (playerId: PlayerId): string => `coins:${playerId}`;

/** One coin, after "if you would flip a coin, instead flip two coins and ignore one" (CR 614.5: each once). */
function oneCoin(game: Game, playerId: PlayerId, chooser: CoinChooser | null): boolean {
  const thumbs = Math.min(8, staticDummies(game, "coin-flip-replacement", playerId).length);
  const coins = Array.from({ length: 2 ** thumbs }, () => randint(game.rng, 0, 1) === 1);
  const kept = coins.length === 1 ? coins[0]! : (chooser?.chooseCoin?.(game, playerId, coins) ?? coins.includes(true));
  // An ignored flip never happened; only a side that came up can be kept.
  return coins.includes(kept) ? kept : coins[0]!;
}

/** Flip `count` coins, or one again and again until a flip is lost. */
export function flipCoins(
  game: Game,
  playerId: PlayerId,
  count: number,
  options: { untilLoss?: boolean; uncalled?: boolean; source?: ObjectId; chooser?: CoinChooser | null } = {},
): Coins {
  let heads = 0;
  let tails = 0;
  const most = options.untilLoss ? MOST_FLIPS : Math.max(0, count); // CR 107.1b
  // "The first time you flip one or more coins each turn, those coins come up heads and you win those flips."
  const first = !game.turnHistory.has(flippedKey(playerId));
  const fixed = first && staticDummies(game, "coin-flips-come-up-heads", playerId).length > 0;
  for (let i = 0; i < most; i += 1) {
    // Flipping until a loss is flipping again each time: only the first is the first.
    const good = fixed && (i === 0 || !options.untilLoss) ? true : oneCoin(game, playerId, options.chooser ?? null);
    if (good) heads += 1;
    else tails += 1;
    game.turnHistory.set(flippedKey(playerId), (game.turnHistory.get(flippedKey(playerId)) ?? 0) + 1);
    logRecord(game, `${player(game, playerId).name} flips ${good ? "heads" : "tails"}`, { kind: "coin", player: playerId });
    // CR 705.2: only the player who flips the coin wins or loses the flip.
    if (!options.uncalled) emit(game, event(good ? EventKind.COIN_FLIP_WON : EventKind.COIN_FLIP_LOST, { player: playerId, source: options.source }));
    if (options.untilLoss && !good) break;
  }
  return options.uncalled ? { won: 0, lost: 0, heads, tails } : { won: heads, lost: tails, heads, tails };
}
