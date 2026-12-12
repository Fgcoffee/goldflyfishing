// Triage of the parser-owned findings in audit/AUDIT_LOG.md against the IR
// as exported now (schema/fixtures), 15 Nov. Each test states what the card
// says and checks the reading; `it.fails` marks a finding still open
// (KNOWN: Fxx), and comes out when the reading is fixed. F28 (overload) is
// fixed in the engine from the keyword (rules b28f152; audit_triage_real.test.ts).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { complete, faceAbilities, type Ability, type Effect } from "../../src/ir";
import { AbilityKindValues as AK, CostKindValues as CK, EffectKindValues as EK, PlayerScopeValues as PS, ValueKindValues as VK, ZoneValues as Z } from "../../src/ir/types";
import { CardType, Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, invalidateAllCharacteristics, player } from "../../src/kernel/game";
import { playerTarget } from "../../src/kernel/ids";
import { attach, destroy, draw } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { action, ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { computeTotalCost } from "../../src/rules/cr600_spells_and_abilities/total_cost";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { amountOfColor } from "../../src/rules/mana/pool";
import { moveObject } from "../../src/rules/zones";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { canBlock } from "../../src/rules/cr500_turn_structure/combat";
import { pair } from "../../src/rules/cr700_additional_rules/soulbond";
import { RealBoard, REAL_ABILITIES, realCard, realDocument as doc } from "./real_cards";

/** A card's abilities as the engine reads them (face 0), defaults filled in. */
// The reading itself (every ability, inactive ones included), not what a game sees.
const abilities = (name: string): Ability[] => faceAbilities(doc(name).faces[0]!).map((a) => complete(a) as Ability);
const ability = (name: string, text: string): Ability => {
  const found = abilities(name).find((a) => (a.text ?? "").includes(text));
  if (found === undefined) throw new Error(`${name}: no ability with "${text}"`);
  return found;
};
/** Every effect in an ability, depth first. */
function effects(a: Ability): Effect[] {
  const out: Effect[] = [];
  const walk = (list: readonly Effect[] | undefined) => {
    for (const e of list ?? []) {
      out.push(e);
      walk(e.children as Effect[] | undefined);
    }
  };
  walk(a.effects as Effect[]);
  return out;
}
const ofKind = (a: Ability, kind: number) => effects(a).filter((e) => e.kind === kind);

describe("fixed: the reading matches the card", () => {
  it("F25 Ertai's Trickery stays unread rather than counter on its own kicker", () => {
    expect(ability("Ertai's Trickery", "Counter target spell").unparsed).toBe(true);
  });

  it("F31 Counterspell targets a spell, never an ability", () => {
    const [counter] = ofKind(ability("Counterspell", "Counter"), EK.COUNTER_SPELL!);
    expect(counter!.is_targeted).toBe(true);
    expect((counter!.targets as { is_ability?: boolean }).is_ability).toBe(false);
  });

  it("F33 Turn to Frog lasts until end of turn, on the one target", () => {
    const frog = ability("Turn to Frog", "Until end of turn");
    const leaves = effects(frog).filter((e) => e.kind !== EK.SEQUENCE);
    expect(leaves.map((e) => e.duration)).toEqual([1, 1, 1, 1]); // abilities, Frog, blue, 1/1
    expect(leaves.slice(1).every((e) => e.same_target === true)).toBe(true);
  });

  it("F43 Sly Instigator: one target creature an opponent controls, then goad it", () => {
    const sly = ability("Sly Instigator", "can't be blocked");
    expect(ofKind(sly, EK.RESTRICTION!)[0]!.is_targeted).toBe(true);
    expect((ofKind(sly, EK.GOAD!)[0]!.targets as { remembered?: boolean }).remembered).toBe(true);
  });

  it("F46 Harnesser of Storms stays unread rather than read 'noncreature or Otter' as AND", () => {
    // Parsed vs working: the trigger is read only partly, so the ability is an
    // outline whose placeholder is approximate-trigger (inactive), never a
    // reading of the filter.
    const harnesser = ability("Harnesser of Storms", "noncreature or Otter");
    expect(effects(harnesser).map((e) => [e.kind, e.rule])).toEqual([[EK.DUMMY, "approximate-trigger"]]);
  });

  it("F51 Ulamog, the Ceaseless Hunger's cast trigger takes two targets", () => {
    const [exile] = ofKind(ability("Ulamog, the Ceaseless Hunger", "two target permanents"), EK.EXILE!);
    expect(exile!.is_targeted).toBe(true);
    expect((exile!.targets as { count?: { constant?: number } }).count?.constant).toBe(2);
  });

  it("F58 Replication Technique makes a token copy of the one target permanent you control", () => {
    const [create] = ofKind(ability("Replication Technique", "token that's a copy"), EK.CREATE_TOKEN!);
    expect(create!.is_targeted).toBe(true);
    expect((create!.token as { copy_of?: unknown }).copy_of).toBeTruthy();
  });

  it("F59 Soul-Guide Lantern: today's Oracle says 'from a graveyard', and that's the reading", () => {
    const enters = ability("Soul-Guide Lantern", "When this artifact enters");
    expect(enters.text).toContain("from a graveyard");
    expect(ofKind(enters, EK.EXILE!)[0]!.is_targeted).toBe(true);
  });

  it("F4 Crew taps creatures with total power N, not N creatures", () => {
    const crew = ability("Cultivator's Caravan", "Crew 3");
    const tap = (crew.cost!.components ?? []).find((c) => c.kind === CK.TAP_OTHER)!;
    expect(tap.total_power).toBe(true);
    expect(tap.amount?.constant).toBe(3);
  });

  it("F49 Llanowar Wastes deals its damage on either coloured mana", () => {
    const pain = ability("Llanowar Wastes", "{B} or {G}");
    expect(effects(pain)[0]!.kind).toBe(EK.CHOOSE_MODE);
    expect((pain.effects as Effect[]).at(-1)!.kind).toBe(EK.DAMAGE);
  });

  it("F49 targets read as targets: Chainwhip Cyclops, Phase Dolphin, Insufferable Balladeer", () => {
    for (const [name, text] of [["Chainwhip Cyclops", "can't block"], ["Phase Dolphin", "can't be blocked"], ["Insufferable Balladeer", "can't block"]] as const) {
      expect(ofKind(ability(name, text), EK.RESTRICTION!)[0]!.is_targeted).toBe(true);
    }
  });

  it("F49 Jaya Ballard discards up to three, then draws that many", () => {
    const jaya = ability("Jaya Ballard", "Discard up to three");
    const discard = ofKind(jaya, EK.DISCARD!)[0]!;
    expect((discard.targets as { count?: { constant?: number }; up_to?: boolean }).count?.constant).toBe(3);
    expect((discard.targets as { up_to?: boolean }).up_to).toBe(true);
    expect(ofKind(jaya, EK.DRAW!)[0]!.amount?.kind).toBe(VK.EVENT_AMOUNT);
  });

  it("F49 builders: echo sacrifices if unpaid, outlast taps, cumulative upkeep pays per age counter, detain takes up to two until your next turn", () => {
    const echo = ability("Avalanche Riders", "Echo");
    expect(ofKind(echo, EK.IF_YOU_DONT!).length).toBe(1);
    expect(ofKind(echo, EK.SACRIFICE!).length).toBe(1);
    expect((ability("Ainok Bond-Kin", "Outlast").cost!.components ?? []).some((c) => c.kind === CK.TAP_SELF)).toBe(true);
    expect(ofKind(ability("Mystic Remora", "Cumulative upkeep"), EK.PAY_COST!)[0]!.amount?.kind).toBe(VK.COUNTERS);
    const detain = ofKind(ability("Lyev Decree", "Detain"), EK.RESTRICTION!)[0]!;
    expect(detain.duration).toBe(3);
    expect((detain.targets as { count?: { constant?: number }; up_to?: boolean }).count?.constant).toBe(2);
  });

  it("F34 embalm is a named dummy (Sacred Cat) rather than misbuilt; the engine builds it from the dummy", () => {
    const embalm = ability("Sacred Cat", "Embalm");
    expect(effects(embalm).map((e) => e.kind)).toEqual([EK.DUMMY]);
    // L2: recognised, not implemented yet; the engine skips it (parser-2's keyword dummies).
    expect(effects(embalm).map((e) => e.rule)).toEqual(["keyword-embalm"]);
    // Embalm is built (rules/dummies.ts): in a game it is an activated ability from the graveyard.
    const inGame = REAL_ABILITIES.abilitiesFor(realCard("Sacred Cat"), 0).find((a) => (a.text ?? "").includes("Embalm"))!;
    expect(inGame.kind).toBe(AK.ACTIVATED);
  });

});

describe("fixed after the triage", () => {
  it("Turn to Frog becomes a BLUE Frog: the colour is set until end of turn (CR 105.3)", () => {
    const [colour] = ofKind(ability("Turn to Frog", "blue Frog"), EK.SET_COLOR!);
    expect([colour!.colors, colour!.duration, colour!.same_target]).toEqual([2, 1, true]);
  });

  it("F17 Tannuk: 'Artifact cards and red creature cards' - red is the creatures' only", () => {
    const grant = ofKind(ability("Tannuk, Steadfast Second", "warp"), EK.GRANT_ABILITY!)[0]!;
    const t = grant.targets as { colors_any?: number; any_of?: { types_all?: number; colors_any?: number }[] };
    expect(t.colors_any ?? 0).toBe(0);
    expect(t.any_of!.map((a) => [a.types_all ?? 0, a.colors_any ?? 0])).toEqual([[1, 0], [4, 8]]); // artifact; red creature
  });

  it("F49 Relentless Pursuit: a creature card AND/OR a land card - up to one of each", () => {
    const moves = ofKind(ability("Relentless Pursuit", "and/or"), EK.MOVE_ZONE!).filter((e) => e.zone === Z.HAND);
    expect(moves).toHaveLength(2);
    for (const move of moves) {
      const t = move.targets as { count?: { constant?: number }; up_to?: boolean; from_pile?: boolean };
      expect([t.count?.constant, t.up_to, t.from_pile]).toEqual([1, true, true]);
    }
    const types = (m: Effect) => { const t = m.targets as { types_any?: number; types_all?: number }; return (t.types_all ?? 0) | (t.types_any ?? 0); };
    expect(moves.map(types)).toEqual([4, 16]); // creature, land
  });

  it("F49 Chandra, Spark Hunter's +2: you may choose one of two, then 'if you do, draw'", () => {
    const plus = ability("Chandra, Spark Hunter", "+2");
    const top = plus.effects as Effect[];
    expect(top.map((e) => e.kind)).toEqual([EK.OPTIONAL, EK.REFLEXIVE_TRIGGER]);
    const choice = top[0]!.children![0]!;
    expect(choice.kind).toBe(EK.CHOOSE_MODE);
    expect(choice.children!.map((e) => e.kind)).toEqual([EK.SACRIFICE, EK.DISCARD]);
  });

  it("F49 Arcade Cabinet's 'each of up to four target creatures' are targets", () => {
    expect(ofKind(ability("Arcade Cabinet", "up to four target"), EK.ADD_COUNTERS!)[0]!.is_targeted).toBe(true);
  });

  it("F49 Fists of Flame: +1/+0 for each card drawn this turn, on the board", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (let i = 0; i < 5; i++) createObject(b.game, realCard("Forest"), 0, Zone.LIBRARY);
    const bears = b.play("Grizzly Bears", 0);
    draw(b.game, 0, 2);
    const fists = b.hand("Fists of Flame");
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 2);
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === fists.id)!;
    expect(perform(b.game, 0, cast)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    // Two drawn before, one by Fists itself: +3/+0.
    expect(characteristicsOf(b.game, bears).power).toBe(5);
  });});

describe("F37 Toxic Deluge: 'pay X life' is an additional cost (CR 601.2b, 601.2h)", () => {
  it("is read as the spell's additional cost, with X the spell's own", () => {
    const deluge = ability("Toxic Deluge", "pay X life");
    const pay = (deluge.additional_cost?.cost?.components ?? [])[0]!;
    expect(pay.kind).toBe(CK.PAY_LIFE);
    expect(pay.amount?.kind).toBe(VK.X);
    expect(ofKind(deluge, EK.LOSE_LIFE!)).toEqual([]);
  });

  it("cast with X = 3: 3 life is paid as it's cast, and creatures get -3/-3", () => {
    // F37's engine half (rules): componentAmount reads X from the spell paying it.
    // The bot itself still never picks an X above 0 (Python neither); the action brings it.
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    const giant = b.play("Grizzly Bears", 1);
    const deluge = b.hand("Toxic Deluge");
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
    const life = player(b.game, 0).life;
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === deluge.id)!;
    expect(cast).toBeDefined();
    expect(perform(b.game, 0, { ...cast, xValue: 3 })).toBe(true);
    // Paid while casting, before anything resolves.
    expect(player(b.game, 0).life).toBe(life - 3);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(giant.zone === Zone.BATTLEFIELD && !giant.supersededBy).toBe(false);
  });
});

describe("open: the reading doesn't match the card", () => {





  it("F3 Sudden Impact and F49 Viseling count only that player's hand (fixed by F88)", () => {
    // KNOWN: F3 - the hand count has no owner, so it counts every hand.
    for (const [name, text] of [["Sudden Impact", "that player's hand"], ["Viseling", "their hand"]] as const) {
      const amount = effects(ability(name, text)).find((e) => e.kind === EK.DAMAGE)!.amount!;
      const counted = JSON.stringify(amount);
      // An owner on the counted cards, or a hand count of one player.
      expect(/"owner":[1-9]/.test(counted) || amount.kind === VK.CARDS_IN_HAND).toBe(true);
    }
  });

  it.fails("F49 Borrowed Knowledge's first mode counts target opponent's hand, not every opponent's", () => {
    // KNOWN: F49 - "target opponent" is read as every opponent (controller: OPPONENT, untargeted).
    const draw = ofKind(ability("Borrowed Knowledge", "Choose one"), EK.DRAW!)[0]!;
    expect(JSON.stringify(draw.amount)).toContain(`"scope":${PS.TARGET_OPPONENT}`);
  });




});

describe("cards that didn't read (roadmap: cards that don't read yet)", () => {
  it("Tireless Provisioner: a land enters, and one token is made - a Food or a Treasure", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    b.play("Tireless Provisioner");
    const forest = b.hand("Forest");
    const land = legalActions(b.game, 0).find((a) => a.kind === ActionKind.PLAY_LAND && a.source === forest.id)!;
    expect(perform(b.game, 0, land)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    const tokens = b.game.battlefield
      .map((id) => characteristicsOf(b.game, b.game.objects.get(id)!))
      .filter((c) => c.typeLine.subtypes.some((t) => t === "Food" || t === "Treasure"));
    expect(tokens).toHaveLength(1);
  });

  it("Cauldron of Souls: 'Choose any number of target creatures. Each of those creatures gains persist' - the Bears come back once", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    const cauldron = b.play("Cauldron of Souls");
    const bears = b.play("Grizzly Bears");
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === cauldron.id)!;
    expect(act).toBeDefined();
    expect(perform(b.game, 0, { ...act, targets: [[bears.id]] })).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    destroy(b.game, bears);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    const back = [...b.game.objects.values()].filter((o) => !o.supersededBy && (o.card as { name?: string } | null)?.name === "Grizzly Bears");
    expect(back.map((o) => o.zone)).toEqual([Zone.BATTLEFIELD]);
    expect(back[0]!.counters.get("-1/-1")).toBe(1);
  });

  /** A Grizzly Bears that is player 0's commander, in the command zone (CR 903.3, 903.6). */
  const commanderBears = (b: RealBoard) => {
    const bears = createObject(b.game, realCard("Grizzly Bears"), 0, Zone.COMMAND);
    bears.isCommander = true;
    b.game.epoch += 1;
    return bears;
  };
  const mainPhase = (b: RealBoard) => {
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
  };
  const resolveAll = (b: RealBoard) => {
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
  };

  it("Command Beacon: 'Put your commander into your hand from the command zone'", () => {
    const b = new RealBoard();
    mainPhase(b);
    const beacon = b.play("Command Beacon");
    const bears = commanderBears(b);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === beacon.id)!;
    expect(act).toBeDefined();
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    const now = [...b.game.objects.values()].filter((o) => !o.supersededBy && o.isCommander);
    expect(now.map((o) => o.zone)).toEqual([Zone.HAND]);
    expect(player(b.game, 0).hand).toContain(now[0]!.id);
    expect(bears.zone).toBe(Zone.COMMAND); // the old object; the card moved on as a new one
  });

  it("Jeweled Lotus: 'Spend this mana only to cast your commander' - pays for the commander, not for the same card in hand", () => {
    const b = new RealBoard();
    mainPhase(b);
    b.play("Jeweled Lotus");
    const inHand = b.hand("Grizzly Bears");
    const casts = (id: number) => legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === id);
    expect(casts(inHand.id)).toBe(false);
    const commander = commanderBears(b);
    expect(casts(commander.id)).toBe(true);
  });

  it("Skyfire Phoenix: 'When you cast your commander, return this card from your graveyard to the battlefield'", () => {
    const b = new RealBoard();
    mainPhase(b);
    b.play("Forest");
    b.play("Forest");
    const phoenix = b.graveyard("Skyfire Phoenix");
    const commander = commanderBears(b);
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === commander.id)!;
    expect(cast).toBeDefined();
    expect(perform(b.game, 0, cast)).toBe(true);
    resolveAll(b);
    const back = [...b.game.objects.values()].filter((o) => !o.supersededBy && (o.card as { name?: string } | null)?.name === "Skyfire Phoenix");
    expect(back.map((o) => o.zone)).toEqual([Zone.BATTLEFIELD]);
    expect(phoenix).toBeDefined();
  });

  it("Hymn to Tourach: 'discards two cards at random' - the game picks, not the player", () => {
    const b = new RealBoard();
    mainPhase(b);
    for (let i = 0; i < 2; i += 1) b.play("Swamp");
    const hymn = b.hand("Hymn to Tourach");
    for (let i = 0; i < 5; i += 1) b.hand("Grizzly Bears", 1);
    // An agent that would always pick: random discards must not ask it.
    let asked = 0;
    b.game.agents.set(1, { chooseDiscard: (game: typeof b.game, pid: number) => { asked += 1; return player(game, pid).hand[0]!; } });
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === hymn.id)!;
    expect(cast).toBeDefined();
    expect(perform(b.game, 0, { ...cast, targets: [[playerTarget(1)]] })).toBe(true);
    resolveAll(b);
    expect(player(b.game, 1).hand).toHaveLength(3);
    expect(player(b.game, 1).graveyard).toHaveLength(2);
    expect(asked).toBe(0);
  });

  it("Boseiju, Who Endures: its controller 'may search their library for a land card with a basic land type'", () => {
    const b = new RealBoard();
    mainPhase(b);
    b.play("Forest");
    b.play("Forest");
    const boseiju = b.hand("Boseiju, Who Endures");
    const tower = b.play("Command Tower", 1);
    const island = createObject(b.game, realCard("Island"), 1, Zone.LIBRARY);
    createObject(b.game, realCard("Command Tower"), 1, Zone.LIBRARY); // not a basic land type
    b.game.epoch += 1;
    const channel = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === boseiju.id)!;
    expect(channel).toBeDefined();
    expect(perform(b.game, 0, { ...channel, targets: [[tower.id]] })).toBe(true);
    resolveAll(b);
    const live = (name: string) => [...b.game.objects.values()].filter(
      (o) => !o.supersededBy && (o.card as { name?: string } | null)?.name === name && o.controller === 1);
    expect(live("Command Tower").map((o) => o.zone).sort()).toEqual([Zone.LIBRARY, Zone.GRAVEYARD].sort());
    expect(live("Island").map((o) => o.zone)).toEqual([Zone.BATTLEFIELD]);
    expect(island.zone).toBe(Zone.LIBRARY); // the old object; the card moved on as a new one
  });

  it("Beacon of Destruction: 'Shuffle this into its owner's library' - into the library, not the graveyard", () => {
    const b = new RealBoard();
    mainPhase(b);
    for (let i = 0; i < 5; i += 1) b.play("Mountain");
    for (let i = 0; i < 10; i += 1) createObject(b.game, realCard("Forest"), 0, Zone.LIBRARY);
    const beacon = b.hand("Beacon of Destruction");
    b.game.epoch += 1;
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === beacon.id)!;
    expect(cast).toBeDefined();
    expect(perform(b.game, 0, { ...cast, targets: [[playerTarget(1)]] })).toBe(true);
    resolveAll(b);
    expect(player(b.game, 1).life).toBe(35);
    const me = player(b.game, 0);
    const named = (id: number) => (b.game.objects.get(id)!.card as { name?: string }).name;
    expect(me.graveyard.map(named)).not.toContain("Beacon of Destruction");
    expect(me.library.map(named)).toContain("Beacon of Destruction");
  });

  it("Chaos Warp: 'shuffles it into their library' - shuffled in, not put on the bottom", () => {
    const b = new RealBoard();
    mainPhase(b);
    for (let i = 0; i < 3; i += 1) b.play("Mountain");
    const warp = b.hand("Chaos Warp");
    const tower = b.play("Command Tower", 1);
    for (let i = 0; i < 30; i += 1) createObject(b.game, realCard("Island"), 1, Zone.LIBRARY);
    b.game.epoch += 1;
    const before = player(b.game, 1).library.slice();
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === warp.id)!;
    expect(perform(b.game, 0, { ...cast, targets: [[tower.id]] })).toBe(true);
    resolveAll(b);
    // The targeted Tower left the battlefield (it was read as moving nothing).
    expect(tower.supersededBy).toBeTruthy();
    const lib = player(b.game, 1).library;
    const named = (id: number) => (b.game.objects.get(id)!.card as { name?: string }).name;
    // Shuffled: the Islands that are still there are in a new order, and the
    // Tower is in the library (or, revealed on top, back on the battlefield).
    expect(lib.filter((id) => before.includes(id))).not.toEqual(before.filter((id) => lib.includes(id)));
    const towers = [...b.game.objects.values()].filter((o) => !o.supersededBy && named(o.id) === "Command Tower");
    expect(towers).toHaveLength(1);
    expect([Zone.LIBRARY, Zone.BATTLEFIELD]).toContain(towers[0]!.zone);
  });

  it("Scute Swarm: 'If you control six or more lands, create a token that's a copy of this creature instead'", () => {
    const swarmTokens = (lands: number) => {
      const b = new RealBoard();
      mainPhase(b);
      for (let i = 0; i < lands; i += 1) b.play("Forest");
      b.play("Scute Swarm");
      const forest = b.hand("Forest");
      const land = legalActions(b.game, 0).find((a) => a.kind === ActionKind.PLAY_LAND && a.source === forest.id)!;
      expect(perform(b.game, 0, land)).toBe(true);
      resolveAll(b);
      return b.game.battlefield
        .map((id) => b.game.objects.get(id)!)
        .filter((o) => o.kind === 1 /* token */)
        .map((o) => characteristicsOf(b.game, o).name);
    };
    expect(swarmTokens(2)).toEqual(["Insect"]); // 3 lands: the Insect
    expect(swarmTokens(5)).toEqual(["Scute Swarm"]); // 6 lands: a copy, instead
  });

  it("Kor Duelist: 'As long as this creature is equipped, it has double strike'", () => {
    const b = new RealBoard();
    const duelist = b.play("Kor Duelist");
    const keywords = () => (b.chars(duelist).abilities as readonly { keyword?: string }[]).map((a) => (a.keyword ?? "").toLowerCase());
    expect(keywords()).not.toContain("double strike");
    const bears = b.play("Grizzly Bears");
    const sword = b.play("Sword of Fire and Ice");
    expect(attach(b.game, sword, duelist)).toBe(true);
    b.game.epoch += 1;
    invalidateAllCharacteristics(b.game);
    expect(keywords()).toContain("double strike");
    // "It" is the Duelist: another creature gets nothing (readings_queue.md,
    // first read as "whatever was just referred to", which was everything).
    const bearsKeywords = (b.chars(bears).abilities as readonly { keyword?: string }[]).map((a) => (a.keyword ?? "").toLowerCase());
    expect(bearsKeywords).not.toContain("double strike");
  });

  it("Mystic Sanctuary: 'When this land enters untapped' - not when it enters tapped (readings_queue.md)", () => {
    const triggersWith = (islands: number) => {
      const b = new RealBoard();
      mainPhase(b);
      for (let i = 0; i < islands; i += 1) b.play("Island");
      b.graveyard("Lightning Bolt");
      const sanctuary = b.hand("Mystic Sanctuary");
      const land = legalActions(b.game, 0).find((a) => a.kind === ActionKind.PLAY_LAND && a.source === sanctuary.id)!;
      expect(perform(b.game, 0, land)).toBe(true);
      settle(b.game);
      return b.game.stack.length;
    };
    expect(triggersWith(0)).toBe(0); // fewer than three other Islands: enters tapped
    expect(triggersWith(3)).toBe(1); // enters untapped: the trigger goes on the stack
  });

  it("The Great Henge: 'costs {X} less, where X is the greatest power among creatures you control' (readings_queue.md)", () => {
    // Read as "costs 0 less" (an {X} symbol has mana value 0), so it always cost {7}{G}{G}.
    const b = new RealBoard();
    const henge = b.hand("The Great Henge");
    const cast = action(ActionKind.CAST_SPELL, { source: henge.id });
    expect(computeTotalCost(b.game, henge, 0, cast).reduction).toBe(0);
    b.play("Grizzly Bears");
    b.game.epoch += 1;
    invalidateAllCharacteristics(b.game);
    expect(computeTotalCost(b.game, henge, 0, cast).reduction).toBe(2);
  });

  it("Teysa Karlov: 'a creature dying causes' doubles dies triggers, not entering ones (CR 603.2b)", () => {
    // The parser skipped the participle: Teysa doubled every trigger a creature caused.
    const b = new RealBoard();
    b.play("Teysa Karlov");
    b.play("Blood Artist"); // whenever a creature dies
    b.play("Soul Warden"); // whenever another creature enters
    const bears = b.hand("Grizzly Bears");
    b.game.pendingTriggers.length = 0;
    const entered = moveObject(b.game, bears, Zone.BATTLEFIELD);
    expect(b.game.pendingTriggers).toHaveLength(1);
    b.game.pendingTriggers.length = 0;
    expect(destroy(b.game, entered)).toBe(true);
    expect(b.game.pendingTriggers).toHaveLength(2);
  });

  it("Purphoros: not a creature below devotion five, a creature at five (CR 700.5)", () => {
    const b = new RealBoard();
    const isCreature = (o: ReturnType<RealBoard["play"]>) => (b.chars(o).typeLine.types & CardType.CREATURE) !== 0;
    const god = b.play("Purphoros, God of the Forge"); // {3}{R}: devotion 1
    expect(isCreature(god)).toBe(false);
    for (let i = 0; i < 4; i += 1) b.play("Purphoros, God of the Forge"); // five red symbols in all
    b.game.epoch += 1;
    invalidateAllCharacteristics(b.game);
    expect(isCreature(god)).toBe(true);
  });

  it("Cabal Ritual (an authored reading, mtgfish/ir/authored): {B}{B}{B}, or five with seven cards in the graveyard", () => {
    const blackAfter = (graveyard: number) => {
      const b = new RealBoard();
      b.game.activePlayer = 0;
      b.game.phase = Phase.PRECOMBAT_MAIN;
      b.game.step = Step.MAIN;
      for (let i = 0; i < graveyard; i += 1) b.graveyard("Grizzly Bears");
      const ritual = b.hand("Cabal Ritual");
      addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 1);
      addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
      const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === ritual.id)!;
      expect(perform(b.game, 0, cast)).toBe(true);
      settle(b.game);
      while (b.game.stack.length > 0) {
        resolveTop(b.game);
        settle(b.game);
      }
      return amountOfColor(player(b.game, 0).manaPool, Color.BLACK);
    };
    expect(blackAfter(0)).toBe(3);
    expect(blackAfter(7)).toBe(5);
  });

  it("Living Death: each player sacrifices their creatures and gets their own back (CR 110.2a)", () => {
    // Read as "you sacrifice", and every returned creature entered under the caster's control.
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Grizzly Bears", 1);
    b.graveyard("Grizzly Bears", 0);
    b.graveyard("Grizzly Bears", 1);
    const spell = b.hand("Living Death");
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 2);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 3);
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
    expect(perform(b.game, 0, cast)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    const onBattlefield = [...b.game.battlefield].map((id) => b.game.objects.get(id)!).filter((o) => (o.card as { name?: string } | null)?.name === "Grizzly Bears");
    expect(onBattlefield.map((o) => o.controller).sort()).toEqual([0, 1]);
    expect(onBattlefield.some((o) => o.id === mine.id || o.id === theirs.id)).toBe(false);
  });

  it("Explosive Growth: one target chosen on cast, the branch on resolution (CR 601.2c, 608.2c)", () => {
    const powerAfter = (kicked: boolean) => {
      const b = new RealBoard();
      b.game.activePlayer = 0;
      b.game.phase = Phase.PRECOMBAT_MAIN;
      b.game.step = Step.MAIN;
      const bears = b.play("Grizzly Bears");
      const growth = b.hand("Explosive Growth");
      addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 1);
      addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 5);
      const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === growth.id)!;
      expect(perform(b.game, 0, { ...cast, targets: [[bears.id]], additionalCosts: kicked ? [0] : [] })).toBe(true);
      settle(b.game);
      while (b.game.stack.length > 0) {
        resolveTop(b.game);
        settle(b.game);
      }
      return b.chars(bears).power;
    };
    expect(powerAfter(false)).toBe(4);
    expect(powerAfter(true)).toBe(7);
  });

  it("Aggravated Assault: an additional combat phase, then an additional main phase (CR 500.8)", () => {
    // Read as one extra phase whose amount was a count: "combat followed by main" (2) added only a combat.
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    const assault = b.play("Aggravated Assault");
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 2);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 3);
    const activate = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === assault.id)!;
    expect(perform(b.game, 0, activate)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    // Popped last first: the combat runs, then the main phase.
    expect([...b.game.extraPhases].reverse()).toEqual([Phase.COMBAT, Phase.POSTCOMBAT_MAIN]);
  });

  it("Flicker: 'return it to the battlefield under its owner's control' gives an opponent's creature back to them", () => {
    // The phrase was consumed as the default, and the engine returned it under the caster's control.
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    const theirs = b.play("Grizzly Bears", 1);
    const flicker = b.hand("Flicker");
    addMana(player(b.game, 0).manaPool, manaKind(Color.WHITE), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === flicker.id)!;
    expect(perform(b.game, 0, { ...cast, targets: [[theirs.id]] })).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    const back = [...b.game.battlefield].map((id) => b.game.objects.get(id)!).filter((o) => (o.card as { name?: string } | null)?.name === "Grizzly Bears");
    expect(back.map((o) => o.controller)).toEqual([1]);
  });

  it("Malakir Rebirth (authored): the creature that dies this turn comes back tapped", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    const bears = b.play("Grizzly Bears", 0);
    const rebirth = b.hand("Malakir Rebirth // Malakir Mire");
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 1);
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === rebirth.id && a.faceIndex === 0)!;
    expect(perform(b.game, 0, { ...cast, targets: [[bears.id]] })).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(destroy(b.game, b.game.objects.get(bears.id)!)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    const back = [...b.game.battlefield].map((id) => b.game.objects.get(id)!).filter((o) => (o.card as { name?: string } | null)?.name === "Grizzly Bears");
    expect(back.length).toBe(1);
    expect(back[0]!.tapped).toBe(true);
  });
  it("Wolfir Silverheart: while paired, both creatures get +4/+4 (CR 702.95b)", () => {
    const b = new RealBoard();
    const wolfir = b.play("Wolfir Silverheart", 0);
    const bears = b.play("Grizzly Bears", 0);
    const other = b.play("Grizzly Bears", 0);
    expect(b.chars(bears).power).toBe(2);
    expect(pair(b.game, wolfir, bears, 0)).toBe(true);
    invalidateAllCharacteristics(b.game);
    expect(b.chars(wolfir).power).toBe(8);
    expect(b.chars(bears).power).toBe(6);
    expect(b.chars(other).power).toBe(2);
  });

  it("Fleecemane Lion: hexproof and indestructible only once monstrous", () => {
    const b = new RealBoard();
    const lion = b.play("Fleecemane Lion", 0);
    expect(hasKeyword(characteristicsOf(b.game, lion), "Hexproof")).toBe(false);
    lion.counters.set("monstrous", 1);
    invalidateAllCharacteristics(b.game);
    expect(hasKeyword(characteristicsOf(b.game, lion), "Hexproof")).toBe(true);
    expect(hasKeyword(characteristicsOf(b.game, lion), "Indestructible")).toBe(true);
  });

  it("Akki War Paint: +2/+1 on an enchanted creature", () => {
    const b = new RealBoard();
    const bears = b.play("Grizzly Bears", 0);
    const paint = b.play("Akki War Paint", 0);
    attach(b.game, paint, bears);
    invalidateAllCharacteristics(b.game);
    expect(b.chars(bears).power).toBe(4);
    expect(b.chars(bears).toughness).toBe(3);
  });
  it("Victimize (authored): two creature cards chosen on cast come back tapped after the sacrifice", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    b.play("Grizzly Bears", 0);
    const one = b.graveyard("Wolfir Silverheart", 0);
    const two = b.graveyard("Fleecemane Lion", 0);
    const spell = b.hand("Victimize");
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
    expect(cast).toBeDefined();
    expect(perform(b.game, 0, { ...cast, targets: [[one.id, two.id]] })).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    const names = [...b.game.battlefield].map((id) => b.game.objects.get(id)!).filter((o) => o.tapped).map((o) => (o.card as { name?: string } | null)?.name).sort();
    expect(names).toEqual(["Fleecemane Lion", "Wolfir Silverheart"]);
  });

  it("Mana Drain (authored): counters; the delayed mana is a placeholder", () => {
    const counter = ofKind(abilities("Mana Drain")[0]!, EK.COUNTER_SPELL!);
    expect(counter.length).toBe(1);
    expect(counter[0]!.is_targeted).toBe(true);
  });
  it("Jhoira, Weatherlight Captain: a historic spell draws (artifact yes, plain creature no)", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    b.play("Jhoira, Weatherlight Captain", 0);
    const castAndResolve = (name: string, mana: number) => {
      const card = b.hand(name);
      addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), mana);
      const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
      expect(perform(b.game, 0, cast)).toBe(true);
      settle(b.game);
      while (b.game.stack.length > 0) {
        resolveTop(b.game);
        settle(b.game);
      }
    };
    for (let i = 0; i < 3; i++) moveObject(b.game, b.hand("Grizzly Bears"), Zone.LIBRARY);
    const library = () => player(b.game, 0).library.length;
    expect(library()).toBe(3);
    castAndResolve("Grizzly Bears", 2);
    expect(library()).toBe(3);
    castAndResolve("Sol Ring", 1);
    expect(library()).toBe(2);
  });
  it("Urza's Tower: {C}{C}{C} with a Mine and a Power Plant, {C} without", () => {
    const tap = (withRest: boolean) => {
      const b = new RealBoard();
      b.game.activePlayer = 0;
      b.game.phase = Phase.PRECOMBAT_MAIN;
      b.game.step = Step.MAIN;
      const tower = b.play("Urza's Tower", 0);
      if (withRest) {
        b.play("Urza's Mine", 0);
        b.play("Urza's Power Plant", 0);
      }
      const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_MANA_ABILITY && a.source === tower.id)!;
      expect(perform(b.game, 0, act)).toBe(true);
      return amountOfColor(player(b.game, 0).manaPool, Color.NONE);
    };
    expect(tap(true)).toBe(3);
    expect(tap(false)).toBe(1);
  });

  it("Questing Beast: can't be blocked by power 2 or less, can by power 3 or more (CR 509.1b)", () => {
    const b = new RealBoard();
    const beast = b.play("Questing Beast", 0);
    const bears = b.play("Grizzly Bears", 1);
    const big = b.play("Wolfir Silverheart", 1);
    expect(canBlock(b.game, bears, beast)).toBe(false);
    expect(canBlock(b.game, big, beast)).toBe(true);
  });

  it("Banishing Light: exiles until this enchantment leaves, then returns it", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    const theirs = b.play("Grizzly Bears", 1);
    const light = b.hand("Banishing Light");
    addMana(player(b.game, 0).manaPool, manaKind(Color.WHITE), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === light.id)!;
    expect(perform(b.game, 0, cast)).toBe(true);
    const run = () => {
      settle(b.game);
      while (b.game.stack.length > 0) {
        resolveTop(b.game);
        settle(b.game);
      }
    };
    run();
    const bearsOnField = () => [...b.game.battlefield].map((id) => b.game.objects.get(id)!).filter((o) => (o.card as { name?: string } | null)?.name === "Grizzly Bears").length;
    expect(bearsOnField()).toBe(0);
    const onField = [...b.game.battlefield].map((id) => b.game.objects.get(id)!).find((o) => (o.card as { name?: string } | null)?.name === "Banishing Light")!;
    expect(destroy(b.game, onField)).toBe(true);
    run();
    expect(bearsOnField()).toBe(1);
    expect(theirs.id).toBeDefined();
  });

});
