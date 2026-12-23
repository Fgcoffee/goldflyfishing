// attached-object-static (CR 613.1, 301.5, 303.4), on real cards: an Aura's or
// Equipment's static ability that changes the object it's attached to in
// several ways at once ("Enchanted creature gets +4/+4, has flying and first
// strike, and is an Angel in addition to its other types."), read piece by
// piece as the parser reads each piece alone. The cards' IR is exported by
// mtgfish.ir.store.card_document into attached_object_static_cards.json (the
// shared fixtures don't have them); Nim Deathmantle is in schema/fixtures.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Ability, CardDocument } from "../../src/ir";
import { complete, faceAbilities } from "../../src/ir";
import type { CardDef } from "../../src/kernel/card";
import { CardType, Color, Phase, Step, Supertype, Zone } from "../../src/kernel/enums";
import { createObject, newGame, player, type Game } from "../../src/kernel/game";
import { addCounters, type GameObject } from "../../src/kernel/gameobject";
import { attach, detach } from "../../src/rules/cr100_game_concepts/actions";
import { newPlayer } from "../../src/rules/cr100_game_concepts/player";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { abilityKeyword, type Characteristics } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { attackers, canAttack, canBlock, declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { Act, prohibited } from "../../src/rules/cr500_turn_structure/restrictions";
import { DEFAULT_TURN_OPTIONS, turnBasedActions } from "../../src/rules/cr500_turn_structure/turn";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { manaOptions } from "../../src/rules/cr600_spells_and_abilities/mana_host";
import { activeAbilities, attachedStaticOf, IMPLEMENTED_DUMMIES, staticGoaders, understoodWording } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import DOCS from "./attached_object_static_cards.json";
import { REAL_ABILITIES, realCard } from "./real_cards";

const BY_NAME = new Map<string, CardDocument>((DOCS as unknown as CardDocument[]).map((d) => [d.name, d]));
const CARDS = new Map<string, CardDef>();
function cardOf(name: string): CardDef {
  const doc = BY_NAME.get(name);
  if (doc === undefined) return realCard(name);
  let card = CARDS.get(name);
  if (card === undefined) CARDS.set(name, (card = complete(doc.card) as unknown as CardDef));
  return card;
}

class Table {
  readonly game: Game;
  constructor(players = 2) {
    this.game = newGame(Array.from({ length: players }, (_, i) => newPlayer(i)), {
      abilityProvider: {
        abilitiesFor(card: unknown, faceIndex: number): readonly Ability[] {
          const name = (card as CardDef | null)?.name;
          const doc = name === undefined ? undefined : BY_NAME.get(name);
          if (doc === undefined) return REAL_ABILITIES.abilitiesFor(card, faceIndex);
          const face = doc.faces.find((f) => f.face === faceIndex);
          return face === undefined ? [] : activeAbilities(faceAbilities(face));
        },
      },
    });
    this.game.activePlayer = 0;
    this.game.phase = Phase.PRECOMBAT_MAIN;
    this.game.step = Step.MAIN;
    for (const p of this.game.players) this.game.agents.set(p.id, new PassingAgent());
  }
  play(name: string, controller = 0): GameObject {
    const obj = createObject(this.game, cardOf(name), controller, Zone.BATTLEFIELD);
    obj.summoningSick = false;
    this.game.epoch += 1;
    return obj;
  }
  /** The Aura or Equipment onto the battlefield, attached to `host`. */
  attach(name: string, host: GameObject, controller = 0): GameObject {
    const att = this.play(name, controller);
    attach(this.game, att, host);
    this.game.epoch += 1;
    return att;
  }
  chars(obj: GameObject): Characteristics {
    return characteristicsOf(this.game, obj);
  }
  keywords(obj: GameObject): Set<string> {
    return new Set(this.chars(obj).abilities.map((a) => abilityKeyword(a).toLowerCase()).filter((k) => k));
  }
}

describe("attached-object-static", () => {
  it("is built, for the wordings read", () => {
    expect(IMPLEMENTED_DUMMIES.has("attached-object-static")).toBe(true);
    expect(understoodWording("attached-object-static", "Enchanted creature gets +2/+2, has vigilance, and can't attack you or planeswalkers you control.")).toBe(true);
    expect(understoodWording("attached-object-static", "Equipped creature gets +3/+3 and has protection from each color that's not in your commander's color identity.")).toBe(false);
    // Grants beside "loses all abilities" in one ability depend on their order (CR 613.7): not read.
    expect(attachedStaticOf("Enchanted creature has base power and toughness 0/2, has defender, and loses all abilities.")).toBeNull();
    // "in addition to its other colors and types" adds a colour, which no effect does yet: not read.
    expect(attachedStaticOf("Equipped creature gets +2/+2, has flying, and is a white Angel in addition to its other colors and types.")).toBeNull();
  });

  it("Angelic Destiny: +4/+4, flying and first strike, an Angel as well as a Bear (CR 613.4c, 613.1f, 205.1b)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Angelic Destiny", bears);
    const c = t.chars(bears);
    expect([c.power, c.toughness]).toEqual([6, 6]);
    expect(t.keywords(bears)).toEqual(new Set(["flying", "first strike"]));
    expect([...c.typeLine.subtypes].sort()).toEqual(["Angel", "Bear"]);
  });

  it("Nim Deathmantle: +2/+2, intimidate, black and a Zombie only (CR 205.1a, 105.3)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Nim Deathmantle", bears);
    const c = t.chars(bears);
    expect([c.power, c.toughness]).toEqual([4, 4]);
    expect(t.keywords(bears).has("intimidate")).toBe(true);
    expect(c.colors).toBe(Color.BLACK);
    expect(c.typeLine.subtypes).toEqual(["Zombie"]);
    expect(c.typeLine.types).toBe(CardType.CREATURE);
  });

  it("Brotherhood Regalia: ward {2}, an Assassin, and can't be blocked (CR 702.21a, 509.1b)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Brotherhood Regalia", bears);
    const ward = t.chars(bears).abilities.find((a) => abilityKeyword(a) === "Ward");
    expect(ward?.trigger).toBeDefined();
    expect(t.chars(bears).typeLine.subtypes).toContain("Assassin");
    const blocker = t.play("Grizzly Bears", 1);
    expect(canBlock(t.game, blocker, bears)).toBe(false);
  });

  it("Brotherhood Regalia's ward: an opponent's Lightning Bolt at the creature is countered unless they pay {2}", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Brotherhood Regalia", bears);
    const bolt = createObject(t.game, cardOf("Lightning Bolt"), 1, Zone.HAND);
    t.game.epoch += 1;
    addMana(player(t.game, 1).manaPool, manaKind(Color.RED), 1);
    const act = legalActions(t.game, 1).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === bolt.id)!;
    expect(perform(t.game, 1, { ...act, targets: [[bears.id]] })).toBe(true);
    settle(t.game);
    expect(t.game.stack.length).toBe(2); // the ward trigger above the Bolt
    while (t.game.stack.length > 0) {
      resolveTop(t.game);
      settle(t.game);
    }
    expect(bears.zone).toBe(Zone.BATTLEFIELD);
    expect(bears.damage).toBe(0);
  });

  it("Arrest: can't attack or block, and no activated ability, mana abilities included (CR 602.5)", () => {
    const t = new Table();
    const elves = t.play("Llanowar Elves");
    const sorcerer = t.play("Prodigal Sorcerer");
    expect(manaOptions(t.game, 0).some((o) => o.some((m) => m.source === elves.id))).toBe(true);
    t.attach("Arrest", elves, 1);
    t.attach("Arrest", sorcerer, 1);
    expect(canAttack(t.game, elves)).toBe(false);
    expect(canBlock(t.game, elves, t.play("Grizzly Bears", 1))).toBe(false);
    expect(manaOptions(t.game, 0).some((o) => o.some((m) => m.source === elves.id))).toBe(false);
    const activations = legalActions(t.game, 0).filter((a) => (a.kind === ActionKind.ACTIVATE_ABILITY || a.kind === ActionKind.ACTIVATE_MANA_ABILITY) && (a.source === elves.id || a.source === sorcerer.id));
    expect(activations).toEqual([]);
  });

  it("Faith's Fetters: can't attack or block, but its mana abilities still can be activated", () => {
    const t = new Table();
    const elves = t.play("Llanowar Elves");
    t.attach("Faith's Fetters", elves, 1);
    expect(canAttack(t.game, elves)).toBe(false);
    expect(canBlock(t.game, elves, t.play("Grizzly Bears", 1))).toBe(false);
    expect(manaOptions(t.game, 0).some((o) => o.some((m) => m.source === elves.id))).toBe(true);
  });

  it("Vow of Duty: +2/+2 and vigilance; can't attack the Vow's controller, may attack another player (CR 508.1c)", () => {
    const t = new Table(3);
    const bears = t.play("Grizzly Bears", 1);
    t.attach("Vow of Duty", bears, 0);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 4]);
    expect(t.keywords(bears).has("vigilance")).toBe(true);
    expect(prohibited(t.game, Act.ATTACK_PLAYER, { obj: bears, player: 0 })).not.toBeNull();
    expect(prohibited(t.game, Act.ATTACK_PLAYER, { obj: bears, player: 2 })).toBeNull();
  });

  it("T-45 Power Armor: +3/+3, and the creature doesn't untap during its controller's untap step (CR 502.3)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const other = t.play("Grizzly Bears");
    t.attach("T-45 Power Armor", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([5, 5]);
    bears.tapped = true;
    other.tapped = true;
    t.game.step = Step.UNTAP;
    turnBasedActions(t.game, Step.UNTAP, DEFAULT_TURN_OPTIONS);
    expect(bears.tapped).toBe(true);
    expect(other.tapped).toBe(false);
  });

  it("Utter Insignificance: Sublime Archangel loses all abilities and is a 1/1 (CR 613.1f, 613.4b)", () => {
    const t = new Table();
    const angel = t.play("Sublime Archangel");
    t.attach("Utter Insignificance", angel);
    expect(t.keywords(angel).size).toBe(0);
    expect(t.chars(angel).abilities).toEqual([]);
    expect([t.chars(angel).power, t.chars(angel).toughness]).toEqual([1, 1]);
  });

  it("On Serra's Wings: legendary, +1/+1, flying, vigilance and lifelink (CR 205.4)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("On Serra's Wings", bears);
    const c = t.chars(bears);
    expect(c.typeLine.supertypes & Supertype.LEGENDARY).toBe(Supertype.LEGENDARY);
    expect([c.power, c.toughness]).toEqual([3, 3]);
    expect(t.keywords(bears)).toEqual(new Set(["flying", "vigilance", "lifelink"]));
  });

  it("Shiny Impetus: +2/+2, and goaded by the Aura's controller: attacks, and another player if able (CR 701.15b)", () => {
    const t = new Table(3);
    t.game.activePlayer = 1;
    const bears = t.play("Grizzly Bears", 1);
    const idle = t.play("Grizzly Bears", 1);
    t.attach("Shiny Impetus", bears, 0);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 4]);
    expect(staticGoaders(t.game, bears)).toEqual([0]);
    t.game.phase = Phase.COMBAT;
    t.game.step = Step.DECLARE_ATTACKERS;
    declareAttackers(t.game);
    expect(attackers(t.game).get(bears.id)).toBe(2);
    expect(attackers(t.game).has(idle.id)).toBe(false);
  });

  it("Bloodthirsty Blade: with two players the goaded creature attacks the goader, the only choice", () => {
    const t = new Table(2);
    t.game.activePlayer = 1;
    const bears = t.play("Grizzly Bears", 1);
    const blade = t.attach("Bloodthirsty Blade", bears, 0);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 2]);
    t.game.phase = Phase.COMBAT;
    t.game.step = Step.DECLARE_ATTACKERS;
    declareAttackers(t.game);
    expect(attackers(t.game).get(bears.id)).toBe(0);
    // Unattached, it is no longer goaded.
    detach(t.game, blade);
    t.game.epoch += 1;
    expect(staticGoaders(t.game, bears)).toEqual([]);
  });

  it("Ethereal Armor: +1/+1 for each enchantment you control, itself included, and first strike (parser's clause)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const other = t.play("Grizzly Bears");
    t.attach("Ethereal Armor", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([3, 3]);
    expect(t.keywords(bears).has("first strike")).toBe(true);
    t.attach("Ethereal Armor", other);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 4]);
  });

  it("Mace of the Valiant: +1/+1 for each charge counter on the Equipment (not the creature), and vigilance", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const mace = t.attach("Mace of the Valiant", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([2, 2]);
    addCounters(mace, "charge", 2);
    t.game.epoch += 1;
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 4]);
    addCounters(bears, "charge", 3);
    t.game.epoch += 1;
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 4]);
    expect(t.keywords(bears).has("vigilance")).toBe(true);
  });

  it("Black Mage's Rod: the quoted trigger works for the creature: a noncreature spell deals 1 damage to each opponent", () => {
    const t = new Table(3);
    const bears = t.play("Grizzly Bears");
    t.attach("Black Mage's Rod", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([3, 2]);
    expect(t.chars(bears).typeLine.subtypes).toContain("Wizard");
    const brainstorm = createObject(t.game, cardOf("Brainstorm"), 0, Zone.HAND);
    for (let i = 0; i < 5; i += 1) createObject(t.game, cardOf("Grizzly Bears"), 0, Zone.LIBRARY);
    t.game.epoch += 1;
    addMana(player(t.game, 0).manaPool, manaKind(Color.BLUE), 1);
    const act = legalActions(t.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === brainstorm.id)!;
    expect(perform(t.game, 0, act)).toBe(true);
    settle(t.game);
    while (t.game.stack.length > 0) {
      resolveTop(t.game);
      settle(t.game);
    }
    expect(t.game.players.map((p) => p.life)).toEqual([40, 39, 39]);
  });

  it("Dancer's Chakrams: +2/+2, lifelink, the quoted static, a Performer", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Dancer's Chakrams", bears);
    const c = t.chars(bears);
    expect([c.power, c.toughness]).toEqual([4, 4]);
    expect(t.keywords(bears).has("lifelink")).toBe(true);
    expect(c.abilities.some((a) => a.text === "Other commanders you control get +2/+2 and have lifelink")).toBe(true);
    expect(c.typeLine.subtypes).toContain("Performer");
  });

  it("Sky Tether: Sublime Archangel has defender and loses flying, and keeps exalted (CR 613.1f)", () => {
    const t = new Table();
    const angel = t.play("Sublime Archangel");
    t.attach("Sky Tether", angel);
    expect(t.keywords(angel)).toEqual(new Set(["defender", "exalted"]));
  });

  it("Wrecking Ball Arm: base 7/7; power 2 or less can't block it, Sublime Archangel (4) can", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Wrecking Ball Arm", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([7, 7]);
    expect(canBlock(t.game, t.play("Llanowar Elves", 1), bears)).toBe(false);
    expect(canBlock(t.game, t.play("Sublime Archangel", 1), bears)).toBe(true);
  });

  it("Skyblinder Staff: creatures with flying can't block it, others can", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Skyblinder Staff", bears);
    expect(canBlock(t.game, t.play("Birds of Paradise", 1), bears)).toBe(false);
    expect(canBlock(t.game, t.play("Llanowar Elves", 1), bears)).toBe(true);
  });

  it("an unread wording stays inactive: Commander's Plate gives nothing", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Commander's Plate", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([2, 2]);
  });
});
