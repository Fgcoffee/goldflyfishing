/**
 * What a player with priority may legally do. Ported from
 * mtgfish/rules/kernel/legality.py. Deterministic order: replay depends on
 * the same list in the same order for the same state.
 */

import { activationForbiddenByChosenName, castForbiddenByChosenName, spellLimitReached, castRestrictionsAllow, hasPlaceholder, miracleOpenFor } from "./dummies";
import type { Ability, AlternativeCost } from "../ir";
import { CardType, Phase, Step, Timing, Zone } from "../kernel/enums";
import { permanents, player, type Game } from "../kernel/game";
import type { GameObject } from "../kernel/gameobject";
import { matchHooks } from "../kernel/hooks";
import { NO_PLAYER, type ObjectId, type PlayerId } from "../kernel/ids";
import { costIsUnparsed, finalMana, manaComponent, newTotalCost, nonManaComponents } from "./cr100_game_concepts/costs";
import { commanderTax } from "./cr100_game_concepts/player";
import { action, ActionKind, PASS, type Action } from "./cr100_game_concepts/priority";
import { asAction, available as specialAvailable } from "./cr100_game_concepts/special_actions";
import { additionalCosts, alternativeCosts, hasKeyword, hasType, isLand, type Characteristics } from "./cr200_parts_of_a_card/characteristics";
import { Act, permitted, prohibited } from "./cr500_turn_structure/restrictions";
import { activatedBy } from "./cr600_spells_and_abilities/activating";
import { CastError } from "./cr600_spells_and_abilities/cast_error";
import { checkPayable, lifeToPayWith } from "./cr600_spells_and_abilities/cost_checks";
import { includesPlayers, targetOptional, targetsAPlayer } from "./cr600_spells_and_abilities/effect_props";
import { characteristicsOf, faceCharacteristics, faceDownCharacteristics } from "./cr600_spells_and_abilities/layers";
import { canProduceFor, paymentContextOf } from "./cr600_spells_and_abilities/mana_host";
import { abilityTargetsAvailable, legalModes, modalEffect } from "./cr600_spells_and_abilities/modes";
import { activationLimitReached, activationRefusal, canPayActivation, manaPayable } from "./cr600_spells_and_abilities/paying";
import {
  abilityIsTargeted,
  auraTargetEffect,
  candidatesFor,
  candidatesForEach,
  distinctTargetsAvailable,
  spellEffects,
  enoughTogether,
  targetBounds,
  targetedNodes,
  slotLikened,
  slotNaming,
  targetingEffects,
} from "./cr600_spells_and_abilities/targeting";
import { applyCostChanges, asItWouldBeCast, castPriceTurnsOnTargets, cheapestModeCost, payableAlternatives, recordedPayments } from "./cr600_spells_and_abilities/total_cost";
import { castableFaceIndices, playableLandFaceIndices } from "./cr700_additional_rules/faces";
import { emergeDiscount } from "./cr700_additional_rules/paid_costs";
import { flag, ir, num, str } from "./ir_read";
import { cardsNamedByPermissions, FREE_CAST, mayPlayAnotherLand, permissionsToPlay, PRICED_CAST, priceFor, pricedPermissions } from "./play_permissions";
import { costKey, fromIR, isEmpty, manaValue, ofAnyType, plus, type ManaCost } from "./mana/cost";
import { findPayment } from "./mana/payment";
import { commanderIdentity } from "./zones";

const ACTIVATED: number = ir("AbilityKind.ACTIVATED");

/** CR 307.1: your main phase, stack empty (and you have priority). */
export function hasSorcerySpeed(game: Game, playerId: PlayerId): boolean {
  return (
    game.activePlayer === playerId &&
    (game.phase === Phase.PRECOMBAT_MAIN || game.phase === Phase.POSTCOMBAT_MAIN) &&
    game.stack.length === 0
  );
}

/** Every action this player could take, passing first. */
export function legalActions(game: Game, playerId: PlayerId): Action[] {
  const sorcerySpeed = hasSorcerySpeed(game, playerId);
  return [
    PASS,
    ...landPlays(game, playerId, sorcerySpeed),
    ...castable(game, playerId, sorcerySpeed),
    ...activatable(game, playerId, sorcerySpeed),
    // CR 116: special actions, in every window a player gets priority.
    ...specialAvailable(game, playerId).map(asAction),
  ];
}

// -- lands (CR 305.1, 116.2a) ------------------------------------------------------

function landPlays(game: Game, playerId: PlayerId, sorcerySpeed: boolean): Action[] {
  const p = player(game, playerId);
  if (!sorcerySpeed) return [];
  // CR 305.2, 505.6b: one land per turn unless an effect allows more.
  if (!mayPlayAnotherLand(game, playerId)) return [];
  if (prohibited(game, Act.PLAY_LAND, { player: playerId }) !== null) return [];
  const out: Action[] = [];
  for (const id of [...p.hand, ...cardsNamedByPermissions(game, Act.PLAY_LAND, playerId)]) {
    const obj = game.objects.get(id)!;
    if (prohibited(game, Act.PLAY_LAND, { obj, player: playerId }) !== null) continue;
    // CR 712.12: an MDFC with a land face is a land drop for that face.
    for (const faceIndex of playableLandFaceIndices(game, obj)) {
      // CR 305.1: from the hand, or from where an effect says it may be played.
      const allowed = obj.zone === Zone.HAND || permissionsToPlay(game, Act.PLAY_LAND, obj, playerId, faceCharacteristics(game, obj, faceIndex)).length > 0;
      if (allowed) out.push(action(ActionKind.PLAY_LAND, { source: id, faceIndex }));
    }
  }
  return out;
}

// -- casting (CR 601.3) ------------------------------------------------------------

function castable(game: Game, playerId: PlayerId, sorcerySpeed: boolean): Action[] {
  const out: Action[] = [];
  const p = player(game, playerId);
  const sources: [ObjectId, Zone][] = [
    ...p.hand.map((id): [ObjectId, Zone] => [id, Zone.HAND]),
    // CR 903.8: a commander its owner may cast from the command zone; nothing else there.
    ...game.command
      .filter((id) => game.objects.get(id)!.owner === playerId && game.objects.get(id)!.isCommander)
      .map((id): [ObjectId, Zone] => [id, Zone.COMMAND]),
    ...p.graveyard.map((id): [ObjectId, Zone] => [id, Zone.GRAVEYARD]),
    ...game.exile.filter((id) => game.objects.get(id)!.owner === playerId).map((id): [ObjectId, Zone] => [id, Zone.EXILE]),
  ];
  // CR 601.3: and whatever an effect says may be cast from where it is.
  const listed = new Set(sources.map(([id]) => id));
  for (const id of cardsNamedByPermissions(game, Act.CAST_SPELL, playerId)) {
    if (!listed.has(id)) sources.push([id, game.objects.get(id)!.zone]);
  }
  for (const [id, zone] of sources) {
    const obj = game.objects.get(id);
    if (obj === undefined) continue;
    let castableAnyway = zone === Zone.HAND || zone === Zone.COMMAND;
    // CR 601.3, 601.4.
    if (prohibited(game, Act.CAST_SPELL, { obj, player: playerId }) !== null) continue;
    for (const faceIndex of castableFaceIndices(game, obj)) {
      // CR 715.3d: the permission covers one face.
      if (obj.playableFromHereBy !== NO_PLAYER && faceIndex !== obj.playableFace) continue;
      const chars = asItWouldBeCast(game, obj, faceCharacteristics(game, obj, faceIndex)); // CR 601.2a-b
      if (isLand(chars)) continue;
      // CR 307.5: "Cast this spell only during the declare attackers step" (Tears of Rage).
      if (hasPlaceholder(game, obj, "cast-only-during-declare-attackers") && game.step !== Step.DECLARE_ATTACKERS) continue;
      if (!castRestrictionsAllow(game, obj, playerId)) continue; // CR 601.3: "cast this spell only ..."
      if (castForbiddenByChosenName(game, obj, playerId, chars.name)) continue; // Meddling Mage (CR 601.3, 601.3e: this face's name)
      if (spellLimitReached(game, playerId)) continue; // Arcane Laboratory (CR 101.2, 601.3)
      // CR 601.3: an effect's permission, for its price or for none (CR 118.9a).
      let permissions = permissionsToPlay(game, Act.CAST_SPELL, obj, playerId, chars);
      let mayCastFromHere =
        zone === Zone.HAND || zone === Zone.COMMAND || (obj.playableFromHereBy === playerId && game.turn >= obj.playableFromTurn);
      if (spellTiming(chars) === Timing.SORCERY && !sorcerySpeed) {
        if (permitted(game, Act.CAST_AS_THOUGH_FLASH, { obj, player: playerId }) === null) {
          // CR 113.6; or "if you cast a spell this way, you may cast it as though it had flash" (Elsha).
          permissions = permissions.filter((p) => flag(p.as_flash));
          if (permissions.length === 0) continue;
          mayCastFromHere = false;
        }
      }
      if (!targetsAvailable(game, obj, playerId)) continue;
      const priced = pricedPermissions(permissions);
      const paying = permissions.filter((p) => !flag(p.without_paying) && p.cost == null);
      if (paying.length > 0) mayCastFromHere = castableAnyway = true;
      const anyMana = zone !== Zone.HAND && zone !== Zone.COMMAND && flag(paying[0]?.any_mana);
      if (hasKeyword(chars, "Aftermath")) mayCastFromHere = zone === Zone.GRAVEYARD; // CR 702.127a
      const offers: { alternativeCost: number; manaIs: ManaIs }[] = [];
      if (mayCastFromHere && chars.hasManaCost) offers.push({ alternativeCost: -1, manaIs: anyMana ? "any type" : "as printed" });
      if (permissions.some((p) => flag(p.without_paying))) offers.push({ alternativeCost: FREE_CAST, manaIs: "not paid" });
      priced.forEach((permission, i) => {
        const price = priceFor(permission.cost!, chars);
        if (price.pays_mana_cost && !chars.hasManaCost) return; // CR 118.6
        if (!affordableAlternative(game, playerId, price, obj, zone, chars)) return;
        out.push(action(ActionKind.CAST_SPELL, { source: id, faceIndex, alternativeCost: PRICED_CAST + i }));
      });
      const costsMore = zone !== Zone.HAND && zone !== Zone.COMMAND ? num(paying[0]?.cost_change) : 0;
      for (const { alternativeCost, manaIs } of offers) {
        if (!withCostChange(obj, manaIs === "not paid" ? 0 : costsMore, () => affordable(game, playerId, obj, zone, chars, [], manaIs))) continue;
        out.push(action(ActionKind.CAST_SPELL, { source: id, faceIndex, alternativeCost }));
        // CR 601.2b, 118.8a: announcing an optional additional cost is another way to cast it.
        for (let announced of optionalCostChoices(chars)) {
          while (affordable(game, playerId, obj, zone, chars, announced, manaIs) && targetsAvailableKicked(game, obj, playerId, recordedPayments(chars, announced))) {
            out.push(action(ActionKind.CAST_SPELL, { source: id, faceIndex, alternativeCost, additionalCosts: announced }));
            if (!repeatableAlone(chars, announced)) break;
            announced = [...announced, announced[0]!];
          }
        }
      }
    }
    // CR 113.6, 118.9: each alternative cost is a separate option.
    const chars = asItWouldBeCast(game, obj, characteristicsOf(game, obj));
    if (isLand(chars)) continue;
    if (castForbiddenByChosenName(game, obj, playerId, chars.name)) continue; // Meddling Mage, alternative costs too
    (alternativeCosts(chars) as AlternativeCost[]).forEach((alternative, index) => {
      const from = alternative.from_zone == null ? null : num(alternative.from_zone);
      if (from !== null && from !== zone) return;
      if (from === null && !castableAnyway) return; // CR 118.9: evoke, overload, wherever it may be cast from
      if (!alternativeAvailableNow(game, playerId, alternative, obj, chars, sorcerySpeed)) return;
      if (!affordableAlternative(game, playerId, alternative, obj, zone)) return;
      if (!targetsAvailableCastAs(game, obj, playerId, alternative)) return;
      out.push(action(ActionKind.CAST_SPELL, { source: id, alternativeCost: index }));
    });
  }
  return out;
}

/** "Spells you cast this way cost {2} less": what `asked` says of the card with that change (CR 601.2f). */
function withCostChange(obj: GameObject, change: number, asked: () => boolean): boolean {
  if (change === 0) return asked();
  const before = obj.costsMore;
  obj.costsMore = change;
  try {
    return asked();
  } finally {
    obj.costsMore = before;
  }
}

/** CR 601.2c, 702.33g: with these optional costs paid, the spell may need targets it otherwise hasn't got. */
function targetsAvailableKicked(game: Game, obj: GameObject, playerId: PlayerId, payments: number[]): boolean {
  const before = obj.additionalCostsPaid;
  obj.additionalCostsPaid = payments;
  try {
    return targetsAvailable(game, obj, playerId);
  } finally {
    obj.additionalCostsPaid = before;
  }
}

/** CR 601.2c as this alternative cost makes the spell: bestowed, it needs a creature (CR 702.103b). */
function targetsAvailableCastAs(game: Game, obj: GameObject, playerId: PlayerId, alternative: AlternativeCost): boolean {
  if (str(alternative.keyword).toLowerCase() === "overload") return true; // CR 702.96b: "each", so no targets
  const before = obj.alternativeCostPaid;
  obj.alternativeCostPaid = str(alternative.keyword); // CR 702.113b: awaken's target only for its cost
  try {
    if (!targetsAvailable(game, obj, playerId)) return false;
  } finally {
    obj.alternativeCostPaid = before;
  }
  if (str(alternative.keyword).toLowerCase() !== "bestow") return true;
  const enchantCreature = {
    $: "Effect" as const, kind: ir("EffectKind.NOTHING"), is_targeted: true,
    targets: { $: "ObjectFilter" as const, types_all: ir("CardType.CREATURE") },
  };
  return candidatesFor(game, obj, enchantCreature, playerId).length > 0;
}

/** Whether this alternative cost may be chosen now: its condition and window (CR 601.2b, 307.1, 702.190a). */
function alternativeAvailableNow(
  game: Game,
  playerId: PlayerId,
  alternative: AlternativeCost,
  obj: GameObject,
  charsIn: Characteristics,
  sorcerySpeed: boolean,
): boolean {
  if (alternative.condition != null && !matchHooks().holds(game, alternative.condition, { source: obj.id, controller: playerId })) return false;
  // Miracle: only while its trigger resolves (rules/dummies.ts).
  if (str(alternative.keyword) === "Miracle") return miracleOpenFor(obj);
  if (miracleOpenFor(obj)) return false;
  // CR 702.143a: for its foretell cost only from exile, once foretold (special_actions.ts).
  const keyword = str(alternative.keyword).toLowerCase();
  if (keyword === "foretell") return false;
  // CR 702.35a: for its madness cost only as its madness trigger resolves (paid_costs.ts).
  if (keyword === "madness") return false;
  // CR 702.187b: "as long as you discarded this card this turn".
  if (keyword === "mayhem" && obj.discardedOnTurn !== game.turn) return false;
  // "As though it had flash if you pay {2} more": at sorcery speed it's cast for its mana cost.
  if (sorcerySpeed && flag(alternative.instant_speed) && flag(alternative.pays_mana_cost)) return false;
  if (sorcerySpeed || flag(alternative.instant_speed)) return true;
  let chars = charsIn;
  // CR 708.4: cast face down, it is judged as the 2/2 it will be.
  if (["Morph", "Megamorph", "Disguise"].includes(str(alternative.keyword))) chars = faceDownCharacteristics(obj);
  if (spellTiming(chars) !== Timing.SORCERY) return true;
  return permitted(game, Act.CAST_AS_THOUGH_FLASH, { obj, player: playerId }) !== null;
}

/** Whether an alternative cost could plausibly be paid (mana exact, the rest by the dry run). */
function affordableAlternative(
  game: Game,
  playerId: PlayerId,
  alternative: AlternativeCost,
  obj: GameObject,
  zone: Zone,
  asCast: Characteristics | null = null,
): boolean {
  if (costIsUnparsed(alternative.cost)) return false;
  for (const component of nonManaComponents(alternative.cost)) {
    try {
      checkPayable(game, playerId, component, obj, { spell: obj });
    } catch (e) {
      if (e instanceof CastError) return false;
      throw e;
    }
  }
  const p = player(game, playerId);
  let cost = manaComponent(alternative.cost);
  if (flag(alternative.pays_mana_cost)) {
    const chars = asCast ?? characteristicsOf(game, obj); // CR 702.133a
    if (!chars.hasManaCost) return false;
    cost = plus(fromIR(chars.manaCost), cost);
  }
  // CR 903.8 with 118.9d: the tax is an increase, charged on an alternative cost too.
  // CR 118.9d: increases and reductions apply to an alternative cost too. A
  // face-down spell isn't what the card is (CR 708.4): left out here.
  const faceDown = ["Morph", "Megamorph", "Disguise"].includes(str(alternative.keyword));
  return (faceDown ? [obj] : withEachTarget(game, obj, playerId)).some((spell) => {
    const total = newTotalCost({
      base: cost,
      increase: zone === Zone.COMMAND && obj.isCommander ? commanderTax(p, commanderIdentity(game, obj.id)) : 0,
      reduction: emergeDiscount(game, playerId, alternative), // CR 702.119a
    });
    if (!faceDown) applyCostChanges(game, spell, playerId, total);
    const mana = finalMana(total);
    if (findPayment(p.manaPool, mana, { lifeAvailable: lifeToPayWith(game, playerId, "cost"), context: paymentContextOf(game, playerId, { spell: obj }) }) !== null) return true;
    return canProduceFor(game, playerId, mana, { spell: obj });
  });
}

/** CR 307.1: instants and flash can be cast any time (granted timing is asked separately). */
function spellTiming(chars: Characteristics): number {
  if (hasType(chars, CardType.INSTANT) || hasKeyword(chars, "Flash")) return Timing.INSTANT;
  return Timing.SORCERY;
}

/** CR 702.62a, 702.62c: "if you could begin to cast this card by putting it onto the stack from your hand". */
export function couldBeginToCast(game: Game, playerId: PlayerId, obj: GameObject): boolean {
  if (prohibited(game, Act.CAST_SPELL, { obj, player: playerId }) !== null) return false;
  if (!castRestrictionsAllow(game, obj, playerId) || spellLimitReached(game, playerId)) return false;
  const chars = asItWouldBeCast(game, obj, characteristicsOf(game, obj));
  if (isLand(chars)) return false;
  if (spellTiming(chars) !== Timing.SORCERY || hasSorcerySpeed(game, playerId)) return true;
  return permitted(game, Act.CAST_AS_THOUGH_FLASH, { obj, player: playerId }) !== null;
}

/** Whether a player could plausibly pay a bare mana cost (special actions: no cost changes). */
export function canAfford(game: Game, playerId: PlayerId, cost: ManaCost | null, named: readonly string[] = []): boolean {
  const p = player(game, playerId);
  if (cost === null || manaValue(cost) === 0) return true;
  if (findPayment(p.manaPool, cost, { lifeAvailable: lifeToPayWith(game, playerId, "cost"), context: paymentContextOf(game, playerId, { named }) }) !== null) return true;
  return canProduceFor(game, playerId, cost, { named });
}

/** Each optional additional cost alone, then all of them together. */
function optionalCostChoices(chars: Characteristics): number[][] {
  const indices: number[] = [];
  (additionalCosts(chars) as { optional?: boolean; cost: never }[]).forEach((a, i) => {
    if (flag(a.optional) && !costIsUnparsed(a.cost)) indices.push(i);
  });
  const choices = indices.map((i) => [i]);
  if (indices.length > 1) choices.push(indices);
  return choices;
}

const MOST_REPEATS = 10;
const PAID_ANY_NUMBER_OF_TIMES = new Set(["replicate", "multikicker", "squad"]);

function repeatableAlone(chars: Characteristics, announced: readonly number[]): boolean {
  if (announced.length === 0 || new Set(announced).size !== 1 || announced.length >= MOST_REPEATS) return false;
  const additional = (additionalCosts(chars) as { keyword?: string }[])[announced[0]!];
  return PAID_ANY_NUMBER_OF_TIMES.has(str(additional?.keyword).toLowerCase());
}

/** How the mana cost is paid: with the mana it asks for, with any (CR 609.4b), or not at all (CR 118.9). */
type ManaIs = "as printed" | "any type" | "not paid";

/** Whether the player could pay for this spell: mana solved exactly by the planner, the rest estimated. */
function affordable(
  game: Game,
  playerId: PlayerId,
  obj: GameObject,
  zone: Zone,
  charsIn: Characteristics | null = null,
  optional: readonly number[] = [],
  manaIs: ManaIs = "as printed",
): boolean {
  const p = player(game, playerId);
  const chars = charsIn ?? characteristicsOf(game, obj);
  // CR 118.5: "without paying its mana cost" (a plotted card) skips only the mana cost.
  let cost: ManaCost = obj.castWithoutPaying || manaIs === "not paid" ? fromIR(null) : fromIR(chars.manaCost);
  const cheapest = cheapestModeCost(game, obj, playerId); // CR 702.172a
  if (cheapest !== null) cost = plus(cost, manaComponent(cheapest));
  // CR 601.2h: a mandatory additional cost is paid with the rest; one written
  // as a choice makes a total for each alternative (CR 601.2b).
  let totals = [cost];
  const additional = additionalCosts(chars) as { optional?: boolean; cost: never }[];
  for (let index = 0; index < additional.length; index += 1) {
    const a = additional[index]!;
    const times = flag(a.optional) ? optional.filter((i) => i === index).length : 1;
    if (!times) continue;
    const mana = payableAlternatives(game, playerId, a.cost, obj).map(manaComponent);
    if (mana.length === 0) return false;
    for (let i = 0; i < times; i += 1) totals = totals.flatMap((t) => mana.map((m) => (isEmpty(m) ? t : plus(t, m))));
    // The same total twice is one question.
    totals = [...new Map(totals.map((t) => [costKey(t), t])).values()];
  }
  const tax = zone === Zone.COMMAND && obj.isCommander ? commanderTax(p, commanderIdentity(game, obj.id)) : 0;
  return withEachTarget(game, obj, playerId).some((spell) => totals.some((each) => {
    const changed = newTotalCost({ base: each, increase: tax });
    applyCostChanges(game, spell, playerId, changed);
    const total = finalMana(changed);
    return manaPayable(game, playerId, manaIs === "any type" ? ofAnyType(total) : total, obj); // CR 609.4b
  }));
}

/**
 * The card as the spell it would be with each target it could have, when what
 * it costs turns on that ("costs {3} less to cast if it targets a tapped
 * creature"): they are chosen before the cost is worked out (CR 601.2c, f).
 * Otherwise, and when it may have none, the card as it is.
 */
function withEachTarget(game: Game, obj: GameObject, playerId: PlayerId): GameObject[] {
  if (!castPriceTurnsOnTargets(game, obj)) return [obj];
  const effects = spellEffects(game, obj);
  const nodes = modalEffect(effects) === null ? targetingEffects(game, obj) : targetedNodes(effects, [], { game, controller: playerId, source: obj });
  const each = [...new Set(candidatesForEach(game, obj, nodes, playerId).flat())];
  const spells = each.map((id) => ({ ...obj, targets: [[id]] }));
  return spells.length === 0 || nodes.every(targetOptional) ? [obj, ...spells] : spells;
}

/** CR 601.2c: a spell needing a target needs a legal one; a charm needs one legal mode (CR 700.2a). */
function targetsAvailable(game: Game, obj: GameObject, playerId: PlayerId): boolean {
  const effects = spellEffects(game, obj);
  const modal = modalEffect(effects);
  let nodes;
  if (modal === null) {
    nodes = targetingEffects(game, obj);
  } else {
    if (legalModes(game, obj, modal, playerId).length === 0) return false; // CR 700.2b
    nodes = targetedNodes(effects, [], { game, controller: playerId, source: obj });
    const enchant = auraTargetEffect(characteristicsOf(game, obj));
    if (enchant !== null) nodes.unshift(enchant);
  }
  // "Target creature that player controls", after a target that says who: somebody must have one.
  const dependent = nodes.map((node, slot) => (slotNaming(nodes, slot) >= 0 || slotLikened(nodes, slot) >= 0) && !targetOptional(node));
  if (dependent.includes(true) && candidatesForEach(game, obj, nodes, playerId).some((ids, slot) => dependent[slot] && ids.length === 0)) return false;
  for (const [slot, node] of nodes.entries()) {
    if (targetsAPlayer(node) || targetOptional(node) || includesPlayers(node.targets) || dependent[slot]) continue; // CR 115.4
    const [fewest] = targetBounds(game, node, playerId, 0, obj.id);
    const found = matchHooks().find(game, node.targets!, { source: obj.id, controller: playerId });
    if (!enoughTogether(game, node, found.map((o) => o.id), Math.max(1, fewest))) return false;
  }
  if (nodes.some((n) => flag(n.distinct_from_earlier_targets))) {
    return distinctTargetsAvailable(nodes, nodes.map((n) => candidatesFor(game, obj, n, playerId)));
  }
  return true;
}

// -- activated abilities (CR 602.5) ------------------------------------------------

/** Permanents, hand, owned command-zone cards and graveyard, each by id (CR 113.6, 602.2, 108.4a). */
function activationSources(game: Game, playerId: PlayerId): GameObject[] {
  const byId = (a: GameObject, b: GameObject) => a.id - b.id;
  const objs = (ids: readonly ObjectId[]) => ids.map((id) => game.objects.get(id)!);
  const p = player(game, playerId);
  return [
    ...[...permanents(game, playerId)].sort(byId),
    // CR 602.2: and another's permanent with an ability that says so ("any player may activate this ability").
    ...[...permanents(game)].filter((o) => o.controller !== playerId && (characteristicsOf(game, o).abilities as readonly Ability[]).some((a) => str(a.activators) !== "")).sort(byId),
    ...objs(p.hand).sort(byId),
    ...objs(game.command).filter((o) => o.owner === playerId).sort(byId),
    ...objs(p.graveyard).sort(byId),
  ];
}

function activatable(game: Game, playerId: PlayerId, sorcerySpeed: boolean): Action[] {
  const out: Action[] = [];
  for (const obj of activationSources(game, playerId)) {
    (characteristicsOf(game, obj).abilities as readonly Ability[]).forEach((ability, index) => {
      if (num(ability.kind) !== ACTIVATED || flag(ability.unparsed)) return;
      if (activationRefusal(game, playerId, obj, ability) !== null) return;
      if (num(ability.timing, Timing.INSTANT) === Timing.SORCERY && !sorcerySpeed) return;
      // CR 209.2, 606.3: loyalty abilities are sorcery-speed.
      if (flag(ability.is_loyalty_ability) && !sorcerySpeed) return;
      if (activationLimitReached(game, obj, ability, index)) return;
      if (activationForbiddenByChosenName(game, obj, flag(ability.is_mana_ability))) return; // Pithing Needle (CR 602.5)
      if (!activatedBy(obj, ability, playerId, () => canPayActivation(game, obj, ability))) return;
      if (abilityIsTargeted(ability) && !abilityTargetsAvailable(game, obj, ability, playerId)) return;
      const act = flag(ability.is_loyalty_ability)
        ? Act.ACTIVATE_LOYALTY_ABILITY
        : flag(ability.is_mana_ability)
          ? Act.ACTIVATE_MANA_ABILITY // CR 605: split second's carve-out
          : Act.ACTIVATE_ABILITY;
      if (prohibited(game, act, { obj, player: playerId }) !== null) return;
      const kind = flag(ability.is_mana_ability) ? ActionKind.ACTIVATE_MANA_ABILITY : ActionKind.ACTIVATE_ABILITY;
      out.push(action(kind, { source: obj.id, abilityIndex: index }));
    });
  }
  return out;
}

