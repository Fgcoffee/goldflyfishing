/**
 * Replacement and prevention effects (CR 614, 615, 616). Ported from
 * mtgfish/rules/cr600_spells_and_abilities/cr614_replacement.py.
 *
 * A replacement effect watches for an event that *would* happen and changes
 * it before it does; nothing is undone, because nothing happened. That is
 * why "if a creature would die, exile it instead" produces no dies trigger.
 *
 * - CR 614.5: a replacement applies at most once to any given event.
 * - CR 616.1: when several could apply, the affected object's controller
 *   (or the affected player) orders them one at a time, re-checking what
 *   still applies after each.
 * - CR 614.15: a self-replacement effect applies before any other.
 *
 * CR 903.9 is split: 903.9b (a commander headed for hand or library) is a
 * replacement and lives here; 903.9a (one in a graveyard or exile) is a
 * state-based action, in sba.ts. A commander that dies really dies first.
 *
 * Importing this module installs it into replacement_hooks.ts.
 */

import { damageUnpreventable } from "../dummies";
import type { Ability, Condition, Effect, ObjectFilter, PlayerFilter, TokenSpec, Value } from "../../ir";
import { CardType, Zone } from "../../kernel/enums";
import { event, EventKind, REDIRECTED, replaced, withAmount, type EventKind as EventKindT, type GameEvent } from "../../kernel/events";
import { agentFor, invalidateAllCharacteristics, livingPlayers, logRecord, player, type Game } from "../../kernel/game";
import { addCounters as putCountersRaw, counterCount, type GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { NO_OBJECT, NO_PLAYER, type ObjectId, type PlayerId } from "../../kernel/ids";
import { emit } from "../emit";
import { flag, ir, list, num, numSet, str, strs } from "../ir_read";
import { besides, EACH_SOURCE, ONLY_IF_PREVENTED, spend } from "./prevention";
import { addCounters } from "../cr100_game_concepts/actions";
import { hasKeyword, hasSubtype, charsManaValue } from "../cr200_parts_of_a_card/characteristics";
import { creatureTypesOf } from "../cr200_parts_of_a_card/typeline";
import { chapterNumbers } from "../cr300_card_types/card_types";
import { becomePrepared } from "../cr700_additional_rules/preparation";
import { junkyardReplacement } from "../cr700_additional_rules/attractions";
import { copyPermanent } from "../cr700_additional_rules/faces";
import { characteristicsOf, type CopyEffect } from "./layers";
import { enteringCounters } from "../zones";
import { installReplacementHooks } from "./replacement_hooks";
import { execute, newResolution } from "./resolve";

/** What a replacement effect does to the event it catches (Python `ReplacementKind`). */
export const ReplacementKind = {
  /** "enters the battlefield tapped" */
  ENTERS_TAPPED: 0,
  /** "enters with N +1/+1 counters on it" */
  ENTERS_WITH_COUNTERS: 1,
  /** "if it would enter, instead ..." - send it somewhere else entirely. */
  REDIRECT_ZONE_CHANGE: 2,
  /** CR 903.9: a commander changing zones may go to the command zone. */
  COMMANDER_ZONE_CHOICE: 3,
  /** Damage: prevent some or all of it (CR 615). */
  PREVENT_DAMAGE: 4,
  /** Damage: change the amount, as doubling or halving effects do. */
  MODIFY_DAMAGE: 5,
  /** Damage: deal it to something else instead (CR 614.9). */
  REDIRECT_DAMAGE: 6,
  /** Counters: add extra, as Doubling Season does. */
  MODIFY_COUNTERS: 7,
  /** Cards: draw a different number, or not at all. */
  MODIFY_DRAW: 8,
  /** The event simply does not happen. */
  PREVENT_ENTIRELY: 9,
  /** Rain of Gore: a life gain becomes a life loss. */
  LIFE_GAIN_BECOMES_LOSS: 10,
  /** Life gain by a different amount. */
  MODIFY_LIFE_CHANGE: 11,
  /** CR 614.12: a self-replacement effect, applied first (CR 616.1). */
  SELF_REPLACEMENT: 12,
  /** CR 614.1: "it creates twice that many instead". */
  MODIFY_TOKENS: 13,
  /** "Lands you control enter untapped": applied last, to beat a tapland's own text. */
  ENTERS_UNTAPPED: 14,
  /** Life loss by a different amount. */
  MODIFY_LIFE_LOSS: 3000,
} as const;
export type ReplacementKind = (typeof ReplacementKind)[keyof typeof ReplacementKind];

/** One active replacement or prevention effect (Python `ReplacementEffect`). */
export interface ReplacementEffect {
  kind: ReplacementKind;
  eventKinds: ReadonlySet<EventKindT>;
  source: ObjectId;
  controller: PlayerId;
  /** Which objects' events this catches; null means the source's own. */
  subject: ObjectFilter | null;
  /** Which players' events this catches. */
  players: PlayerFilter | null;
  /** How much: counters added, damage prevented (-1 for "all"), and so on. */
  amount: number;
  /** "Enters with a number of additional counters equal to ...": counted for each one entering, as it does. */
  howMany: Value | null;
  /** Applied before `amount`: "twice that many, plus one". */
  multiplier: number;
  counterType: string;
  /** Where a redirect sends the object. */
  destination: Zone | null;
  /** What a redirect sends damage to. */
  redirectTo: ObjectId;
  /**
   * A static redirect's destination, read when the damage would be dealt
   * (CR 614.9): "this creature" is the source itself, "enchanted / equipped
   * creature" the permanent the source is attached to. "" uses `redirectTo`.
   */
  redirectRule: "" | "self" | "host";
  /**
   * How much a prevention effect prevents, beyond a plain amount (CR 615.1a):
   * "half that damage, rounded up" (Gisela), "all but N of that damage"
   * (Temple Altisaur, N in `amount`). "" is `amount` (0 or less: all of it).
   */
  preventShare: "" | "half-up" | "all-but";
  /** CR 614.15: applies before every other replacement effect. */
  isSelfReplacement: boolean;
  /** CR 615.5: a shield that is used up once it applies. */
  oneShot: boolean;
  used: boolean;
  /** CR 615.5: what a prevention effect does besides (`prevention.ts`). */
  besides: readonly Effect[];
  /** "If *a source* would deal damage": each source's damage by itself. */
  eachSource: boolean;
  /** "... the damage prevented this way": nothing when none could be (CR 615.12). */
  onlyIfPrevented: boolean;
  /** Damage events: which sources' damage is caught. */
  damageSource: ObjectFilter | null;
  /** CR 615: "dealt to and dealt by" one object. */
  bothWays: boolean;
  /** Counter and token events: the player doing the putting or creating. */
  actor: PlayerFilter | null;
  /** "If an effect would put counters": not a cost's, not CR 714.3b's. */
  effectsOnly: boolean;
  /** Zone changes: where it would have gone, and from where (null: anywhere). */
  watchedToZone: Zone | null;
  watchedFromZone: Zone | null;
  /** A gate on the whole replacement; null is always. */
  condition: Condition | null;
  /** CR 611.2b: how long one made by a resolving spell lasts, and when it began. */
  duration: number;
  createdTurn: number;
  text: string;
}

/** A ReplacementEffect with Python's defaults for everything not given. */
export function newReplacementEffect(
  fields: Partial<ReplacementEffect> & Pick<ReplacementEffect, "kind" | "eventKinds">,
): ReplacementEffect {
  return {
    source: NO_OBJECT,
    controller: NO_PLAYER,
    subject: null,
    players: null,
    amount: 0,
    howMany: null,
    multiplier: 1,
    counterType: "+1/+1",
    destination: null,
    redirectTo: NO_OBJECT,
    redirectRule: "",
    preventShare: "",
    isSelfReplacement: false,
    oneShot: false,
    used: false,
    besides: [],
    eachSource: false,
    onlyIfPrevented: false,
    damageSource: null,
    bothWays: false,
    actor: null,
    effectsOnly: false,
    watchedToZone: null,
    watchedFromZone: null,
    condition: null,
    duration: 0,
    createdTurn: 0,
    text: "",
    ...fields,
  };
}

const describe = (effect: ReplacementEffect): string => effect.text || `replacement ${effect.kind}`;

const EK = {
  REPLACEMENT: ir("EffectKind.REPLACEMENT"),
  PREVENT_DAMAGE: ir("EffectKind.PREVENT_DAMAGE"),
  SEQUENCE: ir("EffectKind.SEQUENCE"),
  CONDITIONAL: ir("EffectKind.CONDITIONAL"),
  OPTIONAL: ir("EffectKind.OPTIONAL"),
  CHOOSE_MODE: ir("EffectKind.CHOOSE_MODE"),
  UNPARSED: ir("EffectKind.UNPARSED"),
  ENTERS_AS_CHOICE: ir("EffectKind.ENTERS_AS_CHOICE"),
  BECOME_PREPARED: ir("EffectKind.BECOME_PREPARED"),
  TAP: ir("EffectKind.TAP"),
  ADD_COUNTERS: ir("EffectKind.ADD_COUNTERS"),
  COPY_PERMANENT: ir("EffectKind.COPY_PERMANENT"),
};
const STATIC: number = ir("AbilityKind.STATIC");
const ALWAYS: number = ir("ConditionKind.ALWAYS");
const AND: number = ir("ConditionKind.AND");

const isAlways = (c: Condition | null | undefined): boolean => c == null || num(c.kind) === ALWAYS;
const children = (e: Effect): readonly Effect[] => list(e.children);
const otherwise = (e: Effect): readonly Effect[] => list(e.otherwise);

/** Python `Effect.walk`: this effect and every descendant. */
function* walk(effect: Effect): Generator<Effect> {
  yield effect;
  for (const child of [...children(effect), ...otherwise(effect)]) yield* walk(child);
}

// ---------------------------------------------------------------------------
// Applying
// ---------------------------------------------------------------------------

/**
 * Run every applicable replacement effect over an event (CR 614, 616). The
 * modified event, or null if it was replaced out of existence. Each applies
 * at most once (CR 614.5), and the applicable set is re-derived after each
 * application (CR 616.2), since applying one changes what the others see.
 */
export function applyReplacements(game: Game, e: GameEvent): GameEvent | null {
  const applied = new Set<ReplacementEffect>();
  let current = e;
  for (let i = 0; i < 32; i++) {
    const candidates = active(game).filter((r) => !applied.has(r) && applies(game, r, current));
    if (candidates.length === 0) return current;
    // CR 614.15: self-replacement first, then the affected player's choice.
    candidates.sort((a, b) => Number(!a.isSelfReplacement) - Number(!b.isSelfReplacement) || a.source - b.source);
    const chosen = choose(game, current, candidates);
    applied.add(chosen);
    const next = perform(game, chosen, current);
    // A prevention shield of a stated size is spent by amount (CR 615.7), in perform.
    if (chosen.oneShot && chosen.kind !== ReplacementKind.PREVENT_DAMAGE) chosen.used = true;
    if (next === null) return null;
    current = next;
  }
  return current;
}

/**
 * Replacements in force: those a resolution registered, plus those a
 * permanent's static ability supplies - derived, not persisted (CR 611.3).
 */
function active(game: Game): ReplacementEffect[] {
  return [...registered(game).filter((r) => !r.used), ...staticReplacements(game)];
}

const registered = (game: Game): ReplacementEffect[] => game.replacementEffects as ReplacementEffect[];

const staticCache = new WeakMap<Game, { epoch: number; effects: ReplacementEffect[] }>();

/** The replacements the permanents' static abilities supply now (cached per epoch). */
export function staticReplacements(game: Game): ReplacementEffect[] {
  const cached = staticCache.get(game);
  if (cached !== undefined && cached.epoch === game.epoch) return cached.effects;
  const out: ReplacementEffect[] = [];
  for (const id of [...game.battlefield]) {
    const obj = game.objects.get(id);
    if (obj === undefined || obj.phasedOut) continue;
    for (const ability of characteristicsOf(game, obj).abilities) {
      if (num(ability.kind) !== STATIC || flag(ability.unparsed)) continue;
      // Partly read: none of it applies, rather than the half that was.
      if (list(ability.effects).some((e) => num(e.kind) === EK.UNPARSED)) continue;
      const gate = isAlways(ability.static_condition) ? null : (ability.static_condition as Condition);
      for (const [effect, condition] of replacementParts(list(ability.effects), gate)) {
        const built = replacementFromEffect(effect, { source: obj.id, controller: obj.controller, condition });
        if (built !== null) out.push(built);
      }
    }
  }
  staticCache.set(game, { epoch: game.epoch, effects: out });
  return out;
}

const andOf = (a: Condition, b: Condition): Condition => ({ $: "Condition", kind: AND, operands: [a, b], text: "and" } as Condition);

/**
 * The replacement and prevention effects inside a static ability, each with
 * its guard: SEQUENCEs are walked, and a CONDITIONAL with no "otherwise" is
 * a gate on what it wraps (CR 604.1).
 */
function* replacementParts(effects: readonly Effect[], gate: Condition | null): Generator<[Effect, Condition | null]> {
  for (const effect of effects) {
    const kind = num(effect.kind);
    if (kind === EK.REPLACEMENT || kind === EK.PREVENT_DAMAGE) yield [effect, gate];
    else if (kind === EK.SEQUENCE) yield* replacementParts(children(effect), gate);
    else if (kind === EK.CONDITIONAL && otherwise(effect).length === 0) {
      let inner = (effect.condition ?? { $: "Condition" }) as Condition;
      if (gate !== null) inner = andOf(gate, inner);
      yield* replacementParts(children(effect), inner);
    }
  }
}

const CONSTANT_VALUE = num(ir("ValueKind.CONSTANT"));

/** Event kinds that are damage being dealt (CR 120). */
const DAMAGE_EVENTS: ReadonlySet<EventKindT> = new Set([EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT]);

/**
 * The replacement effect an Effect describes, or null. One builder for both
 * places a replacement comes from - a permanent's static ability
 * (CR 614.1, 615.1) and a resolving spell that creates one for a duration
 * (CR 611.2) - so the two can't read the same words differently. Null for a
 * REPLACEMENT the engine has no kind for, which is never registered.
 */
export function replacementFromEffect(
  effect: Effect,
  options: { source: ObjectId; controller: PlayerId; condition?: Condition | null; duration?: number; createdTurn?: number },
): ReplacementEffect | null {
  const common = {
    subject: effect.targets ?? null,
    players: effect.players ?? null,
    damageSource: effect.damage_source ?? null,
    bothWays: flag(effect.both_ways),
    source: options.source,
    controller: options.controller,
    // A stated amount is a shield that is used up (CR 615.7); "all" is -1.
    amount: num(effect.amount?.constant),
    howMany: num(effect.replacement_kind) === ReplacementKind.ENTERS_WITH_COUNTERS ? (effect.amount ?? null) : null,
    condition: gateOf(options.condition ?? null, effect),
    duration: options.duration ?? 0,
    createdTurn: options.createdTurn ?? 0,
  };
  if (num(effect.kind) === EK.PREVENT_DAMAGE) {
    const words = strs(effect.keywords);
    return newReplacementEffect({
      ...common,
      besides: children(effect),
      eachSource: words.includes(EACH_SOURCE),
      onlyIfPrevented: words.includes(ONLY_IF_PREVENTED),
      kind: ReplacementKind.PREVENT_DAMAGE,
      eventKinds: damageEvents(strs(effect.keywords)),
      preventShare: shareOf((effect as unknown as { prevent_share?: unknown }).prevent_share),
      text: str(effect.text) || "prevent damage",
    });
  }
  const raw = num(effect.replacement_kind);
  if (num(effect.kind) !== EK.REPLACEMENT || !raw) return null;
  if (!(Object.values(ReplacementKind) as number[]).includes(raw)) return null;
  const kind = raw as ReplacementKind;
  // "That much damage plus X": a resolution works the X out first
  // (registerReplacement); unworked, the amount isn't known, and none is made.
  if (kind === ReplacementKind.MODIFY_DAMAGE && effect.amount != null && num(effect.amount.kind) !== CONSTANT_VALUE) return null;
  let events = eventsFor(kind);
  if (kind === ReplacementKind.MODIFY_DAMAGE || kind === ReplacementKind.PREVENT_DAMAGE || kind === ReplacementKind.REDIRECT_DAMAGE) events = damageEvents(strs(effect.keywords));
  const rule = (effect as unknown as { redirect_rule?: unknown }).redirect_rule;
  const zoneOrNull = (z: unknown): Zone | null => (z === undefined || z === null ? null : (num(z) as Zone));
  return newReplacementEffect({
    ...common,
    kind,
    eventKinds: events,
    actor: effect.actor ?? null,
    effectsOnly: strs(effect.keywords).includes("an effect"),
    multiplier: effect.multiplier === undefined ? 1 : num(effect.multiplier),
    counterType: effect.counter_type === undefined ? "" : str(effect.counter_type),
    destination: zoneOrNull(effect.zone),
    watchedToZone: zoneOrNull(effect.event_zone),
    watchedFromZone: zoneOrNull(effect.from_zone),
    redirectRule: rule === "self" || rule === "host" ? rule : "",
    text: str(effect.text),
  });
}

const shareOf = (v: unknown): ReplacementEffect["preventShare"] => (v === "half-up" || v === "all-but" ? v : "");


/**
 * Where a static redirect sends the damage now, or NO_OBJECT when it does
 * nothing: CR 614.9, the permanent must be on the battlefield and still a
 * battle, creature or planeswalker; and never to the permanent the damage is
 * already being dealt to.
 */
function redirectDestination(game: Game, effect: ReplacementEffect, e: GameEvent): ObjectId {
  const src = game.objects.get(effect.source);
  if (src === undefined || src.zone !== Zone.BATTLEFIELD) return NO_OBJECT;
  const id = effect.redirectRule === "self" ? src.id : src.attachedTo;
  const to = id === NO_OBJECT ? undefined : game.objects.get(id);
  if (to === undefined || to.zone !== Zone.BATTLEFIELD || to.id === e.objectId) return NO_OBJECT;
  const types = characteristicsOf(game, to).typeLine.types;
  if ((types & (CardType.CREATURE | CardType.PLANESWALKER | CardType.BATTLE)) === 0) return NO_OBJECT;
  return to.id;
}

/** The ability's gate and the effect's own condition, together. */
function gateOf(condition: Condition | null, effect: Effect): Condition | null {
  const own = isAlways(effect.condition) ? null : (effect.condition as Condition);
  if (condition === null) return own;
  if (own === null) return condition;
  return andOf(condition, own);
}

/** "combat damage" and "noncombat damage" are narrower than "damage". */
function damageEvents(keywords: readonly string[]): ReadonlySet<EventKindT> {
  if (keywords.includes("combat")) return new Set([EventKind.COMBAT_DAMAGE_DEALT]);
  if (keywords.includes("noncombat")) return new Set([EventKind.DAMAGE_DEALT]);
  return DAMAGE_EVENTS;
}

/** Which events a replacement of this kind watches. */
function eventsFor(kind: ReplacementKind): ReadonlySet<EventKindT> {
  switch (kind) {
    case ReplacementKind.MODIFY_COUNTERS:
      return new Set([EventKind.COUNTER_ADDED]);
    case ReplacementKind.MODIFY_TOKENS:
      return new Set([EventKind.TOKEN_CREATED]);
    case ReplacementKind.MODIFY_DRAW:
      return new Set([EventKind.DREW_CARD]);
    case ReplacementKind.ENTERS_TAPPED:
    case ReplacementKind.ENTERS_UNTAPPED:
      // A static "creatures your opponents control enter tapped" watches every entry.
      return new Set([EventKind.ENTERS_BATTLEFIELD]);
    case ReplacementKind.ENTERS_WITH_COUNTERS:
      // Given all together as it enters (`countersGivenAsItEnters`), not one event after another.
      return new Set();
    case ReplacementKind.MODIFY_DAMAGE:
    case ReplacementKind.PREVENT_DAMAGE:
      return DAMAGE_EVENTS;
    case ReplacementKind.MODIFY_LIFE_CHANGE:
    case ReplacementKind.LIFE_GAIN_BECOMES_LOSS:
      return new Set([EventKind.LIFE_GAINED]);
    case ReplacementKind.MODIFY_LIFE_LOSS:
      return new Set([EventKind.LIFE_LOST]);
    case ReplacementKind.REDIRECT_ZONE_CHANGE:
      return new Set([EventKind.ZONE_CHANGE]);
    default:
      return new Set();
  }
}

interface ReplacementOrderer {
  orderReplacements?(game: Game, affected: PlayerId, e: GameEvent, candidates: ReplacementEffect[]): ReplacementEffect | null;
}

/**
 * CR 616.1: the affected object's controller, or the affected player,
 * chooses - through the agent's `orderReplacements`; without one, the first
 * in the deterministic order, so replays match. "Enters untapped" always
 * goes after "enters tapped", which everyone would choose.
 */
function choose(game: Game, e: GameEvent, candidates: ReplacementEffect[]): ReplacementEffect {
  if (candidates.length > 1 && candidates.some((c) => c.kind === ReplacementKind.ENTERS_UNTAPPED)) {
    const others = candidates.filter((c) => c.kind !== ReplacementKind.ENTERS_UNTAPPED);
    if (others.length) return others[0]!;
  }
  if (candidates.length === 1) return candidates[0]!;
  let affected = e.player;
  if (affected === NO_PLAYER && e.objectId !== NO_OBJECT) {
    const obj = game.objects.get(e.objectId);
    if (obj !== undefined) affected = obj.controller;
  }
  const agent = affected !== NO_PLAYER ? (agentFor(game, affected) as ReplacementOrderer | null | undefined) : null;
  if (agent && typeof agent.orderReplacements === "function") {
    const picked = agent.orderReplacements(game, affected, e, candidates);
    if (picked !== null && candidates.includes(picked)) return picked;
  }
  return candidates[0]!;
}

function applies(game: Game, effect: ReplacementEffect, e: GameEvent): boolean {
  if (!effect.eventKinds.has(e.kind)) return false;
  const hooks = matchHooks();
  if (!isAlways(effect.condition) && !hooks.holds(game, effect.condition!, { source: effect.source, controller: effect.controller })) {
    return false;
  }
  // Each family of event says who is involved in its own fields.
  if (effect.kind === ReplacementKind.REDIRECT_DAMAGE && effect.redirectRule !== "" && redirectDestination(game, effect, e) === NO_OBJECT) return false;
  if (DAMAGE_EVENTS.has(e.kind)) return damageApplies(game, effect, e);
  if (e.kind === EventKind.TOKEN_CREATED) return tokenApplies(game, effect, e);
  if (e.kind === EventKind.COUNTER_ADDED) {
    // "+1/+1 counters" names a kind; an empty kind is any counters.
    if (effect.counterType && (e.data.length === 0 || e.data[0] !== effect.counterType)) return false;
    if (effect.effectsOnly && e.source === NO_OBJECT) return false;
    if (!actorMatches(game, effect, e)) return false;
  }
  if (e.kind === EventKind.ZONE_CHANGE) {
    if (effect.watchedToZone !== null && e.toZone !== effect.watchedToZone) return false;
    if (effect.watchedFromZone !== null && e.fromZone !== effect.watchedFromZone) return false;
  }
  if (effect.subject !== null) {
    const obj = game.objects.get(e.objectId);
    if (obj === undefined) return false;
    if (!hooks.matches(game, obj, effect.subject, { source: effect.source, controller: effect.controller })) return false;
  } else if (
    effect.source !== NO_OBJECT &&
    (effect.kind === ReplacementKind.ENTERS_TAPPED || effect.kind === ReplacementKind.ENTERS_WITH_COUNTERS)
  ) {
    // A self-only replacement applies to its own source and nothing else.
    if (e.objectId !== effect.source) return false;
  }
  if (effect.players !== null && e.player !== NO_PLAYER) {
    if (!hooks.resolvePlayers(game, effect.players, { controller: effect.controller }).includes(e.player)) return false;
  }
  return true;
}

/** CR 120, 614.9, 615: `subject`/`players` are the recipient, `damageSource` the source. */
function damageApplies(game: Game, effect: ReplacementEffect, e: GameEvent): boolean {
  if (effect.bothWays) return recipientMatches(game, effect, e) || sourceMatches(game, effect, effect.subject, e);
  if (!recipientMatches(game, effect, e)) return false;
  return effect.damageSource === null || sourceMatches(game, effect, effect.damageSource, e);
}

/** Who is being dealt the damage: nothing named means anyone. */
function recipientMatches(game: Game, effect: ReplacementEffect, e: GameEvent): boolean {
  const { subject, players } = effect;
  if (subject === null && players === null) return true;
  const hooks = matchHooks();
  if (e.objectId !== NO_OBJECT) {
    // "Damage that would be dealt to you" names a player and no object.
    if (subject === null) return false;
    const obj = game.objects.get(e.objectId);
    if (obj === undefined) return false;
    return hooks.matches(game, obj, subject, { source: effect.source, controller: effect.controller });
  }
  if (e.player === NO_PLAYER) return false;
  // The source too: "damage to enchanted player" is the player the Aura is attached to (CR 303.4b; Curse of Bloodletting).
  if (players !== null) return hooks.resolvePlayers(game, players, { controller: effect.controller, source: effect.source }).includes(e.player);
  return flag(subject?.includes_players);
}

/** Whether the damage's source fits `spec`, as it last existed (CR 609.7b). */
function sourceMatches(game: Game, effect: ReplacementEffect, spec: ObjectFilter | null, e: GameEvent): boolean {
  if (spec === null) return true;
  const obj = game.objects.get(e.source);
  if (obj === undefined) return false;
  return matchHooks().matches(game, obj, spec, { source: effect.source, controller: effect.controller, allowStale: true });
}

/** "If you would put ..." - the controller of what is doing it. */
function actorMatches(game: Game, effect: ReplacementEffect, e: GameEvent): boolean {
  if (effect.actor === null) return true;
  const obj = game.objects.get(e.source);
  if (obj === undefined) return false;
  return matchHooks().resolvePlayers(game, effect.actor, { controller: effect.controller }).includes(obj.controller);
}

/**
 * CR 111.1: who the tokens are for, and what they are - read against the
 * TokenSpec in the event's `data`, because none of them exists yet.
 */
function tokenApplies(game: Game, effect: ReplacementEffect, e: GameEvent): boolean {
  if (!actorMatches(game, effect, e)) return false;
  if (effect.players !== null && !matchHooks().resolvePlayers(game, effect.players, { controller: effect.controller }).includes(e.player)) {
    return false;
  }
  if (effect.subject !== null) {
    const spec = (e.data[0] ?? null) as TokenSpec | null;
    if (spec === null || !tokenSpecMatches(spec, effect.subject)) return false;
  }
  return true;
}

/** Whether a token about to be created fits a type description: types, subtypes, colours. */
export function tokenSpecMatches(spec: TokenSpec, wanted: ObjectFilter): boolean {
  const types = spec.types === undefined ? ir("CardType.CREATURE") : num(spec.types);
  const all = num(wanted.types_all);
  const any = num(wanted.types_any);
  const none = num(wanted.types_none);
  if (all && (types & all) !== all) return false;
  if (any && !(types & any)) return false;
  if (none && types & none) return false;
  const subtypes = new Set(strs(spec.subtypes));
  const subAll = strs(wanted.subtypes_all);
  const subAny = strs(wanted.subtypes_any);
  const subNone = strs(wanted.subtypes_none);
  if (subAll.length && !subAll.every((s) => subtypes.has(s))) return false;
  if (subAny.length && !subAny.some((s) => subtypes.has(s))) return false;
  if (subNone.length && subNone.some((s) => subtypes.has(s))) return false;
  const colors = num(spec.colors);
  const cAll = num(wanted.colors_all);
  const cAny = num(wanted.colors_any);
  const cNone = num(wanted.colors_none);
  if (cAll && (colors & cAll) !== cAll) return false;
  if (cAny && !(colors & cAny)) return false;
  return !(cNone && colors & cNone);
}

/** Carry out one replacement; the modified event, or null. */
function perform(game: Game, effect: ReplacementEffect, e: GameEvent): GameEvent | null {
  const kind = effect.kind;
  if (kind === ReplacementKind.PREVENT_ENTIRELY && (e.kind === EventKind.DAMAGE_DEALT || e.kind === EventKind.COMBAT_DAMAGE_DEALT) && damageUnpreventable(game, e.source, e.kind === EventKind.COMBAT_DAMAGE_DEALT)) return e;
  if (kind === ReplacementKind.PREVENT_ENTIRELY) {
    logRecord(game, `event ${e.kind} is prevented (${describe(effect)})`, { kind: "replace" });
    return null;
  }
  if (kind === ReplacementKind.PREVENT_DAMAGE) {
    // CR 615.12: unpreventable damage: the effect applies and prevents nothing; what else it does still happens.
    if (damageUnpreventable(game, e.source, e.kind === EventKind.COMBAT_DAMAGE_DEALT)) {
      if (!effect.onlyIfPrevented) besides(game, effect, e, e.amount);
      return e;
    }
    // CR 615.1a: Gisela prevents half, rounded up; Temple Altisaur all but N.
    const prevented =
      effect.preventShare === "half-up" ? Math.ceil(e.amount / 2)
      : effect.preventShare === "all-but" ? Math.max(0, e.amount - Math.max(0, effect.amount))
      : effect.amount <= 0 ? e.amount : Math.min(e.amount, effect.amount);
    if (prevented <= 0) return e;
    const remaining = e.amount - prevented;
    if (effect.oneShot && effect.amount > 0) {
      // CR 615.7: "the next 3 damage" is a shield of three, spent across events.
      effect.amount -= prevented;
      if (effect.amount <= 0) effect.used = true;
    } else if (effect.oneShot) {
      // CR 615.8: "the next time ... would deal damage": the next instance, all of it.
      spend(game, effect);
    }
    besides(game, effect, e, prevented);
    emit(game, event(EventKind.DAMAGE_PREVENTED, { objectId: e.objectId, player: e.player, source: e.source, amount: prevented }));
    return remaining <= 0 ? null : withAmount(e, remaining);
  }
  if (kind === ReplacementKind.REDIRECT_DAMAGE && effect.redirectRule !== "") {
    // CR 614.9: the same damage, from the same source, dealt to the permanent instead.
    const to = redirectDestination(game, effect, e);
    if (to === NO_OBJECT) return e;
    logRecord(game, `damage redirected (${describe(effect)})`, { kind: "replace" });
    return replaced(e, { objectId: to, player: NO_PLAYER, data: [REDIRECTED] });
  }
  if (kind === ReplacementKind.REDIRECT_DAMAGE) return replaced(e, { objectId: effect.redirectTo, player: NO_PLAYER });
  if (
    kind === ReplacementKind.MODIFY_COUNTERS ||
    kind === ReplacementKind.MODIFY_DRAW ||
    kind === ReplacementKind.MODIFY_TOKENS ||
    kind === ReplacementKind.MODIFY_DAMAGE ||
    kind === ReplacementKind.MODIFY_LIFE_CHANGE ||
    kind === ReplacementKind.MODIFY_LIFE_LOSS
  ) {
    // One arithmetic for the family: multiply, then add.
    return withAmount(e, Math.max(0, e.amount * effect.multiplier + effect.amount));
  }
  if (kind === ReplacementKind.LIFE_GAIN_BECOMES_LOSS) return { ...e, kind: EventKind.LIFE_LOST };
  if (kind === ReplacementKind.ENTERS_TAPPED || kind === ReplacementKind.ENTERS_UNTAPPED) {
    const obj = game.objects.get(e.objectId);
    if (obj !== undefined) obj.tapped = kind === ReplacementKind.ENTERS_TAPPED;
    return e;
  }
  if (kind === ReplacementKind.ENTERS_WITH_COUNTERS) {
    const obj = game.objects.get(e.objectId);
    if (obj !== undefined) {
      putCountersRaw(obj, effect.counterType, effect.amount);
      invalidateAllCharacteristics(game);
    }
    return e;
  }
  if (kind === ReplacementKind.REDIRECT_ZONE_CHANGE || kind === ReplacementKind.COMMANDER_ZONE_CHOICE) {
    return effect.destination === null ? e : replaced(e, { toZone: effect.destination });
  }
  return e;
}

// ---------------------------------------------------------------------------
// "As this enters" (CR 614.1c-e)
// ---------------------------------------------------------------------------

/**
 * CR 614.1c: "as this enters" effects from the entering object's own text -
 * self-replacements (CR 614.15) supplied by a permanent that isn't on the
 * battlefield yet, so applied at the moment of entry rather than registered.
 * Taplands enter tapped through here.
 */
export function applySelfEntryReplacements(game: Game, obj: GameObject, fromZone: Zone | null = null, copies = 0): void {
  sagaEntersWithLoreCounters(game, obj);
  for (const ability of characteristicsOf(game, obj).abilities) {
    if (num(ability.kind) !== STATIC || flag(ability.unparsed)) continue;
    for (const top of list(ability.effects)) {
      // Only the branch whose condition holds as it enters: "This land
      // enters tapped unless you control three or more other Islands" (CR
      // 614.1c). Walking every branch tapped every such land.
      for (const node of walkTaken(game, obj, top)) {
        const kind = num(node.kind);
        if (isAsThisEnters(node)) {
          asItEnters(game, obj, children(node));
          continue;
        }
        if (kind === EK.CHOOSE_MODE) {
          counterOrAbility(game, obj, node);
          continue;
        }
        if (kind === EK.COPY_PERMANENT && isEntryCopy(node)) {
          if (copies >= MOST_COPIES_ON_ENTERING || !enterAsCopy(game, obj, node, ability)) continue;
          // CR 707.5, 614.12: now it enters as what it copies, with what that says of entering.
          const copied = characteristicsOf(game, obj);
          for (const [counter, amount] of enteringCounters(copied)) {
            if (counterCount(obj, counter) === 0) addCounters(game, obj, counter, amount, { source: obj.id });
          }
          applySelfEntryReplacements(game, obj, fromZone, copies + 1);
          if (!copiedAgain(game, obj, node)) entersWithAsACopy(game, obj, node);
          return;
        }
        if (!isSelfEntry(node)) continue;
        if (kind === EK.ENTERS_AS_CHOICE) {
          becomeChosenCharacteristics(game, obj, node);
          continue;
        }
        if (kind === EK.BECOME_PREPARED) becomePrepared(game, obj); // CR 722.3a
        else if (kind === EK.TAP) obj.tapped = true;
        else if (kind === EK.ADD_COUNTERS) {
          // CR 702.54a, 702.176a: only while its condition holds as it enters.
          if (!entryConditionHolds(game, obj, node)) continue;
          let amount = entersWithHowMany(game, obj, node, fromZone);
          // CR 702.38a: N counters for each card revealed.
          if (str(ability.keyword).toLowerCase() === "amplify") amount *= amplifyReveals(game, obj);
          if (amount <= 0) continue;
          addCounters(game, obj, str(node.counter_type) || "+1/+1", amount, { source: obj.id });
        }
      }
    }
  }
}

/** A Clone copying a Clone that copied nothing may copy again (CR 707.5); this many times, no more. */
const MOST_COPIES_ON_ENTERING = 4;

/** CR 707.9e: whether another copy effect came after this one, as it entered: this one's extra counters don't happen. */
function copiedAgain(game: Game, obj: GameObject, node: Effect): boolean {
  const last = [...game.continuousEffects].reverse().find((ce) => ce.source === obj.id && (ce.effect as CopyEffect).copied !== undefined);
  return last !== undefined && (last.effect as CopyEffect).madeBy !== node;
}

/** "Except it enters with an additional +1/+1 counter on it if it's a creature" (CR 707.9e-f). */
export function entersWithAsACopy(game: Game, obj: GameObject, node: Effect, original: GameObject | null = null): void {
  const copied = original ?? (game.objects.get(num((lastCopyOf(game, obj)?.effect as CopyEffect | undefined)?.copy_source)) ?? null);
  for (const counters of list(node.copy_except?.enters_with) as Effect[]) {
    if (list(counters.keywords).includes(COPIES_YOURS) && copied?.controller !== obj.controller) continue;
    if (counters.targets != null && !matchHooks().matches(game, obj, counters.targets, { source: obj.id, controller: obj.controller })) continue;
    const amount = matchHooks().evaluate(game, counters.amount!, { source: obj.id, controller: obj.controller, xValue: obj.xValue });
    if (amount > 0) addCounters(game, obj, str(counters.counter_type), amount, { source: obj.id });
  }
}
/** The parser's `clauses.COPIES_YOURS`. */
const COPIES_YOURS = "if you control what it copies";
const lastCopyOf = (game: Game, obj: GameObject) =>
  [...game.continuousEffects].reverse().find((ce) => ce.source === obj.id && (ce.effect as CopyEffect).copied !== undefined);

/**
 * How many counters "enters with" gives: a number the card says, or one
 * found as it enters - the X its spell was cast with (CR 107.3m), "for each
 * creature card in your graveyard", "equal to the greatest power among other
 * creatures you control". The permanent isn't there yet while that is
 * counted, and one entering from a graveyard is still a card in it.
 */
function entersWithHowMany(game: Game, obj: GameObject, node: Effect, fromZone: Zone | null): number {
  const amount = node.amount;
  if (amount === undefined || num(amount.kind) === VALUE_CONSTANT) return Math.max(1, num(amount?.constant));
  return countedWithoutIt(game, obj, amount, fromZone, { source: obj.id, controller: obj.controller, xValue: obj.xValue, remembered: [obj.id] });
}

/**
 * CR 614.1c: the counters other permanents' abilities and the turn's effects
 * give what is entering, each with its kind and number. CR 614.12: only those
 * that were there before it, so not a giver entering with it; its own static
 * ability may give it some. "For each Angel you already control" is counted
 * without the one entering.
 */
export function countersGivenAsItEnters(game: Game, obj: GameObject): [string, number][] {
  const given: [string, number][] = [];
  for (const effect of active(game)) {
    if (effect.kind !== ReplacementKind.ENTERS_WITH_COUNTERS || effect.howMany === null || effect.subject === null) continue;
    const giver = game.objects.get(effect.source);
    if (effect.duration === 0 && giver !== undefined && giver.id !== obj.id && giver.enteredBatch !== -1 && giver.enteredBatch === obj.enteredBatch) continue;
    const asked = { source: effect.source, controller: effect.controller };
    if (!isAlways(effect.condition) && !matchHooks().holds(game, effect.condition!, asked)) continue;
    if (!matchHooks().matches(game, obj, effect.subject, asked)) continue;
    const n = givenTo(game, obj, effect.howMany, asked);
    if (n > 0) given.push([effect.counterType || "+1/+1", n]);
  }
  return given;
}

/** How many it is given: counted without it, or read of it ("for each mana from a Treasure spent to cast it"). */
function givenTo(game: Game, obj: GameObject, howMany: Value, asked: { source: ObjectId; controller: PlayerId }): number {
  if (num(howMany.kind) === VALUE_CONSTANT) return num(howMany.constant);
  const about = { ...asked, xValue: 0, remembered: [obj.id] };
  if (howMany.filter?.remembered === true) return Math.max(0, matchHooks().evaluate(game, howMany, about));
  return countedWithoutIt(game, obj, howMany, null, about);
}

/** A number counted as `obj` enters, while it isn't there yet. */
function countedWithoutIt(game: Game, obj: GameObject, amount: Value, fromZone: Zone | null, asked: Parameters<ReturnType<typeof matchHooks>["evaluate"]>[2]): number {
  const [zone, at] = [obj.zone, game.battlefield.indexOf(obj.id)];
  const graveyard = fromZone === Zone.GRAVEYARD ? player(game, obj.owner).graveyard : null;
  if (at >= 0) game.battlefield.splice(at, 1);
  if (graveyard !== null) {
    graveyard.push(obj.id);
    obj.zone = Zone.GRAVEYARD;
  }
  invalidateAllCharacteristics(game);
  try {
    return Math.max(0, matchHooks().evaluate(game, amount, asked));
  } finally {
    if (graveyard !== null) graveyard.splice(graveyard.lastIndexOf(obj.id), 1);
    obj.zone = zone;
    if (at >= 0) game.battlefield.splice(at, 0, obj.id);
    invalidateAllCharacteristics(game);
  }
}
const VALUE_CONSTANT = ir("ValueKind.CONSTANT");

interface EntryChooser {
  chooseAmplifyReveals?(game: Game, playerId: PlayerId, obj: GameObject, eligible: readonly ObjectId[]): readonly ObjectId[] | null;
  chooseReadAhead?(game: Game, playerId: PlayerId, obj: GameObject, final: number): number;
  chooseTributePayer?(game: Game, playerId: PlayerId, obj: GameObject, opponents: readonly PlayerId[]): PlayerId;
  chooseOptional?(game: Game, playerId: PlayerId, effect: Effect): boolean;
  chooseEntryOption?(game: Game, playerId: PlayerId, obj: GameObject, options: readonly Effect[]): number;
  chooseCopyTarget?(game: Game, playerId: PlayerId, candidates: readonly GameObject[]): GameObject | null;
}
const entryAgent = (game: Game, playerId: PlayerId) => (agentFor(game, playerId) ?? {}) as EntryChooser;

/**
 * CR 702.38a: how many cards its controller reveals from hand as `obj`
 * enters, each sharing a creature type with it - the agent's
 * `chooseAmplifyReveals`, else every eligible card.
 */
export function amplifyReveals(game: Game, obj: GameObject): number {
  const types = (o: GameObject) => new Set(creatureTypesOf(characteristicsOf(game, o).typeLine).map((n) => n.toLowerCase()));
  const mine = types(obj);
  if (mine.size === 0) return 0;
  const eligible = player(game, obj.controller).hand.filter((id) => {
    if (id === obj.id) return false;
    const card = game.objects.get(id);
    return card !== undefined && [...types(card)].some((t) => mine.has(t));
  });
  if (eligible.length === 0) return 0;
  let revealed = [...eligible];
  const agent = entryAgent(game, obj.controller);
  if (typeof agent.chooseAmplifyReveals === "function") {
    const picked = agent.chooseAmplifyReveals(game, obj.controller, obj, [...eligible]);
    if (picked != null) revealed = eligible.filter((id) => picked.includes(id));
  }
  for (const id of revealed) emit(game, event(EventKind.REVEALED, { objectId: id, player: obj.controller }));
  if (revealed.length) logRecord(game, `amplify: revealed ${revealed.length} card(s)`, { kind: "replace", player: obj.controller });
  return revealed.length;
}

/** `walk`, but through a CONDITIONAL only into the branch its condition picks as `obj` enters. */
function* walkTaken(game: Game, obj: GameObject, effect: Effect): Generator<Effect> {
  if (num(effect.kind) === EK.CONDITIONAL && !isAlways(effect.condition)) {
    const holds = matchHooks().holds(game, effect.condition as Condition, { source: obj.id, controller: obj.controller });
    for (const child of holds ? children(effect) : otherwise(effect)) yield* walkTaken(game, obj, child);
    return;
  }
  if (num(effect.kind) === EK.OPTIONAL && children(effect).some(isSelfEntry) && !entersThatWay(game, obj, effect)) return;
  yield effect;
  if (isAsThisEnters(effect) || num(effect.kind) === EK.CHOOSE_MODE) return;
  for (const child of [...children(effect), ...otherwise(effect)]) yield* walkTaken(game, obj, child);
}

/**
 * "You may have this permanent enter with an additional +1/+1 counter on it"
 * (unleash, CR 702.98a): its controller's choice - or, for tribute (CR
 * 702.104a), that of an opponent its controller chooses, and noted for "if
 * tribute wasn't paid" (CR 702.104b).
 */
function entersThatWay(game: Game, obj: GameObject, effect: Effect): boolean {
  let decides = obj.controller;
  const tribute = num(effect.players?.scope) === OPPONENT;
  if (tribute) {
    const opponents = livingPlayers(game).map((p) => p.id).filter((p) => p !== obj.controller);
    if (opponents.length === 0) return false;
    const picked = entryAgent(game, obj.controller).chooseTributePayer?.(game, obj.controller, obj, opponents);
    decides = picked !== undefined && opponents.includes(picked) ? picked : opponents[0]!;
  }
  const agent = entryAgent(game, decides);
  const yes = agent.chooseOptional === undefined || agent.chooseOptional(game, decides, effect);
  if (tribute) obj.tributePaid = yes;
  return yes;
}
const OPPONENT = ir("PlayerScope.OPPONENT");

/** Riot (CR 702.136a): a +1/+1 counter as it enters, or haste - the agent's `chooseEntryOption`; the counter without one. */
function counterOrAbility(game: Game, obj: GameObject, effect: Effect): void {
  const options = children(effect);
  const picked = entryAgent(game, obj.controller).chooseEntryOption?.(game, obj.controller, obj, options);
  const chosen = options[picked !== undefined && Number.isInteger(picked) && picked >= 0 && picked < options.length ? picked : 0];
  if (chosen === undefined) return;
  execute(newResolution(game, obj.id, obj.controller), [chosen]);
  invalidateAllCharacteristics(game);
}

/**
 * CR 614.1c, 614.12a: "As this land enters, you may pay 2 life. If you don't,
 * it enters tapped." - all of it before the permanent is there, so it can't
 * be what's returned or sacrificed (Rescuer Sphinx).
 */
function asItEnters(game: Game, obj: GameObject, instructions: readonly Effect[]): void {
  const at = game.battlefield.indexOf(obj.id);
  if (at >= 0) game.battlefield.splice(at, 1);
  try {
    execute(newResolution(game, obj.id, obj.controller, { xValue: obj.xValue }), instructions);
  } finally {
    if (at >= 0) game.battlefield.splice(Math.min(at, game.battlefield.length), 0, obj.id);
    invalidateAllCharacteristics(game);
  }
}

/**
 * "As this enters, [instructions]" (CR 614.1c), marked so by the parser. One
 * that says what the permanent itself enters as is applied node by node.
 */
function isAsThisEnters(effect: Effect): boolean {
  if (num(effect.kind) !== EK.SEQUENCE || str(effect.text) !== "as this enters") return false;
  return !children(effect).some((child) => num(child.kind) === EK.ENTERS_AS_CHOICE || num(child.kind) === EK.COPY_PERMANENT);
}

function entryConditionHolds(game: Game, obj: GameObject, node: Effect): boolean {
  if (isAlways(node.condition)) return true;
  return matchHooks().holds(game, node.condition as Condition, { source: obj.id, controller: obj.controller });
}

/**
 * CR 714.3a-b: a Saga's intrinsic "enters with" lore counters - one, or
 * with read ahead a chosen number up to its final chapter (the agent's
 * `chooseReadAhead`; one without it). Put on with addCounters so chapter I
 * triggers (CR 714.2b).
 */
function sagaEntersWithLoreCounters(game: Game, obj: GameObject): void {
  const chars = characteristicsOf(game, obj);
  if (!hasSubtype(chars, "Saga")) return;
  let amount = 1;
  if (hasKeyword(chars, "Read Ahead")) {
    const numbers = chapterNumbers(chars);
    const final = numbers.length ? numbers[numbers.length - 1]! : 0;
    const agent = entryAgent(game, obj.controller);
    if (typeof agent.chooseReadAhead === "function" && final > 1) {
      const picked = agent.chooseReadAhead(game, obj.controller, obj, final);
      if (Number.isInteger(picked) && picked >= 1 && picked <= final) amount = picked;
    }
  }
  addCounters(game, obj, "lore", amount, { source: obj.id });
}

/**
 * CR 208.2b: "it becomes your choice of a 3/3 creature, a 2/2 creature with
 * flying, or ...", as it enters or is turned face up. The controller picks
 * one of `effect.children` (the agent's `chooseEntryOption`; the first
 * without one), and its effects apply to this object from now on.
 *
 * DIVERGENCE (as in Python): CR 208.2b makes the chosen values copiable;
 * here they're continuous effects, so a copy copies the printed card.
 */
export function becomeChosenCharacteristics(game: Game, obj: GameObject, effect: Effect): void {
  const options = children(effect);
  if (options.length === 0) return;
  let index = 0;
  const agent = entryAgent(game, obj.controller);
  if (typeof agent.chooseEntryOption === "function") {
    const picked = agent.chooseEntryOption(game, obj.controller, obj, options);
    if (Number.isInteger(picked) && picked >= 0 && picked < options.length) index = picked;
  }
  execute(newResolution(game, obj.id, obj.controller), [options[index]!]);
  invalidateAllCharacteristics(game);
  logRecord(game, `${characteristicsOf(game, obj).name} becomes ${str(options[index]!.text) || `option ${index + 1}`}`, {
    kind: "replace",
    player: obj.controller,
  });
}

/** "enters as a copy of ...", told apart from a copy on resolution by its text. */
function isEntryCopy(effect: Effect): boolean {
  return str(effect.text).startsWith("enters as a copy");
}

/**
 * CR 614.1c, 706.2: the permanent enters already being something else. The
 * agent's `chooseCopyTarget` (null declines); without one, the biggest
 * candidate by power, then mana value, then id, so replays match. Returns
 * whether it became one.
 */
function enterAsCopy(game: Game, obj: GameObject, effect: Effect, ability: Ability): boolean {
  const spec = effect.targets ?? null;
  if (spec === null) return false;
  const candidates = matchHooks()
    .find(game, spec, { source: obj.id, controller: obj.controller })
    .filter((other) => other.id !== obj.id);
  if (candidates.length === 0) return false; // it enters as itself
  const agent = entryAgent(game, obj.controller);
  let chosen: GameObject;
  if (typeof agent.chooseCopyTarget === "function") {
    const picked = agent.chooseCopyTarget(game, obj.controller, candidates);
    if (picked == null) return false;
    chosen = picked;
  } else {
    const key = (o: GameObject): [number, number, number] => {
      const c = characteristicsOf(game, o);
      return [c.power ?? 0, charsManaValue(c), o.id];
    };
    chosen = candidates.reduce((best, o) => {
      const [a, b] = [key(o), key(best)];
      return a[0] > b[0] || (a[0] === b[0] && (a[1] > b[1] || (a[1] === b[1] && a[2] > b[2]))) ? o : best;
    });
  }
  copyPermanent(game, obj, chosen, { except: effect.copy_except ?? null, ability, duration: num(effect.duration), madeBy: effect });
  if (list(effect.keywords).includes("tapped")) obj.tapped = true; // "enter tapped as a copy of" (Vesuva)
  invalidateAllCharacteristics(game);
  logRecord(game, `${characteristicsOf(game, obj).name} enters as a copy`, { kind: "replace", player: obj.controller });
  return true;
}

/** Whether this effect is one of the "as it enters" shapes (by its text, as the parser marks them). */
function isSelfEntry(effect: Effect): boolean {
  const kind = num(effect.kind);
  if (kind === EK.ENTERS_AS_CHOICE) return true;
  if (kind !== EK.TAP && kind !== EK.ADD_COUNTERS && kind !== EK.BECOME_PREPARED) return false;
  // No targets is the effect's own source; the grammar writes an explicit self-filter.
  if (effect.targets != null && !flag(effect.targets.source_only)) return false;
  return str(effect.text).startsWith("enters ");
}

// ---------------------------------------------------------------------------
// Commander rule 903.9b
// ---------------------------------------------------------------------------

/** CR 903.9b applies to these zones only; graveyard and exile are the SBA's (903.9a). */
const REPLACED_COMMANDER_ZONES: ReadonlySet<Zone> = new Set([Zone.HAND, Zone.LIBRARY]);

/** CR 903.9b: a commander headed for its owner's hand or library may go to the command zone. */
export function commanderZoneReplacement(game: Game, e: GameEvent): GameEvent {
  const obj = game.objects.get(e.objectId);
  if (obj === undefined || !obj.isCommander) return e;
  if (e.toZone === null || !REPLACED_COMMANDER_ZONES.has(e.toZone)) return e;
  // Leaving the command zone on purpose (Command Beacon): "instead" would be
  // staying where it is, which no owner choosing the move would take.
  if (obj.zone === Zone.COMMAND) return e;
  if (!wantsCommandZone(game, obj, e.toZone)) return e;
  logRecord(game, `${characteristicsOf(game, obj).name} goes to the command zone instead`, { kind: "commander", player: obj.owner });
  emit(game, event(EventKind.COMMANDER_MOVED_TO_COMMAND_ZONE, { objectId: obj.id, player: obj.owner, fromZone: e.fromZone }));
  return replaced(e, { toZone: Zone.COMMAND });
}

/**
 * Whether the commander's owner takes the CR 903.9 option: the agent's
 * `moveCommanderToCommandZone`, else yes - right in nearly every situation.
 */
export function wantsCommandZone(game: Game, obj: GameObject, toZone: Zone): boolean {
  const agent = agentFor(game, obj.owner) as {
    moveCommanderToCommandZone?: (game: Game, owner: PlayerId, obj: GameObject, zone: Zone) => boolean;
  } | null | undefined;
  if (agent && typeof agent.moveCommanderToCommandZone === "function") {
    return Boolean(agent.moveCommanderToCommandZone(game, obj.owner, obj, toZone));
  }
  return true;
}

// ---------------------------------------------------------------------------
// Registration
// ---------------------------------------------------------------------------

/** Register a replacement a resolving spell or ability created (CR 611.2). */
export function register(game: Game, effect: ReplacementEffect): ReplacementEffect {
  game.replacementEffects.push(effect);
  return effect;
}

/** Drop the used-up ones. */
export function clearExpired(game: Game): void {
  game.replacementEffects = registered(game).filter((r) => !r.used);
}

/** Python `Game.has_replacements`: any registered or static replacement in force. */
export function hasReplacements(game: Game): boolean {
  return registered(game).some((r) => !r.used) || staticReplacements(game).length > 0;
}

/** Install into replacement_hooks.ts. Done on import; callable again (tests). */
export function installReplacements(): void {
  installReplacementHooks({
    hasReplacements: (game) => hasReplacements(game),
    replace: (game, e) => (hasReplacements(game) ? applyReplacements(game, e) : e),
    commanderZoneReplacement: (game, e) => commanderZoneReplacement(game, e),
    applySelfEntryReplacements: (game, obj, fromZone) => applySelfEntryReplacements(game, obj, fromZone),
    // CR 717.6, after the other replacements (zones.ts calls it last).
    junkyardReplacement: (game, obj, e) => junkyardReplacement(game, obj, e),
  });
}

installReplacements();
