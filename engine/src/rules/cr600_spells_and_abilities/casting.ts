/**
 * Casting spells, activating abilities and playing lands (CR 601, 602, 305).
 * Ported from mtgfish/rules/cr600_spells_and_abilities/cr601_casting.py
 * (play_land, cast_spell, activate_ability, announced_x, _activate). The
 * rest of that file lives beside this one by topic: targeting.ts, modes.ts,
 * total_cost.ts, cost_checks.ts, paying.ts.
 *
 * A cast or activation that can't be completed throws CastError, having
 * been rewound (CR 601.2h); the priority loop treats it as not having happened.
 */

import type { Ability, Condition } from "../../ir";
import { matchHooks } from "../../kernel/hooks";
import { Zone } from "../../kernel/enums";
import { event, EventKind } from "../../kernel/events";
import { invalidateAllCharacteristics, logRecord, player, type Game } from "../../kernel/game";
import { invalidateCharacteristics, objectText, type GameObject } from "../../kernel/gameobject";
import { NO_OBJECT, type ObjectId, type PlayerId } from "../../kernel/ids";
import type { Action } from "../cr100_game_concepts/priority";
import { asksForX, finalMana, isPayable, requiresTapping } from "../cr100_game_concepts/costs";
import { recordCommanderCast } from "../cr100_game_concepts/player";
import { spentManaDoes } from "../mana_riders";
import { castModeForFace } from "../cr300_card_types/card_types";
import { Act, prohibited } from "../cr500_turn_structure/restrictions";
import { castFaceIndex, entwinedModes, promiseGift, putCastTriggers } from "../cr700_additional_rules/paid_costs";
import { emit } from "../emit";
import { flag, ir, list, num, str } from "../ir_read";
import { commanderIdentity } from "../zones";
import { moveObject } from "../zones";
import { CastError } from "./cast_error";
import { characteristicsOf } from "./layers";
import { chooseModes, modalEffect, noteChosenModes } from "./modes";
import {
  activationLimitReached,
  activationRefusal,
  canPayActivation,
  manaPayable,
  settledX,
  manaCheckpoint,
  pay,
  payActivation,
  recordActivation,
  restoreManaCheckpoint,
} from "./paying";
import { newResolution, resolveManaAbility } from "./resolve";
import { pushAbility } from "./stack";
import {
  abilityIsTargeted,
  announceDivision,
  announceTargets,
  chooseTargets,
  spellEffects,
  targetBounds,
  targetedNodes,
  targetingEffects,
  validateAbilityTargets,
  validateTargets,
} from "./targeting";
import { castPriceTurnsOnTargets, chosenAlternativeCost, computeTotalCost, recordAlternativeCost, recordedPayments } from "./total_cost";
import { priceTurnsOnTargets } from "./activation_costs";
import { targetOptional } from "./effect_props";
import { noteManaAbility, pendingTrigger, resolveManaTriggers } from "./triggers";
import { putStormTriggers, spliceOnto, takeSpellRiders } from "../dummies";
import { FREE_CAST, mayPlayAnotherLand, permissionsFollow, permissionsToPlay, PRICED_CAST, priceFor, pricedPermissions, recordUse } from "../play_permissions";
import type { StandingPermission } from "../cr500_turn_structure/restrictions";
import { faceCharacteristics } from "./layers";
import { asItWouldBeCast, nameOfCost } from "./total_cost";
import { fromIR } from "../mana/cost";
import { activatedBy } from "./activating";
import { payCost } from "./paying";

export { CastError } from "./cast_error";
export { activationManaCost } from "./activation_costs";
export { canPayActivation, payActivation } from "./paying";
export { chooseModes, legalModes, modalEffect } from "./modes";

const ACTIVATED: number = ir("AbilityKind.ACTIVATED");
const nameOf = (game: Game, obj: GameObject): string => objectText(obj, characteristicsOf(game, obj).name);

export interface PlayOptions {
  /** Played with priority, by the rules' or an effect's permission; not as an instruction of something resolving. */
  readonly atPriority?: boolean;
  /** "... and mana of any type can be spent to cast that spell" (CR 609.4b). */
  readonly manaOfAnyType?: boolean;
}

/** The permission this cast uses, if it needs one: from the hand and the command zone only a free cast does. */
function permissionUsed(game: Game, playerId: PlayerId, card: GameObject, act: Action): StandingPermission | null {
  const asCast = () => asItWouldBeCast(game, card, faceCharacteristics(game, card, act.faceIndex));
  if (act.alternativeCost >= PRICED_CAST) {
    return pricedPermissions(permissionsToPlay(game, Act.CAST_SPELL, card, playerId, asCast()))[act.alternativeCost - PRICED_CAST] ?? null;
  }
  const free = act.alternativeCost === FREE_CAST;
  if (!free && (card.zone === Zone.HAND || card.zone === Zone.COMMAND)) return null;
  if (!free && card.playableFromHereBy === playerId) return null;
  const alternative = free ? null : chosenAlternativeCost(game, card, act);
  if (alternative !== null && alternative.from_zone != null) return null; // flashback and its kin allow it themselves
  const usable = permissionsToPlay(game, Act.CAST_SPELL, card, playerId, asCast());
  return usable.find((p) => p.cost == null && flag(p.without_paying) === free) ?? null;
}

/** Play a land (CR 305.1): a special action, no stack, within the land allowance. */
export function playLand(game: Game, playerId: PlayerId, act: Action, options: PlayOptions = {}): boolean {
  const p = player(game, playerId);
  const obj = game.objects.get(act.source);
  if (obj === undefined) throw new CastError("no such card");
  if (!mayPlayAnotherLand(game, p.id)) throw new CastError("land drop already used this turn");
  // CR 101.2: "players can't play lands" stops this as well as the land drop offered.
  if (prohibited(game, Act.PLAY_LAND, { obj, player: playerId }) !== null) throw new CastError("an effect prohibits playing that land");
  const playedFrom = obj.zone; // "play a land from exile" (CR 305.1) asks where it was played from
  const permission = options.atPriority && obj.zone !== Zone.HAND ? permissionsToPlay(game, Act.PLAY_LAND, obj, playerId, faceCharacteristics(game, obj, act.faceIndex))[0] ?? null : null;
  const permanent = moveObject(game, obj, Zone.BATTLEFIELD, { toPlayer: playerId });
  recordUse(game, permission);
  if (permanent.zone !== Zone.BATTLEFIELD) {
    // Lotus Vale unpaid: played (the land play is used, CR 305.2) but put into the graveyard instead (CR 614.1a).
    p.landsPlayed += 1;
    logRecord(game, `${p.name} plays ${nameOf(game, permanent)}; it goes to the graveyard instead`, { kind: "land", player: playerId });
    return true;
  }
  permanent.controller = playerId;
  permanent.faceIndex = act.faceIndex; // CR 712.12: an MDFC played as a land, face chosen
  invalidateAllCharacteristics(game);
  p.landsPlayed += 1;
  logRecord(game, `${p.name} plays ${nameOf(game, permanent)}`, { kind: "land", player: playerId });
  emit(game, event(EventKind.LAND_PLAYED, { objectId: permanent.id, player: playerId, fromZone: playedFrom }));
  return true;
}

/** Keywords whose alternative cost casts the card face down (CR 702.36a, 702.37a, 702.168a). */
const FACE_DOWN_CAST_KEYWORDS = new Set(["Morph", "Megamorph", "Disguise"]);

function isFaceDownCast(game: Game, spell: GameObject, act: Action): boolean {
  if (act.alternativeCost < 0) return false;
  const alternative = chosenAlternativeCost(game, spell, act);
  return alternative !== null && FACE_DOWN_CAST_KEYWORDS.has(str(alternative.keyword));
}

/** Cast a spell, following CR 601.2. Returns the spell on the stack. */
export function castSpell(game: Game, playerId: PlayerId, act: Action, options: PlayOptions = {}): GameObject {
  const cardObject = game.objects.get(act.source);
  if (cardObject === undefined) throw new CastError("no such card");
  const originZone = cardObject.zone;
  const fromCommandZone = originZone === Zone.COMMAND;
  // CR 601.3: Silence stops a cascade or a cast by another spell too.
  if (prohibited(game, Act.CAST_SPELL, { obj: cardObject, player: playerId }) !== null) {
    throw new CastError("an effect prohibits casting that spell");
  }
  // CR 601.2b: an alternative cost from a granted ability is read before CR 400.7 separates them.
  const permission = options.atPriority ? permissionUsed(game, playerId, cardObject, act) : null;
  if (act.alternativeCost >= PRICED_CAST && permission === null) throw new CastError("nothing lets that spell be cast that way");
  const price = permission?.cost != null
    ? priceFor(permission.cost, asItWouldBeCast(game, cardObject, faceCharacteristics(game, cardObject, act.faceIndex)))
    : null;
  const offered = price ?? chosenAlternativeCost(game, cardObject, act);
  // CR 601.2a: to the stack, where it becomes a spell.
  const spell = moveObject(game, cardObject, Zone.STACK, { toPlayer: playerId });
  spell.controller = playerId;
  spell.baseController = playerId; // CR 112.2, 110.2b: and of the permanent it becomes, whoever owns the card
  spell.castFrom = originZone;
  spell.wasCast = true; // CR 601.2, 707.10
  spell.castBy = playerId;
  spell.alternativeCostOffered = offered;
  const chosenAlternative = offered ?? chosenAlternativeCost(game, cardObject, act);
  if (chosenAlternative !== null && str(chosenAlternative.keyword).toLowerCase() === "bestow") {
    spell.bestowed = true; // CR 702.103b
    invalidateAllCharacteristics(game);
  }
  spell.castWithoutPaying = cardObject.castWithoutPaying; // CR 118.5
  spell.manaOfAnyType = flag(permission?.any_mana) || options.manaOfAnyType === true;
  spell.exiledInsteadOfGraveyard = flag(permission?.exile_after);
  spell.costsMore = num(permission?.cost_change);
  spell.entersWithCounter = str(permission?.enters_with);
  spell.entersTapped = flag(permission?.enters_tapped);
  const preparedBy = cardObject.prepareCopyOf; // CR 722.3c
  spell.faceIndex = castFaceIndex(spell, offered, act.faceIndex); // CR 702.162a, 712.8c
  spell.castMode = castModeForFace(spell, act.faceIndex); // CR 715.3, 718.3, 720.3
  invalidateCharacteristics(spell);
  invalidateAllCharacteristics(game);
  // "The next spell you cast this turn has ..." (rules/dummies.ts): from now, before its cost.
  const riders = takeSpellRiders(game, playerId, spell);
  // Splice onto Arcane (rules/dummies.ts): the added text is the spell's before targets; its costs after the spell's own.
  const spliced = spliceOnto(game, playerId, spell, fromIR(characteristicsOf(game, spell).manaCost));
  // CR 702.36a, 708.2: a morph spell is face down from the moment it is on the stack.
  if (isFaceDownCast(game, spell, act)) {
    spell.faceDown = true;
    spell.faceDownBy = str(chosenAlternativeCost(game, spell, act)!.keyword); // CR 702.168a
    invalidateCharacteristics(spell);
    invalidateAllCharacteristics(game);
  }

  // CR 601.2h: an incomplete cast is rewound, mana abilities included.
  const checkpoint = manaCheckpoint(game, playerId);
  try {
    // CR 601.2b: optional additional costs (one entry per payment), gift, modes, X.
    spell.additionalCostsPaid = recordedPayments(characteristicsOf(game, spell), act.additionalCosts);
    promiseGift(game, spell, playerId); // CR 702.174a
    const entwined = entwinedModes(game, spell, modalEffect(spellEffects(game, spell))); // CR 702.42a
    spell.chosenModes = entwined.length > 0
      ? entwined
      : chooseModes(game, spell, spellEffects(game, spell), playerId, { announced: act.modeChoices });
    // CR 107.3b: without paying the mana cost, the only choice for its X is 0.
    const announced = act.alternativeCost === FREE_CAST || (price !== null && !flag(price.pays_mana_cost) && !asksForX(price.cost)) ? { ...act, xValue: 0 } : act;
    spell.xValue = announced.xValue;
    if (spell.xValue > 0) invalidateAllCharacteristics(game); // its mana value counts it (CR 202.3e)
    // CR 601.2b-c: which cost was chosen comes first; some targets are there only for it (CR 702.113b).
    spell.alternativeCostPaid = nameOfCost(chosenAlternativeCost(game, spell, act));
    // CR 601.2c-d: targets, chosen now if the action didn't bring them.
    const within = castPriceTurnsOnTargets(game, spell) ? (id: number) => payableFor(game, spell, playerId, announced, fromCommandZone, id) : undefined;
    const chosen = act.targets.length > 0 ? act.targets : chooseTargets(game, spell, targetingEffects(game, spell), playerId, within);
    validateTargets(game, spell, chosen);
    spell.targets = chosen.map((g) => g.slice());
    // CR 601.2d: the division of anything divided among those targets, announced now.
    spell.dividedAmounts = announceDivision(game, spell, targetingEffects(game, spell), spell.targets, playerId);
    announceTargets(game, spell, playerId);
    // CR 601.2f: the total cost, only now.
    const total = computeTotalCost(game, spell, playerId, announced, fromCommandZone);
    if (!isPayable(total)) throw new CastError("this spell has no mana cost, so its cost is unpayable"); // CR 118.6
    pay(game, playerId, total, spell);
    for (const cost of spliced.costs) if (!payCost(game, playerId, cost)) throw new CastError("cannot pay the splice cost");
    recordAlternativeCost(game, spell, act);
  } catch (e) {
    if (!(e instanceof CastError)) throw e;
    restoreManaCheckpoint(game, playerId, checkpoint);
    riders.undo();
    spliced.undo();
    logRecord(game, "Cast rewound; the game state is unchanged", { kind: "rewind" });
    spell.alternativeCostPaid = ""; // it was never cast: flashback doesn't exile it
    const restored = moveObject(game, spell, originZone, { toPlayer: cardObject.owner, toTop: originZone === Zone.LIBRARY });
    permissionsFollow(game, cardObject.id, restored.id);
    throw e;
  }
  recordUse(game, permission);
  noteAsItWasCast(game, spell);

  if (spell.isCommander && fromCommandZone) {
    // CR 903.8: only casts from the command zone increase the tax.
    recordCommanderCast(player(game, playerId), commanderIdentity(game, spell.id));
    emit(game, event(EventKind.COMMANDER_CAST, { objectId: spell.id, player: playerId }));
  }
  if (preparedBy !== NO_OBJECT) game.preparedPermanents.delete(preparedBy); // CR 722.3b
  spentManaDoes(game, spell);
  logRecord(game, `${player(game, playerId).name} casts ${nameOf(game, spell)}`, { kind: "cast", player: playerId });
  game.spellsCastThisTurn += 1; // CR 731.2
  player(game, playerId).spellsCast += 1;
  const { name } = characteristicsOf(game, spell);
  if (name !== "") player(game, playerId).namesCast.set(name, (player(game, playerId).namesCast.get(name) ?? 0) + 1); // CR 708.2a: none face down
  // CR 601.2i: only now do cast triggers fire.
  emit(game, event(EventKind.CAST_SPELL, { objectId: spell.id, player: playerId }));
  putCastTriggers(game, spell); // CR 702.56a, 702.78a
  for (const rider of riders.taken) if (rider.rider === "cascade") putRiderCascade(game, spell);
  putStormTriggers(game, spell); // keyword-storm (rules/dummies.ts)
  return spell;
}

const AS_IT_WAS_CAST: number = ir("ConditionKind.AS_IT_WAS_CAST");

/** Answer now what the spell, or the permanent it becomes, asks "as you cast this spell" (CR 601.2i, 608.2h). */
function noteAsItWasCast(game: Game, spell: GameObject): void {
  const asked = new Map<string, boolean>();
  const look = (node: unknown): void => {
    if (node === null || typeof node !== "object") return;
    const condition = node as Condition;
    if (condition.$ === "Condition" && num(condition.kind) === AS_IT_WAS_CAST) {
      const holds = list(condition.operands).every((each) => matchHooks().holds(game, each, { source: spell.id, controller: spell.controller }));
      asked.set(JSON.stringify(condition.operands), holds);
      return;
    }
    Object.values(node).forEach(look);
  };
  list(characteristicsOf(game, spell).abilities).forEach(look);
  if (asked.size > 0) spell.asItWasCast = asked;
}

/** CR 702.85a: a cascade a rider gave the spell triggers as it is cast. */
function putRiderCascade(game: Game, spell: GameObject): void {
  const ability: Ability = {
    $: "Ability",
    kind: ir("AbilityKind.TRIGGERED") as never,
    trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.CAST_SPELL] }, functions_in: { $set: [Zone.STACK] }, text: "when you cast this spell" },
    effects: [{ $: "Effect", kind: ir("EffectKind.CASCADE") as never, text: "cascade" }],
    keyword: "Cascade",
    text: "Cascade",
  } as unknown as Ability;
  game.pendingTriggers.push(pendingTrigger(spell.id, ability, event(EventKind.CAST_SPELL, { objectId: spell.id, player: spell.controller }), spell.controller));
}

/** Whether this spell could be paid for with that target (CR 601.2c, 601.2f), when its price turns on it. */
function payableFor(game: Game, spell: GameObject, playerId: PlayerId, act: Action, fromCommandZone: boolean, target: number): boolean {
  const before = spell.targets;
  spell.targets = [[target]];
  try {
    const total = computeTotalCost(game, spell, playerId, act, fromCommandZone);
    return isPayable(total) && manaPayable(game, playerId, finalMana(total), spell);
  } finally {
    spell.targets = before;
  }
}

/** Activate an ability (CR 602.2); a mana ability resolves at once (CR 605.3). */
export function activateAbility(game: Game, playerId: PlayerId, act: Action): GameObject | null {
  const source = game.objects.get(act.source);
  if (source === undefined) throw new CastError("no such permanent");
  const ability = (characteristicsOf(game, source).abilities as readonly Ability[])[act.abilityIndex];
  if (ability === undefined) throw new CastError("no such ability");
  if (flag(ability.unparsed)) throw new CastError("ability could not be understood");
  const refusal = activationRefusal(game, playerId, source, ability);
  if (refusal !== null) throw new CastError(refusal);
  if (activationLimitReached(game, source, ability, act.abilityIndex)) {
    throw new CastError("that ability has already been activated as often as it may be");
  }
  // CR 107.3a, 601.2b: X is announced first; with no X a stray value is ignored.
  return activatedBy(source, ability, playerId, () => {
    const xValue = asksForX(ability.cost) ? settledX(game, source, ability, Math.max(0, act.xValue)) : 0;
    return withAnnouncedX(game, source.id, ability, xValue, () => {
      if (!canPayActivation(game, source, ability, xValue)) throw new CastError("cannot pay the activation cost");
      return activate(game, playerId, act, source, ability, xValue);
    });
  });
}

/**
 * CR 107.3a, 107.3k: while an ability with X in its activation cost is
 * activated or resolves, X is the announced value, not the source's own.
 */
export function withAnnouncedX<T>(game: Game, sourceId: ObjectId, ability: Ability, xValue: number, body: () => T): T {
  const source = game.objects.get(sourceId);
  if (source === undefined || num(ability.kind) !== ACTIVATED || !asksForX(ability.cost)) return body();
  const was = source.xValue;
  source.xValue = xValue;
  try {
    return body();
  } finally {
    source.xValue = was;
  }
}

function activate(game: Game, playerId: PlayerId, act: Action, source: GameObject, ability: Ability, xValue: number): GameObject | null {
  const effects = list(ability.effects);
  // CR 602.2b, 700.2a: modes first; a modal ability with no legal mode can't be activated.
  const chosenModes = chooseModes(game, source, effects, playerId, { announced: act.modeChoices });
  if (chosenModes.length === 0 && modalEffect(effects) !== null) throw new CastError("no legal mode for this ability");

  let targets: readonly (readonly number[])[] = act.targets;
  if (abilityIsTargeted(ability)) {
    if (targets.length === 0) {
      const nodes = targetedNodes(effects, chosenModes.length > 0 ? chosenModes : null, { game, controller: playerId, source });
      // CR 601.2c before 601.2f: of the targets that make the price, only those it can be paid for.
      const within = priceTurnsOnTargets(game, ability) ? (id: number) => canPayActivation(game, source, ability, xValue, [[id]]) : undefined;
      targets = chooseTargets(game, source, nodes, playerId, within);
      nodes.forEach((node, i) => {
        // CR 601.2c: unless the text's number of targets is 0 ("X targets", X = 0).
        if ((targets[i]?.length ?? 0) === 0 && !targetOptional(node) && targetBounds(game, node, playerId, xValue, source.id)[1] !== 0) throw new CastError("no legal target for this ability");
      });
    }
    validateAbilityTargets(game, source, ability, targets, chosenModes, xValue);
  }
  // CR 602.2b, 601.2d: the division of anything divided, announced with the targets.
  const division = announceDivision(game, source, targetedNodes(effects, chosenModes.length > 0 ? chosenModes : null, { game, controller: playerId, source }), targets, playerId);
  // A fresh record per activation.
  source.costPaidObjects = [];
  payActivation(game, source, ability, xValue, targets);
  recordActivation(game, source, ability, act.abilityIndex, playerId);
  noteChosenModes(game, source.id, effects, chosenModes);

  if (flag(ability.is_mana_ability)) {
    // CR 605.3b: at once; the modes travel on the resolution.
    resolveManaAbility(newResolution(game, source.id, playerId, { chosenModes }), effects, { tapped: requiresTapping(ability.cost) });
    resolveManaTriggers(game); // CR 605.4
    noteManaAbility(game, source, ability, playerId, xValue);
    return null;
  }
  const stackObject = pushAbility(game, source, ability, { targets, xValue, chosenModes });
  stackObject.abilityIndex = act.abilityIndex;
  stackObject.dividedAmounts = division;
  announceTargets(game, stackObject, playerId); // CR 602.2b, 702.21a
  stackObject.costPaidObjects = source.costPaidObjects.slice();
  // CR 602.2b, 601.2i: activated once its costs are paid. The event is about the ability; its source is the event's.
  emit(game, event(EventKind.ABILITY_ACTIVATED, { objectId: stackObject.id, player: playerId, source: source.id }));
  return stackObject;
}
