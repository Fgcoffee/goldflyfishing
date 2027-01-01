/**
 * When a continuous effect or standing restriction stops applying
 * (CR 611.2b). Ported from mtgfish/rules/cr600_spells_and_abilities/
 * cr611_durations.py. Checked at three moments: as a turn begins, as the end
 * of combat step ends, and in the cleanup step.
 *
 * The "next turn" durations record the turn they began on, and ask whether
 * their controller has since begun a later turn - extra turns (CR 500.7) make
 * that unknowable when the effect is created.
 */

import { Duration } from "../../kernel/enums";
import { Zone } from "../../kernel/enums";
import { invalidateAllCharacteristics, player, type Game } from "../../kernel/game";
import { isLive } from "../../kernel/gameobject";
import { NO_OBJECT, NO_PLAYER, type ObjectId, type PlayerId } from "../../kernel/ids";

/** Anything with a duration: effects, restrictions, permissions, replacements. */
interface Timed {
  readonly duration: number;
  readonly createdTurn?: number;
  /** Standing restrictions and permissions are IR records: snake_case (restrictions.ts). */
  readonly created_turn?: number;
  readonly controller?: PlayerId;
  readonly source?: ObjectId;
  readonly used?: boolean;
  readonly subject?: { readonly specific?: readonly number[] } | null;
}

/** Is this its controller's turn, and a later one than it began on? */
function controllersLaterTurn(game: Game, entry: Timed): boolean {
  let controller = entry.controller ?? NO_PLAYER;
  if (controller === NO_PLAYER) controller = game.activePlayer;
  if (player(game, controller).hasLost) return true;
  // Effects say createdTurn, standing restrictions and permissions created_turn.
  // Reading only the first left `game.turn > undefined` false for ever: a
  // restriction "until your next turn" (Teferi's Protection's "your life total
  // can't change") never ended, and that player could never lose.
  const created = entry.createdTurn ?? entry.created_turn ?? 0;
  return game.activePlayer === controller && game.turn > created;
}

function isOver(game: Game, entry: Timed, moment: Duration): boolean {
  const d = entry.duration;
  if (moment === Duration.END_OF_COMBAT) return d === Duration.END_OF_COMBAT;
  if (moment === Duration.YOUR_NEXT_TURN) {
    if (d === Duration.END_OF_COMBAT) return true;
    return d === Duration.YOUR_NEXT_TURN && controllersLaterTurn(game, entry);
  }
  if (moment === Duration.YOUR_NEXT_END_STEP) return d === Duration.YOUR_NEXT_END_STEP && game.activePlayer === (entry.controller ?? NO_PLAYER);
  if (moment === Duration.END_OF_TURN) {
    if (d === Duration.END_OF_TURN) return true;
    // "For as long as it remains exiled": the objects it named are gone (CR 400.7).
    if (d === Duration.WHILE_IN_ZONE) return !(entry.subject?.specific ?? []).some((id) => game.objects.has(id) && isLive(game.objects.get(id)!));
    return d === Duration.END_OF_YOUR_NEXT_TURN && controllersLaterTurn(game, entry);
  }
  return false;
}

function expire(game: Game, moment: Duration): void {
  if (endThose(game, (entry) => isOver(game, entry, moment))) invalidateAllCharacteristics(game);
}

/** End every effect, prohibition, requirement, permission and replacement that is over; whether the board may read differently. */
function endThose(game: Game, over: (entry: Timed) => boolean): boolean {
  let changed = false;
  for (const effect of game.continuousEffects) {
    if (!effect.expired && over(effect)) {
      effect.expired = true;
      changed = true;
    }
  }
  if (changed) game.continuousEffects = game.continuousEffects.filter((e) => !e.expired);

  const restrictions = (game.standingRestrictions as Timed[]).filter((r) => !over(r));
  if (restrictions.length !== game.standingRestrictions.length) {
    game.standingRestrictions = restrictions;
    game.restrictionsCache = null;
    changed = true;
  }
  const requirements = (game.standingRequirements as Timed[]).filter((r) => !over(r));
  if (requirements.length !== game.standingRequirements.length) game.standingRequirements = requirements;
  const permissions = (game.standingPermissions as Timed[]).filter((p) => !over(p));
  if (permissions.length !== game.standingPermissions.length) {
    game.standingPermissions = permissions;
    game.permissionsEpoch = -1;
    changed = true;
  }
  const replacements = (game.replacementEffects as Timed[]).filter((r) => !r.used && !over(r));
  if (replacements.length !== game.replacementEffects.length) game.replacementEffects = replacements;
  // "Until your next turn, whenever a creature attacks you, ..." (CR 603.7b): delayed abilities with such a duration.
  const delayed = (game.delayedTriggers as Partial<Timed>[]).filter((t) => t.duration === undefined || !over(t as Timed));
  if (delayed.length !== game.delayedTriggers.length) game.delayedTriggers = delayed;
  return changed;
}

// -- "for as long as ..." its source (CR 611.2b) --------------------------------

const LASTS_WHILE_THERE: ReadonlySet<number> = new Set([
  Duration.WHILE_SOURCE_PERSISTS, Duration.WHILE_YOU_CONTROL_SOURCE, Duration.WHILE_SOURCE_TAPPED, Duration.WHILE_YOURS_AND_TAPPED,
]);
const LASTS_WHILE_YOURS: ReadonlySet<number> = new Set([Duration.WHILE_YOU_CONTROL_SOURCE, Duration.WHILE_YOURS_AND_TAPPED]);
const LASTS_WHILE_TAPPED: ReadonlySet<number> = new Set([Duration.WHILE_SOURCE_TAPPED, Duration.WHILE_YOURS_AND_TAPPED]);

function endForSource(game: Game, sourceId: ObjectId, durations: ReadonlySet<number>): void {
  if (endThose(game, (entry) => durations.has(entry.duration) && entry.source === sourceId)) invalidateAllCharacteristics(game);
}

/**
 * CR 611.2b: an effect "for as long as [its source] remains on the
 * battlefield" ends when the source leaves, or phases out and can't be seen
 * any more (CR 702.26f); a source that comes back is a new object (CR
 * 400.7), so it stays ended.
 */
export const endWhileSourcePersists = (game: Game, sourceId: ObjectId): void => endForSource(game, sourceId, LASTS_WHILE_THERE);

/** "For as long as [its source] remains tapped": over as it untaps, even if it is tapped again. */
export const endWhileSourceTapped = (game: Game, sourceId: ObjectId): void => endForSource(game, sourceId, LASTS_WHILE_TAPPED);

/** Whether anything lasts "for as long as [this] remains tapped". */
export const somethingLastsWhileTapped = (game: Game, sourceId: ObjectId): boolean =>
  [game.continuousEffects, game.standingRestrictions as Timed[]].some((held) =>
    (held as readonly Timed[]).some((entry) => LASTS_WHILE_TAPPED.has(entry.duration) && entry.source === sourceId));

/**
 * "For as long as you control [its source]": over once somebody else does.
 * Asked as control is worked out (layer 2), so nothing is invalidated here;
 * whether an effect ended, which can hand back what it took.
 */
export function endWhatIsNoLongerYours(game: Game): boolean {
  const lost = (entry: Timed): boolean => {
    if (!LASTS_WHILE_YOURS.has(entry.duration)) return false;
    const source = game.objects.get(entry.source ?? NO_OBJECT);
    return source === undefined || source.zone !== Zone.BATTLEFIELD || source.phasedOut || source.controller !== entry.controller;
  };
  return endThose(game, lost);
}

/** CR 511.2, 511.3: "until end of combat", as the end of combat step ends. */
export function expireAtEndOfCombat(game: Game): void {
  expire(game, Duration.END_OF_COMBAT);
}

/** "Until your next turn" ends as that turn begins (CR 611.2b). */
export function expireAtStartOfTurn(game: Game): void {
  expire(game, Duration.YOUR_NEXT_TURN);
}

/** "Until your next end step": over as that step begins (CR 611.2b). */
export function expireAsEndStepBegins(game: Game): void {
  expire(game, Duration.YOUR_NEXT_END_STEP);
}

/** CR 514.2: "until end of turn" and "until the end of your next turn". */
export function expireAtCleanup(game: Game): void {
  expire(game, Duration.END_OF_TURN);
}
