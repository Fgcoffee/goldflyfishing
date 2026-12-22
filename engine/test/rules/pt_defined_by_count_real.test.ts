// pt-defined-by-count (CR 604.3, 613.4a), on real cards: the placeholder is
// the characteristic-defining ability that sets the creature's own power
// and/or toughness, recomputed continuously and working in every zone.
// The cards aren't in schema/fixtures; their parsed documents are in
// data/pt_defined_by_count_cards.json (exported with mtgfish.ir.store.card_document).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Ability, CardDocument } from "../../src/ir";
import { complete, faceAbilities } from "../../src/ir";
import type { CardDef } from "../../src/kernel/card";
import { Zone } from "../../src/kernel/enums";
import { createObject, newGame, player, type Game } from "../../src/kernel/game";
import { addCounters, type GameObject } from "../../src/kernel/gameobject";
import { draw } from "../../src/rules/cr100_game_concepts/actions";
import { newPlayer } from "../../src/rules/cr100_game_concepts/player";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { activeAbilities, IMPLEMENTED_DUMMIES, isInactive, ptCountOf, understoodWording } from "../../src/rules/dummies";
import { moveObject } from "../../src/rules/zones";
import { realCard, REAL_ABILITIES } from "./real_cards";

const FILES = import.meta.glob("./data/pt_defined_by_count_cards.json", { eager: true, import: "default" }) as Record<string, CardDocument[]>;
const BY_NAME = new Map<string, CardDocument>();
for (const docs of Object.values(FILES)) for (const doc of docs) BY_NAME.set(doc.name, doc);
const CARDS = new Map<string, CardDef>();

function cardDef(name: string): CardDef {
  const doc = BY_NAME.get(name);
  if (doc === undefined) return realCard(name);
  let card = CARDS.get(name);
  if (card === undefined) CARDS.set(name, (card = complete(doc.card) as unknown as CardDef));
  return card;
}

class Board {
  readonly game: Game;
  constructor(players = 2) {
    this.game = newGame(Array.from({ length: players }, (_, i) => newPlayer(i)), {
      abilityProvider: {
        abilitiesFor(card: unknown, faceIndex: number): readonly Ability[] {
          const name = (card as CardDef | null)?.name;
          const face = name === undefined ? undefined : BY_NAME.get(name)?.faces.find((f) => f.face === faceIndex);
          return face === undefined ? REAL_ABILITIES.abilitiesFor(card, faceIndex) : activeAbilities(faceAbilities(face));
        },
      },
    });
  }
  put(name: string, zone: Zone, owner = 0): GameObject {
    const obj = createObject(this.game, cardDef(name), owner, zone);
    obj.summoningSick = false;
    this.game.epoch += 1;
    return obj;
  }
  play(name: string, controller = 0): GameObject {
    return this.put(name, Zone.BATTLEFIELD, controller);
  }
  pt(obj: GameObject): [number | null, number | null] {
    this.game.epoch += 1;
    const chars = characteristicsOf(this.game, obj);
    return [chars.power, chars.toughness];
  }
}

describe("pt-defined-by-count: the reader", () => {
  it("is built, and reads only the wordings it handles", () => {
    expect(IMPLEMENTED_DUMMIES.has("pt-defined-by-count")).toBe(true);
    expect(understoodWording("pt-defined-by-count", "its power and toughness are each equal to the number of cards in your opponents' graveyards.")).toBe(true);
    expect(understoodWording("pt-defined-by-count", "its power and toughness are each equal to the number of differently named lands you control.")).toBe(false);
    expect(ptCountOf("its power and toughness are each equal to the life paid as it entered.")).toBeNull();
    expect(ptCountOf("its power is equal to the total power of the exiled cards and its toughness is equal to their total toughness.")).toBeNull();
  });
});

describe("pt-defined-by-count: on the battlefield", () => {
  it("Consuming Aberration counts the cards in its controller's opponents' graveyards, not its own", () => {
    const b = new Board();
    const aberration = b.play("Consuming Aberration", 0);
    expect(b.pt(aberration)).toEqual([0, 0]);
    b.put("Lightning Bolt", Zone.GRAVEYARD, 1);
    b.put("Forest", Zone.GRAVEYARD, 1);
    b.put("Island", Zone.GRAVEYARD, 0);
    expect(b.pt(aberration)).toEqual([2, 2]);
  });

  it("Lhurgoyf: creature cards in all graveyards, toughness that number plus 1", () => {
    const b = new Board();
    const goyf = b.play("Lhurgoyf", 0);
    expect(b.pt(goyf)).toEqual([0, 1]);
    b.put("Grizzly Bears", Zone.GRAVEYARD, 0);
    b.put("Llanowar Elves", Zone.GRAVEYARD, 1);
    b.put("Lightning Bolt", Zone.GRAVEYARD, 1);
    expect(b.pt(goyf)).toEqual([2, 3]);
  });

  it("Tarmogoyf counts card types, not cards (CR 205.2a), in every graveyard", () => {
    const b = new Board();
    const goyf = b.play("Tarmogoyf", 0);
    expect(b.pt(goyf)).toEqual([0, 1]);
    b.put("Lightning Bolt", Zone.GRAVEYARD, 1);
    b.put("Lightning Bolt", Zone.GRAVEYARD, 0);
    expect(b.pt(goyf)).toEqual([1, 2]);
    b.put("Forest", Zone.GRAVEYARD, 0);
    b.put("Grizzly Bears", Zone.GRAVEYARD, 1);
    b.put("Divination", Zone.GRAVEYARD, 1);
    b.put("Sol Ring", Zone.GRAVEYARD, 0);
    expect(b.pt(goyf)).toEqual([5, 6]);
  });

  it("Nighthawk Scavenger: 1 plus the card types in opponents' graveyards; toughness stays printed", () => {
    const b = new Board();
    const hawk = b.play("Nighthawk Scavenger", 0);
    expect(b.pt(hawk)).toEqual([1, 3]);
    b.put("Grizzly Bears", Zone.GRAVEYARD, 0);
    b.put("Lightning Bolt", Zone.GRAVEYARD, 1);
    b.put("Forest", Zone.GRAVEYARD, 1);
    expect(b.pt(hawk)).toEqual([3, 3]);
  });

  it("Wintermoor Commander: toughness is the Knights you control; power stays printed", () => {
    const b = new Board();
    const commander = b.play("Wintermoor Commander", 0);
    // It is a Knight itself.
    expect(b.pt(commander)).toEqual([2, 1]);
    b.play("Wintermoor Commander", 1);
    expect(b.pt(commander)).toEqual([2, 1]);
  });

  it("Dauntless Dourbark: Forests plus Treefolk you control", () => {
    const b = new Board();
    const dourbark = b.play("Dauntless Dourbark", 0);
    b.play("Forest", 0);
    b.play("Forest", 0);
    b.play("Forest", 1);
    expect(b.pt(dourbark)).toEqual([3, 3]);
  });

  it("Abomination of Llanowar: Elves you control plus Elf cards in your graveyard", () => {
    const b = new Board();
    const abomination = b.play("Abomination of Llanowar", 0);
    b.play("Llanowar Elves", 0);
    b.put("Llanowar Elves", Zone.GRAVEYARD, 0);
    b.put("Llanowar Elves", Zone.GRAVEYARD, 1);
    expect(b.pt(abomination)).toEqual([3, 3]);
  });

  it("Masumaro: twice the cards in your hand; Multani: every player's hand", () => {
    const b = new Board();
    const masumaro = b.play("Masumaro, First to Live", 0);
    const multani = b.play("Multani, Maro-Sorcerer", 0);
    b.put("Forest", Zone.HAND, 0);
    b.put("Forest", Zone.HAND, 0);
    b.put("Island", Zone.HAND, 1);
    expect(b.pt(masumaro)).toEqual([4, 4]);
    expect(b.pt(multani)).toEqual([3, 3]);
  });

  it("Territorial Kavu: basic land types among lands you control (domain)", () => {
    const b = new Board();
    const kavu = b.play("Territorial Kavu", 0);
    b.play("Forest", 0);
    b.play("Forest", 0);
    b.play("Island", 0);
    b.play("Swamp", 1);
    expect(b.pt(kavu)).toEqual([2, 2]);
  });

  it("Daxos: toughness is your devotion to white (CR 700.5)", () => {
    const b = new Board();
    const daxos = b.play("Daxos, Blessed by the Sun", 0);
    // Daxos costs {W}{W}.
    expect(b.pt(daxos)).toEqual([2, 2]);
  });

  it("Duelist of the Mind: power is the cards you've drawn this turn", () => {
    const b = new Board();
    const duelist = b.play("Duelist of the Mind", 0);
    for (let i = 0; i < 3; i++) b.put("Forest", Zone.LIBRARY, 0);
    expect(b.pt(duelist)).toEqual([0, 3]);
    draw(b.game, 0, 2);
    expect(b.pt(duelist)).toEqual([2, 3]);
  });

  it("Katilda: permanents you control that are Spirits and/or enchantments", () => {
    const b = new Board();
    const katilda = b.play("Katilda, Dawnhart Martyr // Katilda's Rising Dawn", 0);
    b.play("Grizzly Bears", 0);
    // Katilda is a Spirit herself.
    expect(b.pt(katilda)).toEqual([1, 1]);
  });

  it("Yavimaya Kavu (red and green): the toughness half is read alongside the parsed power half", () => {
    const b = new Board();
    const kavu = b.play("Yavimaya Kavu", 0);
    b.play("Grizzly Bears", 1);
    expect(b.pt(kavu)).toEqual([1, 2]);
  });
});

describe("pt-defined-by-count: in every zone (CR 604.3)", () => {
  it("Tarmogoyf in a graveyard and in hand has its power and toughness, counting itself", () => {
    const b = new Board();
    const inYard = b.put("Tarmogoyf", Zone.GRAVEYARD, 0);
    const other = b.put("Tarmogoyf", Zone.GRAVEYARD, 1);
    b.put("Lightning Bolt", Zone.GRAVEYARD, 1);
    const inHand = b.put("Tarmogoyf", Zone.HAND, 0);
    expect(b.pt(inYard)).toEqual([2, 3]);
    expect(b.pt(other)).toEqual([2, 3]);
    expect(b.pt(inHand)).toEqual([2, 3]);
  });

  it("Cosmogoyf counts the cards its owner has in exile", () => {
    const b = new Board();
    const goyf = b.play("Cosmogoyf", 0);
    b.put("Forest", Zone.EXILE, 0);
    b.put("Forest", Zone.EXILE, 1);
    expect(b.pt(goyf)).toEqual([1, 2]);
  });

  it("recomputed continuously: a creature dying grows Lhurgoyf", () => {
    const b = new Board();
    const goyf = b.play("Lhurgoyf", 0);
    const bears = b.play("Grizzly Bears", 1);
    expect(b.pt(goyf)).toEqual([0, 1]);
    moveObject(b.game, bears, Zone.GRAVEYARD);
    expect(b.pt(goyf)).toEqual([1, 2]);
  });
});

describe("pt-defined-by-count: unread wordings stay inactive", () => {
  it("Awakened Amalgam (differently named lands), Sewer Nemesis (the chosen player), Scourge of the Skyclaves (life totals)", () => {
    for (const name of ["Awakened Amalgam", "Sewer Nemesis", "Scourge of the Skyclaves"]) {
      const face = BY_NAME.get(name)!.faces[0]!;
      const ability = faceAbilities(face).find((a) => a.effects?.some((e) => e.rule === "pt-defined-by-count"))!;
      expect(isInactive(ability)).toBe(true);
    }
    const b = new Board();
    const amalgam = b.play("Awakened Amalgam", 0);
    b.play("Forest", 0);
    expect(b.pt(amalgam)).toEqual([0, 0]);
  });
});

describe("pt-defined-by-count: Mwonvuli Ooze", () => {
  it("1 plus twice its age counters", () => {
    const b = new Board();
    const ooze = b.play("Mwonvuli Ooze", 0);
    addCounters(ooze, "age", 2);
    expect(b.pt(ooze)).toEqual([5, 5]);
  });
});
