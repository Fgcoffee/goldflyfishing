/**
 * Evaluating ObjectFilters and PlayerFilters against the game. Ported from
 * mtgfish/rules/kernel/matching.py.
 *
 * Every unsupported constraint fails closed: if a filter asks something this
 * module cannot answer, the object does not match. An over-broad match lets
 * a spell hit what it should not; a missed one merely does less.
 *
 * IR objects arrive as JSON with their defaults left out, so every field is
 * read with its default (`num`, `numSet`, `str`, `list` from ../ir_read).
 */

import type { Ability, Condition, NumericConstraint, ObjectFilter, PlayerFilter, Value } from "../../ir";
import { CardType, Color, Zone } from "../../kernel/enums";
import { EventKind } from "../../kernel/events";
import { apnapOrder, BoardRead, damagedByKey, noteBoardRead, objectDamagedKey, player as playerOf, zoneList, type Game } from "../../kernel/game";
import { counterCount, enteredThisTurn, isLive, isToken, ObjectKind, type GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { NO_OBJECT, NO_PLAYER, targetPlayer, type ObjectId, type PlayerId } from "../../kernel/ids";
import {
  basePower,
  baseToughness,
  charsManaValue,
  hasKeyword,
  hasSubtype,
  hasType,
  type Characteristics,
  hasEveryCreatureType,
} from "../cr200_parts_of_a_card/characteristics";
import { creatureTypesOf, landTypesOf } from "../cr200_parts_of_a_card/typeline";
import { characteristicsOf } from "../cr600_spells_and_abilities/layers";
import { flag, ir, list, num, numSet, str, strs } from "../ir_read";
import { asksForX } from "../cr100_game_concepts/costs";
import { turnObjectCount } from "../turn_objects";
import { ControllerRelation, PlayerScope, ValueKind } from "./enums";
import type { ExcludingFilter } from "./excluding";
import { evaluate } from "./values";
import { votedLike } from "./votes";

/** Who is asking: the ability's source and its controller ("you"). */
export interface MatchOptions {
  readonly source?: ObjectId;
  readonly controller?: PlayerId;
  /** In-progress characteristics from the layer system (CR 613.8a). */
  readonly override?: Characteristics;
  /** Allow a superseded object - last-known information only (CR 603.6e). */
  readonly allowStale?: boolean;
  /**
   * The player "that player" / "they" stands for: a filter whose owner or
   * controller is SPECIFIC with no player named binds to this one (the
   * player an instruction is being carried out for, else the one chosen
   * earlier, else the trigger event's). Unset, such a filter matches nothing.
   */
  readonly thatPlayer?: PlayerId;
  /** The objects spoken of so far, for "with the same name as that creature" (`shares_with`). */
  readonly remembered?: readonly ObjectId[];
}

/** "Of the chosen type": a subtype, or a card type where that's what was chosen (Serra's Emissary; CR 205.2a). */
function isOfType(chars: Characteristics, wanted: string): boolean {
  const cardType = CardType[wanted.toUpperCase() as keyof typeof CardType] as number | undefined;
  return cardType === undefined ? hasSubtype(chars, wanted) : hasType(chars, cardType as CardType);
}

/**
 * The combat state matching reads (Python's Combat). Until the rules session
 * ports combat, `game.combat` is read through this shape; anything else is
 * "no combat".
 */
export interface CombatView {
  readonly attacking: ReadonlyMap<ObjectId, PlayerId>;
  /** What each attacker that left combat was attacking (CR 508.5): [player, permanent]. */
  readonly leftAttacking?: ReadonlyMap<ObjectId, readonly [PlayerId, ObjectId]>;
  readonly attackingPermanent?: ReadonlyMap<ObjectId, ObjectId>;
  /** What was blocking each attacker that left combat, as it left. */
  readonly leftBlockers?: ReadonlyMap<ObjectId, readonly ObjectId[]>;
  readonly blockers?: ReadonlyMap<ObjectId, readonly ObjectId[]>;
  readonly blocking: ReadonlyMap<ObjectId, readonly ObjectId[]>;
  readonly wasBlocked: ReadonlySet<ObjectId>;
  readonly blockersDeclared: boolean;
  readonly declaredPower?: number;
}

export function combatOf(game: Game): CombatView | null {
  const combat = game.combat as Partial<CombatView> | null | undefined;
  if (!combat || !(combat.attacking instanceof Map)) return null;
  return combat as CombatView;
}

/** CR 306.5c: on the battlefield a planeswalker's loyalty is its loyalty counters. */
export function currentLoyalty(obj: GameObject, chars: Characteristics): number | null {
  if (obj.zone !== Zone.BATTLEFIELD) return chars.loyalty;
  if (!hasType(chars, CardType.PLANESWALKER)) return null;
  return counterCount(obj, "loyalty");
}

function popcount(value: number): number {
  let count = 0;
  for (let v = value >>> 0; v; v &= v - 1) count++;
  return count;
}

/** Whether `obj` satisfies `spec`. */
export function matches(game: Game, obj: GameObject, spec: ObjectFilter, options: MatchOptions = {}): boolean {
  const source = options.source ?? NO_OBJECT;
  const controller = options.controller ?? NO_PLAYER;
  if (!isLive(obj) && !options.allowStale) return false;

  if (spec.source_only && !isSameObject(game, obj.id, source)) return false;
  // "Each other creature that shares a color with it" is other than that one (`inCommon`).
  if (spec.other_than_source && !(spec.shares && list(spec.shares_with).some((r) => r.remembered))) {
    const others = (spec as ExcludingFilter).otherThan;
    if (others === undefined ? isSameObject(game, obj.id, source) : others.some((id) => isSameObject(game, obj.id, id))) return false;
  }
  const specific = list(spec.specific);
  if (specific.length > 0 && !specific.includes(obj.id)) return false;
  if (spec.linked_to_source && !linked(game, obj, spec, source)) return false;
  // A disjunction across fields ("artifact or Goblin spell"): one alternative
  // must match, as well as everything below. Each is asked without zones.
  const anyOf = list(spec.any_of);
  if (
    anyOf.length > 0 &&
    !anyOf.some((alt) => matches(game, obj, { ...alt, zones: { $set: [] } }, options))
  ) {
    return false;
  }

  // "This" names one object wherever it is: a source-only filter's zones are
  // the parser's default, not a claim about where it must be.
  const zones = numSet(spec.zones, [Zone.BATTLEFIELD]);
  if (zones.size > 0 && !spec.source_only && !zones.has(obj.zone)) return false;

  const fromTop = spec.from_top ?? 0;
  if (fromTop && !nearTopOfLibrary(game, obj, Number(fromTop))) return false;

  // Phased-out permanents don't exist (CR 702.26a) unless asked for.
  if (obj.phasedOut && spec.phased_out !== true) return false;

  const bound = options.thatPlayer ?? NO_PLAYER;
  if (!controllerMatches(game, obj, spec, controller, source, bound)) return false;
  if (!ownerMatches(game, source, obj, spec, controller, bound)) return false;

  const chars = options.override ?? characteristicsOf(game, obj);
  const types = chars.typeLine.types;
  const typesAll = num(spec.types_all);
  if (typesAll && (types & typesAll) !== typesAll) return false;
  const typesAny = num(spec.types_any);
  if (typesAny && !(types & typesAny)) return false;
  const typesNone = num(spec.types_none);
  if (typesNone && types & typesNone) return false;

  const supertypesAll = num(spec.supertypes_all);
  const supertypesNone = num(spec.supertypes_none);
  if (supertypesAll || supertypesNone) {
    const supertypes = chars.typeLine.supertypes;
    if (supertypesAll && (supertypes & supertypesAll) !== supertypesAll) return false;
    if (supertypesNone && supertypes & supertypesNone) return false;
  }

  // hasSubtype: changeling is every creature type (CR 702.73a).
  const subtypesAll = strs(spec.subtypes_all);
  if (subtypesAll.length > 0 && !subtypesAll.every((s) => hasSubtype(chars, s))) return false;
  const subtypesAny = strs(spec.subtypes_any);
  if (subtypesAny.length > 0 && !subtypesAny.some((s) => hasSubtype(chars, s))) return false;
  const subtypesNone = strs(spec.subtypes_none);
  if (subtypesNone.length > 0 && subtypesNone.some((s) => hasSubtype(chars, s))) return false;

  if (!colorsMatch(chars.colors, spec)) return false;
  if (spec.shares_color_with_source && !sharesAColor(game, chars, source)) return false;

  const named = strs(spec.named);
  if (named.length > 0 && !named.includes(chars.name)) return false;
  const notNamed = strs(spec.not_named);
  if (notNamed.length > 0 && notNamed.includes(chars.name)) return false;

  if (spec.tapped !== undefined && spec.tapped !== null) {
    noteBoardRead(game, BoardRead.TAPPED);
    if (obj.tapped !== spec.tapped) return false;
  }
  if (spec.face_down !== undefined && spec.face_down !== null && obj.faceDown !== spec.face_down) return false;
  const inset = str(spec.has_inset);
  if (inset && !hasInset(game, obj, inset)) return false;
  if (spec.is_token !== undefined && spec.is_token !== null && isToken(obj) !== spec.is_token) return false;
  if (spec.is_commander !== undefined && spec.is_commander !== null && obj.isCommander !== spec.is_commander) {
    return false;
  }
  if (
    spec.summoning_sick !== undefined &&
    spec.summoning_sick !== null &&
    obj.summoningSick !== spec.summoning_sick
  ) {
    return false;
  }
  if (
    spec.arrived_since_last_turn !== undefined &&
    spec.arrived_since_last_turn !== null &&
    obj.arrivedSinceLastTurn !== spec.arrived_since_last_turn
  ) {
    return false;
  }
  if (spec.convoked_source && !game.objects.get(options.source ?? NO_OBJECT)?.convokedBy.includes(obj.id)) return false;
  if (spec.entered_this_turn !== undefined && spec.entered_this_turn !== null) {
    if (enteredThisTurn(obj, game.turn) !== spec.entered_this_turn) return false;
  }

  if (spec.attacked_this_turn !== undefined && spec.attacked_this_turn !== null) {
    if (obj.attackedThisTurn !== spec.attacked_this_turn) return false;
  }

  if (spec.in_pair_with_source !== undefined && spec.in_pair_with_source !== null) {
    const anchor = game.objects.get(source);
    const partner = anchor !== undefined ? partnerOf(game, anchor) : null;
    const inPair = anchor !== undefined && partner !== null && (obj.id === anchor.id || obj.id === partner.id);
    if (inPair !== spec.in_pair_with_source) return false;
  }

  if (spec.haunted_by_source !== undefined && spec.haunted_by_source !== null) {
    // CR 702.55b
    const anchor = game.objects.get(source);
    const haunted = anchor !== undefined && anchor.haunting !== NO_OBJECT && obj.id === anchor.haunting;
    if (haunted !== spec.haunted_by_source) return false;
  }

  if (spec.modified !== undefined && spec.modified !== null && isModified(game, obj) !== spec.modified) return false;
  if (
    spec.activated_this_turn !== undefined &&
    spec.activated_this_turn !== null &&
    obj.activationsThisTurn.size > 0 !== spec.activated_this_turn
  ) {
    return false;
  }

  if (spec.designated === "with no abilities" || spec.designated === "with abilities") {
    if (chars.abilities.length > 0 !== (spec.designated === "with abilities")) return false; // as it is now: CR 613.1f
  } else if (spec.designated && !isDesignated(game, obj, spec.designated, source)) return false;

  if (spec.ring_bearer !== undefined && spec.ring_bearer !== null) {
    // Read-only: matching runs inside the layer system.
    const asker = controller !== NO_PLAYER ? playerOf(game, controller) : null;
    const bearing =
      asker !== null && asker.ringBearer === obj.id && obj.zone === Zone.BATTLEFIELD && obj.controller === controller;
    if (bearing !== spec.ring_bearer) return false;
  }

  const asksCombat =
    (spec.attacking !== undefined && spec.attacking !== null) ||
    (spec.blocking !== undefined && spec.blocking !== null) ||
    (spec.blocked !== undefined && spec.blocked !== null);
  if (asksCombat) {
    const combat = combatOf(game);
    if (combat === null) return false;
    const attacking = combat.attacking.has(obj.id);
    if (spec.attacking !== undefined && spec.attacking !== null && attacking !== spec.attacking) return false;
    if (spec.blocking !== undefined && spec.blocking !== null) {
      const blocking = (combat.blocking.get(obj.id) ?? []).length > 0;
      if (blocking !== spec.blocking) return false;
    }
    if (spec.blocked !== undefined && spec.blocked !== null) {
      // CR 509.1h: blocked or unblocked only once blockers are declared, and only while attacking.
      if (!combat.blockersDeclared || !attacking) return false;
      if (combat.wasBlocked.has(obj.id) !== spec.blocked) return false;
    }
  }
  if (spec.attacks && !attacks(game, obj, spec.attacks, controller, options.thatPlayer ?? NO_PLAYER)) return false;
  if (spec.blocks && !blocks(game, obj, spec.blocks, source, options.remembered ?? [])) return false;

  const numeric: [NumericConstraint | null | undefined, number | null][] = [
    [spec.power, chars.power],
    [spec.toughness, chars.toughness],
    [spec.base_power, basePower(chars)],
    [spec.base_toughness, baseToughness(chars)],
    [spec.mana_value, charsManaValue(chars)],
  ];
  for (const [constraint, actual] of numeric) {
    if (constraint && !numericHolds(game, actual, constraint, obj, source, controller, options.thatPlayer)) return false;
  }
  // CR 306.5c: loyalty on the battlefield is the board's, not the printing's.
  if (spec.loyalty && !numericHolds(game, currentLoyalty(obj, chars), spec.loyalty, obj, source, controller, options.thatPlayer)) {
    return false;
  }

  if (spec.of_chosen_type || spec.of_chosen_color || spec.not_of_chosen_type || spec.of_chosen_name) {
    const chooser = game.objects.get(source);
    if (chooser === undefined) return false;
    const wanted = chooser.chosenType;
    if (spec.of_chosen_type && (!wanted || !isOfType(chars, wanted))) return false;
    if (spec.not_of_chosen_type && wanted && isOfType(chars, wanted)) return false;
    if (spec.of_chosen_color && !(chars.colors & chooser.chosenColor)) return false;
    // CR 201.4: a chosen name matching nothing in the game is not a failure of the choice.
    if (spec.of_chosen_name && (!chooser.chosenName || chars.name !== chooser.chosenName)) return false;
  }

  if (spec.is_ability !== undefined && spec.is_ability !== null) {
    if ((obj.kind === ObjectKind.ABILITY) !== spec.is_ability) return false;
  }
  if (spec.ability_kind || spec.ability_keyword || spec.mana_ability != null || spec.from_source) {
    if (!isThatAbility(game, obj, spec, options)) return false;
  }

  const counter = str(spec.has_counter);
  if (counter) {
    const count = counterCount(obj, counter);
    if (spec.counter_constraint) {
      if (!numericHolds(game, count, spec.counter_constraint, obj, source, controller, options.thatPlayer)) return false;
    } else if (count <= 0) {
      return false;
    }
  }

  const hasKw = strs(spec.has_keyword);
  if (hasKw.length > 0 && !hasKw.every((k) => hasKeyword(chars, k))) return false;
  const lacksKw = strs(spec.lacks_keyword);
  if (lacksKw.length > 0 && lacksKw.some((k) => hasKeyword(chars, k))) return false;

  if (spec.attached_to) {
    if (spec.attached_to.remembered) {
      // "... attached to it", or to it as it last was (CR 608.2h).
      if (!(options.remembered ?? []).some((id) => obj.attachedTo === id || game.objects.get(id)?.hadAttached?.includes(obj.id))) return false;
    } else {
      const host = obj.attachedTo === NO_OBJECT ? undefined : game.objects.get(obj.attachedTo);
      if (host === undefined || !matches(game, host, spec.attached_to, { source, controller, remembered: options.remembered })) return false;
    }
  }

  if (spec.has_attached) {
    const hasAttached = spec.has_attached;
    const gone = obj.attachments.length === 0 && obj.hadAttached !== undefined && !isLive(obj);
    const any = (gone ? obj.hadAttached! : obj.attachments).some((a) => {
      const attached = game.objects.get(a);
      return attached !== undefined && matches(game, attached, hasAttached, { source, controller, allowStale: gone });
    });
    if (!any) return false;
  }

  // CR 107.3: "a spell with {X} in its mana cost".
  if (spec.mana_cost_has_x != null && obj.kind === ObjectKind.ABILITY) {
    // "an ability with {X} in its activation cost" (CR 602.1a).
    if (asksForX((obj.ability as Ability | null)?.cost) !== spec.mana_cost_has_x) return false;
  } else if (spec.mana_cost_has_x != null && (chars.manaCost.symbols ?? []).some((sym) => (sym.text ?? "").toUpperCase() === "{X}") !== spec.mana_cost_has_x) return false;

  // "With mana cost {0} or {1}" (CR 202.1b): a card with no mana cost hasn't the cost {0}.
  const costs = list(spec.mana_costs);
  if (costs.length > 0 && !costs.includes((chars.manaCost.symbols ?? []).map((sym) => sym.text ?? "").join(""))) return false;

  // CR 601.2a: where the spell was cast from; a hand, graveyard or library its caster's own.
  const castFrom = numSet(spec.cast_from);
  if (castFrom.size > 0 && !castFromAny(obj, castFrom)) return false;
  const notCastFrom = numSet(spec.not_cast_from);
  if (notCastFrom.size > 0 && (obj.castFrom === null || castFromAny(obj, notCastFrom))) return false;

  if (num(spec.nth_cast) > 0) {
    // "The first creature spell you cast each turn": of those its caster has cast this turn (CR 601.2i), this is that one.
    const before = turnObjectCount(game, [EventKind.CAST_SPELL], { ...spec, nth_cast: 0 }, [obj.controller], { source, controller, before: obj.id });
    if (before !== num(spec.nth_cast) - 1) return false;
  }

  const enteredFrom = numSet(spec.entered_from);
  if (enteredFrom.size > 0 && !castFromAny(obj, enteredFrom) && !(obj.enteredFrom !== null && enteredFrom.has(obj.enteredFrom))) return false;
  if (spec.cast_for && obj.alternativeCostPaid.toLowerCase() !== spec.cast_for) return false;

  // "a spell they don't own" (CR 108.3; a spell's controller is who cast it, CR 601.2a).
  if (spec.owned_by_controller != null && (obj.owner === obj.controller) !== spec.owned_by_controller) return false;
  // "with the same name as a card in their graveyard" (CR 201.2a): its controller's.
  if (spec.same_name_in_graveyard && !nameInGraveyard(game, obj, chars.name)) return false;
  // "with the same name as that permanent", "that shares a creature type with it" (CR 201.2a, 205.3m).
  // "a card other than a basic land card", "all permanents except for basic lands".
  if (list(spec.not_matching).some((leftOut) => matches(game, obj, leftOut, options))) return false;
  if (spec.shares && inCommon(game, obj, chars, spec, options) === (spec.shares_none === true)) return false;
  // "a spell that targets you" (CR 115.1): one of its targets is such a player.
  if (spec.targets_player) {
    const wanted = new Set(resolvePlayers(game, spec.targets_player, { controller, source }));
    if (!obj.targets.flat().some((t) => t < 0 && wanted.has(targetPlayer(t)))) return false;
  }

  if (spec.targets_only && !spec.targets_matching) {
    // CR 115.9a: "with a single target" counts each time something became a target of it.
    if (obj.targets.flat().length !== 1) return false;
  } else if (spec.targets_matching && spec.targets_only) {
    // CR 115.9c: "targets only [something]" - one different object or player was
    // chosen as its targets, and it is that; CR 115.9b: an object no longer in
    // the zone it was in is ignored (not live, so it doesn't match).
    const chosen = new Set(obj.targets.flat());
    if (chosen.size !== 1) return false;
    const [only] = [...chosen];
    const target = only !== undefined && only > 0 ? game.objects.get(only) : undefined;
    if (target === undefined || !matches(game, target, spec.targets_matching, { source, controller })) return false;
  } else if (spec.targets_matching) {
    // "A spell that targets a creature you control" (CR 115.1): one of the spell's or
    // ability's object targets, as chosen (CR 601.2c), is such a thing. Players are
    // encoded as negative ids and are not objects.
    const wanted = spec.targets_matching;
    const any = obj.targets.some((group) =>
      group.some((t) => {
        const target = t > 0 ? game.objects.get(t) : undefined;
        return target !== undefined && matches(game, target, wanted, { source, controller });
      }),
    );
    if (!any) return false;
  }

  return true;
}

/**
 * "A triggered ability", "a loyalty ability" (CR 113.3b-c, 606.2), "an exhaust ability", "an ability that isn't a mana
 * ability" (CR 605.1), "an ability of an artifact": what an ability is, and what its source is - as it last existed if
 * it has left (CR 113.7a). "Another" source is other than the object asking.
 */
function isThatAbility(game: Game, obj: GameObject, spec: ObjectFilter, options: MatchOptions): boolean {
  const ability = obj.ability as Ability | null;
  if (ability === null) return false;
  if (spec.ability_kind) {
    const wanted = spec.ability_kind === "triggered" ? ir("AbilityKind.TRIGGERED") : ir("AbilityKind.ACTIVATED");
    if (num(ability.kind) !== wanted) return false;
    if (spec.ability_kind === "loyalty" && !flag(ability.is_loyalty_ability)) return false;
  }
  if (spec.mana_ability != null && flag(ability.is_mana_ability) !== spec.mana_ability) return false;
  if (spec.ability_keyword) {
    const word = spec.ability_keyword.toLowerCase();
    const keyword = str(ability.keyword).toLowerCase();
    // CR 702.29f, 702.49d: a typecycling ability is a cycling ability, and commander ninjutsu is ninjutsu.
    const variant = word === "cycling" ? keyword.endsWith("cycling") : keyword.endsWith(` ${word}`);
    if (keyword !== word && !variant && !str(ability.text).toLowerCase().startsWith(word)) return false;
  }
  if (spec.from_source) {
    const from = game.objects.get(obj.source);
    if (from === undefined || !matches(game, from, spec.from_source, { ...options, allowStale: true })) return false;
  }
  return true;
}

/**
 * Whether the spell was cast from one of these zones. A card in a hand,
 * graveyard or library is in its owner's (CR 400.3), so "your (their) hand"
 * is the spell's owner being its controller, the player who cast it.
 */
function castFromAny(obj: GameObject, zones: ReadonlySet<number>): boolean {
  const zone = obj.castFrom;
  if (zone === null || !zones.has(zone)) return false;
  const own = zone === Zone.HAND || zone === Zone.GRAVEYARD || zone === Zone.LIBRARY;
  return !own || obj.owner === obj.controller;
}

/**
 * Whether two ids are the same object across one zone change: a dies
 * trigger's source is the card in the graveyard, while "this creature" is
 * the permanent that left. One step, deliberately.
 */
export function isSameObject(game: Game, objectId: ObjectId, source: ObjectId): boolean {
  if (objectId === source) return true;
  const sourceObj = game.objects.get(source);
  if (sourceObj !== undefined && sourceObj.previousId === objectId) return true;
  const other = game.objects.get(objectId);
  return other !== undefined && other.previousId === source;
}

function sharesAColor(game: Game, chars: Characteristics, source: ObjectId): boolean {
  const obj = game.objects.get(source);
  if (obj === undefined) return false;
  return (chars.colors & characteristicsOf(game, obj).colors) !== 0;
}

function controllerMatches(
  game: Game,
  obj: GameObject,
  spec: ObjectFilter,
  controller: PlayerId,
  source: ObjectId,
  bound: PlayerId,
): boolean {
  const relation = num(spec.controller);
  if (relation === ControllerRelation.ANY) return true;
  if (relation === ControllerRelation.YOU) return obj.controller === controller;
  if (relation === ControllerRelation.OPPONENT) return obj.controller !== controller && controller !== NO_PLAYER;
  if (relation === ControllerRelation.SPECIFIC) return obj.controller === (spec.controller_specific ?? (bound === NO_PLAYER ? null : bound));
  if (relation === ControllerRelation.SAME_AS_SOURCE) return obj.controller === controller;
  if (relation === ControllerRelation.DEFENDING_PLAYER) return defendingPlayers(game, source).includes(obj.controller);
  if (relation === ControllerRelation.CHOSEN_PLAYER) return isChosenPlayer(game, source, obj.controller);
  if (relation === ControllerRelation.ENCHANTED_PLAYER) {
    const enchanted = game.objects.get(source)?.attachedPlayer ?? NO_PLAYER; // CR 303.4b
    return enchanted !== NO_PLAYER && obj.controller === enchanted;
  }
  return true;
}

/** Who goads it (cr700_additional_rules/goad.ts, which reads static abilities too). */
let goadersOf = (_game: Game, obj: GameObject): ReadonlySet<PlayerId> => obj.goadedBy;
export function setGoadersOf(read: typeof goadersOf): void {
  goadersOf = read;
}

/** "Creature that was dealt damage this turn" (CR 120.3): that object, whatever its damage is now. */
function wasDealtDamage(game: Game, obj: GameObject, what: string): boolean {
  noteBoardRead(game, BoardRead.ANYTHING);
  const kinds = what.startsWith("dealt noncombat") ? [EventKind.DAMAGE_DEALT] : what.startsWith("dealt combat") ? [EventKind.COMBAT_DAMAGE_DEALT] : [EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT];
  return kinds.some((kind) => (game.turnHistory.get(objectDamagedKey(kind, obj.id)) ?? 0) > 0);
}

/** Whether this permanent, or the one it was, dealt that one damage this turn (CR 120.3). */
export function dealtDamageTo(game: Game, source: ObjectId, obj: GameObject): boolean {
  noteBoardRead(game, BoardRead.ANYTHING);
  const sources = [source, game.objects.get(source)?.previousId];
  const dealt = [obj.id, obj.previousId];
  return sources.some((by) => by !== undefined && by !== NO_OBJECT && dealt.some((to) => game.turnHistory.has(damagedByKey(by, to))));
}

/** A designation permanents have (CR 701.15b, 701.60b, 702.112b): `ObjectFilter.designated`. */
function isDesignated(game: Game, obj: GameObject, what: string, source: ObjectId): boolean {
  if (what === "put there by this") return obj.arrivedBy === `put there by ${source}`;
  // One that left still says what it was (CR 608.2h); the card it became is a new object without it.
  if (what === "suspected") return obj.suspected;
  // "Protection from Ring-bearers" (CR 701.54a): anybody's.
  if (what === "a Ring-bearer") return obj.zone === Zone.BATTLEFIELD && game.players.some((p) => p.ringBearer === obj.id);
  const least = /^dealt (\d+) damage this turn$/.exec(what);
  if (least !== null) {
    const dealt = [EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT].map((kind) => game.turnHistory.get(objectDamagedKey(kind, obj.id)) ?? 0);
    return dealt[0]! + dealt[1]! >= Number(least[1]);
  }
  if (what.startsWith("dealt damage by ")) {
    const giver = game.objects.get(source);
    return dealtDamageTo(game, what.includes("its host") ? (giver?.attachedTo ?? NO_OBJECT) : source, obj);
  }
  if (what.startsWith("dealt ")) return wasDealtDamage(game, obj, what);
  // "If it wasn't sacrificed" (Urza's Miter): the permanent, or the card it became.
  if (what === "sacrificed") return game.turnObjects.some((past) => past.kind === EventKind.SACRIFICED && [obj.id, obj.previousId].includes(past.objectId));
  if (what === "off its base power") {
    const chars = (isLive(obj) ? null : obj.lastKnownCharacteristics) ?? characteristicsOf(game, obj);
    return (chars.power ?? 0) !== (basePower(chars) ?? chars.power ?? 0); // CR 613.4b
  }
  if (what === "died") return hasDied(game, obj);
  const arrived = /^(milled|discarded|put there)(?: from (the battlefield|library|elsewhere))? this turn$/.exec(what);
  if (arrived !== null) return arrivedThisTurn(game, obj, arrived[1]!, arrived[2]);
  return what === "goaded" ? goadersOf(game, obj).size > 0 : what === "renowned" && obj.renowned;
}

/** CR 700.4: whether it was put into a graveyard from the battlefield, asked of what it was there or the card it became. */
function hasDied(game: Game, obj: GameObject): boolean {
  if (obj.kind === ObjectKind.TOKEN) return !isLive(obj) && obj.zone === Zone.GRAVEYARD; // CR 111.7
  const [was, is] = obj.zone === Zone.GRAVEYARD ? [game.objects.get(obj.previousId), obj] : [obj, game.objects.get(obj.supersededBy)];
  return was?.zone === Zone.BATTLEFIELD && is?.zone === Zone.GRAVEYARD;
}

/** "A card in your graveyard that was put there from the battlefield this turn", "... that was milled this turn". */
function arrivedThisTurn(game: Game, obj: GameObject, how: string, from: string | undefined): boolean {
  if (how === "discarded") return obj.discardedOnTurn === game.turn;
  if (obj.arrivedTurn !== game.turn || (how === "milled" && obj.arrivedBy !== "milled")) return false;
  const origin = game.objects.get(obj.previousId)?.zone;
  if (from === undefined) return true;
  return from === "library" ? origin === Zone.LIBRARY : (origin === Zone.BATTLEFIELD) === (from === "the battlefield");
}

/** Whether it attacks this player, or also a planeswalker of theirs (CR 508.6): `ObjectFilter.attacks`. */
function attacks(game: Game, obj: GameObject, whom: string, controller: PlayerId, thatPlayer: PlayerId): boolean {
  const combat = combatOf(game);
  const attacked = combat?.attacking.get(obj.id);
  if (combat === null || attacked === undefined) return false;
  const [who, theirs] = whom.split(" or "); // "you or yours", "opponents or theirs"
  const permanent = combat.attackingPermanent?.get(obj.id);
  if (whom === "yours" && permanent === undefined) return false;
  if (who === "you" || who === "yours" ? attacked !== controller : who === "opponents" ? attacked === controller : attacked !== thatPlayer) return false;
  if (permanent === undefined) return true;
  const chars = theirs !== undefined || whom === "yours" ? game.objects.get(permanent) : undefined;
  return chars !== undefined && hasType(characteristicsOf(game, chars), CardType.PLANESWALKER);
}

/**
 * Whether it blocks this attacking creature (CR 509.1h): `ObjectFilter.blocks`.
 * One that has left combat is asked about as it last was there (CR 608.2h).
 */
function blocks(game: Game, obj: GameObject, whom: string, source: ObjectId, remembered: readonly ObjectId[]): boolean {
  const combat = combatOf(game);
  if (combat === null) return false;
  const attackers = whom === "host" ? [game.objects.get(source)?.attachedTo ?? NO_OBJECT] : whom === "it" && remembered.length > 0 ? remembered : [source];
  const blocked = combat.blocking.get(obj.id) ?? [];
  return attackers.some((id) => blocked.includes(id) || (!combat.attacking.has(id) && (combat.leftBlockers?.get(id) ?? []).includes(obj.id)));
}

/** "Defending player" (CR 506.2): who the source attacks, or the one defender there is. */
export function defendingPlayers(game: Game, source: ObjectId): PlayerId[] {
  const combat = combatOf(game);
  if (combat === null) return [];
  // CR 508.5: or the player it was attacking before it left combat.
  const attacked = combat.attacking.get(source) ?? combat.leftAttacking?.get(source)?.[0];
  if (attacked !== undefined) return [attacked];
  const defenders = [...new Set(combat.attacking.values())];
  return defenders.length === 1 ? defenders : [];
}

/** CR 607.2d: "the chosen player", as the source recorded. */
const isChosenPlayer = (game: Game, source: ObjectId, pid: PlayerId): boolean => {
  const chosen = game.objects.get(source)?.chosenPlayer ?? NO_PLAYER;
  return chosen !== NO_PLAYER && pid === chosen;
};

/** CR 108.3: who owns it, which is not who controls it. */
function ownerMatches(game: Game, source: ObjectId, obj: GameObject, spec: ObjectFilter, controller: PlayerId, bound: PlayerId): boolean {
  const relation = num(spec.owner);
  if (relation === ControllerRelation.ANY) return true;
  if (relation === ControllerRelation.YOU) return obj.owner === controller;
  if (relation === ControllerRelation.OPPONENT) return obj.owner !== controller && controller !== NO_PLAYER;
  if (relation === ControllerRelation.SPECIFIC) return obj.owner === (spec.controller_specific ?? (bound === NO_PLAYER ? null : bound));
  if (relation === ControllerRelation.SAME_AS_SOURCE) return obj.owner === controller;
  if (relation === ControllerRelation.CHOSEN_PLAYER) return isChosenPlayer(game, source, obj.owner);
  return true;
}

/** CR 607.2: what the other half of a linked ability refers to (Python actions.linked_objects). */
export function linkedObjects(game: Game, sourceId: ObjectId, linkId = 0): GameObject[] {
  const recorded = game.exiledWith.get(sourceId);
  if (!recorded) return [];
  const out: GameObject[] = [];
  for (const [objectId, entryLink] of recorded) {
    if (linkId && entryLink !== linkId) continue;
    const obj = game.objects.get(objectId);
    if (obj !== undefined && isLive(obj)) out.push(obj);
  }
  return out;
}

/** CR 607.2a-c: whether the source's linked ability affected `obj`, one step back for a source that just left. */
function linked(game: Game, obj: GameObject, spec: ObjectFilter, source: ObjectId): boolean {
  const sources = [source];
  const sourceObj = game.objects.get(source);
  if (sourceObj !== undefined && sourceObj.zone !== Zone.BATTLEFIELD && sourceObj.zone !== Zone.STACK) {
    const previous = game.objects.get(sourceObj.previousId);
    if (previous !== undefined && previous.zone === Zone.BATTLEFIELD) sources.push(previous.id);
  }
  const linkId = spec.link_id ?? 0;
  return sources.some((candidate) => linkedObjects(game, candidate, linkId).some((l) => l.id === obj.id));
}

function colorsMatch(colors: Color, spec: ObjectFilter): boolean {
  if (spec.must_be_colorless && colors !== Color.NONE) return false;
  if (spec.must_be_coloured && colors === Color.NONE) return false;
  if (spec.must_be_multicolored && popcount(colors) < 2) return false;
  if (spec.must_be_monocolored && popcount(colors) !== 1) return false;
  const all = num(spec.colors_all);
  if (all && (colors & all) !== all) return false;
  const any = num(spec.colors_any);
  if (any && !(colors & any)) return false;
  const none = num(spec.colors_none);
  if (none && colors & none) return false;
  return true;
}

export { partnerOf };

/** CR 700.9: a counter on it, equipped, or enchanted by an Aura its controller controls. */
/** CR 201.2a: an object's names; a split card has both halves' (CR 709.4). */
function namesOf(name: string): Set<string> {
  return new Set((name ?? "").split("//").map((part) => part.trim()).filter((part) => part.length > 0));
}

/**
 * Whether a card in `obj`'s controller's graveyard has a name in common with it
 * (CR 201.2a); an object with no name has none in common. Python `_name_in_graveyard`.
 */
/** An object's creature types (CR 205.3m); null for every one - changeling (CR 702.73a). Python `_creature_types`. */
function creatureTypesFor(chars: Characteristics): Set<string> | null {
  if (hasEveryCreatureType(chars)) return null;
  return new Set(creatureTypesOf(chars.typeLine));
}

/**
 * Whether `obj` has what `spec.shares` names in common with another object
 * that is one of `spec.shares_with`; a remembered one there is asked as it is
 * or, if it has left, as it last was (CR 608.2h). Python `_in_common`.
 */
function inCommon(game: Game, obj: GameObject, chars: Characteristics, spec: ObjectFilter, options: MatchOptions): boolean {
  noteBoardRead(game, BoardRead.ANYTHING);
  const quality = String(spec.shares);
  for (const reference of list(spec.shares_with)) {
    // An object has everything in common with itself, unless told apart: "each
    // *other* creature that shares ... with it", "the same name as *another* creature".
    const apart = reference.remembered ? spec.other_than_source : reference.other_than_source;
    const others = reference.remembered
      ? (options.remembered ?? []).map((id) => game.objects.get(id)).filter((o) => o !== undefined)
      : find(game, { ...reference, other_than_source: false }, { source: options.source, controller: options.controller, thatPlayer: options.thatPlayer });
    for (const other of others) if (!(apart && other.id === obj.id) && shares(quality, chars, characteristicsOf(game, other))) return true;
  }
  return false;
}

/** Whether these objects all have one land type, or one creature type, in common (CR 205.3i, 205.3m). */
export function allShare(quality: "land type" | "creature type", cards: readonly Characteristics[]): boolean {
  const each = cards
    .map((chars) => (quality === "land type" ? new Set(landTypesOf(chars.typeLine)) : creatureTypesFor(chars)))
    .filter((types) => types !== null); // null: every type there is, a changeling's
  return each.length === 0 || [...each[0]!].some((type) => each.every((types) => types.has(type)));
}

/** Whether these cards all have different names (CR 201.2a: a split card has two). */
export function differentNames(cards: readonly Characteristics[]): boolean {
  return cards.every((card, i) => cards.slice(0, i).every((other) => !shares("name", card, other)));
}

/** Whether two objects have this in common; nothing in common with an object that has none of it. */
function shares(quality: string, mine: Characteristics, theirs: Characteristics): boolean {
  const meet = (a: ReadonlySet<string>, b: ReadonlySet<string>): boolean => [...a].some((each) => b.has(each));
  if (quality === "name") return meet(namesOf(mine.name), namesOf(theirs.name)); // CR 201.2a
  if (quality === "color") return (mine.colors & theirs.colors) !== 0;
  if (quality === "card type") return (mine.typeLine.types & theirs.typeLine.types) !== 0; // CR 205.2a
  if (quality === "land type") return meet(new Set(landTypesOf(mine.typeLine)), new Set(landTypesOf(theirs.typeLine))); // CR 205.3i
  if (quality !== "creature type") return false;
  const [a, b] = [creatureTypesFor(mine), creatureTypesFor(theirs)]; // CR 205.3m, 702.73a
  if (a !== null && b !== null) return meet(a, b);
  return a === b || (a ?? b)!.size > 0;
}

function nameInGraveyard(game: Game, obj: GameObject, name: string): boolean {
  const mine = namesOf(name);
  if (mine.size === 0) return false;
  noteBoardRead(game, BoardRead.ANYTHING);
  for (const id of zoneList(game, Zone.GRAVEYARD, obj.controller)) {
    const card = game.objects.get(id);
    if (card === undefined || card.id === obj.id) continue;
    for (const other of namesOf(characteristicsOf(game, card).name)) if (mine.has(other)) return true;
  }
  return false;
}

export function isModified(game: Game, obj: GameObject): boolean {
  for (const amount of obj.counters.values()) if (amount > 0) return true;
  for (const id of game.battlefield) {
    const other = game.objects.get(id);
    if (other === undefined || other.attachedTo !== obj.id) continue;
    const subtypes = characteristicsOf(game, other).typeLine.subtypes;
    if (subtypes.includes("Equipment")) return true;
    if (subtypes.includes("Aura") && other.controller === obj.controller) return true;
  }
  return false;
}

// -- numeric bounds -------------------------------------------------------------

const CHARACTERISTIC_VALUES = new Set<number>([
  ValueKind.POWER,
  ValueKind.TOUGHNESS,
  ValueKind.MANA_VALUE,
  ValueKind.COUNTERS,
  ValueKind.BASE_POWER,
]);
const PER_OBJECT_VALUES = new Set<number>([ValueKind.GREATEST_AMONG, ValueKind.LEAST_AMONG, ValueKind.TOTAL_AMONG, ValueKind.DISTINCT_AMONG]);
const SOURCE_VALUES = new Set<number>([
  ValueKind.X,
  ValueKind.MANA_SPENT,
  ValueKind.COST_PAID_POWER,
  ValueKind.COST_PAID,
]);
const ARITHMETIC_VALUES = new Set<number>([
  ValueKind.SUM,
  ValueKind.PRODUCT,
  ValueKind.DIFFERENCE,
  ValueKind.HALF_ROUNDED_UP,
  ValueKind.HALF_ROUNDED_DOWN,
  ValueKind.MAXIMUM,
  ValueKind.MINIMUM,
]);

/** Python Comparison.holds: EQ, NE, LT, LE, GT, GE, EVEN, ODD. */
export function compare(comparison: unknown, left: number, right: number): boolean {
  switch (num(comparison)) {
    case 0:
      return left === right;
    case 1:
      return left !== right;
    case 2:
      return left < right;
    case 3:
      return left <= right;
    case 4:
      return left > right;
    case 6: // "with even mana values": 0 is even
      return left % 2 === 0;
    case 7:
      return left % 2 !== 0;
    default:
      return left >= right;
  }
}

/**
 * Compare one of `obj`'s numbers with a bound that may vary. A characteristic
 * marked `of_affected` is the tested object's own; anything else is a fact
 * about the ability (its X, the lands you control) and is read off the
 * source. A bound needing an ability with none to ask, or mixing both, fails.
 */
const CHOSEN_PARITY: number = ir("Comparison.CHOSEN_PARITY");

function numericHolds(
  game: Game,
  actual: number | null,
  constraint: NumericConstraint,
  obj: GameObject,
  source: ObjectId,
  controller: PlayerId,
  thatPlayer?: PlayerId,
): boolean {
  if (actual === null) return false;
  if (num(constraint.comparison) === CHOSEN_PARITY) {
    // "With mana value of the chosen quality": odd or even, as the source recorded; zero is even.
    const chosen = game.objects.get(source)?.chosenWord ?? "";
    return chosen === "odd" ? actual % 2 !== 0 : chosen === "even" && actual % 2 === 0;
  }
  const value = constraint.value;
  if (num(value.kind) === ValueKind.CHOSEN_NUMBER && (game.objects.get(source)?.chosenNumber ?? null) === null) return false; // none chosen
  if (num(value.kind) === ValueKind.CONSTANT) return compare(constraint.comparison, actual, value.constant ?? 0);
  if ((num(value.kind) === ValueKind.GREATEST_AMONG || num(value.kind) === ValueKind.LEAST_AMONG) && value.filter) {
    // "The greatest power among creatures *they* control": the same player's
    // as this one. "Each *other* creature's power": other than this one.
    const others = value.filter.other_than_source === true;
    const asking = { source: others ? obj.id : source, controller: controller !== NO_PLAYER ? controller : obj.controller, thatPlayer: obj.controller };
    if (others && find(game, value.filter, asking).length === 0) return true; // nothing to fall short of
    return compare(constraint.comparison, actual, evaluate(game, value, asking));
  }
  const [affected, fromSource, contextual] = valueSubjects(value);
  if (affected && fromSource) return false;
  let subject: ObjectId;
  if (affected) subject = obj.id;
  else if (contextual && source === NO_OBJECT) return false;
  else subject = source;
  const asker = controller !== NO_PLAYER ? controller : obj.controller;
  return compare(constraint.comparison, actual, evaluate(game, value, { source: subject, controller: asker, thatPlayer }));
}

/** What a bound reads: the tested object, the ability's source, anything at all. */
export function valueSubjects(value: Value): [boolean, boolean, boolean] {
  let affected = false;
  let fromSource = false;
  let contextual = false;
  const pending: Value[] = [value];
  while (pending.length > 0) {
    const node = pending.pop() as Value;
    const kind = num(node.kind);
    if (kind === ValueKind.CONSTANT) continue;
    if (ARITHMETIC_VALUES.has(kind)) {
      pending.push(...list(node.operands));
      continue;
    }
    contextual = true;
    if (CHARACTERISTIC_VALUES.has(kind)) {
      if (node.of_affected) affected = true;
      else fromSource = true;
    } else if (SOURCE_VALUES.has(kind)) {
      fromSource = true;
    } else if (!PER_OBJECT_VALUES.has(kind)) {
      // An unrecognised kind might read anything: walk on, so it fails closed.
      pending.push(...list(node.operands));
    }
  }
  return [affected, fromSource, contextual];
}

// -- finding ---------------------------------------------------------------------

/** Every object matching `spec`, in zone order (deterministic, for replay). */
export function find(game: Game, spec: ObjectFilter, options: MatchOptions = {}): GameObject[] {
  const zones = [...numSet(spec.zones, [Zone.BATTLEFIELD])].sort((a, b) => a - b);
  const out: GameObject[] = [];
  for (const zone of zones.length > 0 ? zones : [Zone.BATTLEFIELD]) {
    for (const obj of objectsInZone(game, zone)) {
      if (matches(game, obj, spec, { source: options.source, controller: options.controller, thatPlayer: options.thatPlayer, remembered: options.remembered })) out.push(obj);
    }
  }
  if (spec.source_only && out.length === 0) return theSourceWhereverItIs(game, spec, options);
  return out;
}

/** "This spell", "it": the source in whatever zone, or the object it just was (CR 603.10a). */
function theSourceWhereverItIs(game: Game, spec: ObjectFilter, options: MatchOptions): GameObject[] {
  const obj = game.objects.get(options.source ?? NO_OBJECT);
  if (obj === undefined || !isLive(obj)) return [];
  const anywhere: ObjectFilter = { ...spec, zones: { $set: [] } };
  const previous = obj.previousId ? game.objects.get(obj.previousId) : undefined;
  for (const candidate of [obj, previous]) {
    if (
      candidate !== undefined &&
      matches(game, candidate, anywhere, { source: options.source, controller: options.controller, allowStale: true })
    ) {
      return [candidate];
    }
  }
  return [];
}

/** CR 401.2: "the top N cards" of the owner's library. */
function nearTopOfLibrary(game: Game, obj: GameObject, depth: number): boolean {
  if (obj.zone !== Zone.LIBRARY) return false;
  return playerOf(game, obj.owner).library.slice(0, depth).includes(obj.id);
}

function* objectsInZone(game: Game, zone: Zone): Generator<GameObject> {
  if (zone === Zone.BATTLEFIELD || zone === Zone.STACK || zone === Zone.EXILE || zone === Zone.COMMAND) {
    for (const id of zoneList(game, zone)) {
      const obj = game.objects.get(id);
      if (obj !== undefined) yield obj;
    }
    return;
  }
  for (const p of game.players) {
    for (const id of zoneList(game, zone, p.id)) {
      const obj = game.objects.get(id);
      if (obj !== undefined) yield obj;
    }
  }
}

// -- players ---------------------------------------------------------------------

/** "Each player who does", "who can't" (CR 608.2c): nobody, where who did it isn't known. */
export function didAsSaid(which: string, pid: PlayerId, whoDid: ReadonlySet<PlayerId> | null): boolean {
  return which === "" || (whoDid !== null && whoDid.has(pid) === (which === "did"));
}

/** Which players a PlayerFilter names, in APNAP order (CR 101.4). */
export function resolvePlayers(
  game: Game,
  spec: PlayerFilter,
  options: { controller?: PlayerId; source?: ObjectId; whoDid?: ReadonlySet<PlayerId> | null; remembered?: readonly ObjectId[] } = {},
): PlayerId[] {
  const who = spec.who as Condition | null | undefined;
  if (who != null) {
    // "Each player who controls a creature with power 4 or greater": asked of each.
    const { controller = NO_PLAYER, source = NO_OBJECT, remembered = [] } = options;
    return resolvePlayers(game, { ...spec, who: null }, options).filter((pid) => matchHooks().holds(game, who, { controller, source, remembered, thatPlayer: pid }));
  }
  const which = str(spec.this_way);
  if (which !== "") return resolvePlayers(game, { ...spec, this_way: "" }, options).filter((pid) => didAsSaid(which, pid, options.whoDid ?? null));
  const controller = options.controller ?? NO_PLAYER;
  const scope = num(spec.scope);
  if (scope === PlayerScope.SPECIFIC && spec.specific !== undefined && spec.specific !== null) return [spec.specific];
  if (scope === PlayerScope.YOU) return controller !== NO_PLAYER ? [controller] : [];
  if (scope === PlayerScope.ACTIVE_PLAYER) return [game.activePlayer];
  if (scope === PlayerScope.MONARCH) return game.players.filter((p) => p.isMonarch && !p.hasLost).map((p) => p.id);
  if (scope === PlayerScope.ENCHANTED_PERMANENT_CONTROLLER) {
    // The controller of the permanent the source is attached to. Python `resolve_players`.
    const attachment = game.objects.get(options.source ?? NO_OBJECT);
    const host = attachment === undefined ? undefined : game.objects.get(attachment.attachedTo);
    return host === undefined || host.zone !== Zone.BATTLEFIELD ? [] : [host.controller];
  }
  if (scope === PlayerScope.PLAYER_CHOSEN_ON_ENTERING) {
    // CR 607.2d: nobody, if none was chosen or they left the game.
    const chosen = game.objects.get(options.source ?? NO_OBJECT)?.chosenPlayer ?? NO_PLAYER;
    return chosen === NO_PLAYER || playerOf(game, chosen).hasLost ? [] : [chosen];
  }
  if (scope === PlayerScope.ENCHANTED_PLAYER) {
    // CR 303.4b: the player the source Aura is attached to.
    const aura = game.objects.get(options.source ?? NO_OBJECT);
    if (aura === undefined || aura.attachedPlayer === NO_PLAYER) return [];
    return playerOf(game, aura.attachedPlayer).hasLost ? [] : [aura.attachedPlayer];
  }
  if (scope === PlayerScope.EACH_OPPONENT || scope === PlayerScope.OPPONENT || scope === PlayerScope.TARGET_OPPONENT) {
    return apnapOrder(game).filter((p) => p !== controller);
  }
  if (scope === PlayerScope.EACH_PLAYER) return apnapOrder(game);
  if (scope === PlayerScope.OPPONENTS_VOTED_ALIKE || scope === PlayerScope.OPPONENTS_VOTED_OTHERWISE) {
    const alike = scope === PlayerScope.OPPONENTS_VOTED_ALIKE;
    return apnapOrder(game).filter((pid) => pid !== controller && votedLike(game, controller, pid, alike));
  }
  if (scope === PlayerScope.CONTROLLER_OF || scope === PlayerScope.OWNER_OF) {
    const obj = game.objects.get(spec.reference ?? NO_OBJECT);
    if (obj === undefined) return [];
    return [scope === PlayerScope.CONTROLLER_OF ? obj.controller : obj.owner];
  }
  return [];
}

/**
 * CR 715.2a, 720.2a: whether the object has an Adventure or an Omen - a face
 * of its card other than the front with that subtype, followed through copy
 * effects (CR 613.2); a face-down permanent has none.
 */
export function hasInset(game: Game, obj: GameObject, subtype: string): boolean {
  const seen = new Set<ObjectId>();
  let current: GameObject | undefined = obj;
  while (current !== undefined && !seen.has(current.id)) {
    seen.add(current.id);
    if (current.faceDown) return false;
    const id = current.id;
    const copying = game.continuousEffects.filter((ce) => {
      const effect = ce.effect as { kind?: unknown } | null;
      return ce.source === id && effect !== null && num(effect.kind) === COPY_PERMANENT;
    });
    if (copying.length === 0) break;
    const latest = copying.reduce((a, b) => (b.timestamp > a.timestamp ? b : a));
    current = game.objects.get((latest.effect as { copy_source?: number }).copy_source ?? NO_OBJECT);
  }
  if (current === undefined) return false;
  const faces = (current.card as { faces?: readonly { type_line?: { subtypes?: readonly unknown[] } }[] } | null)?.faces ?? [];
  return faces.slice(1).some((face) => strs((face.type_line?.subtypes ?? []) as never).includes(subtype));
}

import { EffectKindValues } from "../../ir";
import { partnerOf } from "../cr700_additional_rules/soulbond";
const COPY_PERMANENT = EffectKindValues.COPY_PERMANENT ?? -1;
