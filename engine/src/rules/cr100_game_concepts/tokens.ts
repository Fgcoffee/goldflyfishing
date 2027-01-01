/**
 * Tokens (CR 111) and emblems (CR 114). Ported from
 * mtgfish/rules/cr100_game_concepts/cr111_tokens.py.
 *
 * Both exist without a card behind them, so each gets a synthetic card: the
 * shape layers' `printedCharacteristics` reads (faces, plus the abilities it
 * carries instead of asking the IR).
 *
 * CR 111.4: a token's name defaults to its subtypes plus "Token" ("Soldier
 * Token"), which matters the moment anything counts tokens by name.
 * CR 111.5: a token that a prohibition stops entering is never created -
 * not created and then removed.
 */

import type { Ability, CopyExceptions, ManaCost, TokenSpec } from "../../ir";
import { PREDEFINED_TOKENS } from "../../ir/predefined_tokens";
import type { FaceDef } from "../../kernel/card";
import { CardType, Color, Layout, Supertype, Zone } from "../../kernel/enums";
import { event, EventKind } from "../../kernel/events";
import { createObject, invalidateAllCharacteristics, invalidateObjects, logRecord, player, type Game } from "../../kernel/game";
import { ObjectKind, type GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { NO_OBJECT, NO_PLAYER, type ObjectId, type PlayerId } from "../../kernel/ids";
import { emit } from "../emit";
import { addCounters } from "./actions";
import { flag, ir, irEqual, list, num, str, strs } from "../ir_read";
import { enterAttacking } from "../cr500_turn_structure/combat";
import { constantOf } from "../cr600_spells_and_abilities/effect_props";
import { characteristicsOf, copiableCharacteristics, intrinsicAbilities, withCopyExceptions } from "../cr600_spells_and_abilities/layers";
import { manaValue } from "../mana/ir_value";
import { Act, prohibited } from "../cr500_turn_structure/restrictions";
import { replacementHooks } from "../cr600_spells_and_abilities/replacement_hooks";
import { chooseProtector, enteringCounters, removeFromZone } from "../zones";
import { extraTokensInstead } from "../dummies";

const STATIC: number = ir("AbilityKind.STATIC");
const ZERO_COST: ManaCost = { $: "ManaCost", symbols: [] };

/** A stand-in card for an object that has no card (Python `SyntheticCard`). */
export interface SyntheticCard {
  readonly oracle_id: string;
  readonly name: string;
  readonly layout: Layout;
  readonly faces: readonly FaceDef[];
  readonly abilities: readonly Ability[];
  /** Each face's own abilities, for a double-faced token; empty means `abilities` serves every face. */
  readonly face_abilities: readonly (readonly Ability[])[];
  readonly mana_value: number;
  readonly color_identity: Color;
  readonly commander_legal: boolean;
}

/** CR 111.4: subtypes plus "Token", unless the effect named it. */
export function tokenName(spec: TokenSpec): string {
  const name = str(spec.name);
  if (name) return name;
  const subtypes = strs(spec.subtypes);
  return subtypes.length ? `${subtypes.join(" ")} Token` : "Token";
}

/** One face of a token, and the abilities that face has. */
function tokenFace(game: Game, spec: TokenSpec, source: ObjectId): [FaceDef, Ability[]] {
  const types = spec.types === undefined ? CardType.CREATURE : num(spec.types);
  // CR 208.3, 301.7a: a Vehicle has its power and toughness while it isn't a creature too.
  const sized = (types & CardType.CREATURE) !== 0 || strs(spec.subtypes).includes("Vehicle");
  const value = (v: TokenSpec["power"]) => matchHooks().evaluate(game, v ?? { $: "Value" }, { source });
  const keywords = strs(spec.keywords);
  const abilities: Ability[] = [
    ...predefinedAbilities(spec, types),
    ...list(spec.abilities),
    ...keywords.map((word): Ability => ({ $: "Ability", kind: STATIC, keyword: word, text: word })),
  ];
  const face: FaceDef = {
    name: tokenName(spec),
    mana_cost: ZERO_COST,
    has_mana_cost: false,
    type_line: { supertypes: num(spec.supertypes) as Supertype, types, subtypes: strs(spec.subtypes) },
    oracle_text: "",
    power: sized ? String(value(spec.power)) : null,
    toughness: sized ? String(value(spec.toughness)) : null,
    loyalty: null,
    defense: null,
    colors: num(spec.colors),
    color_indicator: null,
    keywords,
    produced_mana: [],
  };
  return [face, abilities];
}

/**
 * CR 111.10: "create a Treasure token" names a definition in the rules, which
 * says what the token can do. The effect creating it "may also modify or add
 * to the predefined characteristics", so what the spec says comes on top. A
 * creature that is also a Treasure (Vraska) is described in full instead.
 */
function predefinedAbilities(spec: TokenSpec, types: number): readonly Ability[] {
  const subtypes = strs(spec.subtypes);
  const known = subtypes.length === 1 ? PREDEFINED_TOKENS[subtypes[0]!] : undefined;
  return known !== undefined && types === known.types ? known.abilities : [];
}

function syntheticCard(name: string, faces: FaceDef[], fields: Partial<SyntheticCard> = {}): SyntheticCard {
  return {
    oracle_id: "",
    name,
    layout: Layout.NORMAL,
    faces,
    abilities: [],
    face_abilities: [],
    mana_value: 0,
    color_identity: Color.NONE,
    commander_legal: false,
    ...fields,
  };
}

/** Turn a TokenSpec into something the characteristics layer can read. */
export function buildTokenCard(game: Game, spec: TokenSpec, source: ObjectId = NO_OBJECT): SyntheticCard {
  const [face, abilities] = tokenFace(game, spec, source);
  if (spec.back === undefined || spec.back === null) return syntheticCard(face.name, [face], { abilities });
  // CR 111.10i, 712.8: a double-faced token has its front face's
  // characteristics until it transforms, and its back face's after.
  const [back, backAbilities] = tokenFace(game, spec.back, source);
  return syntheticCard(face.name, [face, back], {
    abilities,
    layout: Layout.DOUBLE_FACED_TOKEN,
    face_abilities: [abilities, backAbilities],
  });
}

/**
 * The card a token copy of `original` is built from (Python
 * `cr702_cost_keyword_rules.copy_token_card`). CR 707.2: the copiable
 * values, fixed as the token is created. CR 707.9b: a power and toughness
 * on the spec ("except it's 1/1") are part of those values.
 */
export function copyTokenCard(game: Game, original: GameObject, spec: TokenSpec, except: CopyExceptions | null = null): SyntheticCard {
  const chars = withCopyExceptions(copiableCharacteristics(game, original), except);
  let power = chars.power;
  let toughness = chars.toughness;
  const p = spec.power ?? { $: "Value" as const };
  const t = spec.toughness ?? { $: "Value" as const };
  if (constantOf(p) !== 0 || constantOf(t) !== 0) {
    power = matchHooks().evaluate(game, p, { source: original.id });
    toughness = matchHooks().evaluate(game, t, { source: original.id });
  }
  // The type line's own abilities come back with the type line (CR 305.6).
  const intrinsic = intrinsicAbilities(chars.typeLine);
  const abilities = chars.abilities.filter((a) => !intrinsic.some((i) => irEqual(i, a)));
  const text = (v: number | null): string | null => (v === null ? null : String(v));
  const face: FaceDef = {
    name: chars.name,
    mana_cost: chars.manaCost,
    has_mana_cost: chars.hasManaCost,
    type_line: chars.typeLine,
    oracle_text: chars.text,
    power: text(power),
    toughness: text(toughness),
    loyalty: text(chars.loyalty),
    defense: text(chars.defense),
    colors: chars.colors,
    color_indicator: chars.colors,
    keywords: [],
    produced_mana: [],
  };
  return syntheticCard(chars.name, [face], { abilities, mana_value: manaValue(chars.manaCost) });
}

/**
 * How many tokens are actually created, after replacement (CR 614.1c):
 * Doubling Season and friends replace the token-creation event, so the
 * count goes past the replacement system before any token exists. Two
 * doublers give four times as many (CR 614.5). Null (prevented) is zero.
 */
function replacedCount(game: Game, controller: PlayerId, count: number, source: ObjectId, spec: TokenSpec): number {
  const prospective = replacementHooks().replace(
    game,
    // `data` carries what the tokens would be, so "if one or more creature
    // tokens would be created" can tell a Treasure from a Soldier.
    event(EventKind.TOKEN_CREATED, { player: controller, source, amount: count, data: [spec] }),
  );
  return prospective === null ? 0 : prospective.amount;
}

/**
 * Create tokens on the battlefield (CR 111.1); the tokens actually created,
 * which may be fewer than asked for (CR 111.5, 101.3). `card` is what a
 * token copy is built from (CR 707.2), in place of the spec's own.
 */
/**
 * Not a rule: a cap on the battlefield's size, past which a game is stopped
 * as a runaway. Token doublers (Krenko, Mob Boss) grow a board
 * exponentially, and every token recomputes the board, so a swarm of
 * thousands ran for minutes in the browser (the bench's slow games had
 * 800-5,800 permanents). No real game gets near it. Deterministic, so a
 * stopped game still replays.
 */
export const MAX_PERMANENTS = 500;

/** Stops the game as a runaway named for the card making the tokens (Python's observer reports runaways). */
function stopTokenSwarm(game: Game, source: ObjectId, token: string): void {
  if (game.gameOver) return;
  const maker = game.objects.get(source);
  const makerName = (maker?.card as { name?: string } | null | undefined)?.name ?? token;
  game.runaway = `TOKEN SWARM ${makerName}`;
  logRecord(game, `${game.battlefield.length} permanents on the battlefield; stopping. Tokens made by ${makerName}`, { kind: "runaway" });
  game.gameOver = true;
}

export function createTokens(
  game: Game,
  spec: TokenSpec,
  controller: PlayerId,
  count = 1,
  options: {
    source?: ObjectId; card?: unknown; applied?: ReadonlySet<ObjectId>; defender?: PlayerId;
    /** Attaches an Aura token to what it was said to be attached to; false where it can't be (CR 303.4i). */
    onto?: (token: GameObject) => boolean;
    /** Done as each token enters: "except it enters with an additional +1/+1 counter on it" (CR 707.9e). */
    asItEnters?: (token: GameObject) => void;
  } = {},
): GameObject[] {
  const source = options.source ?? NO_OBJECT;
  if (count <= 0) return [];
  // CR 800.4b: no token is created under a player who has left the game.
  if (player(game, controller).hasLost) return [];
  // Replacements apply to the number asked for, before any token exists.
  count = replacedCount(game, controller, count, source, spec);
  if (count <= 0) return [];

  const card = options.card ?? buildTokenCard(game, spec, source);
  const name = (card as { name?: string }).name ?? "Token";
  const created: GameObject[] = [];
  for (let i = 0; i < count; i++) {
    if (game.battlefield.length >= MAX_PERMANENTS) {
      stopTokenSwarm(game, source, name);
      break;
    }
    const obj = createObject(game, card, controller, Zone.BATTLEFIELD, { kind: ObjectKind.TOKEN });
    obj.tapped = flag(spec.enters_tapped);
    obj.enteredBattlefieldTurn = game.turn;
    obj.enteredBatch = game.eventBatch;
    obj.summoningSick = true;
    invalidateObjects(game, [obj.id]); // only the new token changed (rules/layers' partial recompute)

    // CR 111.5: checked after building it, since the prohibition is about
    // the token's characteristics.
    if (prohibited(game, Act.ENTER_BATTLEFIELD, { obj }) !== null) {
      logRecord(game, `${name} is not created (it can't enter the battlefield)`, { kind: "restriction" });
      removeFromZone(game, obj);
      game.objects.delete(obj.id);
      invalidateAllCharacteristics(game);
      continue;
    }

    if (options.onto !== undefined && !options.onto(obj)) {
      logRecord(game, `${name} is not created (nothing it can be attached to)`, { kind: "restriction" }); // CR 303.4i
      removeFromZone(game, obj);
      game.objects.delete(obj.id);
      invalidateAllCharacteristics(game);
      continue;
    }

    created.push(obj);
    // A token enters like anything else (CR 111.1, 614.12): a copy of a planeswalker with
    // its loyalty counters (CR 306.5b), a copy of Triskelion with its three +1/+1 counters.
    chooseProtector(game, obj);
    for (const [counter, amount] of enteringCounters(characteristicsOf(game, obj))) addCounters(game, obj, counter, amount, { source: obj.id });
    replacementHooks().applySelfEntryReplacements(game, obj);
    options.asItEnters?.(obj);
    // CR 508.4: put onto the battlefield attacking - what it attacks is
    // chosen as it enters. It never "attacked" (no ATTACKS event).
    // "attacking that player": `defender`, or NO_PLAYER when that one can't be attacked.
    if (flag(spec.enters_attacking) && options.defender !== NO_PLAYER) {
      enterAttacking(game, obj, { beside: source, ...(options.defender !== undefined ? { defender: options.defender, orTheirPlaneswalker: flag(spec.or_their_planeswalker) } : {}) });
    }
    emit(game, event(EventKind.TOKEN_CREATED, { objectId: obj.id, player: controller, source }));
    emit(game, event(EventKind.ENTERS_BATTLEFIELD, { objectId: obj.id, player: controller }));
  }
  // "Those tokens plus an additional Food token are created instead" (Peregrin
  // Took; rules/dummies.ts extraTokensInstead): each such replacement once.
  if (created.length > 0) {
    const applied = new Set(options.applied ?? []);
    const extras = extraTokensInstead(game, controller, spec, created.length, applied); // in rounds (CR 616.1f)
    for (const extra of extras) applied.add(extra.source);
    // Part of the one instruction: "create a tapped Treasure token" makes the tokens that join it tapped too.
    const how = { enters_tapped: spec.enters_tapped, enters_attacking: spec.enters_attacking };
    for (const extra of extras) {
      created.push(...createTokens(game, { ...extra.spec, ...how } as TokenSpec, controller, extra.count, { ...options, card: undefined, onto: undefined, asItEnters: undefined, applied }));
    }
  }
  return created;
}

/**
 * Put an emblem into the command zone (CR 114.2). It has no
 * characteristics beyond its abilities (CR 114.3), which function from the
 * command zone (CR 114.4).
 */
export function createEmblem(
  game: Game,
  controller: PlayerId,
  abilities: readonly Ability[],
  options: { text?: string } = {},
): GameObject {
  const inCommandZone = abilities.map((a): Ability => {
    const out: Ability = { $: "Ability", kind: a.kind ?? 0, functions_in: { $set: [Zone.COMMAND] } } as Ability;
    if (a.effects !== undefined) out.effects = a.effects;
    if (a.text !== undefined) out.text = a.text;
    if (a.cost !== undefined) out.cost = a.cost;
    // Triggers read the zone from their condition (triggers.ts functionsIn): an emblem's work in the command zone.
    if (a.trigger !== undefined && a.trigger !== null) out.trigger = { ...a.trigger, functions_in: { $set: [Zone.COMMAND] } };
    if (a.static_condition !== undefined) out.static_condition = a.static_condition;
    if (a.keyword !== undefined) out.keyword = a.keyword;
    return out;
  });
  const face: FaceDef = {
    name: "",
    mana_cost: ZERO_COST,
    has_mana_cost: false,
    type_line: { supertypes: Supertype.NONE, types: CardType.EMBLEM, subtypes: [] },
    oracle_text: options.text ?? "",
    power: null,
    toughness: null,
    loyalty: null,
    defense: null,
    colors: Color.NONE,
    color_indicator: null,
    keywords: [],
    produced_mana: [],
  };
  const card = syntheticCard("Emblem", [face], { abilities: inCommandZone });
  const obj = createObject(game, card, controller, Zone.COMMAND, { kind: ObjectKind.EMBLEM });
  invalidateAllCharacteristics(game);
  logRecord(game, `${player(game, controller).name} gets an emblem`, { kind: "emblem" });
  return obj;
}
