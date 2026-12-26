/**
 * Special actions (CR 116): taken with priority, never using the stack, so
 * they can't be responded to. Ported from
 * mtgfish/rules/cr100_game_concepts/cr116_special_actions.py. Playing a
 * land is in casting.ts. `available` and `perform` must agree: the
 * enumerator is the legality model.
 */

import { ActValues } from "../../ir";
import type { Ability, AlternativeCost } from "../../ir";
import type { CardDef } from "../../kernel/card";
import { Duration, Zone } from "../../kernel/enums";
import { event, EventKind } from "../../kernel/events";
import { logRecord, player, type Game } from "../../kernel/game";
import { addCounters, objectText, type GameObject } from "../../kernel/gameobject";
import { NO_OBJECT, type ObjectId, type PlayerId } from "../../kernel/ids";
import { alternativeCosts, hasKeyword } from "../cr200_parts_of_a_card/characteristics";
import { bringIntoGame, cannotBringIn, COMPANION_COST } from "../cr400_zones/outside_game";
import { CastError } from "../cr600_spells_and_abilities/cast_error";
import { characteristicsOf, printedCharacteristics } from "../cr600_spells_and_abilities/layers";
import { pay } from "../cr600_spells_and_abilities/paying";
import { cannotTurnFaceUp, manaCostToTurnUp, turnFaceUp as turnUp } from "../cr700_additional_rules/face_down";
import { emit } from "../emit";
import { registerStandingPermission } from "../cr500_turn_structure/restrictions";
import { ir, list, num, numSet, str } from "../ir_read";
import { parseCost, substituteX, variableCount, type ManaCost } from "../mana/cost";
import { canAfford, couldBeginToCast, hasSorcerySpeed } from "../legality";
import { manaComponent, newTotalCost } from "./costs";
import { action, ActionKind, type Action } from "./priority";
import { moveObject } from "../zones";

const X_VALUE: number = ir("ValueKind.X");

/** Which special action, by its CR 116.2 letter. */
export const SpecialKind = {
  PLAY_LAND: 0, // 116.2a - in casting.ts
  TURN_FACE_UP: 1, // 116.2b
  END_CONTINUOUS_EFFECT: 2, // 116.2c
  IGNORE_STATIC: 3, // 116.2d
  DISCARD_SELF: 4, // 116.2e
  SUSPEND: 5, // 116.2f
  COMPANION: 6, // 116.2g
  FORETELL: 7, // 116.2h
  ROLL_PLANAR_DIE: 8, // 116.2i - Planechase, out of scope
  UNLOCK_CONSPIRACY: 9, // 116.2j - Conspiracy Draft, out of scope
  PLOT: 10, // 116.2k
  UNLOCK_ROOM: 11, // 116.2m
} as const;
export type SpecialKind = (typeof SpecialKind)[keyof typeof SpecialKind];
const KIND_NAMES = Object.fromEntries(Object.entries(SpecialKind).map(([k, v]) => [v, k])) as Record<number, string>;
export const OUT_OF_SCOPE: ReadonlySet<number> = new Set([SpecialKind.ROLL_PLANAR_DIE, SpecialKind.UNLOCK_CONSPIRACY]);

/** One available special action. */
export interface SpecialAction {
  readonly kind: SpecialKind;
  readonly source: ObjectId;
  readonly cost: ManaCost | null;
  readonly keyword: string;
  readonly option: number;
}

const special = (kind: SpecialKind, fields: Partial<Omit<SpecialAction, "kind">> = {}): SpecialAction => ({
  kind, source: NO_OBJECT, cost: null, keyword: "", option: -1, ...fields,
});

export const asAction = (s: SpecialAction): Action =>
  action(ActionKind.SPECIAL, { source: s.source, abilityIndex: s.kind, alternativeCost: s.option });

/** Every special action this player may take now (land drops are legal actions' PLAY_LAND). */
export function available(game: Game, playerId: PlayerId): SpecialAction[] {
  return [...turnFaceUpOptions(game, playerId), ...fromHand(game, playerId), ...companion(game, playerId)];
}

/** Take a special action; whether anything happened. */
export function perform(game: Game, playerId: PlayerId, act: Action): boolean {
  const kind = act.abilityIndex;
  const obj = game.objects.get(act.source);
  if (kind === SpecialKind.TURN_FACE_UP) return obj !== undefined && payAndTurnFaceUp(game, playerId, obj, act.alternativeCost, act.xValue);
  if (kind === SpecialKind.SUSPEND || kind === SpecialKind.FORETELL) {
    return obj !== undefined && exileFromHand(game, playerId, obj, kind, act.xValue);
  }
  if (kind === SpecialKind.DISCARD_SELF) return obj !== undefined && discardSelf(game, playerId, obj);
  if (kind === SpecialKind.COMPANION) return putCompanionIntoHand(game, playerId);
  if (OUT_OF_SCOPE.has(kind)) {
    logRecord(game, `${KIND_NAMES[kind]} is not supported in this format`, { kind: "unsupported", player: playerId });
    return false;
  }
  return false;
}

// -- turning face up (CR 116.2b, 702.37e, 702.168d, 701.40b) ---------------------------

export const FACE_UP_KEYWORDS: Readonly<Record<string, number>> = { Morph: 0, Megamorph: 1, Disguise: 0 };

/** What these costs are, for "spend this mana only to turn permanents face up" (CR 106.6). */
const TURNING_FACE_UP: readonly string[] = ["turn face up"];

function* turnFaceUpOptions(game: Game, playerId: PlayerId): Generator<SpecialAction> {
  for (const id of game.battlefield) {
    const obj = game.objects.get(id);
    if (obj === undefined || obj.controller !== playerId || !obj.faceDown) continue;
    const options = faceUpOptions(game, obj);
    for (let option = 0; option < options.length; option += 1) {
      const [keyword, cost] = options[option]!;
      if (canAfford(game, playerId, cost, TURNING_FACE_UP)) yield special(SpecialKind.TURN_FACE_UP, { source: id, cost, keyword, option });
    }
  }
}

/** Every way to turn this face-down permanent up, with its cost (CR 701.40c, 701.58c, 701.40g). */
export function faceUpOptions(game: Game, obj: GameObject): [string, ManaCost][] {
  if (obj.card == null || cannotTurnFaceUp(game, obj)) return [];
  const options = faceUpCosts(game, obj);
  const manaCost = manaCostToTurnUp(game, obj);
  if (manaCost !== null) options.push([obj.faceDownBy, manaCost]);
  return options;
}

/** The morph-family keywords on the face-down permanent's real card (CR 708.4). */
function faceUpCosts(game: Game, obj: GameObject): [string, ManaCost][] {
  if (obj.card == null) return [];
  const out: [string, ManaCost][] = [];
  for (const ability of printedCharacteristics(game, obj).abilities as readonly Ability[]) {
    const keyword = str(ability.keyword);
    if (!(keyword in FACE_UP_KEYWORDS) || ability.alternative_cost != null) continue;
    if (!numSet(ability.functions_in, [Zone.BATTLEFIELD]).has(Zone.BATTLEFIELD)) continue;
    out.push([keyword, manaComponent(ability.cost)]);
  }
  return out;
}

/** Turn a face-down permanent face up (CR 708.8); only a megamorph cost leaves a counter (CR 702.37b). */
export function turnFaceUp(game: Game, obj: GameObject, keyword: string | null = null): boolean {
  const megamorph = keyword === null ? hasKeyword(printedCharacteristics(game, obj), "Megamorph") : keyword === "Megamorph";
  return turnUp(game, obj, { megamorph });
}

function payAndTurnFaceUp(game: Game, playerId: PlayerId, obj: GameObject, option: number, xValue = 0): boolean {
  if (obj.controller !== playerId || !obj.faceDown) return false;
  const options = faceUpOptions(game, obj);
  if (options.length === 0) return false;
  const [keyword, cost] = options[option >= 0 && option < options.length ? option : 0]!;
  try {
    pay(game, playerId, newTotalCost({ base: cost, xValue }), obj, TURNING_FACE_UP);
  } catch (e) {
    if (!(e instanceof CastError)) throw e;
    logRecord(game, `cannot turn ${objectText(obj, characteristicsOf(game, obj).name)} face up: ${e.message}`, { kind: "illegal", player: playerId });
    return false;
  }
  if (variableCount(cost) > 0) obj.xValue = Math.max(0, xValue);
  return turnFaceUp(game, obj, keyword);
}

// -- from hand: suspend, foretell, Circling Vultures (plot is in rules/dummies.ts) ---

function* fromHand(game: Game, playerId: PlayerId): Generator<SpecialAction> {
  for (const id of player(game, playerId).hand.slice()) {
    const obj = game.objects.get(id);
    if (obj === undefined) continue;
    const chars = characteristicsOf(game, obj);
    if (hasKeyword(chars, "Suspend") && couldBeginToCast(game, playerId, obj)) {
      const cost = suspendCost(game, obj); // CR 116.2f
      const least = cost !== null && variableCount(cost) > 0 ? substituteX(cost, 1) : cost;
      if (canAfford(game, playerId, least, ["suspend"])) yield special(SpecialKind.SUSPEND, { source: id, cost, keyword: "Suspend" });
    }
    if (hasKeyword(chars, "Foretell") && game.activePlayer === playerId) {
      if (canAfford(game, playerId, FORETELLING, ["foretell"])) yield special(SpecialKind.FORETELL, { source: id, cost: FORETELLING, keyword: "Foretell" });
    }
    if (chars.name === "Circling Vultures") yield special(SpecialKind.DISCARD_SELF, { source: id });
  }
}

/** CR 702.143a: foretelling costs {2}, whatever the foretell cost. */
const FORETELLING: ManaCost = parseCost("{2}");

/** The ability that says what suspending this card from the hand costs, and with how many counters (CR 702.62a). */
function suspendAbility(game: Game, obj: GameObject): Ability | undefined {
  return (characteristicsOf(game, obj).abilities as readonly Ability[]).find(
    (a) => str(a.keyword).toLowerCase() === "suspend" && numSet(a.functions_in, [Zone.BATTLEFIELD]).has(Zone.HAND),
  );
}

function suspendCost(game: Game, obj: GameObject): ManaCost | null {
  const ability = suspendAbility(game, obj);
  return ability?.cost == null ? null : manaComponent(ability.cost);
}

/** CR 702.62a: N, or the X that was paid. */
function suspendAmount(game: Game, obj: GameObject, xValue: number): number {
  const amount = list(suspendAbility(game, obj)?.effects)[0]?.amount;
  if (amount == null) return 1;
  return num(amount.kind) === X_VALUE ? xValue : Math.max(1, num(amount.constant));
}

/** Suspend or foretell a card from hand: pay, exile, link (CR 607, 702.62a, 702.143a). */
function exileFromHand(game: Game, playerId: PlayerId, obj: GameObject, kind: SpecialKind, xValue = 0): boolean {
  const verb = KIND_NAMES[kind]!.toLowerCase();
  const cost = kind === SpecialKind.SUSPEND ? suspendCost(game, obj) : FORETELLING;
  const refuse = (why: string): false => {
    logRecord(game, `cannot ${verb} ${objectText(obj, characteristicsOf(game, obj).name)}: ${why}`, { kind: "illegal", player: playerId });
    return false;
  };
  const counters = kind === SpecialKind.SUSPEND ? suspendAmount(game, obj, xValue) : 0;
  if (kind === SpecialKind.SUSPEND && counters < 1) return refuse("X can't be 0");
  if (cost !== null) {
    try {
      pay(game, playerId, newTotalCost({ base: cost, xValue }), obj, [verb]);
    } catch (e) {
      if (!(e instanceof CastError)) throw e;
      return refuse(e.message);
    }
  }
  const price = kind === SpecialKind.FORETELL ? foretellCost(game, obj) : null;
  const faceDown = kind !== SpecialKind.SUSPEND;
  const exiled = moveObject(game, obj, Zone.EXILE, faceDown ? { faceDown: "" } : {});
  exiled.faceDown = faceDown;
  if (!game.exiledWith.has(obj.id)) game.exiledWith.set(obj.id, []);
  logRecord(game, `${objectText(obj, characteristicsOf(game, obj).name)} exiled (${verb})`, { kind: "special-action", player: playerId });
  if (kind === SpecialKind.SUSPEND) {
    addCounters(exiled, "time", counters);
    emit(game, event(EventKind.COUNTER_ADDED, { objectId: exiled.id, player: playerId, amount: counters, data: ["time"] }));
  }
  if (price !== null) becomesForetold(game, exiled, playerId, price);
  return true;
}

/** The foretell cost the card has in hand: printed, or given to it (Dream Devourer). */
function foretellCost(game: Game, obj: GameObject): AlternativeCost | null {
  const costs = alternativeCosts(characteristicsOf(game, obj)) as AlternativeCost[];
  return costs.find((c) => str(c.keyword).toLowerCase() === "foretell") ?? null;
}

/** CR 702.143a, 702.143d: from the next turn on, its owner may cast it for that cost while it stays in exile. */
function becomesForetold(game: Game, exiled: GameObject, playerId: PlayerId, cost: AlternativeCost): void {
  registerStandingPermission(game, {
    $: "Restriction",
    act: ActValues.CAST_SPELL!,
    subject: { $: "ObjectFilter", specific: [exiled.id], zones: { $set: [] } },
    players: { $: "PlayerFilter", scope: ir("PlayerScope.YOU") },
    cost: { ...cost, keyword: "Foretell" },
    condition: { $: "Condition" },
    source: exiled.id,
    controller: playerId,
    duration: Duration.PERMANENT,
    created_turn: game.turn,
    from_turn: game.turn + 1,
    key: `foretold|${exiled.id}`,
  } as never);
}

/** CR 116.2e. */
function discardSelf(game: Game, playerId: PlayerId, obj: GameObject): boolean {
  moveObject(game, obj, Zone.GRAVEYARD);
  emit(game, event(EventKind.DISCARDED, { objectId: obj.id, player: playerId }));
  return true;
}

// -- companion (CR 116.2g, 702.139a) -------------------------------------------------

function companionMayComeIn(game: Game, playerId: PlayerId): boolean {
  const p = player(game, playerId);
  if (p.companion == null || p.companionBroughtIn) return false;
  if (!hasSorcerySpeed(game, playerId)) return false;
  return cannotBringIn(game, playerId, p.companion as CardDef) === null;
}

function* companion(game: Game, playerId: PlayerId): Generator<SpecialAction> {
  if (!companionMayComeIn(game, playerId)) return;
  const cost = parseCost(COMPANION_COST);
  if (canAfford(game, playerId, cost)) yield special(SpecialKind.COMPANION, { cost, keyword: "Companion" });
}

function putCompanionIntoHand(game: Game, playerId: PlayerId): boolean {
  if (!companionMayComeIn(game, playerId)) return false;
  const p = player(game, playerId);
  const card = p.companion as CardDef;
  try {
    pay(game, playerId, newTotalCost({ base: parseCost(COMPANION_COST) }), null);
  } catch (e) {
    if (!(e instanceof CastError)) throw e;
    logRecord(game, `cannot put ${card.name} into hand: ${e.message}`, { kind: "illegal", player: playerId });
    return false;
  }
  if (bringIntoGame(game, playerId, card, Zone.HAND) === null) return false;
  p.companionBroughtIn = true;
  logRecord(game, `${p.name} puts their companion ${card.name} into their hand`, { kind: "special-action", player: playerId });
  return true;
}

/** Whether the player has any special action available (CR 724 auto-pass). */
export function canTakeSpecialActions(game: Game, playerId: PlayerId): boolean {
  return available(game, playerId).length > 0;
}

