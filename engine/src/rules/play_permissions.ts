/**
 * Playing cards from somewhere other than the hand (CR 305.1, 601.3): the
 * lands a player may play this turn, the permissions effects give ("You may
 * play lands from your graveyard", "Until the end of your next turn, you may
 * play those cards"), and casting "without paying its mana cost" (CR 118.9).
 *
 * A permission is an IR Restriction for the act PLAY_LAND or CAST_SPELL whose
 * subject says which cards and from which zone; restrictions.ts collects
 * them from static abilities and from what resolved spells left behind.
 */

import { ActValues } from "../ir";
import type { AlternativeCost, Effect, ObjectFilter, Restriction } from "../ir";
import { Duration, Zone } from "../kernel/enums";
import { player, type Game } from "../kernel/game";
import type { GameObject } from "../kernel/gameobject";
import { matchHooks } from "../kernel/hooks";
import { NO_OBJECT, NO_PLAYER, type ObjectId, type PlayerId } from "../kernel/ids";
import { Rule, ruleIsSuspended } from "./cr100_game_concepts/rule_overrides";
import { charsManaValue, type Characteristics } from "./cr200_parts_of_a_card/characteristics";
import { registerStandingPermission, standingPermissionsInForce, type StandingPermission } from "./cr500_turn_structure/restrictions";
import { additionalLandPlays } from "./dummies";
import { flag, ir, list, num, numSet } from "./ir_read";
import { isAbout, staticEffects } from "./static_effects";

const EXTRA_LAND_DROP: number = ir("EffectKind.EXTRA_LAND_DROP");
const MANA_VALUE: number = ir("ValueKind.MANA_VALUE");
const PLAY_LAND: number = ActValues.PLAY_LAND!;
const CAST_SPELL: number = ActValues.CAST_SPELL!;

// -- lands (CR 305.2) ------------------------------------------------------------------------

/** CR 305.2: one land, plus each "you may play an additional land" (Exploration), counted now. */
export function mayPlayAnotherLand(game: Game, playerId: PlayerId): boolean {
  const p = player(game, playerId);
  let most = p.maxLands + additionalLandPlays(game, playerId);
  for (const standing of staticEffects(game, EXTRA_LAND_DROP)) {
    if (isAbout(game, standing, playerId)) most += Math.max(1, num(standing.effect.amount?.constant, 1));
  }
  // CR 101.1: a card may switch the limit off altogether.
  return p.landsPlayed < most || ruleIsSuspended(game, Rule.ONE_LAND_PER_TURN, { player: playerId }) !== null;
}

// -- permissions -----------------------------------------------------------------------------

const isPlay = (permission: StandingPermission): boolean => {
  const act = num(permission.act);
  return (act === PLAY_LAND || act === CAST_SPELL) && permission.subject != null;
};

const usesKey = (permission: StandingPermission): string => `play-permission|${permission.key ?? ""}`;

/** "Once during each of your turns": whether that use is still there this turn. */
function usesLeft(game: Game, permission: StandingPermission): boolean {
  const most = num(permission.per_turn);
  return most === 0 || (game.turnHistory.get(usesKey(permission)) ?? 0) < most;
}

/**
 * The permissions that let `playerId` play this card as a land or cast it
 * now, judged on the face being played (CR 712.11c, 712.12): any number of times
 * first, then the ones with a use left this turn.
 */
export function permissionsToPlay(game: Game, act: number, obj: GameObject, playerId: PlayerId, chars: Characteristics): StandingPermission[] {
  const hooks = matchHooks();
  const out: StandingPermission[] = [];
  for (const permission of standingPermissionsInForce(game)) {
    if (num(permission.act) !== act || !isPlay(permission) || !usesLeft(game, permission)) continue;
    if (game.turn < num(permission.from_turn)) continue; // CR 702.143a: "after the current turn has ended"
    const scope = { source: num(permission.source, NO_OBJECT), controller: num(permission.controller, NO_PLAYER) };
    if (permission.players != null && !hooks.resolvePlayers(game, permission.players, { controller: scope.controller }).includes(playerId)) continue;
    if (!hooks.matches(game, obj, permission.subject!, { ...scope, override: chars })) continue;
    const condition = permission.condition;
    if (condition != null && num(condition.kind) !== 0 && !hooks.holds(game, condition, scope)) continue;
    out.push(permission);
  }
  return out.sort(
    (a, b) =>
      Number(num(a.per_turn) > 0) - Number(num(b.per_turn) > 0) ||
      Number(flag(b.as_flash)) - Number(flag(a.as_flash)) ||
      Number(flag(b.any_mana)) - Number(flag(a.any_mana)),
  );
}

/** Cards outside the hand that some permission of this player might be about, in a fixed order. */
export function cardsNamedByPermissions(game: Game, act: number, playerId: PlayerId): ObjectId[] {
  const p = player(game, playerId);
  const out = new Set<ObjectId>();
  for (const permission of standingPermissionsInForce(game)) {
    if (num(permission.act) !== act || !isPlay(permission)) continue;
    const spec = permission.subject!;
    const specific = list(spec.specific);
    if (specific.length > 0) {
      for (const id of specific) if (game.objects.has(id)) out.add(id);
      continue;
    }
    if (flag(spec.source_only)) {
      out.add(num(permission.source, NO_OBJECT));
      continue;
    }
    const zones = numSet(spec.zones, [Zone.BATTLEFIELD]);
    if (zones.has(Zone.LIBRARY)) for (const id of p.library.slice(0, num(spec.from_top))) out.add(id);
    if (zones.has(Zone.GRAVEYARD)) for (const id of p.graveyard) out.add(id);
    if (zones.has(Zone.EXILE)) for (const id of game.exile) out.add(id);
  }
  out.delete(NO_OBJECT);
  return [...out].filter((id) => game.objects.get(id)?.zone !== Zone.HAND);
}

/** Count one use of a permission that has only so many each turn. */
export function recordUse(game: Game, permission: StandingPermission | null): void {
  if (permission === null || num(permission.per_turn) === 0) return;
  if (permission.key?.startsWith(GIVEN)) {
    // "You may cast a spell from among those cards": that one, and no more.
    game.standingPermissions = (game.standingPermissions as StandingPermission[]).filter((p) => p.key !== permission.key);
    game.permissionsEpoch = -1;
    return;
  }
  const key = usesKey(permission);
  game.turnHistory.set(key, (game.turnHistory.get(key) ?? 0) + 1);
}

/**
 * A cast that is rewound puts the card back as it was (CR 733.1): the
 * permissions that named it name the object it now is.
 */
export function permissionsFollow(game: Game, from: ObjectId, to: ObjectId): void {
  if (from === to) return;
  game.standingPermissions = (game.standingPermissions as StandingPermission[]).map((permission) => {
    const specific = list(permission.subject?.specific);
    if (!specific.includes(from)) return permission;
    return { ...permission, subject: { ...permission.subject!, specific: specific.map((id) => (id === from ? to : id)) } };
  });
  game.permissionsEpoch = -1;
}

const GIVEN = "given|";

/**
 * "You may play those cards this turn", as a spell or ability resolves (CR
 * 611.2a): a permission for its stated time. About named cards, it names the
 * objects they are now: one that changes zones is a new object it says
 * nothing about (CR 400.7).
 */
export function givePermission(game: Game, effect: Effect, named: readonly ObjectId[] | null, source: ObjectId, controller: PlayerId): void {
  if (named !== null && named.length === 0) return;
  // One permission, whichever of its acts is used ("play a land or cast a spell").
  const key = `${GIVEN}${source}|${game.epoch}|${game.standingPermissions.length}`;
  for (const r of list(effect.restrictions) as readonly Restriction[]) {
    let subject: ObjectFilter | null = r.subject ?? (named === null ? effect.targets ?? null : null);
    if (named !== null) subject = { ...(subject ?? { $: "ObjectFilter" }), specific: [...named], zones: { $set: [] } } as ObjectFilter;
    registerStandingPermission(game, {
      ...r,
      subject,
      players: r.players ?? effect.players ?? null,
      source,
      controller,
      condition: { $: "Condition" },
      duration: num(effect.duration, Duration.END_OF_TURN),
      created_turn: game.turn,
      key,
    } as StandingPermission);
  }
}

// -- without paying (CR 118.9) ----------------------------------------------------------------

/** An action's `alternativeCost` for "without paying its mana cost", clear of the card's own alternatives. */
export const FREE_CAST = 1000;

/** The first of an action's `alternativeCost`s for a cost a permission asks: "by sacrificing a land in addition to ...". */
export const PRICED_CAST = 2000;

/** The permissions among these that ask a cost of their own (CR 118.8, 118.9), in the order PRICED_CAST counts them. */
export function pricedPermissions(permissions: readonly StandingPermission[]): StandingPermission[] {
  return permissions.filter((p) => p.cost != null);
}

/** "Life equal to its mana value": the cost, for the face being cast (X in its mana cost is 0, CR 107.3b). */
export function priceFor(asked: Restriction["cost"], chars: Characteristics): AlternativeCost {
  const price = asked as AlternativeCost;
  const components = list(price.cost.components).map((component) =>
    component.amount != null && num(component.amount.kind) === MANA_VALUE && component.amount.filter == null
      ? { ...component, amount: { $: "Value" as const, constant: charsManaValue(chars) } }
      : component,
  );
  return { ...price, cost: { ...price.cost, components } };
}

/** CR 118.9a: casting without paying the mana cost is an alternative cost of nothing. */
export const WITHOUT_PAYING: AlternativeCost = { $: "AlternativeCost", cost: { $: "Cost" }, text: "without paying its mana cost" };
