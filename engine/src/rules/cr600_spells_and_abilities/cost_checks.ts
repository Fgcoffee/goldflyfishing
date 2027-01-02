/**
 * Whether a cost component can be paid, and what can pay it (CR 118.3,
 * 601.2h). Ported from cr601_casting.py: _check_payable, _choose_permanents,
 * cost_permanents, discard_candidates, pick_discard, _exile_candidates,
 * material_candidates, _choose_exiled, _exile_shortfall,
 * creatures_with_total_power, _is_this_card, _PAYABLE_KINDS; and
 * _life_change_prohibited from actions.py.
 *
 * The dry run mirrors the payment's checks rather than sharing them: the
 * payment re-checks, since an earlier component may have used up what this
 * one needs (CR 118.10).
 */

import { ControllerRelationValues } from "../../ir";
import type { Ability, CostComponent, ObjectFilter } from "../../ir";
import { Zone } from "../../kernel/enums";
import { agentFor, player, zoneList, type Game } from "../../kernel/game";
import { counterCount, isLive, type GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { NO_OBJECT, type ObjectId, type PlayerId } from "../../kernel/ids";
import { choice } from "../../kernel/random";
import { CostKind, EXILE_ZONES, componentKind, requiredAmount } from "../cr100_game_concepts/costs";
import { Act, canBeSacrificed, powerFor, prohibited } from "../cr500_turn_structure/restrictions";
import { charsManaValue, hasSubtype, isCreature } from "../cr200_parts_of_a_card/characteristics";
import { flag } from "../ir_read";
import { CastError } from "./cast_error";
import { characteristicsOf } from "./layers";

export const PAYABLE_KINDS: ReadonlySet<number> = new Set([
  CostKind.PAY_LIFE, CostKind.PAY_ENERGY, CostKind.TAP_SELF, CostKind.UNTAP_SELF, CostKind.TAP_OTHER,
  CostKind.UNTAP_OTHER, CostKind.SACRIFICE, CostKind.RETURN_TO_HAND, CostKind.UNATTACH, CostKind.DISCARD,
  CostKind.DISCARD_AT_RANDOM, ...EXILE_ZONES.keys(), CostKind.EXILE_MATERIALS, CostKind.MILL,
  CostKind.REMOVE_COUNTERS, CostKind.PUT_COUNTERS, CostKind.REVEAL, CostKind.CHOOSE, CostKind.BEHOLD,
  CostKind.COLLECT_EVIDENCE, CostKind.FORAGE, CostKind.EXERT_SELF,
]);

/** Agents may implement this to pick what they sacrifice, return, exile or tap to pay a cost. */
export interface CostPermanentChooser {
  chooseCostPermanents?(game: Game, player: PlayerId, candidates: GameObject[], amount: number): GameObject[] | null;
}

/** "Discard this card", "exile this card from your hand": paid by the source. */
export const isThisCard = (c: CostComponent): boolean => c.filter != null && flag(c.filter.source_only);

/** The object a cost is about: the ability's source, else the object itself. */
export const costSubjectId = (context: GameObject): ObjectId => context.source || context.id;

/** CR 101.2, 119.7-8: a prohibition stopping this player's life total moving this way. */
export function lifeChangeProhibited(game: Game, playerId: PlayerId, gain: boolean): boolean {
  return [Act.LIFE_TOTAL_CHANGE, gain ? Act.GAIN_LIFE : Act.LOSE_LIFE].some((act) => prohibited(game, act, { player: playerId }) !== null);
}

/**
 * What a component charges for this player now (`required_amount` of the
 * evaluated amount). `source` is the object paying it: a spell's "pay X
 * life" reads X from the spell (F37's engine half; CR 601.2b, 107.3a).
 * Without one, X is 0, as Python evaluated it.
 */
export function componentAmount(game: Game, component: CostComponent, playerId: PlayerId, source?: ObjectId): number {
  const hooks = matchHooks();
  if (component.amount == null) return requiredAmount(component, 0);
  const evaluated = hooks.evaluate(game, component.amount, source === undefined ? { controller: playerId } : { source, controller: playerId });
  return requiredAmount(component, evaluated, hooks.wasUndeterminable());
}

const byManaValueThenId = (game: Game) => (a: GameObject, b: GameObject): number =>
  charsManaValue(characteristicsOf(game, a)) - charsManaValue(characteristicsOf(game, b)) || a.id - b.id;

/**
 * Raise CastError if this component could not be paid, paying nothing.
 * `spell` is a card asked about before it is cast: it can't pay for itself.
 */
export function checkPayable(
  game: Game,
  playerId: PlayerId,
  component: CostComponent,
  context: GameObject,
  options: { spell?: GameObject | null } & CostUse = {},
): void {
  const spell = options.spell ?? null;
  const use = options.forCost ?? (spell !== null ? "cost" : undefined);
  const p = player(game, playerId);
  // A spell's own X (F37); an ability's X isn't on its source, so none there.
  const amount = componentAmount(game, component, playerId, context.ability === null ? context.id : undefined);
  const kind = componentKind(component);
  const subject = (): GameObject | undefined => game.objects.get(costSubjectId(context));

  if (kind === CostKind.UNPARSED) throw new CastError("cost could not be understood");
  if (!PAYABLE_KINDS.has(kind)) throw new CastError(`cannot pay a cost of kind ${kind}`);
  if (kind === CostKind.PAY_LIFE && p.life < amount) throw new CastError("not enough life");
  // CR 119.8 (CR 119.4b: paying 0 always can).
  if (kind === CostKind.PAY_LIFE && amount > 0 && lifeChangeProhibited(game, playerId, false)) {
    throw new CastError("that player's life total can't change");
  }
  if (kind === CostKind.PAY_LIFE && amount > 0 && lifeForCostProhibited(game, playerId, use)) throw new CastError("life can't be paid for that");
  if (kind === CostKind.PAY_ENERGY && p.energy < amount) throw new CastError("not enough energy");
  if (kind === CostKind.DISCARD && isThisCard(component)) {
    if (context.zone !== Zone.HAND) throw new CastError("this card is not in its owner's hand");
    return;
  }
  if ((kind === CostKind.DISCARD || kind === CostKind.DISCARD_AT_RANDOM) && discardCandidates(game, playerId, component, context, spell).length < amount) {
    throw new CastError("not enough cards in hand to discard");
  }
  if (EXILE_ZONES.has(kind) && exileCandidates(game, playerId, component, context, spell).length < amount) {
    throw new CastError(exileShortfall(component));
  }
  if (kind === CostKind.EXILE_MATERIALS && materialCandidates(game, playerId, component, context).length < amount) {
    throw new CastError("not enough materials to exile");
  }
  if (kind === CostKind.UNTAP_SELF) {
    const obj = subject();
    if (obj === undefined || !obj.tapped || (obj.summoningSick && isCreature(characteristicsOf(game, obj)))) {
      throw new CastError("cannot untap");
    }
  }
  if (kind === CostKind.MILL && p.library.length < amount) throw new CastError("not enough cards in the library");
  if (kind === CostKind.REMOVE_COUNTERS && !enoughCounters(game, playerId, component, amount, context)) {
    throw new CastError(`not enough ${component.counter_type ?? ""} counters`);
  }
  if ((kind === CostKind.REVEAL || kind === CostKind.BEHOLD) && shownFor(game, playerId, component, context.id, amount, spell) === null) {
    throw new CastError("nothing to reveal or behold");
  }
  if (kind === CostKind.COLLECT_EVIDENCE && evidenceFor(game, playerId, amount, spell) === null) {
    throw new CastError(`not enough mana value in the graveyard to collect evidence ${amount}`); // CR 701.59b
  }
  if (kind === CostKind.FORAGE && forageWith(game, playerId, context.id, spell) === null) throw new CastError("cannot forage");
  if (kind === CostKind.PUT_COUNTERS && component.filter != null && !isThisCard(component)) {
    // CR 701.68b: with no creature to put them on, blighting can't be chosen.
    if (costPermanents(game, playerId, component, context.id).length < 1) throw new CastError("no permanent to put the counters on");
  }
  if ((kind === CostKind.SACRIFICE || kind === CostKind.RETURN_TO_HAND) && component.filter != null) {
    if (costPermanents(game, playerId, component, context.id, { forCost: use, cause: options.cause }).length < amount) throw new CastError("not enough permanents to pay the cost");
  }
  if (kind === CostKind.SACRIFICE && component.filter == null) {
    // "Sacrifice this creature": not if it can't be (CR 614.17b).
    const obj = subject();
    if (obj !== undefined && (!canBeSacrificed(game, obj) || sacrificeForCostProhibited(game, playerId, obj, use))) throw new CastError("that permanent can't be sacrificed");
  }
  if (kind === CostKind.EXERT_SELF && subject()?.zone !== Zone.BATTLEFIELD) throw new CastError("cannot exert"); // CR 701.43c
  if (kind === CostKind.TAP_SELF) {
    const obj = subject();
    if (obj === undefined || obj.tapped) throw new CastError("cannot tap");
  }
  if ((kind === CostKind.TAP_OTHER || kind === CostKind.UNTAP_OTHER) && component.filter != null) {
    // CR 702.78a: conspire's two creatures, asked before the cast is offered.
    const tapping = kind === CostKind.TAP_OTHER;
    const available = matchHooks()
      .find(game, component.filter, { source: context.id, controller: playerId })
      .filter((obj) => obj.tapped !== tapping && obj.id !== context.id);
    if (flag(component.total_power) && tapping) {
      if (creaturesWithTotalPower(game, available, amount, context) === null) throw new CastError(`not enough total power to tap (${amount})`);
    } else if (available.length < Math.max(1, amount)) {
      throw new CastError("not enough permanents to tap");
    }
  }
}

/**
 * Untapped creatures whose total power is at least `needed` (crew, saddle, teamwork),
 * or null: the smallest single one that suffices, else strongest first.
 */
export function creaturesWithTotalPower(game: Game, untapped: readonly GameObject[], needed: number, crewing: GameObject | null = null): GameObject[] | null {
  if (needed <= 0) return [];
  // "Can't attack, block, or crew Vehicles" (Bound in Gold; CR 702.122a).
  const vehicle = crewing !== null && hasSubtype(characteristicsOf(game, crewing), "Vehicle");
  const candidates = untapped.filter((obj) => !vehicle || prohibited(game, Act.CREW, { obj }) === null);
  // A spell's teamwork cost (CR 702.194a) is neither crewing nor saddling.
  const ownPower = crewing !== null && crewing.zone !== Zone.BATTLEFIELD;
  const powerOf = (o: GameObject) => (ownPower ? (characteristicsOf(game, o).power ?? 0) : powerFor(game, vehicle ? Act.CREW : Act.SADDLE, o));
  const power = new Map(candidates.map((o) => [o.id, Math.max(0, powerOf(o))]));
  const sum = [...power.values()].reduce((a, b) => a + b, 0);
  if (sum < needed) return null;
  const alone = candidates.filter((o) => power.get(o.id)! >= needed).sort((a, b) => power.get(a.id)! - power.get(b.id)! || a.id - b.id);
  if (alone.length > 0) return [alone[0]!];
  const chosen: GameObject[] = [];
  let total = 0;
  for (const obj of [...candidates].sort((a, b) => power.get(b.id)! - power.get(a.id)! || a.id - b.id)) {
    chosen.push(obj);
    total += power.get(obj.id)!;
    if (total >= needed) return chosen;
  }
  return null;
}

/**
 * Pick permanents to pay a sacrifice-style cost (CR 118.10). Without a
 * filter, the source. Default: cheapest first, then id, so replays match.
 */
export function choosePermanents(game: Game, playerId: PlayerId, component: CostComponent, amount: number, context: GameObject, use: CostUse = {}): GameObject[] {
  if (component.filter == null) {
    const obj = game.objects.get(costSubjectId(context));
    return obj !== undefined ? [obj] : [];
  }
  const candidates = costPermanents(game, playerId, component, context.id, use);
  if (candidates.length < amount) throw new CastError("not enough permanents to pay the cost");
  return choosePayment(game, playerId, [...candidates].sort(byManaValueThenId(game)), amount);
}

/** Agents may implement this to pick which kind of counter a "remove a counter" cost takes. */
export interface CostCounterChooser {
  chooseCostCounter?(game: Game, player: PlayerId, from: GameObject, kinds: string[]): string | null;
}

/**
 * What a "remove N counters from ..." cost may take them from, cheapest
 * first: this permanent, or those the words describe ("a creature you
 * control", "among artifacts you control") that have any (CR 118.3).
 */
export function counterBearers(game: Game, playerId: PlayerId, component: CostComponent, context: GameObject): GameObject[] {
  const type = component.counter_type ?? "";
  if (component.filter == null || isThisCard(component)) {
    const obj = game.objects.get(costSubjectId(context));
    return obj !== undefined ? [obj] : [];
  }
  return matchHooks()
    .find(game, component.filter, { source: context.id, controller: playerId })
    .filter((obj) => counterCount(obj, type) > 0)
    .sort(byManaValueThenId(game));
}

/** CR 118.3: enough of them - on one permanent, or together for "from among". */
export function enoughCounters(game: Game, playerId: PlayerId, component: CostComponent, amount: number, context: GameObject): boolean {
  const type = component.counter_type ?? "";
  const counts = counterBearers(game, playerId, component, context).map((obj) => counterCount(obj, type));
  return (flag(component.among) ? counts.reduce((a, b) => a + b, 0) : Math.max(0, ...counts)) >= amount;
}

/** Counters a permanent is better off without come off first, loyalty last. */
const COUNTER_ORDER = ["-1/-1", "stun", "finality"];
const COUNTERS_LAST = ["+1/+1", "loyalty"];

/** Which counter a cost that names no kind removes from this permanent. */
export function counterToRemove(game: Game, playerId: PlayerId, obj: GameObject): string {
  const rank = (kind: string): number =>
    COUNTER_ORDER.includes(kind) ? COUNTER_ORDER.indexOf(kind) - 10 : COUNTERS_LAST.indexOf(kind) + 1;
  const kinds = [...obj.counters.entries()].filter(([, n]) => n > 0).map(([kind]) => kind)
    .sort((a, b) => rank(a) - rank(b) || (a < b ? -1 : 1));
  const picked = kinds.length > 1 ? (agentFor(game, playerId) as CostCounterChooser | null)?.chooseCostCounter?.(game, playerId, obj, [...kinds]) : null;
  return picked != null && kinds.includes(picked) ? picked : kinds[0] ?? "";
}

/** Which `amount` of these the player pays with (CR 601.2b, 602.2b); with no answer, the first ones. */
export function choosePayment(game: Game, playerId: PlayerId, candidates: GameObject[], amount: number): GameObject[] {
  const agent = agentFor(game, playerId) as CostPermanentChooser | null;
  const picked = candidates.length > amount ? (agent?.chooseCostPermanents?.(game, playerId, [...candidates], amount) ?? null) : null;
  const paying = picked === null ? [] : [...new Set(picked)].filter((obj) => candidates.includes(obj));
  return paying.length === amount ? paying : candidates.slice(0, amount);
}

/** Permanents that could pay a sacrifice or return cost; you sacrifice only your own (CR 701.21a). */
export function costPermanents(game: Game, playerId: PlayerId, component: CostComponent, source: ObjectId, options: CostUse = {}): GameObject[] {
  const found = matchHooks().find(game, component.filter!, { source, controller: playerId });
  if (componentKind(component) !== CostKind.SACRIFICE) return found;
  // CR 614.17b: one that can't be sacrificed can't pay, nor by a spell or ability that can't cause it.
  return found.filter((o) => o.controller === playerId && canBeSacrificed(game, o, options.cause) && !sacrificeForCostProhibited(game, playerId, o, options.forCost));
}

/** What a cost is paid for: a spell or ability being cast or activated (a mana ability apart), or something a resolving one asks. */
export interface CostUse {
  readonly forCost?: "cost" | "mana ability" | undefined;
  /** The controller of the spell or ability that asks for it as it resolves. */
  readonly cause?: PlayerId | undefined;
}

/** "Players can't sacrifice creatures to cast spells or activate abilities" (Angel of Jubilation, Yasharn; CR 614.17b). */
function sacrificeForCostProhibited(game: Game, playerId: PlayerId, obj: GameObject, use: CostUse["forCost"]): boolean {
  if (use === undefined) return false;
  return prohibited(game, use === "mana ability" ? Act.SACRIFICE_FOR_MANA_ABILITY : Act.SACRIFICE_FOR_COST, { obj, player: playerId }) !== null;
}

/** "Players can't pay life to cast spells or to activate abilities that aren't mana abilities" (Karn's Sylex). */
export function lifeForCostProhibited(game: Game, playerId: PlayerId, use: CostUse["forCost"]): boolean {
  if (use === undefined) return false;
  return prohibited(game, use === "mana ability" ? Act.PAY_LIFE_FOR_MANA_ABILITY : Act.PAY_LIFE_FOR_COST, { player: playerId }) !== null;
}

/** What an activation cost is paid for (CR 605.1a). */
export const activationUse = (ability: Ability): CostUse => ({ forCost: flag(ability.is_mana_ability) ? "mana ability" : "cost" });

/** The life this player could pay with, for Phyrexian mana and the like (CR 107.4f, 119.4): none if an effect says they can't. */
export function lifeToPayWith(game: Game, playerId: PlayerId, use: CostUse["forCost"]): number {
  return lifeChangeProhibited(game, playerId, false) || lifeForCostProhibited(game, playerId, use) ? 0 : player(game, playerId).life;
}

/**
 * What a reveal or behold cost shows: cards in hand (never the spell
 * itself, on the stack by then, CR 601.2a), and for behold permanents the
 * player controls, which come first as they give nothing away (CR 701.4a).
 * Null if there aren't enough.
 */
export function shownFor(
  game: Game,
  playerId: PlayerId,
  component: CostComponent,
  source: ObjectId,
  amount: number,
  spell: GameObject | null = null,
): GameObject[] | null {
  const scope = { source, controller: playerId };
  const spec = component.filter ?? ({ $: "ObjectFilter" } as ObjectFilter);
  if (flag(spec.source_only)) {
    // "Reveal this card from your hand" (forecast, CR 702.57b).
    const own = game.objects.get(source);
    return own !== undefined && own.zone === Zone.HAND ? [own] : null;
  }
  const board = componentKind(component) === CostKind.BEHOLD
    ? matchHooks().find(game, inZone(spec, Zone.BATTLEFIELD, { controller: ControllerRelationValues.YOU as never, count: null }), scope)
    : [];
  const wanted = inZone(spec, Zone.HAND, { count: null });
  const hand = zoneList(game, Zone.HAND, playerId)
    .map((id) => game.objects.get(id)!)
    .filter((obj) => obj !== undefined && obj.id !== source && obj.id !== spell?.id && matchHooks().matches(game, obj, wanted, scope));
  const all = [...board, ...hand];
  return all.length < Math.max(1, amount) ? null : all.slice(0, Math.max(1, amount));
}

/**
 * Cards from this graveyard with total mana value `needed` or greater (CR
 * 701.59a), or null. Highest first, then whatever the rest make unneeded is
 * left there.
 */
export function evidenceFor(game: Game, playerId: PlayerId, needed: number, spell: GameObject | null = null): GameObject[] | null {
  const value = (o: GameObject): number => charsManaValue(characteristicsOf(game, o));
  const cards = zoneList(game, Zone.GRAVEYARD, playerId)
    .map((id) => game.objects.get(id)!)
    .filter((o) => o !== undefined && o.id !== spell?.id)
    .sort((a, b) => value(b) - value(a) || a.id - b.id);
  const chosen: GameObject[] = [];
  let total = 0;
  for (const card of cards) {
    if (total >= needed) break;
    chosen.push(card);
    total += value(card);
  }
  if (total < needed) return null;
  for (const card of [...chosen].reverse()) {
    if (total - value(card) < needed) continue;
    total -= value(card);
    chosen.splice(chosen.indexOf(card), 1);
  }
  return chosen;
}

/** What foraging uses (CR 701.61a): a Food to sacrifice, else three cards from the graveyard; null if neither. */
export function forageWith(game: Game, playerId: PlayerId, source: ObjectId, spell: GameObject | null = null): GameObject[] | null {
  const foods = matchHooks().find(game, FOOD, { source, controller: playerId }).filter((o) => o.controller === playerId);
  if (foods.length > 0) return [[...foods].sort(byManaValueThenId(game))[0]!];
  const cards = zoneList(game, Zone.GRAVEYARD, playerId)
    .map((id) => game.objects.get(id)!)
    .filter((o) => o !== undefined && o.id !== spell?.id && o.id !== source)
    .sort(byManaValueThenId(game));
  return cards.length < 3 ? null : cards.slice(0, 3);
}
const FOOD = { $: "ObjectFilter", subtypes_any: ["Food"], controller: ControllerRelationValues.YOU, zones: { $set: [Zone.BATTLEFIELD] } } as unknown as ObjectFilter;

/**
 * The permanent an "on a creature you control" counter cost is paid with
 * (CR 701.68a). By default one that survives -1/-1 counters, then the
 * cheapest.
 */
export function chooseCounterBearer(game: Game, playerId: PlayerId, component: CostComponent, amount: number, context: GameObject): GameObject {
  const candidates = costPermanents(game, playerId, component, context.id);
  if (candidates.length === 0) throw new CastError("no permanent to put the counters on");
  const agent = agentFor(game, playerId) as CostPermanentChooser | null;
  const picked = agent?.chooseCostPermanents?.(game, playerId, candidates, 1);
  if (picked && picked.length === 1) return picked[0]!;
  const dies = (o: GameObject): number => Number((component.counter_type ?? "") === "-1/-1" && (characteristicsOf(game, o).toughness ?? 0) - o.damage <= amount);
  return [...candidates].sort((a, b) => dies(a) - dies(b) || byManaValueThenId(game)(a, b))[0]!;
}

const inZone = (spec: ObjectFilter, zone: Zone, extra: Partial<ObjectFilter> = {}): ObjectFilter =>
  ({ ...spec, zones: { $set: [zone] }, ...extra }) as ObjectFilter;

/** Cards in the payer's hand that could pay a discard cost (CR 118.3); never the spell itself. */
export function discardCandidates(
  game: Game,
  playerId: PlayerId,
  component: CostComponent,
  context: GameObject | null = null,
  spell: GameObject | null = null,
): GameObject[] {
  const hand = player(game, playerId)
    .hand.filter((id) => game.objects.has(id) && (spell === null || id !== spell.id))
    .map((id) => game.objects.get(id)!);
  if (component.filter == null) return hand;
  const spec = inZone(component.filter, Zone.HAND, { count: null });
  const source = context !== null ? context.id : NO_OBJECT;
  return hand.filter((obj) => matchHooks().matches(game, obj, spec, { source, controller: playerId }));
}

/** One card to discard for a cost: at random by the game (CR 701.9b), else the payer's pick or the last. */
export function pickDiscard(game: Game, playerId: PlayerId, component: CostComponent, candidates: readonly GameObject[]): GameObject {
  if (componentKind(component) === CostKind.DISCARD_AT_RANDOM) return choice(game.rng, candidates);
  const agent = agentFor(game, playerId) as { chooseDiscard?(game: Game, player: PlayerId): ObjectId } | null;
  const picked = agent?.chooseDiscard !== undefined ? agent.chooseDiscard(game, playerId) : undefined;
  return candidates.find((c) => c.id === picked) ?? candidates[candidates.length - 1]!;
}

/** What could pay an exile cost, from the zone it names only; never the spell itself. */
export function exileCandidates(
  game: Game,
  playerId: PlayerId,
  component: CostComponent,
  context: GameObject,
  spell: GameObject | null = null,
): GameObject[] {
  const zone = EXILE_ZONES.get(componentKind(component))!;
  if (isThisCard(component)) {
    const obj = game.objects.get(costSubjectId(context));
    return obj !== undefined && isLive(obj) && obj.zone === zone ? [obj] : [];
  }
  const own = (): GameObject[] => zoneList(game, zone, playerId).map((id) => game.objects.get(id)!);
  let pool: GameObject[];
  const scope = { source: context.id, controller: playerId };
  if (component.filter == null) {
    // A bare count: any of the payer's cards there; never a permanent.
    pool = zone === Zone.BATTLEFIELD ? [] : own();
  } else {
    const spec = inZone(component.filter, zone);
    pool = zone === Zone.BATTLEFIELD
      ? matchHooks().find(game, spec, scope)
      : own().filter((obj) => matchHooks().matches(game, obj, spec, scope));
  }
  return pool.filter((obj) => spell === null || obj.id !== spell.id);
}

/** Craft's materials (CR 702.167a-b): your matching permanents and graveyard cards, not the crafter. */
export function materialCandidates(game: Game, playerId: PlayerId, component: CostComponent, context: GameObject): GameObject[] {
  const spec = component.filter;
  const scope = { source: context.id, controller: playerId };
  const onBattlefield = spec != null
    ? matchHooks().find(game, inZone(spec, Zone.BATTLEFIELD, { controller: ControllerRelationValues.YOU as never }), scope)
    : [];
  const inGraveyard = zoneList(game, Zone.GRAVEYARD, playerId)
    .map((id) => game.objects.get(id)!)
    .filter((obj) => spec == null || matchHooks().matches(game, obj, inZone(spec, Zone.GRAVEYARD), scope));
  const crafter = costSubjectId(context);
  return [...onBattlefield, ...inGraveyard].filter((obj) => obj.id !== crafter);
}

/** Pick what pays an exile cost: the top of a library in order (CR 401.2), else the player's choice. */
export function chooseExiled(game: Game, playerId: PlayerId, component: CostComponent, amount: number, context: GameObject): GameObject[] {
  const candidates = exileCandidates(game, playerId, component, context);
  if (candidates.length < amount) throw new CastError(exileShortfall(component));
  if (EXILE_ZONES.get(componentKind(component)) === Zone.LIBRARY) return candidates.slice(0, amount);
  return choosePayment(game, playerId, [...candidates].sort(byManaValueThenId(game)), amount);
}

const ZONE_NAMES: Record<number, string> = { [Zone.BATTLEFIELD]: "battlefield", [Zone.HAND]: "hand", [Zone.GRAVEYARD]: "graveyard", [Zone.LIBRARY]: "library" };

export function exileShortfall(component: CostComponent): string {
  const zone = ZONE_NAMES[EXILE_ZONES.get(componentKind(component))!] ?? "zone";
  return isThisCard(component) ? `this card is not in the ${zone}` : `not enough to exile from the ${zone}`;
}
