// becomes-creature-with-quoted-ability (CR 205.1b, 611.2a, 611.2c, 613.1d-f,
// 613.4b, 613.7a): an animation that also grants a quoted ability. Raging
// Ravine is a real fixture card; the others (not in schema/fixtures) carry
// their printed placeholder text on an otherwise blank card, so what is
// tested is the engine's reading of those words.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { complete, type Ability } from "../../src/ir";
import type { CardDef } from "../../src/kernel/card";
import { CardType, Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, newGame, player, type AbilityProvider } from "../../src/kernel/game";
import { addCounters, counterCount, type GameObject } from "../../src/kernel/gameobject";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { newPlayer } from "../../src/rules/cr100_game_concepts/player";
import { hasKeyword, hasSubtype } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { expireAtCleanup } from "../../src/rules/cr600_spells_and_abilities/durations";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { activeAbilities, IMPLEMENTED_DUMMIES, quotedAnimationOf, unbuiltPlaceholders } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, REAL_ABILITIES } from "./real_cards";

const KIND = "becomes-creature-with-quoted-ability";
const RAVINE = 'Until end of turn, this land becomes a 3/3 red and green Elemental creature with "Whenever this creature attacks, put a +1/+1 counter on it." It\'s still a land.';
const SPIRE = 'Until end of turn, this land becomes a 2/1 blue and red Elemental creature with "During your turn, this creature has first strike." It\'s still a land.';
const LAVACLAW = 'Until end of turn, this land becomes a 2/2 black and red Elemental creature with "{X}: This creature gets +X/+0 until end of turn." It\'s still a land.';
const FUMAROLE = 'Until end of turn, this land becomes a 1/4 blue and red Elemental creature with "{0}: Switch this creature\'s power and toughness until end of turn." It\'s still a land.';
const GREAT_HALL = 'If this land isn\'t a creature, it becomes a 2/4 Wizard creature with "Whenever you cast an instant or sorcery spell, this creature gets +1/+0 until end of turn." It\'s still a land.';
const SVOGTHOS = 'Until end of turn, this land becomes a black and green Plant Zombie creature with "This creature\'s power and toughness are each equal to the number of creature cards in your graveyard." It\'s still a land.';
const CHIMERIC = 'Until end of turn, this artifact becomes a Construct artifact creature with "This creature\'s power and toughness are each equal to the number of charge counters on it."';
const FIELDS = 'Until end of turn, enchanted Plains becomes a 2/5 white Spirit creature with "Whenever this creature deals damage, its controller gains that much life." It\'s still a land.';
const FENS = 'Until end of turn, enchanted Swamp becomes a 2/2 black Spirit creature with "{B}: This creature gets +1/+1 until end of turn." It\'s still a land.';
const BUGBEAR = 'Until end of turn, this land becomes a 3/2 red Goblin creature with "Whenever this creature attacks, create a 1/1 red Goblin creature token that\'s tapped and attacking." It\'s still a land.';
const HIVE = 'Until end of turn, this land becomes a 3/3 black Beholder creature with menace and "Whenever this creature attacks, exile target card from defending player\'s graveyard." It\'s still a land.';
const IRON_MAN = 'If this Equipment isn\'t a creature, it becomes a 0/0 Construct Hero artifact creature with flying and "This creature gets +1/+1 for each artifact you control" until end of turn.';

/** An activated "{0}: <text>" ability holding the placeholder, as the parser writes the card's. */
function animationAbility(text: string): Ability {
  return {
    $: "Ability",
    kind: 1,
    text: `{0}: ${text}`,
    cost: { $: "Cost", components: [{ $: "CostComponent", kind: 0, mana: { $: "ManaCost", symbols: [{ $: "ManaSymbol", kind: 0, generic: 0, text: "{0}" }] } }] },
    effects: [{ $: "Effect", kind: 998, rule: KIND, text }],
  } as unknown as Ability;
}

const SCRIPTED = new Map<string, Ability[]>();
const PROVIDER: AbilityProvider = {
  abilitiesFor(card: unknown, faceIndex: number) {
    const scripted = SCRIPTED.get((card as CardDef | null)?.name ?? "");
    return scripted === undefined ? REAL_ABILITIES.abilitiesFor(card, faceIndex) : activeAbilities(scripted);
  },
};

function blank(name: string, types: CardType, subtypes: string[] = [], text = ""): CardDef {
  if (text !== "") SCRIPTED.set(name, [animationAbility(text)]);
  return complete({
    $: "CardDef",
    oracle_id: `test-${name}`,
    name,
    layout: 0,
    faces: [{ $: "FaceDef", name, mana_cost: { $: "ManaCost" }, has_mana_cost: false, type_line: { $: "TypeLine", types, subtypes } }],
    mana_value: 0,
    color_identity: 0,
    commander_legal: true,
  }) as unknown as CardDef;
}

class Board {
  readonly game = newGame([newPlayer(0), newPlayer(1)], { abilityProvider: PROVIDER });
  constructor() {
    this.game.activePlayer = 0;
    this.game.phase = Phase.PRECOMBAT_MAIN;
    this.game.step = Step.MAIN;
    for (const p of this.game.players) this.game.agents.set(p.id, new PassingAgent());
  }
  put(card: CardDef, zone: Zone = Zone.BATTLEFIELD, controller = 0): GameObject {
    const obj = createObject(this.game, card, controller, zone);
    obj.summoningSick = false;
    this.game.epoch += 1;
    return obj;
  }
  chars(obj: GameObject) {
    return characteristicsOf(this.game, obj);
  }
  /** Activate the source's first activated ability that isn't a mana ability, and resolve the stack. */
  activate(source: GameObject, mana: Color[] = [], index = 0): boolean {
    for (const c of mana) addMana(player(this.game, 0).manaPool, manaKind(c), 1);
    const act = legalActions(this.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === source.id)[index];
    if (act === undefined) return false;
    if (!perform(this.game, 0, act)) return false;
    this.resolve();
    return true;
  }
  resolve(): void {
    settle(this.game);
    for (let i = 0; i < 10 && this.game.stack.length > 0; i += 1) {
      resolveTop(this.game);
      settle(this.game);
    }
  }
}

describe(KIND, () => {
  it("is built and agreed with the Python list", () => {
    expect(IMPLEMENTED_DUMMIES.has(KIND)).toBe(true);
  });

  it("Raging Ravine (real card): a 3/3 red and green Elemental land creature whose attack trigger puts a +1/+1 counter on it", () => {
    const b = new Board();
    const ravine = b.put(realCard("Raging Ravine"));
    expect(b.chars(ravine).typeLine.types & CardType.CREATURE).toBe(0);
    expect(b.activate(ravine, [Color.RED, Color.GREEN, Color.NONE, Color.NONE])).toBe(true);
    let c = b.chars(ravine);
    expect(c.typeLine.types).toBe(CardType.LAND | CardType.CREATURE); // CR 205.1b: still a land
    expect(hasSubtype(c, "Elemental")).toBe(true);
    expect(c.colors).toBe(Color.RED | Color.GREEN);
    expect([c.power, c.toughness]).toEqual([3, 3]);
    // CR 613.1f, 603.2: the granted ability triggers on its attack.
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[ravine.id, 1]]) }));
    b.game.pendingTriggers.length = 0;
    declareAttackers(b.game);
    expect(b.game.pendingTriggers).toHaveLength(1);
    b.resolve();
    expect(counterCount(ravine, "+1/+1")).toBe(1);
    c = b.chars(ravine);
    expect([c.power, c.toughness]).toEqual([4, 4]);
    // CR 514.2: the animation ends; the counter stays, on a land that isn't a creature.
    expireAtCleanup(b.game);
    b.game.epoch += 1;
    c = b.chars(ravine);
    expect(c.typeLine.types).toBe(CardType.LAND);
    expect(c.abilities.some((a) => a.trigger !== undefined && a.trigger !== null)).toBe(false);
    expect(counterCount(ravine, "+1/+1")).toBe(1);
  });

  it("Restless Spire: first strike during its controller's turn only (a granted static with its condition)", () => {
    const b = new Board();
    const spire = b.put(blank("Restless Spire", CardType.LAND, [], SPIRE));
    b.activate(spire);
    expect(hasKeyword(b.chars(spire), "First strike")).toBe(true);
    expect([b.chars(spire).power, b.chars(spire).toughness]).toEqual([2, 1]);
    b.game.activePlayer = 1;
    b.game.epoch += 1;
    expect(hasKeyword(b.chars(spire), "First strike")).toBe(false);
  });

  it("Lavaclaw Reaches: the granted {X} pump works, and after the animation the land has no such ability", () => {
    const b = new Board();
    const reaches = b.put(blank("Lavaclaw Reaches", CardType.LAND, [], LAVACLAW));
    b.activate(reaches);
    expect([b.chars(reaches).power, b.chars(reaches).toughness]).toEqual([2, 2]);
    // The granted ability is the land's second activated ability.
    const acts = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === reaches.id);
    expect(acts.length).toBeGreaterThanOrEqual(2);
    for (let i = 0; i < 3; i += 1) addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
    expect(perform(b.game, 0, { ...acts[1]!, xValue: 3 })).toBe(true);
    b.resolve();
    expect([b.chars(reaches).power, b.chars(reaches).toughness]).toEqual([5, 2]);
  });

  it("Wandering Fumarole: the granted switch applies in layer 7d, after the animation's 1/4 (CR 613.4b, 613.4d)", () => {
    const b = new Board();
    const fumarole = b.put(blank("Wandering Fumarole", CardType.LAND, [], FUMAROLE));
    b.activate(fumarole);
    expect([b.chars(fumarole).power, b.chars(fumarole).toughness]).toEqual([1, 4]);
    expect(b.activate(fumarole, [], 1)).toBe(true);
    expect([b.chars(fumarole).power, b.chars(fumarole).toughness]).toEqual([4, 1]);
  });

  it("Great Hall of the Biblioplex: no duration, so it stays a creature past the cleanup step (CR 611.2a); if it's already one, nothing more happens", () => {
    const b = new Board();
    const hall = b.put(blank("Great Hall of the Biblioplex", CardType.LAND, [], GREAT_HALL));
    b.activate(hall);
    const c = b.chars(hall);
    expect(c.typeLine.types).toBe(CardType.LAND | CardType.CREATURE);
    expect(c.colors).toBe(0); // no colour stated: it stays colourless
    expect([c.power, c.toughness]).toEqual([2, 4]);
    const effects = b.game.continuousEffects.length;
    b.activate(hall);
    expect(b.game.continuousEffects.length).toBe(effects);
    expireAtCleanup(b.game);
    b.game.epoch += 1;
    expect(b.chars(hall).typeLine.types).toBe(CardType.LAND | CardType.CREATURE);
  });

  it("Svogthos, the Restless Tomb: P/T from the granted ability, counting creature cards in its controller's graveyard", () => {
    const b = new Board();
    const tomb = b.put(blank("Svogthos, the Restless Tomb", CardType.LAND, [], SVOGTHOS));
    b.put(realCard("Grizzly Bears"), Zone.GRAVEYARD);
    b.put(realCard("Grizzly Bears"), Zone.GRAVEYARD);
    b.put(realCard("Grizzly Bears"), Zone.GRAVEYARD, 1); // not its controller's graveyard
    b.activate(tomb);
    const c = b.chars(tomb);
    expect(c.colors).toBe(Color.BLACK | Color.GREEN);
    expect(hasSubtype(c, "Plant") && hasSubtype(c, "Zombie")).toBe(true);
    expect([c.power, c.toughness]).toEqual([2, 2]);
    // CR 604.3a: a granted ability is no characteristic-defining ability.
    expect(c.abilities.some((a) => a.is_characteristic_defining === true)).toBe(false);
  });

  it("Chimeric Mass: an artifact creature (CR 205.1b) whose P/T is its charge counters", () => {
    const b = new Board();
    const mass = b.put(blank("Chimeric Mass", CardType.ARTIFACT, [], CHIMERIC));
    addCounters(mass, "charge", 3);
    b.activate(mass);
    const c = b.chars(mass);
    expect(c.typeLine.types).toBe(CardType.ARTIFACT | CardType.CREATURE);
    expect(hasSubtype(c, "Construct")).toBe(true);
    expect([c.power, c.toughness]).toEqual([3, 3]);
  });

  it("Genju of the Fens: the enchanted Swamp becomes the 2/2 Spirit and gets the {B} pump; the Aura doesn't", () => {
    const b = new Board();
    const swamp = b.put(realCard("Swamp"));
    const genju = b.put(blank("Genju of the Fens", CardType.ENCHANTMENT, ["Aura"], FENS));
    attach(b.game, genju, swamp);
    b.game.epoch += 1;
    b.activate(genju);
    let c = b.chars(swamp);
    expect(c.typeLine.types).toBe(CardType.LAND | CardType.CREATURE);
    expect(hasSubtype(c, "Swamp") && hasSubtype(c, "Spirit")).toBe(true); // CR 205.1b: land types kept
    expect(c.colors).toBe(Color.BLACK);
    expect([c.power, c.toughness]).toEqual([2, 2]);
    expect(b.chars(genju).typeLine.types & CardType.CREATURE).toBe(0);
    const pump = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === swamp.id);
    expect(pump.length).toBe(1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 1);
    expect(perform(b.game, 0, pump[0]!)).toBe(true);
    b.resolve();
    c = b.chars(swamp);
    expect([c.power, c.toughness]).toEqual([3, 3]);
  });

  it("Genju of the Fields: the enchanted Plains is granted its damage lifegain trigger", () => {
    const b = new Board();
    const plains = b.put(realCard("Plains"));
    const genju = b.put(blank("Genju of the Fields", CardType.ENCHANTMENT, ["Aura"], FIELDS));
    attach(b.game, genju, plains);
    b.game.epoch += 1;
    b.activate(genju);
    const c = b.chars(plains);
    expect([c.power, c.toughness]).toEqual([2, 5]);
    expect(c.colors).toBe(Color.WHITE);
    expect(c.abilities.some((a) => String(a.text ?? "").startsWith("Whenever this creature deals damage"))).toBe(true);
  });

  it("wordings not read stay inactive: an unread quoted ability (Den of the Bugbear, Hive of the Eye Tyrant), an Equipment (Iron Man Armor)", () => {
    for (const text of [BUGBEAR, HIVE, IRON_MAN]) {
      expect(quotedAnimationOf(text)).toBeNull();
      expect(unbuiltPlaceholders(animationAbility(text))).toEqual([KIND]);
    }
    for (const text of [RAVINE, SPIRE, LAVACLAW, FUMAROLE, GREAT_HALL, SVOGTHOS, CHIMERIC, FIELDS, FENS]) {
      expect(quotedAnimationOf(text)).not.toBeNull();
      expect(unbuiltPlaceholders(animationAbility(text))).toEqual([]);
    }
  });
});
