/**
 * Whether a condition holds. Ported from mtgfish/rules/kernel/conditions.py.
 *
 * Conditions the TS kernel has no record for yet fail closed, each marked
 * `// PENDING(rules): ...` with what it needs (engine/status/parser.md);
 * none are left.
 */

import type { Condition, ObjectFilter, PlayerFilter, Value } from "../../ir";
import { CardType, Phase, Step, Zone } from "../../kernel/enums";
import { EventKind, looksBackInTime, type GameEvent } from "../../kernel/events";
import { BoardRead, COMBAT_PHASES_KEY, drawStepStartKey, notedKey, noteBoardRead, player as playerOf, turnHistoryCountKey, turnHistoryKey, type Game } from "../../kernel/game";
import { counterCount, type GameObject } from "../../kernel/gameobject";
import { NO_OBJECT, NO_PLAYER, type ObjectId, type PlayerId } from "../../kernel/ids";
import { charsManaValue, hasType } from "../cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "../cr600_spells_and_abilities/layers";
import { atMaxSpeed } from "../cr100_game_concepts/player";
import { flag, list, num, str } from "../ir_read";
import { combatDamageBySharedType, combatDamageDealtBy } from "../cr700_additional_rules/combat_damage_record";
import { paidAdditionalKeywords } from "../cr700_additional_rules/paid_costs";
import { ConditionKind, ControllerRelation, PlayerScope, ValueKind } from "./enums";
import { combatOf, compare, find, matches, partnerOf, resolvePlayers } from "./matching";
import { turnObjectCount } from "../turn_objects";
import { evaluate, manaSpentOf, paidAsItWas, popcount, type EvaluateOptions } from "./values";

export interface HoldsOptions {
  readonly source?: ObjectId;
  readonly controller?: PlayerId;
  /** What the resolution last acted on - "if it's blue". */
  readonly remembered?: readonly ObjectId[];
  /** The event a trigger is about. */
  readonly event?: GameEvent | null;
  /** The resolution's own numbers, for a value it measures ("if you win the flip"). */
  readonly numbers?: EvaluateOptions;
  /** Who "that player" is, where the asker knows (the player a creature would attack). */
  readonly thatPlayer?: PlayerId;
  /** Who was chosen or targeted earlier in the resolution: "choose an opponent. If *that player* has ...". */
  readonly chosenPlayers?: readonly PlayerId[];
}

const YOU: PlayerFilter = { $: "PlayerFilter", scope: PlayerScope.YOU } as unknown as PlayerFilter;
const OPPONENT: PlayerFilter = { $: "PlayerFilter", scope: PlayerScope.OPPONENT } as unknown as PlayerFilter;

const CAST_ZONES: Readonly<Record<string, Zone>> = {
  hand: Zone.HAND,
  graveyard: Zone.GRAVEYARD,
  exile: Zone.EXILE,
  library: Zone.LIBRARY,
  command: Zone.COMMAND,
};

/** CR 702.105a: attacking a player, and nobody still in the game has more life. */
function attackingTheMostLife(game: Game, source: ObjectId): boolean {
  const combat = combatOf(game);
  if (combat === null || !combat.attacking.has(source)) return false;
  if ((combat.attackingPermanent?.get(source) ?? NO_OBJECT) !== NO_OBJECT) return false;
  const defender = combat.attacking.get(source) as PlayerId;
  const living = game.players.filter((p) => !p.hasLost).map((p) => p.life);
  return living.length > 0 && playerOf(game, defender).life >= Math.max(...living);
}

/** Whether something the resolution last acted on fits the description, as it was (last-known information). */
function rememberedMatches(game: Game, condition: Condition, remembered: readonly ObjectId[], controller: PlayerId, source: ObjectId): boolean {
  if (remembered.length === 0 || !condition.filter) return false;
  const filter = condition.filter;
  const types = num(filter.types_any) | num(filter.types_all);
  const noPermanent = types !== 0 && (types & ~(CardType.INSTANT | CardType.SORCERY)) === 0;
  return remembered.some((id) => {
    const it = game.objects.get(id);
    // "Whenever a face-down creature you control dies, exile it if it's an instant or sorcery card": the card it is now.
    const obj = noPermanent && it?.zone === Zone.BATTLEFIELD && it.supersededBy ? game.objects.get(it.supersededBy) : it;
    return obj !== undefined && matches(game, obj, filter, { controller, source, allowStale: true });
  });
}

/** CR 102.3: "an opponent" is some one opponent. */
function existential(players: PlayerFilter | null | undefined): boolean {
  return !!players && num(players.scope) === PlayerScope.OPPONENT;
}

function isEach(players: PlayerFilter | null | undefined): boolean {
  if (!players) return false;
  const scope = num(players.scope);
  return scope === PlayerScope.EACH_OPPONENT || scope === PlayerScope.EACH_PLAYER;
}

/**
 * The players a condition is about: by relation to its controller, or the one
 * the trigger's event names - "if that player has no cards in hand", "if
 * defending player controls an Island" (CR 603.4 asks it again on resolution,
 * of the same event).
 */
function playersAsked(game: Game, spec: PlayerFilter, options: HoldsOptions): PlayerId[] {
  const event = options.event ?? null;
  const one = (p: PlayerId | undefined): PlayerId[] => (p === undefined || p === NO_PLAYER ? [] : [p]);
  switch (num(spec.scope)) {
    case PlayerScope.TRIGGER_PLAYER:
      return one(event?.player);
    case PlayerScope.TRIGGER_SOURCE_CONTROLLER:
      return one(event?.sourceController);
    case PlayerScope.TRIGGER_OBJECT_CONTROLLER:
      return one(objectOfEvent(game, event)?.controller);
    case PlayerScope.ATTACKED_PLAYER:
      return one(event?.kind === EventKind.ATTACKS ? (event.amount as PlayerId) : undefined);
    case PlayerScope.CHOSEN_PLAYER:
      return [...(options.chosenPlayers ?? [])];
    case PlayerScope.THAT_PLAYER:
      if (options.thatPlayer !== undefined) return one(options.thatPlayer);
      return resolvePlayers(game, spec, { controller: options.controller ?? NO_PLAYER });
    case PlayerScope.DEFENDING_PLAYER:
      // CR 508.5: the player it attacked, though it may have left combat.
      if (event?.kind === EventKind.ATTACKS) return one(event.amount as PlayerId);
      return one((combatOf(game)?.attacking.get(options.source ?? NO_OBJECT) ?? combatOf(game)?.leftAttacking?.get(options.source ?? NO_OBJECT)?.[0]) as PlayerId | undefined);
    default:
      return resolvePlayers(game, spec, { controller: options.controller ?? NO_PLAYER });
  }
}

const OF_THE_EVENT: ReadonlySet<number> = new Set([PlayerScope.TRIGGER_PLAYER, PlayerScope.TRIGGER_SOURCE_CONTROLLER, PlayerScope.TRIGGER_OBJECT_CONTROLLER, PlayerScope.ATTACKED_PLAYER, PlayerScope.CHOSEN_PLAYER]);

/** A value, one the event's player has told of them ("no opponent has more life than that player"); null if there is nobody. */
function theirOwn(game: Game, value: Value, asked: EvaluateOptions, options: HoldsOptions): number | null {
  if (!value.players || !OF_THE_EVENT.has(num(value.players.scope))) return evaluate(game, value, asked);
  const [who] = playersAsked(game, value.players, options);
  return who === undefined ? null : evaluate(game, { ...value, players: { ...value.players, scope: PlayerScope.THAT_PLAYER } as PlayerFilter }, { ...asked, thatPlayer: who });
}

/** How much of something happened in the turn `history` tells of, against a constraint; "count" asks how many times. */
function happened(game: Game, condition: Condition, options: HoldsOptions, history: ReadonlyMap<string, number>): boolean {
  const controller = options.controller ?? NO_PLAYER;
  const players = playersAsked(game, condition.players ?? YOU, options);
  if (players.length === 0) return false;
  const counting = (condition.counter_type ?? "") === "count";
  const constraint = condition.constraint;
  const expected = constraint ? evaluate(game, constraint.value, { controller }) : 0;
  const satisfied = (total: number) => (constraint ? compare(constraint.comparison, total, expected) : total > 0);
  const tally = (p: PlayerId) =>
    list(condition.event_kinds).reduce<number>((total, e) => {
      const key = counting ? turnHistoryCountKey(num(e), p) : turnHistoryKey(num(e), p);
      return total + (history.get(key) ?? 0);
    }, 0);
  // "An opponent lost 2 or more life" is about one opponent, not the sum.
  if (existential(condition.players)) return players.some((p) => satisfied(tally(p)));
  if (isEach(condition.players)) return players.every((p) => satisfied(tally(p)));
  return satisfied(players.reduce((t, p) => t + tally(p), 0));
}

/** The trigger event's object, as it last existed for a look-back event (CR 603.10a, 608.2h). */
function triggerObjectMatches(
  game: Game,
  condition: Condition,
  event: GameEvent | null | undefined,
  source: ObjectId,
  controller: PlayerId,
): boolean {
  if (!condition.filter) return false;
  const obj = objectOfEvent(game, event);
  if (obj === undefined) return false;
  return matches(game, obj, condition.filter, { source, controller, allowStale: true });
}

/** The object an event is about, as it last existed for one that looks back (CR 603.10a). */
function objectOfEvent(game: Game, event: GameEvent | null | undefined): GameObject | undefined {
  if (!event) return undefined;
  const before = looksBackInTime(event) && event.data.length > 0 ? game.objects.get(event.data[0] as ObjectId) : undefined;
  return before ?? game.objects.get(event.objectId);
}

/**
 * Whose casting a condition asks about (CR 400.7d): the ability's source
 * ("if this spell was kicked"), or the object the trigger was about when the
 * filter says so ("whenever a player casts a spell, if no mana was spent to
 * cast it").
 */
function castObject(game: Game, condition: Condition, source: ObjectId, event: GameEvent | null | undefined): GameObject | undefined {
  return flag(condition.filter?.remembered) ? objectOfEvent(game, event) : game.objects.get(source);
}

/** "If *you* cast it", of what entered (CR 400.7d): who cast it, whoever controls it now. Otherwise whoever did. */
function castByThem(condition: Condition, obj: GameObject | undefined, controller: PlayerId): GameObject | undefined {
  const asks = flag(condition.filter?.remembered) && condition.players != null && num(condition.players.scope) === PlayerScope.YOU;
  return asks && obj?.castBy !== controller ? undefined : obj;
}

/** One player's count against a value, player by player: "an opponent controls more lands than you". */
function compareCounts(game: Game, condition: Condition, options: HoldsOptions): boolean {
  const controller = options.controller ?? NO_PLAYER;
  const { filter, constraint } = condition;
  if (!filter || !constraint) return false;
  const players = playersAsked(game, condition.players ?? OPPONENT, options);
  const target = evaluate(game, constraint.value, { controller });
  const results: boolean[] = [];
  for (const p of players) {
    if (playerOf(game, p).hasLost) continue;
    const spec: ObjectFilter = { ...filter, controller: ControllerRelation.SPECIFIC, controller_specific: p } as ObjectFilter;
    results.push(compare(constraint.comparison, find(game, spec, { controller }).length, target));
  }
  if (results.length === 0) return false;
  return isEach(condition.players) ? results.every(Boolean) : results.some(Boolean);
}

/** Which object a designation condition asks about: a named object, else the source. */
function subjectOf(condition: Condition, source: ObjectId): ObjectId {
  const specific = list(condition.filter?.specific);
  return specific.length > 0 ? (specific[0] as ObjectId) : source;
}

/** Whether a condition is true now. */
const STEADY: ReadonlySet<number> = new Set([
  ConditionKind.ALWAYS,
  ConditionKind.NEVER,
  ConditionKind.UNPARSED,
  ConditionKind.AND,
  ConditionKind.OR,
  ConditionKind.NOT,
  ConditionKind.VALUE_COMPARE,
  ConditionKind.OBJECT_COUNT,
  ConditionKind.CONTROLS_MATCHING,
  ConditionKind.COMPARE_COUNTS,
  ConditionKind.CARDS_IN_HAND,
  ConditionKind.COUNTER_COUNT,
  ConditionKind.IS_YOUR_TURN,
  ConditionKind.REMEMBERED_MATCHES,
  ConditionKind.AFFECTED_MATCHES,
]);

export function holds(game: Game, condition: Condition, options: HoldsOptions = {}): boolean {
  const source = options.source ?? NO_OBJECT;
  const controller = options.controller ?? NO_PLAYER;
  const remembered = options.remembered ?? [];
  const event = options.event ?? null;
  const kind = num(condition.kind);
  const constraint = condition.constraint;
  const expectedValue = () => (constraint ? evaluate(game, constraint.value, { source, controller }) : 0);

  if (!STEADY.has(kind)) noteBoardRead(game, kind === ConditionKind.LIFE ? BoardRead.LIFE : BoardRead.ANYTHING);

  switch (kind) {
    case ConditionKind.REMEMBERED_MATCHES:
    case ConditionKind.AFFECTED_MATCHES: // the caller passes the guarded effect's objects as `remembered`
      return rememberedMatches(game, condition, remembered, controller, source);
    case ConditionKind.TRIGGER_OBJECT_MATCHES:
      return triggerObjectMatches(game, condition, event, source, controller);
    case ConditionKind.VALUE_COMPARE: {
      if (!condition.value || !constraint) return false;
      const lastTurn = num(condition.value.kind) === ValueKind.OBJECT_EVENTS_LAST_TURN;
      if (lastTurn || num(condition.value.kind) === ValueKind.OBJECT_EVENTS_THIS_TURN) {
        // "If that player didn't cast a creature spell this turn" (Predatory Advantage).
        const players = playersAsked(game, condition.value.players ?? YOU, options);
        if (players.length === 0) return false;
        return compare(constraint.comparison, turnObjectCount(game, list(condition.value.event_kinds).map(num), condition.value.filter, players, { source, controller, how: str(condition.value.counter_type), lastTurn }), expectedValue());
      }
      const asked = { remembered, ...(options.thatPlayer === undefined ? {} : { thatPlayer: options.thatPlayer }), ...options.numbers, source, controller };
      const [is, against] = [condition.value, constraint.value].map((value) => theirOwn(game, value, asked, options));
      return is !== null && against !== null && compare(constraint.comparison, is!, against!);
    }
    case ConditionKind.ALWAYS:
      return true;
    case ConditionKind.WAS_CAST:
      return castByThem(condition, castObject(game, condition, source, event), controller)?.wasCast ?? false;
    case ConditionKind.COMPARE_COUNTS:
      return compareCounts(game, condition, options);
    case ConditionKind.EVENT_THIS_TURN:
      return happened(game, condition, options, game.turnHistory);
    case ConditionKind.EVENT_LAST_TURN:
      return happened(game, condition, options, game.lastTurnHistory);
    case ConditionKind.CAST_FROM: {
      const from = castByThem(condition, castObject(game, condition, source, event), controller)?.castFrom ?? null;
      return from !== null && from === CAST_ZONES[str(condition.keyword)];
    }
    case ConditionKind.DAY_OR_NIGHT: {
      const asked = str(condition.keyword);
      return game.dayNight === (asked === "day" ? true : asked === "night" ? false : null);
    }
    case ConditionKind.PLAYER_COUNT: {
      const living = resolvePlayers(game, condition.players ?? YOU, { controller }).filter(
        (p) => !playerOf(game, p).hasLost,
      );
      if (!constraint) return living.length > 0;
      return compare(constraint.comparison, living.length, evaluate(game, constraint.value, { controller }));
    }
    case ConditionKind.AT_MAX_SPEED:
      // CR 702.178a: the controller's speed.
      return controller !== NO_PLAYER && atMaxSpeed(playerOf(game, controller));
    case ConditionKind.NEVER:
    case ConditionKind.UNPARSED:
      return false;
    case ConditionKind.AND:
      return list(condition.operands).every((c) => holds(game, c, options));
    case ConditionKind.OR:
      return list(condition.operands).some((c) => holds(game, c, options));
    case ConditionKind.NOT:
      return !list(condition.operands).some((c) => holds(game, c, options));
    case ConditionKind.OBJECT_COUNT:
    case ConditionKind.CONTROLS_MATCHING: {
      if (!condition.filter || !constraint) return false;
      return compare(constraint.comparison, find(game, condition.filter, { source, controller }).length, expectedValue());
    }
    case ConditionKind.LIFE:
    case ConditionKind.CARDS_IN_HAND: {
      if (!constraint) return false;
      const players = playersAsked(game, condition.players ?? YOU, options);
      if (players.length === 0) return false;
      const expected = expectedValue();
      const results = players
        .map((id) => playerOf(game, id))
        .filter((p) => !p.hasLost)
        .map((p) => compare(constraint.comparison, kind === ConditionKind.LIFE ? p.life : p.hand.length, expected));
      if (results.length === 0) return false;
      return existential(condition.players) ? results.some(Boolean) : results.every(Boolean);
    }
    case ConditionKind.IS_YOUR_TURN:
      // "Only during their own turns": that player's, not this permanent's controller's.
      return condition.players == null ? game.activePlayer === controller : playersAsked(game, condition.players, options).includes(game.activePlayer);
    case ConditionKind.SORCERY_TIMING:
      // CR 307.1: a main phase of theirs, and nothing on the stack (not even what is resolving, CR 608.2n).
      return (
        (game.phase === Phase.PRECOMBAT_MAIN || game.phase === Phase.POSTCOMBAT_MAIN) && game.stack.length === 0 &&
        playersAsked(game, condition.players ?? YOU, options).includes(game.activePlayer)
      );
    case ConditionKind.COUNTER_COUNT: {
      if (!constraint) return false;
      // "If *it* had a +1/+1 counter on it": what was just acted on, or what the event was about as it last was
      // (CR 603.10a); the permanent itself where nothing else has been named.
      const it = flag(condition.filter?.remembered) && list(condition.filter?.specific).length === 0
        ? game.objects.get(remembered[0] ?? NO_OBJECT) ?? objectOfEvent(game, event)
        : undefined;
      const subject = it ?? game.objects.get(subjectOf(condition, source));
      if (subject === undefined) return false;
      return compare(constraint.comparison, counterCount(subject, condition.counter_type ?? ""), expectedValue());
    }
    case ConditionKind.CLASS_LEVEL: {
      // CR 716.2d: no level is level 1.
      if (!constraint) return false;
      const subject = subjectOf(condition, source);
      if (subject === NO_OBJECT) return false;
      return compare(constraint.comparison, game.classLevels.get(subject) ?? 1, expectedValue());
    }
    case ConditionKind.IS_SOLVED: {
      const subject = subjectOf(condition, source);
      return subject !== NO_OBJECT && game.solvedPermanents.has(subject);
    }
    case ConditionKind.WORD_WAS_CHOSEN: {
      const subject = game.objects.get(subjectOf(condition, source));
      return subject !== undefined && subject.chosenWord !== "" && subject.chosenWord.toLowerCase() === str(condition.counter_type).toLowerCase();
    }
    case ConditionKind.COST_PAID_MATCHES: {
      // "If the sacrificed creature was a Human": an object the cost used, as it last existed (CR 608.2h).
      const filter = condition.filter;
      if (!filter) return false;
      return (game.objects.get(source)?.costPaidObjects ?? []).some((id) => {
        const paid = game.objects.get(id);
        const chars = paidAsItWas(game, id);
        return paid !== undefined && chars !== null && matches(game, paid, filter, { source, controller, override: chars, allowStale: true });
      });
    }
    case ConditionKind.IS_PREPARED:
      return game.preparedPermanents.has(subjectOf(condition, source));
    case ConditionKind.NO_MANA_SPENT: {
      const spell = str(condition.keyword) === "the target" ? game.objects.get(options.remembered?.[0] ?? NO_OBJECT) : castObject(game, condition, source, event);
      return spell !== undefined && !spell.manaSpent;
    }
    case ConditionKind.MANA_WAS_SPENT: {
      const about = flag(condition.filter?.remembered);
      const spell = castObject(game, condition, source, event) ?? (about ? game.objects.get(options.remembered?.[0] ?? NO_OBJECT) : undefined);
      if (spell === undefined || !condition.value || !constraint) return false;
      const spent = num(condition.value.kind) === ValueKind.COLORS_OF_MANA_SPENT ? popcount(spell.manaSpentColors) : manaSpentOf(spell, condition.value);
      // "Less than its mana value": the spell's own.
      const bound = flag(constraint.value.of_affected) ? charsManaValue(characteristicsOf(game, spell)) : expectedValue();
      return compare(constraint.comparison, spent, bound);
    }
    case ConditionKind.IS_PAIRED: {
      const obj = game.objects.get(source);
      return obj !== undefined && partnerOf(game, obj) !== null;
    }
    case ConditionKind.IS_SADDLED: {
      const obj = game.objects.get(source);
      return obj !== undefined && obj.zone === Zone.BATTLEFIELD && !!obj.saddledTurn && obj.saddledTurn === game.turn;
    }
    case ConditionKind.ATTACKING_PLAYER_WITH_MOST_LIFE: {
      // The attacking creature: the attack event's object ("whenever equipped
      // creature attacks the player with the most life"), else the source (dethrone).
      const e = options.event ?? null;
      return attackingTheMostLife(game, e !== null && e.kind === EventKind.ATTACKS ? e.objectId : source);
    }
    case ConditionKind.FIRST_COMBAT_PHASE:
      return game.phase === Phase.COMBAT && (game.turnHistory.get(COMBAT_PHASES_KEY) ?? 0) <= 1;
    case ConditionKind.ATTACKED_WITH_TOTAL_POWER:
      return constraint != null && controller === game.activePlayer && compare(constraint.comparison, (combatOf(game)?.declaredPower ?? 0), expectedValue());
    case ConditionKind.EVENT_PLAYERS_TURN: {
      // "during their turn": the trigger event's player is the active player (CR 102.1).
      const e = options.event ?? null;
      return e !== null && e.player >= 0 && e.player === game.activePlayer;
    }
    case ConditionKind.FIRST_DRAW_IN_OWN_DRAW_STEP: {
      // CR 504.1: in the drawing player's own draw step, the card that takes
      // their draws this turn one past the count as the step began.
      const e = options.event ?? null;
      if (e === null || e.kind !== EventKind.DREW_CARD) return false;
      if (game.step !== Step.DRAW || game.activePlayer !== e.player) return false;
      const start = game.turnHistory.get(drawStepStartKey(e.player));
      const drawn = game.turnHistory.get(turnHistoryCountKey(EventKind.DREW_CARD, e.player)) ?? 0;
      return start !== undefined && drawn === start + 1;
    }
    case ConditionKind.YOU_HAVE_MOST_LIFE: {
      // No player still in the game has more life than you (a tie counts).
      const living = game.players.filter((p) => !p.hasLost).map((p) => p.life);
      return controller !== NO_PLAYER && living.length > 0 && playerOf(game, controller).life >= Math.max(...living);
    }
    case ConditionKind.IS_HARNESSED: {
      const obj = game.objects.get(source);
      return obj !== undefined && obj.harnessed && obj.zone === Zone.BATTLEFIELD;
    }
    case ConditionKind.SPELL_MANA_EXCEEDS_POWER_OR_TOUGHNESS: {
      // CR 702.191a: the trigger event's spell, against this creature.
      if (!event) return false;
      const obj = game.objects.get(source);
      const spell = game.objects.get(event.objectId);
      if (obj === undefined || spell === undefined || obj.zone !== Zone.BATTLEFIELD) return false;
      const chars = characteristicsOf(game, obj);
      if (!hasType(chars, CardType.CREATURE)) return false;
      return spell.manaSpent > (chars.power ?? 0) || spell.manaSpent > (chars.toughness ?? 0);
    }
    case ConditionKind.WON_THE_CLASH:
      return controller !== NO_PLAYER && game.clashWinner === controller; // CR 701.30d
    case ConditionKind.IS_RENOWNED: {
      const obj = game.objects.get(source);
      return obj !== undefined && obj.renowned && obj.zone === Zone.BATTLEFIELD;
    }
    case ConditionKind.HAS_ENDURING_STORY:
      return controller !== NO_PLAYER && playerOf(game, controller).hasEnduringStory;
    case ConditionKind.HAS_CITYS_BLESSING:
      return controller !== NO_PLAYER && playerOf(game, controller).hasCityBlessing;
    case ConditionKind.IS_MONARCH:
      // "An opponent is the monarch", "that player is the monarch"; otherwise you.
      return playersAsked(game, condition.players ?? YOU, options).some((p) => playerOf(game, p).isMonarch);
    case ConditionKind.AS_IT_WAS_CAST: {
      const spell = game.objects.get(source);
      if (spell === undefined || !spell.wasCast) return false; // CR 707.10: a copy wasn't cast
      // Still being cast: the modes are chosen for what holds now (CR 601.2b).
      if (spell.asItWasCast === null) return spell.zone === Zone.STACK && list(condition.operands).every((c) => holds(game, c, options));
      return spell.asItWasCast.get(JSON.stringify(condition.operands)) ?? false;
    }
    case ConditionKind.TAPPED_BY_ATTACKING:
      return event?.kind === EventKind.TAPPED && event.data[0] === "attacking";
    case ConditionKind.NOTED_THIS_TURN:
      return game.turnHistory.has(notedKey(str(condition.keyword), source));
    case ConditionKind.CARDS_ABOVE: {
      // CR 404.2: a graveyard is ordered, the newest card on top.
      const obj = game.objects.get(source);
      if (obj === undefined || obj.zone !== Zone.GRAVEYARD || !condition.filter || !constraint) return false;
      const pile = playerOf(game, obj.owner).graveyard;
      const above = pile.slice(pile.indexOf(obj.id) + 1, str(condition.keyword) === "directly" ? pile.indexOf(obj.id) + 2 : undefined);
      const fits = above.filter((id) => matches(game, game.objects.get(id)!, condition.filter!, { source, controller }));
      return compare(constraint.comparison, fits.length, expectedValue());
    }
    case ConditionKind.COMPLETED_DUNGEON: {
      // CR 309.7: read the record.
      if (controller === NO_PLAYER) return false;
      const completed = playerOf(game, controller).completedDungeons;
      const wanted = str(condition.keyword).toLowerCase();
      if (!wanted) return completed.length > 0;
      return completed.some((name) => name.toLowerCase() === wanted);
    }
    case ConditionKind.HAS_INITIATIVE:
      return controller !== NO_PLAYER && playerOf(game, controller).hasInitiative;
    case ConditionKind.RING_TEMPTED_TIMES: {
      if (!constraint || controller === NO_PLAYER) return false;
      return compare(constraint.comparison, playerOf(game, controller).ringTemptedCount, expectedValue());
    }
    case ConditionKind.FIRST_RESOLUTION_OF_NAME: {
      const spell = game.objects.get(source);
      if (spell === undefined) return false;
      const name = characteristicsOf(game, spell).name.toLowerCase();
      return !(game.spellResolutions.get(`${controller}|${name}`) ?? 0);
    }
    case ConditionKind.ALTERNATIVE_COST_PAID: {
      const obj = castObject(game, condition, source, event);
      if (obj === undefined || !obj.alternativeCostPaid) return false;
      const wanted = str(condition.keyword);
      return !wanted || obj.alternativeCostPaid.toLowerCase() === wanted.toLowerCase();
    }
    case ConditionKind.WAS_KICKED: {
      // CR 702.33b: the optional additional cost was chosen at announcement.
      const spell = castObject(game, condition, source, event);
      if (str(condition.keyword) === "tribute") return spell?.tributePaid ?? false; // CR 702.104b
      if (spell === undefined || spell.additionalCostsPaid.length === 0) return false;
      if (!str(condition.keyword)) return true;
      if (str(condition.keyword) === "kicker twice") return paidAdditionalKeywords(game, spell).filter((k) => k === "kicker").length > 1; // CR 702.33f
      // CR 702.33e, 702.175b: a rider is linked to its own keyword's cost
      // (CR 607): "if its offspring cost was paid" isn't answered by kicker.
      return paidAdditionalKeywords(game, spell).includes(str(condition.keyword).toLowerCase());
    }
    case ConditionKind.COMBAT_DAMAGE_DEALT_BY:
      // CR 702.173a: what the source was as it dealt the damage.
      return controller !== NO_PLAYER && combatDamageDealtBy(game, condition, controller);
    case ConditionKind.COMBAT_DAMAGE_BY_SHARED_CREATURE_TYPE:
      // CR 702.76a: a source that had any of this spell's creature types.
      return controller !== NO_PLAYER && combatDamageBySharedType(game, source, controller);
    case ConditionKind.IS_STEP: {
      // Both the step and, when given, whose turn it is.
      if (!constraint) return false;
      if (!compare(constraint.comparison, game.step, expectedValue())) return false;
      if (condition.players) {
        return resolvePlayers(game, condition.players, { controller }).includes(game.activePlayer);
      }
      return true;
    }
    case ConditionKind.IS_MAIN_PHASE:
      return game.phase === Phase.PRECOMBAT_MAIN || game.phase === Phase.POSTCOMBAT_MAIN;
    default:
      return false;
  }
}
