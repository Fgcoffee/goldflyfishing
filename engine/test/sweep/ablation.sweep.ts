/**
 * Which instructions do nothing? Every card whose abilities work is played on
 * a full board, once as it is and once for each of its instructions with that
 * instruction taken out. If the game goes the same way on every board tried,
 * the instruction was read and never carried out (F134: 88 cards said "can't
 * be countered" and nothing asked).
 *
 * An instant or sorcery is cast and resolved. A permanent is cast and its
 * abilities activated, and then two turns are played, its controller's and an
 * opponent's, with spells, lands, attacks and blocks. That is slow, and most
 * triggers never trigger: with "abilities", each triggered or activated
 * ability is put on the stack by itself, as if the thing it waits for had
 * just happened or its cost been paid, and resolved.
 *
 *   SWEEP_BOARD=board.json SWEEP_IN=docs_0.json SWEEP_OUT=out_0.json \
 *     SWEEP_WHAT=spells|permanents|abilities SWEEP_PART=0/4 npx vitest run --config vitest.sweep.config.ts
 *
 * Both inputs are JSON lists of card documents; board.json has the cards
 * named below. A hit is a question, not a verdict: the board may simply not
 * have what the instruction is about.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { Ability, CardDocument, Effect } from "../../src/ir";
import { complete, faceAbilities } from "../../src/ir";
import { ir, list, numSet } from "../../src/rules/ir_read";
import { matches, resolvePlayers } from "../../src/rules/match/matching";
import type { CardDef } from "../../src/kernel/card";
import { CardType, Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { createObject, newGame, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { attach, attachToPlayer, draw, gainLife, loseLife } from "../../src/rules/cr100_game_concepts/actions";
import { createTokens } from "../../src/rules/cr100_game_concepts/tokens";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { newPlayer } from "../../src/rules/cr100_game_concepts/player";
import { ActionKind, PASS, perform, settle, type Action } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { takeTurn } from "../../src/rules/cr500_turn_structure/turn";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { pendingTrigger, putTriggersOnStack } from "../../src/rules/cr600_spells_and_abilities/triggers";
import { activeAbilities } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "../rules/agent_util";

const INSTANT = ir("CardType.INSTANT") as number;
const SORCERY = ir("CardType.SORCERY") as number;
const LAND = ir("CardType.LAND") as number;
const ACTIVATED = ir("AbilityKind.ACTIVATED") as number;
const TRIGGERED = ir("AbilityKind.TRIGGERED") as number;

type Json = Record<string, unknown>;
const read = (path: string): CardDocument[] => JSON.parse(readFileSync(path, "utf8")) as CardDocument[];
const BOARD = new Map(read(process.env["SWEEP_BOARD"]!).map((d) => [d.name, d]));
const [PART, PARTS] = (process.env["SWEEP_PART"] ?? "0/1").split("/").map(Number) as [number, number];
const DOCS = read(process.env["SWEEP_IN"]!).filter((_, i) => i % PARTS === PART);
const ABILITIES = process.env["SWEEP_WHAT"] === "abilities";
const SPELLS = !ABILITIES && (process.env["SWEEP_WHAT"] ?? "spells") === "spells";
/** SWEEP_CHANGES=1: also write what each instruction changed, to look for changes its text doesn't speak of. */
const CHANGES = (process.env["SWEEP_CHANGES"] ?? "") !== "";
const CHOOSE_MODE = ir("EffectKind.CHOOSE_MODE") as number;
const NOTHING = { $: "Effect", kind: ir("EffectKind.SEQUENCE"), children: [] } as unknown as Effect;

const cards = new Map<string, CardDef>();
const readings = new Map<string, readonly Ability[]>();
function cardOf(doc: CardDocument): CardDef {
  let card = cards.get(doc.name);
  if (card === undefined) cards.set(doc.name, (card = complete(doc.card) as unknown as CardDef));
  return card;
}
const isTested = (o: GameObject): boolean => (o.card as CardDef | null)?.name === tested.name;
/** The face's abilities as play.ts gives them, with some taken out. */
let tested = { name: "", face: 0, abilities: [] as readonly Ability[], mode: 0, index: 0 };
const provider = {
  abilitiesFor(card: unknown, faceIndex: number): readonly Ability[] {
    const name = (card as CardDef | null)?.name ?? "";
    if (name === tested.name && faceIndex === tested.face) return tested.abilities;
    const doc = BOARD.get(name);
    if (doc === undefined) return [];
    let found = readings.get(name);
    const face = doc.faces.find((f) => f.face === faceIndex);
    if (found === undefined) readings.set(name, (found = face === undefined ? [] : activeAbilities(faceAbilities(face))));
    return found;
  },
};

interface Board {
  game: Game;
  card: GameObject;
}
interface Variant {
  name: string;
  /** Which candidate is chosen for each target. */
  pick: "first" | "last";
  scene: "main" | "stack" | "combat" | "turns";
}
const TURNS: Variant[] = [
  { name: "turns/last", pick: "last", scene: "turns" },
  { name: "turns/first", pick: "first", scene: "turns" },
];
const SPELL: Variant[] = [
  { name: "main/last", pick: "last", scene: "main" },
  { name: "main/first", pick: "first", scene: "main" },
  { name: "combat/last", pick: "last", scene: "combat" },
  { name: "combat/first", pick: "first", scene: "combat" },
  { name: "stack/last", pick: "last", scene: "stack" },
];
const ABILITY: Variant[] = SPELL.filter((v) => v.scene !== "stack");
const VARIANTS = ABILITIES ? ABILITY : SPELLS ? SPELL : TURNS;
const PERMANENTS = ["Grizzly Bears", "Air Elemental", "Isamaru, Hound of Konda", "Bronze Sable", "Universal Automaton", "Sol Ring", "Bonesplitter", "Intangible Virtue", "Jace Beleren", "Forest", "Island", ...(SPELLS || ABILITIES ? ["Plains", "Mountain", "Swamp", "Wastes"] : []), ...(ABILITIES ? ["Vampire Nighthawk", "Raging Goblin", "Wall of Wood", "Command Tower", "Snow-Covered Swamp"] : [])];
const HAND = ["Shock", "Hill Giant", "Forest", "Sol Ring"];
const GRAVEYARD = ["Grizzly Bears", "Shock", "Divination", "Forest", "Sol Ring", "Air Elemental", "Intangible Virtue", ...(ABILITIES ? ["Isamaru, Hound of Konda", "Jace Beleren", "Bonesplitter", "Pacifism", "Vampire Nighthawk", "Universal Automaton"] : [])];
const LIBRARY = ["Hill Giant", "Forest", "Shock", "Air Elemental", "Island", "Sol Ring", "Divination", "Plains", "Isamaru, Hound of Konda", "Intangible Virtue", "Mountain", "Jace Beleren", "Swamp", "Grizzly Bears", "Wastes"];

function build(doc: CardDocument, variant: Variant): Board {
  const game = newGame([newPlayer(0), newPlayer(1), newPlayer(2)], { abilityProvider: provider });
  game.turn = 5;
  game.activePlayer = 0;
  game.phase = Phase.PRECOMBAT_MAIN;
  game.step = Step.MAIN;
  const put = (name: string, who: number, zone: Zone): GameObject => createObject(game, cardOf(BOARD.get(name)!), who, zone);
  for (const who of [0, 1]) {
    for (const name of PERMANENTS) {
      const o = put(name, who, Zone.BATTLEFIELD);
      o.summoningSick = false;
      if (name === "Jace Beleren") o.counters.set("loyalty", 3);
      if (name === "Air Elemental") {
        o.counters.set("+1/+1", 1);
        o.damage = 1;
      }
      if (name === "Isamaru, Hound of Konda" || name === "Island") o.tapped = true;
    }
    for (const name of HAND) put(name, who, Zone.HAND);
    for (const name of GRAVEYARD) put(name, who, Zone.GRAVEYARD);
    for (const name of LIBRARY) put(name, who, Zone.LIBRARY);
    player(game, who).energy = 4;
    player(game, who).life = 30;
  }
  const card = createObject(game, cardOf(doc), 0, Zone.HAND);
  for (const who of [0, 1, 2]) {
    setAgent(game, who, {
      chooseTargets: (_g: Game, _p: number, _s: number, candidates: readonly (readonly number[])[]) =>
        candidates.map((group) => (variant.pick === "first" ? group.slice(0, 3) : group.slice(-1))),
      chooseModes: (_g: Game, _p: number, _s: number, offered: [number, unknown, number][]) =>
        [offered.find(([i]) => i === tested.mode)?.[0] ?? offered[0]![0]],
      declareBlockers: (_g: Game, _p: number, combat: { attacking: Map<number, unknown> }, able: GameObject[]) =>
        new Map(able.length > 0 && combat.attacking.size > 0 ? [[able[able.length - 1]!.id, [[...combat.attacking.keys()][0]!]]] : []),
      declareAttackers: (_g: Game, _p: number, able: GameObject[]) => new Map([...able].sort((a, b) => Number(isTested(b)) - Number(isTested(a))).slice(0, 3).map((o) => [o.id, o.controller === 0 ? 1 : 0])),
    });
  }
  for (const c of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(game, 0).manaPool, manaKind(c), 4);
  game.epoch += 1;
  let shown = card;
  if (ABILITIES) {
    shown = moveObject(game, card, Zone.BATTLEFIELD);
    if (tested.face > 0) shown.faceIndex = tested.face;
    shown.summoningSick = false;
    shown.xValue = 2;
    // Whatever counters it speaks of, it has.
    const said = tested.abilities.map((a) => a.text ?? "").join(" ");
    for (const [, kind] of said.matchAll(/([+-]\d+\/[+-]\d+|[a-z]+) counters?\b/g)) if (!NOT_COUNTERS.has(kind!)) shown.counters.set(kind!, 3);
    for (const kind of ["charge", "+1/+1", "loyalty"]) shown.counters.set(kind, 3);
    if (/cumulative upkeep/i.test(said)) shown.counters.set("age", 3);
    for (const who of [0, 1]) {
      createTokens(game, { $: "TokenSpec", types: CardType.ARTIFACT, subtypes: ["Treasure"] } as never, who, 1);
      createTokens(game, { $: "TokenSpec", types: CardType.CREATURE, subtypes: ["Soldier"], colors: Color.WHITE, power: { $: "Value", constant: 1 }, toughness: { $: "Value", constant: 1 } } as never, who, 1);
    }
    gainLife(game, 0, 2);
    loseLife(game, 0, 1);
    draw(game, 0, 1);
    // An Aura or Equipment is on something of the kind it speaks of.
    const on = /(?:enchanted|equipped) (creature|land|planeswalker|artifact|permanent|enchantment|player|opponent|Vehicle|Forest|Equipment)/.exec(said)?.[1];
    if (on === "player" || on === "opponent") attachToPlayer(game, shown, 1);
    else if (on !== undefined) {
      const host = [...game.battlefield].map((id) => game.objects.get(id)!).find((o) => o.controller === 0 && o !== shown && nameIs(o, HOST[on] ?? "Grizzly Bears"));
      if (host !== undefined) attach(game, shown, host);
    }
    game.pendingTriggers = [];
    game.epoch += 1;
  }
  if (variant.scene === "combat") {
    game.phase = Phase.COMBAT;
    game.step = Step.DECLARE_ATTACKERS;
    declareAttackers(game);
    game.step = Step.DECLARE_BLOCKERS;
    declareBlockers(game);
    settle(game);
  }
  if (variant.scene === "stack") {
    const spell = createObject(game, cardOf(BOARD.get("Hill Giant")!), 1, Zone.STACK);
    spell.wasCast = true;
    if (!game.stack.includes(spell.id)) game.stack.push(spell.id);
  }
  return { game, card: shown };
}

const NOT_COUNTERS: ReadonlySet<string> = new Set(["a", "the", "those", "more", "that", "no", "of", "with", "each", "all", "other", "many", "two", "three"]);
const HOST: Readonly<Record<string, string>> = { land: "Forest", Forest: "Forest", planeswalker: "Jace Beleren", artifact: "Sol Ring", enchantment: "Intangible Virtue", Equipment: "Bonesplitter" };
const nameIs = (o: GameObject, name: string): boolean => (o.card as CardDef | null)?.name === name;

/** Everything about the game that a player could see or a rule could ask, without the ids. */
function signature(game: Game): Json {
  const nameOf = (id: number): string => {
    const o = game.objects.get(id);
    return o === undefined ? "?" : ((o.card as CardDef | null)?.name ?? "token") + "/" + o.owner;
  };
  const plain = (x: unknown, depth = 0): unknown => {
    if (x instanceof Map) return [...x.entries()].map(([k, v]) => [String(k), plain(v, depth + 1)]);
    if (x instanceof Set) return [...x].map((v) => plain(v, depth + 1));
    if (Array.isArray(x)) return x.map((v) => plain(v, depth + 1));
    if (typeof x === "bigint") return String(x);
    if (typeof x === "function") return "f";
    if (x !== null && typeof x === "object") {
      if (depth > 12) return "...";
      return Object.fromEntries(Object.entries(x).filter(([k]) => !["game", "timestamp", "card", "text"].includes(k)).map(([k, v]) => [k, plain(v, depth + 1)]));
    }
    return x;
  };
  const state: Json = {};
  for (const p of game.players) {
    const { library, hand, graveyard, manaPool, ...rest } = p;
    state["player" + p.id] = plain({ ...rest, commanders: [], outsideGame: [], startingDeckNames: [] });
    state["library" + p.id] = library.map(nameOf);
    state["hand" + p.id] = hand.map(nameOf);
    state["graveyard" + p.id] = graveyard.map(nameOf);
    state["mana" + p.id] = plain(manaPool);
  }
  state["battlefield"] = game.battlefield.map((id) => {
    const o = game.objects.get(id)!;
    const c = characteristicsOf(game, o) as unknown as Json;
    return [nameOf(id), o.controller, o.tapped, o.damage, o.phasedOut, o.faceDown, o.attachments.map(nameOf), nameOf(o.attachedTo), o.regenerationShields, [...o.goadedBy], o.skipsNextUntap, o.summoningSick, [...o.counters], o.chosenType, o.chosenColor, o.chosenName, o.faceIndex,
      plain(Object.fromEntries(Object.entries(c).filter(([k]) => k !== "abilities"))), (c["abilities"] as unknown[]).length].map((x) => x ?? null);
  });
  state["stack"] = game.stack.map((id) => [nameOf(id), game.objects.get(id)?.targets.length, game.objects.get(id)?.controller]);
  state["exile"] = game.exile.map((id) => [nameOf(id), game.objects.get(id)?.faceDown, game.objects.get(id)?.playableFromHereBy, [...(game.objects.get(id)?.counters ?? [])]]);
  state["command"] = game.command.map(nameOf);
  state["turn"] = [game.extraTurns, game.extraPhases, game.extraSteps, [...game.skippedSteps], game.endTurnRequested, game.dayNight, game.gameOver, [...game.controlledPlayers]];
  state["combat"] = plain(game.combat);
  for (const list of ["delayedTriggers", "replacementEffects", "standingPermissions", "standingRestrictions", "standingRequirements", "ruleOverrides", "spellRiders", "continuousEffects"] as const)
    state["~" + list] = (game[list] as unknown[]).map((x) => plain(x));
  return state;
}

const texts = (state: Json): Record<string, string> => Object.fromEntries(Object.entries(state).map(([k, v]) => [k, JSON.stringify(v)]));

function play(doc: CardDocument, variant: Variant): Record<string, string> | null {
  const { game, card } = build(doc, variant);
  if (variant.scene === "turns") return playTurns(game, card);
  if (ABILITIES) return playAbility(game, card);
  const acts = legalActions(game, 0).filter((a: Action) => a.source === card.id && a.kind === ActionKind.CAST_SPELL && a.faceIndex === tested.face);
  if (acts.length === 0) return null;
  // Kicked and with X = 2 where that can be paid.
  const act = [...acts].sort((a, b) => b.additionalCosts.length - a.additionalCosts.length)[variant.pick === "first" ? 0 : acts.length - 1]!;
  if (!perform(game, 0, { ...act, xValue: 2 }) && !perform(game, 0, act)) return null;
  settle(game);
  for (let i = 0; i < 30 && game.stack.length > 0 && !game.gameOver; i += 1) {
    resolveTop(game);
    settle(game);
  }
  if (process.env["SWEEP_SHOW"]) show(game, variant);
  return texts(signature(game));
}

/** What the ability waits for has just happened, or its cost was paid: it goes on the stack and resolves. */
function playAbility(game: Game, card: GameObject): Record<string, string> | null {
  const ability = tested.abilities[tested.index]!;
  const waits = (list(ability.trigger?.alternatives)[0] ?? ability.trigger) as Ability["trigger"];
  const kinds = [...numSet(waits?.event_kinds)];
  // What it happened to: this, or something it describes.
  const described = waits?.subject ?? null;
  const scope = { source: card.id, controller: 0, allowStale: true };
  const things = [...game.objects.values()].filter((o) => o.id !== card.id && o.zone === Zone.BATTLEFIELD);
  const about = described === null ? null : [...things, card, ...game.objects.values()].find((o) => matches(game, o, { ...described, zones: { $set: [] } }, scope)) ?? null;
  const cause = waits?.source == null ? (about?.id === card.id ? things.find((o) => o.controller === 1 && nameIs(o, "Air Elemental"))! : null) : [card, ...things].find((o) => matches(game, o, waits.source!, scope)) ?? null;
  const could = waits?.players == null ? [] : resolvePlayers(game, waits.players, { controller: 0, source: card.id });
  const who = waits?.players == null ? (about?.controller ?? 0) : could.includes(1) ? 1 : (could[0] ?? 0);
  const happened = event(kinds[0] ?? EventKind.TAPPED, { objectId: about?.id ?? 0, player: who, source: cause?.id ?? about?.id ?? 0, amount: 3 });
  if (kinds[0] === EventKind.DIES && about !== null) moveObject(game, about, Zone.GRAVEYARD);
  game.pendingTriggers = [];
  const paidWith = createObject(game, cardOf(BOARD.get("Hill Giant")!), 0, Zone.BATTLEFIELD);
  // Whether it would trigger, and whether its "if" holds, is another question.
  const { intervening_if: _asked, ...trigger } = (ability.trigger ?? { $: "TriggerCondition" }) as Json;
  const now = { ...ability, kind: TRIGGERED, trigger } as unknown as Ability;
  game.pendingTriggers.push(pendingTrigger(card.id, now, happened, 0) as never);
  // Gone before targets are chosen: as a target it would only make the ability do nothing.
  const paidLooked = characteristicsOf(game, paidWith);
  moveObject(game, paidWith, Zone.GRAVEYARD);
  const mine = game.pendingTriggers.filter((t) => (t as { source?: number }).source === card.id);
  game.pendingTriggers = mine.slice(0, 1);
  if (putTriggersOnStack(game) === 0) return null;
  const onStack = game.objects.get(game.stack[game.stack.length - 1]!)!;
  onStack.xValue = 2;
  // It is both the ability's and the source's (casting.ts).
  onStack.costPaidObjects = [paidWith.id];
  card.costPaidObjects = [paidWith.id];
  game.costPaidLastKnown.set(paidWith.id, paidLooked);
  for (let i = 0; i < 30 && game.stack.length > 0 && !game.gameOver; i += 1) {
    resolveTop(game);
    settle(game);
  }
  if (process.env["SWEEP_SHOW"]) show(game, { name: "ability", pick: "last", scene: "main" });
  return texts(signature(game));
}

/** SWEEP_SHOW=1: how it ended up, for a person to read. */
function show(game: Game, variant: Variant): void {
  const name = (id: number): string => (game.objects.get(id)?.card as CardDef | null)?.name ?? characteristicsOf(game, game.objects.get(id)!).name;
  console.log(`${tested.name} [${variant.name}] mode ${tested.mode}`);
  for (const p of game.players.slice(0, 2)) {
    const own = game.battlefield.map((id) => game.objects.get(id)!).filter((o) => o.controller === p.id);
    const words = own.map((o) => {
      const c = characteristicsOf(game, o);
      return `${name(o.id)}${c.power === null ? "" : ` ${c.power}/${c.toughness}`}${o.damage ? ` dmg${o.damage}` : ""}${o.tapped ? " T" : ""}`;
    });
    console.log(`  p${p.id} life ${p.life} hand ${p.hand.length} library ${p.library.length} graveyard ${p.graveyard.map(name).slice(7).join(", ")} | ${words.join("; ")}`);
  }
}

/** The card is cast, everything it offers is done once, and two turns go by. */
function playTurns(game: Game, card: GameObject): Record<string, string> | null {
  const seen: Record<string, string> = {};
  const events: unknown[] = [];
  const nameOf = (id: number): string => (game.objects.get(id)?.card as CardDef | null)?.name ?? (id > 0 ? "?" : "");
  game.observer = (_g, e) => {
    if (e.kind === EventKind.PRIORITY_RECEIVED) return;
    events.push([e.kind, nameOf(e.objectId), e.player, e.amount]);
  };
  let moment = 0;
  let looked = 0;
  let cast = false;
  const done = new Set<string>();
  for (const who of [0, 1]) {
    Object.assign(game.agents.get(who) as object, {
      chooseAction: (g: Game, p: number, legal: readonly Action[]): Action => {
        for (const id of g.battlefield) if (isTested(g.objects.get(id)!)) g.objects.get(id)!.summoningSick = false;
        if (p === 0 && g.stack.length === 0 && moment < 25 && events.length > looked) {
          looked = events.length;
          for (const [k, v] of Object.entries(texts(signature(g)))) seen[`${moment}:${k}`] = v;
          seen[`${moment}:legal`] = legal.map((a) => [a.kind, nameOf(a.source), a.abilityIndex, a.xValue, a.alternativeCost].join()).sort().join(";");
          moment += 1;
        }
        if (g.stack.length > 0) return PASS;
        const own = (a: Action): boolean => a.source === card.id || nameOf(a.source) === tested.name;
        const key = (a: Action): string => [p, a.kind, nameOf(a.source), a.kind === ActionKind.ACTIVATE_ABILITY ? a.abilityIndex : 0].join();
        const open = legal.filter((a) => a.kind !== ActionKind.PASS && a.kind !== ActionKind.ACTIVATE_MANA_ABILITY && a.xValue <= 2 && !done.has(key(a)));
        const next = open.filter(own).sort((a, b) => b.xValue - a.xValue)[0] ?? (g.activePlayer === p ? open.filter((a) => a.kind !== ActionKind.ACTIVATE_ABILITY)[0] : undefined);
        if (next === undefined) return PASS;
        done.add(key(next));
        if (own(next)) cast = true;
        for (const c of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(g, p).manaPool, manaKind(c), 4);
        return next;
      },
    });
  }
  for (const who of [0, 1]) {
    game.activePlayer = who;
    takeTurn(game);
    if (game.gameOver) break;
  }
  if (!cast) return null;
  // Last, it dies.
  for (const id of [...game.battlefield]) if (isTested(game.objects.get(id)!)) moveObject(game, game.objects.get(id)!, Zone.GRAVEYARD);
  settle(game);
  for (let i = 0; i < 30 && game.stack.length > 0 && !game.gameOver; i += 1) {
    resolveTop(game);
    settle(game);
  }
  for (const [k, v] of Object.entries(texts(signature(game)))) seen["end:" + k] = v;
  seen["events"] = JSON.stringify(events);
  return seen;
}

type Path = (string | number)[];
/** Each instruction that can be taken out, and the mode it is in: leaves, not the branches of a condition. */
function* instructions(effects: readonly Effect[], path: Path, mode = 0): Generator<[Path, Effect, number]> {
  for (const [i, e] of effects.entries()) {
    const here = [...path, i];
    const children = (e.children ?? []) as readonly Effect[];
    if (Number(e.kind) === CHOOSE_MODE) {
      for (const [m, child] of children.entries()) {
        const inside = (child.children ?? []) as readonly Effect[];
        if (inside.length > 0) yield* instructions(inside, [...here, "children", m, "children"], m);
        else yield [[...here, "children", m], child, m];
      }
    } else if (children.length > 0 && e.condition == null && ((e.otherwise ?? []) as unknown[]).length === 0) {
      yield* instructions(children, [...here, "children"], mode);
    } else yield [here, e, mode];
  }
}
function without(ability: Ability, path: Path): Ability {
  const copy = structuredClone(ability) as unknown as Json;
  let at: unknown = copy;
  for (const step of path.slice(0, -1)) at = (at as Json)[step as string];
  (at as unknown[])[path[path.length - 1] as number] = NOTHING;
  return copy as unknown as Ability;
}

const COLUMNS = ["name", "controller", "tapped", "damage", "phased", "faceDown", "attachments", "attachedTo", "regeneration", "goaded", "skipsUntap", "sick", "counters", "type", "color", "chosenName", "face", "characteristics", "abilities"];

/** What one instruction changed, in short: "p1 life -2", "Grizzly Bears/0 damage", "me tapped", "hand0 +1". */
function facts(less: Record<string, string>, full: Record<string, string>, keys: readonly string[], own: string): string[] {
  const out: string[] = [];
  for (const key of keys) {
    if (key.startsWith("~")) continue;
    const [a, b] = [JSON.parse(less[key] ?? "null") as unknown, JSON.parse(full[key] ?? "null") as unknown];
    if (key.startsWith("player")) {
      const [x, y] = [a as Json, b as Json];
      for (const field of Object.keys(y)) {
        if (JSON.stringify(x[field]) === JSON.stringify(y[field])) continue;
        const delta = typeof y[field] === "number" && typeof x[field] === "number" ? ` ${(y[field] as number) - (x[field] as number) > 0 ? "+" : ""}${(y[field] as number) - (x[field] as number)}` : "";
        out.push(`p${key.slice(6)} ${field}${delta}`);
      }
    } else if (/^(library|hand|graveyard|exile|command)/.test(key)) {
      const n = (b as unknown[]).length - (a as unknown[]).length;
      out.push(`${key} ${n > 0 ? "+" : ""}${n}`);
    } else if (key === "battlefield") {
      const [x, y] = [a as unknown[][], b as unknown[][]];
      const name = (row: unknown[]): string => (String(row[0]).startsWith(`${own}/`) ? "me" : String(row[0]));
      const used = new Set<number>();
      for (const row of y) {
        const at = x.findIndex((r, i) => !used.has(i) && r[0] === row[0]);
        if (at < 0) {
          out.push(`+${name(row)}`);
          continue;
        }
        used.add(at);
        const was = x[at]!;
        const columns = COLUMNS.filter((_, i) => JSON.stringify(was[i]) !== JSON.stringify(row[i]));
        if (columns.length > 0) out.push(`${name(row)} ${columns.join(",")}`);
      }
      x.forEach((row, i) => { if (!used.has(i)) out.push(`-${name(row)}`); });
    } else out.push(key);
  }
  return out;
}

it("plays every card with and without each instruction", () => {
  const out: Json[] = [];
  let runs = 0;
  let uncast = 0;
  const failed: Json[] = [];
  const changed: Json[] = [];
  for (const doc of DOCS) {
    for (const face of doc.faces) {
      const types = Number(((cardOf(doc).faces[face.face] as unknown as Json)["type_line"] as Json)["types"] ?? 0);
      if (((types & (INSTANT | SORCERY)) !== 0) !== SPELLS || (!ABILITIES && (types & LAND) !== 0)) continue;
      const all = activeAbilities(faceAbilities(face));
      const base = new Map<string, Record<string, string> | null>();
      const run = (abilities: readonly Ability[], v: Variant, mode: number, index: number): Record<string, string> | null => {
        tested = { name: doc.name, face: face.face, abilities, mode, index };
        runs += 1;
        try {
          return play(doc, v);
        } catch (error) {
          failed.push({ name: doc.name, variant: v.name, error: String(error).slice(0, 200) });
          return null;
        }
      };
      let anyCast = false;
      for (const [k, ability] of all.entries()) {
        const kind = Number(ability.kind ?? 0);
        if (SPELLS && kind !== 0) continue; // an instant's own static abilities are asked elsewhere
        if (ABILITIES && kind !== TRIGGERED && kind !== ACTIVATED) continue;
        for (const [path, effect, mode] of instructions((ability.effects ?? []) as Effect[], ["effects"])) {
          let differs = "";
          let tried = 0;
          for (const v of VARIANTS) {
            const at = `${v.name}#${mode}#${ABILITIES ? k : 0}`;
            if (!base.has(at)) base.set(at, run(all, v, mode, k));
            const full = base.get(at);
            if (full == null) continue;
            anyCast = true;
            const less = run(all.map((a, i) => (i === k ? without(a, path) : a)), v, mode, k);
            if (less === null) {
              differs = "uncastable";
              continue;
            }
            tried += 1;
            const keys = [...new Set([...Object.keys(full), ...Object.keys(less)].filter((key) => full[key] !== less[key]).map((key) => key.replace(/^\w+:/, "")))];
            if (keys.length === 0) continue;
            if (CHANGES) changed.push({ name: doc.name, variant: v.name, kind: effect.kind, targets: effect.targets ?? null, players: effect.players ?? null, line: ability.text, diff: facts(less, full, keys, doc.name) });
            const visible = keys.filter((key) => !key.startsWith("~"));
            differs = visible.length > 0 ? "yes" : keys.join(",");
            if (visible.length > 0) break;
          }
          if (tried > 0 && differs !== "yes" && differs !== "uncastable")
            out.push({ name: doc.name, only: differs, ability: kind, kind: effect.kind, rule: (effect as unknown as Json)["rule"] ?? "", text: effect.text, line: ability.text, path: path.join(".") });
        }
      }
      if (!anyCast) uncast += 1;
    }
  }
  writeFileSync(process.env["SWEEP_OUT"]!, JSON.stringify({ runs, uncast, failed, out, ...(CHANGES ? { changed } : {}) }, null, CHANGES ? 0 : 1));
  console.log(`${DOCS.length} cards, ${runs} runs, ${uncast} never cast, ${failed.length} failed, ${out.length} instructions without a visible effect`);
});
