// counter-placement-replacement (CR 614.1a, 122.6), on real cards:
// Lae'zel ("If you would put one or more counters on a creature or
// planeswalker you control or on yourself, put that many plus one ...") and
// Pir ("If one or more counters would be put on a permanent your team
// controls, that many plus one ... are put on that permanent instead.").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { counterCount } from "../../src/kernel/gameobject";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { counterReplacementOf, IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { RealBoard } from "./real_cards";

describe("counter-placement-replacement", () => {
  it("Lae'zel: two +1/+1 counters you put on your Grizzly Bears become three; an opponent's putting them doesn't", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    const laezel = b.play("Lae'zel, Vlaakith's Champion", 0);
    const bears = b.play("Grizzly Bears", 0);
    const theirSource = b.play("Llanowar Elves", 1);
    b.game.epoch += 1;
    addCounters(b.game, bears, "+1/+1", 2, { source: laezel.id });
    expect(counterCount(bears, "+1/+1")).toBe(3);
    addCounters(b.game, bears, "+1/+1", 1, { source: theirSource.id });
    expect(counterCount(bears, "+1/+1")).toBe(4);
    expect(IMPLEMENTED_DUMMIES.has("counter-placement-replacement")).toBe(true);
  });
  it("Pir: any counters put on your permanents, by anyone, get one more; an opponent's permanent doesn't", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Pir, Imaginative Rascal", 0);
    const bears = b.play("Grizzly Bears", 0);
    const theirs = b.play("Grizzly Bears", 1);
    b.game.epoch += 1;
    addCounters(b.game, bears, "+1/+1", 1, { source: theirs.id });
    addCounters(b.game, theirs, "+1/+1", 1, { source: bears.id });
    expect([counterCount(bears, "+1/+1"), counterCount(theirs, "+1/+1")]).toEqual([2, 1]);
  });
  it("other wordings stay unread", () => {
    expect(counterReplacementOf("If an opponent would put one or more counters on a permanent or player, they put half that many of each of those kinds of counters on that permanent or player instead, rounded down.")).toBeNull();
    expect(counterReplacementOf("If you would get one or more {E}, you get twice that many {E} instead.")).toBeNull();
  });
});
