/**
 * Dummy abilities the engine now carries out. The parser emits
 * `EffectKind.DUMMY` with a `rule` naming a shape it recognises but no
 * engine could do (mtgfish/parser/dummies.py); the shapes listed in
 * `IMPLEMENTED_DUMMIES` are done here, read off the dummy's own fields
 * (`targets` when the parser gives one, else its words, matched exactly).
 * Not a Python port: Python had no such abilities.
 */

import { countersGivenAsItEnters, register as registerReplacementEffect, replacementFromEffect, ReplacementKind } from "./cr600_spells_and_abilities/replacement";
import { isStillPaired, pair } from "./cr700_additional_rules/soulbond";
import type { Ability, Condition, Cost, Effect, ObjectFilter, TokenSpec } from "../ir";
import { PREDEFINED_TOKENS } from "../ir/predefined_tokens";
import { CardType, cardTypesOf, Color, Duration, Phase, SPELL_TYPES, Step, Zone } from "../kernel/enums";
import { agentFor, apnapOrder, drawStepStartKey, invalidateAllCharacteristics, invalidateObjects, logRecord, permanents, player, turnHistoryCountKey, type Game, type SpellRider } from "../kernel/game";
import { addCounters, ANY_COUNTER, counterCount, isLive, ObjectKind, removeCounters } from "../kernel/gameobject";
import { addCounters as addCountersReplaceable, attach, discard as discardCard, draw as drawCards, drawSingle, exile, linkedObjects, loseLife, playerWins, sacrifice } from "./cr100_game_concepts/actions";
import { legalActions } from "./legality";
import { ActionKind } from "./cr100_game_concepts/priority";
import { castSpell } from "./cr600_spells_and_abilities/casting";
import { CastError } from "./cr600_spells_and_abilities/cast_error";
import { attackers, enterAttacking } from "./cr500_turn_structure/combat";
import { copyTokenCard, createTokens } from "./cr100_game_concepts/tokens";
import { becomePrepared } from "./cr700_additional_rules/preparation";
import { couldProduce } from "./cr600_spells_and_abilities/mana_host";
import { constantOf } from "./cr600_spells_and_abilities/effect_props";
import { endWhileSourceTapped } from "./cr600_spells_and_abilities/durations";
import { moveObject } from "./zones";
import type { Characteristics } from "./cr200_parts_of_a_card/characteristics";
import { dealtDamageTo } from "./match/matching";
import { printedCharacteristics } from "./cr600_spells_and_abilities/layers";
import type { GameObject } from "../kernel/gameobject";
import { matchHooks } from "../kernel/hooks";
import { playerTarget, type PlayerId } from "../kernel/ids";
import { Act, BLOCKS_IF_ABLE, permitted, prohibited, registerStanding } from "./cr500_turn_structure/restrictions";
import { characteristicsOf, layerFor } from "./cr600_spells_and_abilities/layers";
import { allocateTimestamp, NO_OBJECT, type ObjectId } from "../kernel/ids";
import { abilityKeyword, charsManaValue, hasEveryCreatureType, hasKeyword, hasSubtype, hasType } from "./cr200_parts_of_a_card/characteristics";
import { shuffle } from "../kernel/random";
import { creatureTypesOf, subtypeKind } from "./cr200_parts_of_a_card/typeline";
import { addMana, manaOfKind, removeMana, type ManaKind, type ManaRider } from "./mana/pool";
import { fromIR, increasedBy, parseCost, plus, reducedBy, reducedByMana, type ManaCost } from "./mana/cost";
import { canProduceFor } from "./cr600_spells_and_abilities/mana_host";
import { canPayCost, payCost } from "./cr600_spells_and_abilities/paying";
import { delayedTrigger, pendingTrigger } from "./cr600_spells_and_abilities/triggers";
import { MAY_CHOOSE_NEW_TARGETS } from "./cr700_additional_rules/faces";
import { event, EventKind, LEAVE_BATTLEFIELD_KINDS, type GameEvent } from "../kernel/events";
import { commanderIdentity } from "./zones";
import { flag, ir, list, num, strs } from "./ir_read";
import { QUOTED_ABILITIES } from "./quoted_abilities";
import { ATTACHED_CLAUSES, ATTACHED_CONDITIONS, ATTACHED_QUOTED } from "./attached_clauses";
import { functionsHere, standingConditionHolds } from "./static_effects";
import { monarch } from "./cr700_additional_rules/designations";

/** The dummy shapes the engine carries out; the parser can report their cards as read. */
export const IMPLEMENTED_DUMMIES: ReadonlySet<string> = new Set(["untap-during-others-untap-step", "may-choose-not-to-untap", "activation-cost-change", "begin-game-on-battlefield", "next-spell-rider", "mana-not-lost", "mana-spent-trigger", "mana-spent-rider", "mana-colour-limit", "protection-chosen-colour", "keyword-storm", "keyword-hideaway", "keyword-evolve", "keyword-fabricate", "keyword-annihilator", "keyword-aftermath", "keyword-eternalize", "keyword-embalm", "keyword-living-weapon", "keyword-dethrone", "keyword-harmonize", "keyword-splice", "keyword-encore", "keyword-myriad", "keyword-plot", "keyword-impending", "keyword-champion", "keyword-compleated", "create-emblem", "keyword-miracle", "keyword-devour", "keyword-backup", "keyword-sunburst", "keyword-training", "keyword-for-mirrodin", "keyword-graft", "keyword-partner-with", "keyword-recover", "max-one-blocker", "self-exile-instead-of-graveyard", "cast-only-during-declare-attackers", "can-be-your-commander", "attack-only-if-defender-controls", "must-be-blocked-if-able", "prepared", "keyword-gravestorm", "doesnt-untap-next-untap-step", "keyword-soulbond", "choose-discard-from-hand", "lure", "deck-construction-only", "becomes-creature-until-end-of-turn", "cast-only-restriction", "next-time-this-turn", "keyword-ripple", "extra-tokens-instead", "enters-with-counters", "others-enter-with-additional-counters", "spell-cost-increase", "self-shuffle-instead-of-graveyard", "legend-rule-off", "entering-doesnt-trigger", "described-entering-doesnt-trigger", "chosen-name-cant-be-cast", "chosen-name-cant-be-activated", "nonbasic-lands-are-type", "level-band", "level-band-pt", "players-cant-search-libraries", "library-searches-limited", "delayed-trigger-for-duration", "activate-as-though-haste", "draw-count-limit", "triggers-additional-time", "counter-placement-replacement", "graveyard-replacement", "would-die-instead", "spell-count-limit", "damage-cant-be-prevented", "mana-production-multiplied", "lace-colour", "prevent-all-damage", "damage-to-described-recipients", "copy-spell", "create-token-copy", "blocker-filter-restriction", "min-blockers", "block-additional-creatures", "max-attackers-blockers", "maximum-hand-size-change", "additional-land-plays", "mana-doesnt-empty", "prevent-damage-if-would-be-dealt", "gain-control", "becomes-creature-with-quoted-ability", "damage-redirect", "attack-as-though-no-defender", "pt-defined-by-count", "divided-damage", "escapes-with-counters", "attack-block-alone-restriction", "damage-to-each-of-n-targets", "attached-object-static", "coin-flip-replacement", "coin-flips-come-up-heads", "draw-more-instead", "draw-replacement", "discards-counted-cards", "action-amount-replacement", "stated-replacement-effect", "mill-more-instead", "boast-twice", "ability-limit-raised", "exhaust-again"]);

const DUMMY = ir("EffectKind.DUMMY") as number;
/**
 * Placeholder kinds that only add a benefit (Path of Ancestry's scry): while
 * unbuilt, the placeholder is skipped and the rest of its ability runs. The
 * parser's registry decides (mtgfish/parser/dummies.py); mirrored here.
 */
export const BONUS_DUMMIES: ReadonlySet<string> = new Set<string>(["mana-spent-trigger"]);

/**
 * Placeholder kinds that are drawbacks (enters tapped, upkeep costs, "sacrifice
 * it at end of turn"): switching their ability off makes the card stronger
 * than printed, so such cards are listed (`strongerThanPrinted`). The parser's
 * registry decides; mirrored here.
 */
export const DRAWBACK_DUMMIES: ReadonlySet<string> = new Set<string>([
  "mana-colour-limit",
  "keyword-champion",
  "keyword-compleated",
  "keyword-spree",
  "activate-only-if-you-created-a-token-this-turn",
]);

/** An unread-* or approximate placeholder carries its own flags in `keywords` (mtgfish/parser/dummies.py flags_of). */
const ownFlags = (rule: string): boolean => rule.startsWith("unread-") || rule === "approximate-trigger" || rule === "approximate-target";
function placeholderFlags(effect: Record<string, unknown>): Set<string> {
  const rule = String(effect.rule ?? "");
  const out = new Set<string>();
  if (ownFlags(rule)) {
    for (const k of list(effect.keywords as never) as unknown[]) if (k === "drawback" || k === "bonus" || k === "replacement") out.add(String(k));
  } else {
    if (BONUS_DUMMIES.has(rule)) out.add("bonus");
    if (DRAWBACK_DUMMIES.has(rule)) out.add("drawback");
  }
  return out;
}

/** The unbuilt placeholder kinds anywhere in an ability (effects, costs, granted abilities), bonus ones aside. */
/**
 * Kinds built for some wordings only: a placeholder of such a kind whose
 * wording isn't read keeps its ability inactive (as an unbuilt kind would).
 */
/**
 * The kinds built for some wordings only (F95): `engine/status/partial_kinds.json`
 * lists, per kind, every wording in the card pool and whether it is read;
 * the Python side's "working" count reads that file (partial_kinds.test.ts
 * keeps it in step with UNDERSTOOD).
 */
export function partialKinds(): string[] {
  return Object.keys(UNDERSTOOD).sort();
}

/** Whether a placeholder of this kind with these words is read (true for a fully built kind). */
export function understoodWording(rule: string, text: string): boolean {
  const check = UNDERSTOOD[rule];
  return check === undefined ? IMPLEMENTED_DUMMIES.has(rule) : IMPLEMENTED_DUMMIES.has(rule) && check({ $: "Effect", text } as unknown as Effect);
}

const UNDERSTOOD: Record<string, (effect: Effect) => boolean> = {
  // cr700_additional_rules/coins.ts: Krark's Thumb; Edgar, King of Figaro. Not "until both players' coins come up heads".
  "coin-flip-replacement": (e) => /^if you would flip a coin, instead flip two coins and ignore one\.$/i.test(String(e.text ?? "")),
  "coin-flips-come-up-heads": (e) => /^the first time you flip one or more coins each turn, those coins come up heads and you win those flips\.$/i.test(String(e.text ?? "")),
  "becomes-creature-until-end-of-turn": (e) => animationOf(String(e.text ?? "")) !== null,
  "becomes-creature-with-quoted-ability": (e) => quotedAnimationOf(String(e.text ?? "")) !== null,
  "cast-only-restriction": (e) => String(e.text ?? "") === CONDITION_READ || castRestrictionOf(String(e.text ?? "")) !== null,
  "next-time-this-turn": (e) => nextTimeShieldOf(String(e.text ?? "")) !== null,
  "extra-tokens-instead": (e) => extraTokensOf(String(e.text ?? "")) !== null,
  "action-amount-replacement": (e) => actionAmountTokensOf(String(e.text ?? "")) !== null || PROLIFERATES_TWICE.test(String(e.text ?? "")),
  "enters-with-counters": (e) => enteringCountersOf(String(e.text ?? "")) !== null,
  "escapes-with-counters": (e) => escapeCountersOf(String(e.text ?? "")) !== null,
  "others-enter-with-additional-counters": (e) => othersEnteringCountersOf(String(e.text ?? "")) !== null,
  "nonbasic-lands-are-type": (e) => bloodMoonTypeOf(String(e.text ?? "")) !== null,
  "prevent-all-damage": (e) => preventAllOf(String(e.text ?? "")) !== null,
  "prevent-damage-if-would-be-dealt": (e) => preventSomeOf(String(e.text ?? "")) !== null,
  "damage-redirect": (e) => damageRedirectOf(String(e.text ?? "")) !== null,
  "blocker-filter-restriction": (e) => blockerFilterOf(String(e.text ?? "")) !== null,
  "min-blockers": (e) => minBlockersOf(String(e.text ?? "")) !== null,
  "max-attackers-blockers": (e) => combatLimitOf(String(e.text ?? "")) !== null,
  "lace-colour": (e) => laceColourOf(String(e.text ?? "")) !== null,
  "pt-defined-by-count": (e) => ptCountOf(String(e.text ?? "")) !== null,
  "gain-control": (e) => gainControlOf(String(e.text ?? "")) !== null,
  "stated-replacement-effect": (e) => enterInsteadOf(String(e.text ?? "")) !== null,
  "discards-counted-cards": (e) => handSwapOf(String(e.text ?? "")) !== null,
  "draw-more-instead": (e) => drawRuleOf(String(e.text ?? "")) !== null,
  "draw-replacement": (e) => drawRuleOf(String(e.text ?? "")) !== null,
  "maximum-hand-size-change": (e) => handSizeOf(String(e.text ?? "")) !== null,
  "additional-land-plays": (e) => landPlaysOf(String(e.text ?? "")) !== null,
  "mana-doesnt-empty": (e) => manaKeptOf(String(e.text ?? "")) !== null,
  "copy-spell": (e) => copySpellOf(String(e.text ?? "")) !== null,
  "create-token-copy": (e) => tokenCopyOf(String(e.text ?? "")) !== null,
  "damage-to-described-recipients": (e) => describedDamageOf(String(e.text ?? "")) !== null,
  "divided-damage": (e) => dividedDamageOf(String(e.text ?? "")) !== null,
  "damage-to-each-of-n-targets": (e) => eachTargetDamageOf(String(e.text ?? "")) !== null,
  "attached-object-static": (e) => attachedStaticOf(String(e.text ?? "")) !== null,
  "spell-count-limit": (e) => spellLimitOf(String(e.text ?? "")) !== null,
  "damage-cant-be-prevented": (e) => unpreventableOf(String(e.text ?? "")) !== null,
  "mana-production-multiplied": (e) => manaMultiplierOf(String(e.text ?? "")) !== null,
  "graveyard-replacement": (e) => graveyardReplacementOf(String(e.text ?? "")) !== null,
  "mill-more-instead": (e) => millMoreOf(String(e.text ?? "")) !== null,
  "would-die-instead": (e) => wouldDieInsteadOf(String(e.text ?? "")) !== null,
  "counter-placement-replacement": (e) => counterReplacementOf(String(e.text ?? "")) !== null,
  "triggers-additional-time": (e) => additionalTimeOf(String(e.text ?? "")) !== null,
  "activate-as-though-haste": (e) => hasteForActivationOf(String(e.text ?? "")) !== null,
  "draw-count-limit": (e) => drawLimitOf(String(e.text ?? "")) !== null,
  "delayed-trigger-for-duration": (e) => tideOf(String(e.text ?? "")) !== null,
  "players-cant-search-libraries": (e) => searchBanOf(String(e.text ?? "")),
  "library-searches-limited": (e) => searchedTopOf(String(e.text ?? "")) !== null,
  "described-entering-doesnt-trigger": (e) => silenceOf(String(e.text ?? "")) !== null,
  "legend-rule-off": (e) => legendRuleOffOf(String(e.text ?? "")) !== null,
  "chosen-name-cant-be-cast": (e) => chosenNameCastOf(String(e.text ?? "")) !== null,
  "chosen-name-cant-be-activated": (e) => chosenNameActivateOf(String(e.text ?? "")) !== null,
  "spell-cost-increase": (e) => [perTargetIncreaseOf, targetTaxOf, statedTaxOf].some((read) => read(String(e.text ?? "")) !== null),
  "block-additional-creatures": (e) => blockAdditionalOf(String(e.text ?? "")) !== null,
  "attack-as-though-no-defender": (e) => attackDespiteDefenderOf(String(e.text ?? "")) !== null,
  "attack-block-alone-restriction": (e) => aloneRestrictionOf(String(e.text ?? "")) !== null,
};

// -- stated-replacement-effect: "If this would enter, [pay] instead" ----------------------

type EnterInstead = { kind: "discardLand" } | { kind: "sacrifice"; count: number; untapped: boolean; subtype: string };
const enterInsteadOf = (text: string): EnterInstead | null => {
  const t = text.trim().replace(/\.$/, "");
  const tail = /^If this (land|artifact) would enter, (.+?) instead\. If you do, put this \1 onto the battlefield\. If you don't, put it into its owner's graveyard$/.exec(t);
  if (tail === null) return null;
  const cost = tail[2]!;
  if (cost === "you may discard a land card") return { kind: "discardLand" };
  const m = /^sacrifice (an?|two) (untapped )?(lands|Plains|Island|Swamp|Mountain|Forest)$/.exec(cost);
  if (m === null) return null;
  const count = m[1] === "two" ? 2 : 1;
  if ((count === 2) !== (m[3] === "lands")) return null;
  return { kind: "sacrifice", count, untapped: m[2] !== undefined, subtype: m[3] === "lands" ? "" : m[3]! };
};
const ENTER_INSTEAD: ReadonlySet<string> = new Set(["stated-replacement-effect"]);

/**
 * Mox Diamond ("If this artifact would enter, you may discard a land card
 * instead. If you do, put this artifact onto the battlefield. If you don't,
 * put it into its owner's graveyard."), Lotus Vale, Scorched Ruins, Heart of
 * Yavimaya and the other Ice Age lands ("sacrifice [two untapped lands /
 * a Forest / an untapped Mountain] instead"). CR 614.1a, 614.12: the
 * replacement is the card's own, applied as it would enter from any zone.
 * Returns where it goes instead: the battlefield if the cost was paid, the
 * graveyard if not; null when the card has no such text.
 * A "may" is the controller's (the default discards a land card when one is
 * in hand); a sacrifice without "may" is made if possible (CR 101.3).
 */
export function enterInstead(game: Game, obj: GameObject, controller: PlayerId): Zone | null {
  if (obj.card === null) return null;
  let rule: EnterInstead | null = null;
  for (const d of dummiesOf(game, obj, ENTER_INSTEAD)) rule = rule ?? enterInsteadOf(String(d.text ?? ""));
  if (rule === null) return null;
  if (rule.kind === "discardLand") {
    const lands = player(game, controller).hand.map((id) => game.objects.get(id)).filter((o): o is GameObject => o !== undefined && o.id !== obj.id && hasType(characteristicsOf(game, o), CardType.LAND));
    if (lands.length === 0) return Zone.GRAVEYARD;
    discardCard(game, lands[lands.length - 1]!, { source: obj.id });
    return Zone.BATTLEFIELD;
  }
  const { count, untapped, subtype } = rule;
  const fit = permanents(game, controller).filter((p) => {
    const c = characteristicsOf(game, p);
    return p.id !== obj.id && hasType(c, CardType.LAND) && (!untapped || !p.tapped) && (subtype === "" || hasSubtype(c, subtype));
  });
  if (fit.length < count) return Zone.GRAVEYARD;
  // Tapped ones first: they can't make mana this turn anyway.
  const chosen = [...fit].sort((a, b) => Number(b.tapped) - Number(a.tapped) || a.id - b.id).slice(0, count);
  for (const p of chosen) sacrifice(game, p, { source: obj.id });
  return Zone.BATTLEFIELD;
}

// -- discards-counted-cards ----------------------------------------------------------------

const handSwapOf = (text: string): "greatest" | "minusOne" | null => {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  if (t === "each player discards their hand, then draws cards equal to the greatest number of cards a player discarded this way") return "greatest";
  if (t === "each player discards all the cards in their hand, then draws that many cards minus one") return "minusOne";
  return null;
};

/**
 * Windfall, Whispering Madness ("Each player discards their hand, then draws
 * cards equal to the greatest number of cards a player discarded this way"),
 * Dark Deal ("... then draws that many cards minus one"). CR 101.4: the
 * players discard at the same time, then draw in APNAP order. CR 701.9a:
 * "this way" counts the cards actually discarded.
 */
const HAND_SWAP: ReadonlySet<string> = new Set(["discards-counted-cards"]);

function discardHandsThenDraw(game: Game, source: ObjectId, mode: "greatest" | "minusOne"): boolean {
  const order = apnapOrder(game);
  const counts = new Map<PlayerId, number>();
  for (const pid of order) {
    let n = 0;
    for (const id of [...player(game, pid).hand]) {
      const obj = game.objects.get(id);
      if (obj === undefined) continue;
      discardCard(game, obj, { source });
      n += 1;
    }
    counts.set(pid, n);
  }
  const greatest = Math.max(0, ...counts.values());
  for (const pid of order) drawCards(game, pid, mode === "greatest" ? greatest : Math.max(0, (counts.get(pid) ?? 0) - 1));
  return true;
}

// -- draw-more-instead, draw-replacement (CR 121.6, 614.11) --------------------------------

type DrawRule = {
  who: "you" | "opponents";
  when: "always" | "emptyHand" | "emptyLibrary" | "notFirstInDrawStep";
  result: "drawTwo" | "win" | "skip" | "drawTwoLoseOne" | "skipAndYouDraw";
};
const DRAW_WHEN: [string, DrawRule["when"]][] = [
  ["", "always"],
  [" while you have no cards in hand", "emptyHand"],
  [" while your library has no cards in it", "emptyLibrary"],
  [" except the first one you draw in each of your draw steps", "notFirstInDrawStep"],
  [" except the first one they draw in each of their draw steps", "notFirstInDrawStep"],
];
const DRAW_RESULT: [string, DrawRule["result"]][] = [
  [", draw two cards instead", "drawTwo"],
  [", you win the game instead", "win"],
  [", skip that draw instead", "skip"],
  [", instead you draw two cards and you lose 1 life", "drawTwoLoseOne"],
  [", instead that player skips that draw and you draw a card", "skipAndYouDraw"],
];
/** The wordings read; any other text of these kinds is refused (the ability stays off). */
const drawRuleOf = (text: string): DrawRule | null => {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  for (const who of ["you", "an opponent"] as const) {
    for (const [w, when] of DRAW_WHEN) {
      if ((who === "you") === w.includes("they draw")) continue;
      for (const [r, result] of DRAW_RESULT) {
        if ((result === "skipAndYouDraw") !== (who === "an opponent")) continue;
        if (t === `if ${who} would draw a card${w}${r}`) return { who: who === "you" ? "you" : "opponents", when, result };
      }
    }
  }
  return null;
};
const DRAW_KINDS: ReadonlySet<string> = new Set(["draw-more-instead", "draw-replacement"]);

/** An agent may choose which draw replacement applies first (CR 616.1); else the first on the battlefield. */
export interface DrawReplacementOrderer {
  orderDrawReplacements?(game: Game, playerId: PlayerId, sources: ObjectId[]): ObjectId | null;
}

/** CR 504.1: would the next card this player draws be the first one in their own draw step? */
function nextDrawIsFirstInDrawStep(game: Game, playerId: PlayerId): boolean {
  if (game.step !== Step.DRAW || game.activePlayer !== playerId) return false;
  const start = game.turnHistory.get(drawStepStartKey(playerId));
  const drawn = game.turnHistory.get(turnHistoryCountKey(EventKind.DREW_CARD, playerId)) ?? 0;
  return start !== undefined && drawn === start;
}

/**
 * CR 121.6, 614.11: replace one card draw. Alhammarret's Archive, Teferi's
 * Ageless Insight, Mr. Spock, Phial of Galadriel ("draw two cards instead"),
 * Laboratory Maniac / Jace ("you win the game instead"), Living Conundrum
 * ("skip that draw instead"), Blood Scrivener, Notion Thief. CR 121.6a: these
 * apply even with an empty library. CR 614.5: one effect replaces a given
 * draw once; the draws it makes can be replaced by the others (two Archives:
 * four cards). With several, the first on the battlefield applies first
 * (CR 616.1 lets the affected player choose; no agent hook yet).
 * Returns null when nothing replaces the draw; else whether to stop drawing.
 */
export function replaceDraw(game: Game, playerId: PlayerId, applied: ReadonlySet<string>): { cards: GameObject[]; stop: boolean } | null {
  const p0 = player(game, playerId);
  const candidates: { p: GameObject; key: string; rule: DrawRule }[] = [];
  for (const p of permanents(game)) {
    let i = 0;
    for (const d of dummiesOf(game, p, DRAW_KINDS)) {
      const key = `${p.id}:${i++}`;
      if (applied.has(key)) continue;
      const rule = drawRuleOf(String(d.text ?? ""));
      if (rule === null) continue;
      if ((rule.who === "you") !== (p.controller === playerId)) continue;
      if (rule.when === "emptyHand" && p0.hand.length > 0) continue;
      if (rule.when === "emptyLibrary" && p0.library.length > 0) continue;
      if (rule.when === "notFirstInDrawStep" && nextDrawIsFirstInDrawStep(game, playerId)) continue;
      candidates.push({ p, key, rule });
    }
  }
  if (candidates.length === 0) return null;
  // CR 616.1: the player who would draw chooses which applies first.
  let chosen = candidates[0]!;
  const agent = agentFor(game, playerId) as DrawReplacementOrderer | null | undefined;
  if (candidates.length > 1 && agent && typeof agent.orderDrawReplacements === "function") {
    const picked = agent.orderDrawReplacements(game, playerId, candidates.map((c) => c.p.id));
    const found = candidates.find((c) => c.p.id === picked);
    if (found !== undefined) chosen = found;
  }
  const { p, key, rule } = chosen;
  const next = new Set(applied).add(key);
  logRecord(game, `draw replaced by ${p.id}: ${rule.result}`, { player: playerId });
  switch (rule.result) {
    case "skip":
      return { cards: [], stop: false };
    case "win":
      playerWins(game, playerId);
      return { cards: [], stop: true };
    case "skipAndYouDraw":
      drawSingle(game, p.controller, next); // another player's draw: not this draw's cards
      return { cards: [], stop: false };
    case "drawTwo":
    case "drawTwoLoseOne": {
      const first = drawSingle(game, playerId, next);
      const second = first.stop ? { cards: [], stop: true } : drawSingle(game, playerId, next);
      if (rule.result === "drawTwoLoseOne") loseLife(game, playerId, 1, { source: p.id });
      return { cards: [...first.cards, ...second.cards], stop: second.stop };
    }
  }
  return null;
}

// -- maximum-hand-size-change, additional-land-plays, mana-doesnt-empty --------------------

const handSizeOf = (text: string): { who: "you" | "opponents"; set?: number; delta?: number } | null => {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  let m = /^your maximum hand size is (\w+)$/.exec(t);
  if (m !== null && NUMBER_WORDS[m[1]!] !== undefined) return { who: "you", set: NUMBER_WORDS[m[1]!] };
  m = /^(your|each opponent's) maximum hand size is (increased|reduced) by (\w+)$/.exec(t);
  if (m !== null && NUMBER_WORDS[m[3]!] !== undefined) return { who: m[1] === "your" ? "you" : "opponents", delta: (m[2] === "increased" ? 1 : -1) * NUMBER_WORDS[m[3]!]! };
  return null;
};
const NUMBER_WORDS: Record<string, number> = { zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, thirteen: 13, fifteen: 15, twenty: 20 };

/**
 * CR 402.2: "Each player has a maximum hand size, which is normally seven
 * cards"; CR 514.1 discards down to it. Null Profusion, Necrodominance ("Your
 * maximum hand size is N"), Minamo Scrollkeeper, the Misers and Thought Eaters
 * ("... increased / reduced by N"). They change a game rule, so they apply in
 * timestamp order (CR 613.11): a later "is two" overrides an earlier "+1".
 */
export function maximumHandSize(game: Game, playerId: PlayerId, base: number): number {
  let size = base;
  for (const p of [...permanents(game)].sort((x, y) => Number(x.timestamp) - Number(y.timestamp))) {
    for (const d of dummiesOf(game, p, HAND_SIZE)) {
      const rule = handSizeOf(String(d.text ?? ""));
      if (rule === null) continue;
      const applies = rule.who === "you" ? p.controller === playerId : p.controller !== playerId;
      if (!applies) continue;
      size = rule.set ?? size + (rule.delta ?? 0);
    }
  }
  return Math.max(0, size);
}
const HAND_SIZE: ReadonlySet<string> = new Set(["maximum-hand-size-change"]);

const landPlaysOf = (text: string): { each: number } | { thisTurn: number } | null => {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  if (/^each player may play an additional land (on|during) each of their turns$/.test(t)) return { each: 1 };
  const m = /^you may play up to (\w+) additional lands? this turn$/.exec(t);
  if (m !== null && NUMBER_WORDS[m[1]!] !== undefined) return { thisTurn: NUMBER_WORDS[m[1]!]! };
  return null;
};

/** Ghirapur Orrery, Storm Cauldron: "Each player may play an additional land on each of their turns" (CR 305.2). */
export function additionalLandPlays(game: Game, playerId: PlayerId): number {
  void playerId;
  let n = 0;
  for (const p of permanents(game)) {
    for (const d of dummiesOf(game, p, LAND_PLAYS)) {
      const rule = landPlaysOf(String(d.text ?? ""));
      if (rule !== null && "each" in rule) n += rule.each;
    }
  }
  return n;
}
const LAND_PLAYS: ReadonlySet<string> = new Set(["additional-land-plays"]);

const KEEP_MANA_KEY = "placeholder|mana-doesnt-empty|";
const manaKeptOf = (text: string): { colours: number; thisTurn: boolean; everyone: boolean } | null => {
  const m = /^(until end of turn, )?(you|players) don't lose unspent ((white|blue|black|red|green) )?mana as steps and phases end\.?$/i.exec(text.trim());
  if (m === null) return null;
  return { colours: m[4] === undefined ? -1 : ANIMATION_COLOURS[m[4].toLowerCase()]!, thisTurn: m[1] !== undefined, everyone: m[2]!.toLowerCase() === "players" };
};

/**
 * Upwelling ("Players don't lose unspent mana as steps and phases end."),
 * Ashling, Fangorn (one colour), The Last Agni Kai (until end of turn, as it
 * resolves). CR 500.5: unused mana empties as each step and phase ends;
 * these say it doesn't. The colours kept for this player (-1: all mana).
 */
export function manaKeptAtStepEnd(game: Game, playerId: PlayerId): number {
  let mask = game.turnHistory.get(KEEP_MANA_KEY + playerId) ?? 0;
  for (const p of permanents(game)) {
    for (const d of dummiesOf(game, p, KEEP_MANA)) {
      const rule = manaKeptOf(String(d.text ?? ""));
      if (rule === null || rule.thisTurn) continue;
      if (!rule.everyone && p.controller !== playerId) continue;
      mask = rule.colours === -1 ? -1 : mask === -1 ? -1 : mask | rule.colours;
    }
  }
  return mask;
}
const KEEP_MANA: ReadonlySet<string> = new Set(["mana-doesnt-empty"]);

// -- spell-count-limit, damage-cant-be-prevented, mana-production-multiplied ----------------

const spellLimitOf = (text: string): { you: boolean } | null => {
  const m = /^(each player|you) can't cast more than one spell each turn\.?$/i.exec(text.trim());
  return m === null ? null : { you: m[1]!.toLowerCase() === "you" };
};

/** Arcane Laboratory ("Each player can't cast more than one spell each turn."), Colfenor's Plans ("You can't ..."). CR 101.2, 601.3. */
export function spellLimitReached(game: Game, caster: PlayerId): boolean {
  if ((game.turnHistory.get(turnHistoryCountKey(EventKind.CAST_SPELL, caster)) ?? 0) < 1) return false;
  return permanents(game).some((p) =>
    dummiesOf(game, p, SPELL_LIMIT).some((d) => {
      const rule = spellLimitOf(String(d.text ?? ""));
      return rule !== null && (!rule.you || p.controller === caster);
    }),
  );
}
const SPELL_LIMIT: ReadonlySet<string> = new Set(["spell-count-limit"]);

const UNPREVENTABLE_KEY = "placeholder|damage-cant-be-prevented";
type UnpreventableRule = { combatOnly: boolean; who: "any" | "this" | "yours" };
const unpreventableOf = (text: string): UnpreventableRule | "this turn" | null => {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  if (t === "damage can't be prevented") return { combatOnly: false, who: "any" };
  if (t === "damage can't be prevented this turn") return "this turn";
  if (t === "combat damage can't be prevented") return { combatOnly: true, who: "any" };
  if (t === "damage that would be dealt by this creature can't be prevented") return { combatOnly: false, who: "this" };
  if (t === "combat damage that would be dealt by creatures you control can't be prevented") return { combatOnly: true, who: "yours" };
  return null;
};

/**
 * CR 615.12: "Some effects state that damage 'can't be prevented.' If
 * unpreventable damage would be dealt, any applicable prevention effects are
 * still applied to it. Those effects won't prevent any damage". Everlasting
 * Torment, Leyline of Punishment, Excruciator, Questing Beast, Flaring Pain
 * ("this turn", taken as the spell resolves).
 */
export function damageUnpreventable(game: Game, source: ObjectId, combat: boolean): boolean {
  if ((game.turnHistory.get(UNPREVENTABLE_KEY) ?? 0) > 0) return true;
  const src = game.objects.get(source);
  // "The damage can't be prevented" (Combust), of this spell's damage.
  if (src !== undefined && prohibited(game, Act.PREVENT_DAMAGE, { obj: src }) !== null) return true;
  return permanents(game).some((p) =>
    dummiesOf(game, p, UNPREVENTABLE).some((d) => {
      const rule = unpreventableOf(String(d.text ?? ""));
      if (rule === null || rule === "this turn") return false;
      if (rule.combatOnly && !combat) return false;
      if (rule.who === "this") return source === p.id;
      if (rule.who === "yours") return src !== undefined && src.controller === p.controller && hasType(characteristicsOf(game, src), CardType.CREATURE);
      return true;
    }),
  );
}
const UNPREVENTABLE: ReadonlySet<string> = new Set(["damage-cant-be-prevented"]);

const manaMultiplierOf = (text: string): { factor: number; basicOnly: boolean } | null => {
  const m = /^if you tap an? (permanent|basic land) for mana, it produces (twice|three times) as much of that mana instead\.?$/i.exec(text.trim());
  return m === null ? null : { factor: m[2]!.toLowerCase() === "twice" ? 2 : 3, basicOnly: m[1]!.toLowerCase() === "basic land" };
};

/**
 * Mana Reflection, Nyxbloom Ancient ("If you tap a permanent for mana, it
 * produces twice / three times as much of that mana instead."): CR 106.12b
 * (a replacement on mana produced by tapping). Several multiply together.
 */
export function manaProductionFactor(game: Game, controller: PlayerId, tapped: GameObject): number {
  let factor = 1;
  const basic = (characteristicsOf(game, tapped).typeLine.supertypes & ir("Supertype.BASIC")) !== 0 && hasType(characteristicsOf(game, tapped), CardType.LAND);
  for (const p of permanents(game, controller)) {
    for (const d of dummiesOf(game, p, MANA_MULTIPLIED)) {
      const rule = manaMultiplierOf(String(d.text ?? ""));
      if (rule !== null && (!rule.basicOnly || basic)) factor *= rule.factor;
    }
  }
  return factor;
}
const MANA_MULTIPLIED: ReadonlySet<string> = new Set(["mana-production-multiplied"]);

// -- graveyard-replacement, would-die-instead ----------------------------------------------

export interface GraveyardRedirect {
  readonly zone: Zone;
  readonly toTop: boolean;
  readonly counter: [string, number] | null;
  /** "..., instead exile it *and you gain 2 life*": what else is done, by whose ability. */
  readonly also?: { readonly giver: GameObject; readonly effects: readonly Effect[] };
}
type RedirectRule = { applies: (game: Game, giver: GameObject, obj: GameObject) => boolean; to: GraveyardRedirect };

const COUNTER_WORDS: Record<string, number> = { a: 1, an: 1, one: 1, two: 2, three: 3 };

/**
 * Rest in Peace, Leyline of the Void, Dauthi Voidwalker, Forbidden Crypt,
 * Dryad Militant: "If a [card or token / card / permanent / instant or
 * sorcery card] would be put into [your / an opponent's / a] graveyard
 * [from anywhere], exile it instead [with a void counter on it]."
 */
export function graveyardReplacementOf(text: string): RedirectRule | null {
  const exile = { zone: Zone.EXILE, toTop: false, counter: null };
  const said = text.trim().replace(/\.$/, "").toLowerCase();
  // While the turn lasts (`exileThisTurn`), not while it is somewhere.
  if (THIS_TURN_EXILED.test(said)) return { to: exile, applies: () => false };
  const card = (obj: GameObject): boolean => obj.kind !== ObjectKind.TOKEN && obj.card !== null;
  if (said === "if a card you didn't control would be put into an opponent's graveyard from anywhere, exile it instead")
    return { to: exile, applies: (_g, giver, obj) => card(obj) && obj.owner !== giver.controller && !((obj.zone === Zone.BATTLEFIELD || obj.zone === Zone.STACK) && obj.controller === giver.controller) };
  if (said === "if a nontoken creature an opponent owns would die or a creature card not on the battlefield would be put into an opponent's graveyard, exile that card instead")
    return { to: exile, applies: (game, giver, obj) => card(obj) && obj.owner !== giver.controller && hasType(characteristicsOf(game, obj), CardType.CREATURE) };
  if (said === "if a black or red permanent, spell, or card not on the battlefield would be put into a graveyard, exile it instead")
    return { to: exile, applies: (game, _giver, obj) => (characteristicsOf(game, obj).colors & (ir("Color.BLACK") | ir("Color.RED"))) !== 0 };
  const m = /^if an? (card or token|card|permanent|instant or sorcery card) would be put into (your|an opponent's|a) graveyard(?: from anywhere)?, (?:instead )?exile (?:it|that card)(?: instead)?(?: with (an?|two|three) (\w+) counters? on it)?\.?$/i.exec(text.trim());
  if (m === null) return null;
  const what = m[1]!.toLowerCase();
  const whose = m[2]!.toLowerCase();
  const counter: [string, number] | null = m[4] !== undefined ? [m[4].toLowerCase(), COUNTER_WORDS[m[3]!.toLowerCase()] ?? 1] : null;
  return {
    to: { zone: Zone.EXILE, toTop: false, counter },
    applies: (game, giver, obj) => {
      if (whose === "your" && obj.owner !== giver.controller) return false;
      if (whose === "an opponent's" && obj.owner === giver.controller) return false;
      const token = obj.kind === ObjectKind.TOKEN;
      if (what === "card" && (token || obj.card === null)) return false;
      if (what === "permanent" && obj.zone !== Zone.BATTLEFIELD) return false;
      if (what === "instant or sorcery card") {
        if (token) return false;
        if ((characteristicsOf(game, obj).typeLine.types & (CardType.INSTANT | CardType.SORCERY)) === 0) return false;
      }
      return true;
    },
  };
}

/**
 * "If [this creature / a creature an opponent controls / another creature /
 * a nontoken creature / a [Type] you control] would die, [exile it / put it
 * on top / the bottom of its owner's library] instead [with N K counters]."
 * (Corpseweaver Prodigy, Gloomshrieker, Void Maw, Draugr Necromancer,
 * Darigaaz Reincarnated, Gravebane Zombie). CR 700.4: dies = put into a
 * graveyard from the battlefield (a creature).
 */
export function wouldDieInsteadOf(text: string): RedirectRule | null {
  // Frostwielder, Kumano, Master Yamabushi (this), Kumano's Blessing (the creature it enchants).
  const by = /^if a creature dealt damage by (this|this creature|enchanted creature) this turn would die, exile it instead\.?$/i.exec(text.trim());
  if (by !== null)
    return {
      to: { zone: Zone.EXILE, toTop: false, counter: null },
      applies: (game, giver, obj) => obj.zone === Zone.BATTLEFIELD && hasType(characteristicsOf(game, obj), CardType.CREATURE) && dealtDamageTo(game, by[1]!.toLowerCase().startsWith("this") ? giver.id : giver.attachedTo, obj),
    };
  const m = /^if (this creature|this|a creature an opponent controls|a nontoken creature an opponent controls|another creature|a nontoken creature|a creature|an? ([A-Z][a-z]+) you control) would die, (?:instead )?(exile (?:it|that card)|put it on (top|the bottom) of its owner's library)(?: instead)?(?: with (an?|two|three) (\w+) counters? on it)?(?: instead)?\.?$/.exec(text.trim().replace(/^If/, "if"));
  if (m === null) return null;
  const who = m[1]!;
  const library = m[3]!.startsWith("put");
  const counter: [string, number] | null = m[6] !== undefined ? [m[6].toLowerCase(), COUNTER_WORDS[m[5]!.toLowerCase()] ?? 1] : null;
  return {
    to: { zone: library ? Zone.LIBRARY : Zone.EXILE, toTop: m[4] === "top", counter },
    applies: (game, giver, obj) => {
      if (obj.zone !== Zone.BATTLEFIELD || !hasType(characteristicsOf(game, obj), CardType.CREATURE)) return false;
      if (who === "this creature" || who === "this") return obj.id === giver.id;
      if (who === "another creature") return obj.id !== giver.id;
      if (who.includes("an opponent controls") && obj.controller === giver.controller) return false;
      if (who.includes("nontoken") && obj.kind === ObjectKind.TOKEN) return false;
      if (m[2] !== undefined) return obj.controller === giver.controller && hasSubtype(characteristicsOf(game, obj), m[2]);
      return true;
    },
  };
}

/**
 * CR 614.1a, 614.6: where a card or token about to be put into a graveyard
 * goes instead, by the first such replacement (its own first, then by object
 * id; CR 616.1 lets the affected object's controller choose).
 */
export function graveyardRedirect(game: Game, obj: GameObject): GraveyardRedirect | null {
  if (obj.kind !== ObjectKind.TOKEN && obj.card !== null && (game.turnHistory.get(EXILED_THIS_TURN + obj.owner) ?? 0) > 0) return { zone: Zone.EXILE, toTop: false, counter: null };
  const givers = [...permanents(game)].sort((a, b) => (a.id === obj.id ? -1 : b.id === obj.id ? 1 : a.id - b.id));
  for (const giver of givers) {
    for (const d of dummiesOf(game, giver, GRAVEYARD_REPLACEMENT)) {
      const text = String(d.text ?? "");
      const rule = d.rule === "would-die-instead" ? wouldDieInsteadOf(text) : graveyardReplacementOf(text);
      if (rule !== null && rule.applies(game, giver, obj)) return list(d.children).length > 0 ? { ...rule.to, also: { giver, effects: list(d.children) } } : rule.to;
    }
  }
  return null;
}
const GRAVEYARD_REPLACEMENT: ReadonlySet<string> = new Set(["graveyard-replacement", "would-die-instead"]);

/** Yawgmoth's Will: "If a card would be put into your graveyard from anywhere this turn, exile that card instead." */
const THIS_TURN_EXILED = /^if a card would be put into your graveyard from anywhere this turn, exile (?:that card|it) instead$/;
const EXILED_THIS_TURN = "placeholder|graveyard-replacement|";
const thisTurnExiled = (d: Effect): boolean => THIS_TURN_EXILED.test(String(d.text ?? "").trim().replace(/\.$/, "").toLowerCase());

// -- mill-more-instead --------------------------------------------------------------------

const millMoreOf = (text: string): ((n: number) => number) | null => {
  const m = /^if an opponent would mill one or more cards, they mill (?:(twice that many cards)|that many cards plus (one|two|three|four|five)) instead\.?$/i.exec(text.trim());
  if (m === null) return null;
  const more = ["one", "two", "three", "four", "five"].indexOf(String(m[2]).toLowerCase()) + 1;
  return m[1] !== undefined ? (n) => 2 * n : (n) => n + more;
};

/** CR 614.1a: how many cards that player mills (Bruvac the Grandiloquent, The Water Crystal). */
export function cardsMilled(game: Game, playerId: PlayerId, count: number): number {
  let n = count;
  if (n <= 0) return n;
  const changes = permanents(game).filter((p) => p.controller !== playerId).flatMap((p) => dummiesOf(game, p, MILL_MORE).map((d) => millMoreOf(String(d.text ?? ""))));
  // CR 616.1: that player chooses the order; the additions first would mill them more.
  for (const change of changes.filter((c) => c !== null && c(0) === 0)) n = change!(n);
  for (const change of changes.filter((c) => c !== null && c(0) !== 0)) n = change!(n);
  return n;
}
const MILL_MORE: ReadonlySet<string> = new Set(["mill-more-instead"]);

// -- triggers-additional-time -------------------------------------------------------------

type CausePredicate = (game: Game, e: { kind: number; objectId: ObjectId; player: PlayerId }, doublerController: PlayerId) => boolean;

/**
 * "If [an event] causes a triggered ability of a permanent you control to
 * trigger, that ability triggers an additional time." (Isshin, Veyran, Krang,
 * Dr. Beverly Crusher, Panoptic Projektor): the event it names, or null.
 */
export function additionalTimeOf(text: string): CausePredicate | null {
  const m = /^if (.+?) causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time\.?$/i.exec(text.trim());
  if (m === null) return null;
  const cause = m[1]!.toLowerCase();
  // F104: "whenever you attack" (ATTACKERS_DECLARED, at least one attacker) is caused by creatures attacking too.
  if (cause === "a creature attacking") return (_g, e) => e.kind === EventKind.ATTACKS || (e.kind === EventKind.ATTACKERS_DECLARED && (e as { amount?: number }).amount! > 0);
  if (cause === "a player drawing a card") return (_g, e) => e.kind === EventKind.DREW_CARD;
  if (cause === "you gaining life") return (_g, e, you) => e.kind === EventKind.LIFE_GAINED && e.player === you;
  if (cause === "turning a face-down permanent face up") return (_g, e) => e.kind === EventKind.TURNED_FACE_UP;
  if (cause === "you casting or copying an instant or sorcery spell") {
    return (g, e, you) => {
      if (e.kind !== EventKind.CAST_SPELL || e.player !== you) return false;
      const spell = g.objects.get(e.objectId);
      return spell !== undefined && (characteristicsOf(g, spell).typeLine.types & (CardType.INSTANT | CardType.SORCERY)) !== 0;
    };
  }
  return null;
}

/**
 * CR 603.2d: "determine how many times it should trigger, then that ability
 * triggers that many times." How many more times this permanent's ability
 * triggers for this event: one per such permanent its controller controls.
 */
export function additionalTriggers(game: Game, obj: GameObject, e: { kind: number; objectId: ObjectId; player: PlayerId }): number {
  if (obj.zone !== Zone.BATTLEFIELD) return 0;
  let n = 0;
  for (const doubler of permanents(game, obj.controller)) {
    for (const d of dummiesOf(game, doubler, ADDITIONAL_TIME)) {
      const cause = additionalTimeOf(String(d.text ?? ""));
      if (cause !== null && cause(game, e, doubler.controller)) n += 1;
    }
  }
  return n;
}
const ADDITIONAL_TIME: ReadonlySet<string> = new Set(["triggers-additional-time"]);

// -- activate-as-though-haste, draw-count-limit -------------------------------------------

const hasteForActivationOf = (text: string): { other: boolean } | null => {
  const m = /^you may activate abilities of (other )?creatures you control as though those creatures had haste\.?$/i.exec(text.trim());
  return m === null ? null : { other: m[1] !== undefined };
};

/** Shang-Chi, Dynaheir: "You may activate abilities of [other] creatures you control as though those creatures had haste." (CR 302.6, 702.10b) */
export function activatesAsThoughHaste(game: Game, obj: GameObject): boolean {
  return permanents(game, obj.controller).some((giver) =>
    dummiesOf(game, giver, HASTE_FOR_ACTIVATION).some((d) => {
      const rule = hasteForActivationOf(String(d.text ?? ""));
      return rule !== null && !(rule.other && giver.id === obj.id);
    }),
  );
}
const HASTE_FOR_ACTIVATION: ReadonlySet<string> = new Set(["activate-as-though-haste"]);

const drawLimitOf = (text: string): { opponentsOnly: boolean } | null => {
  const m = /^each (player|opponent) can't draw more than one card each turn\.?$/i.exec(text.trim());
  return m === null ? null : { opponentsOnly: m[1]!.toLowerCase() === "opponent" };
};

/**
 * Spirit of the Labyrinth ("Each player can't draw more than one card each
 * turn."), Leovold ("Each opponent ..."). CR 101.2: the "can't" wins; a draw
 * past the first this turn doesn't happen (and isn't an attempt to draw from
 * an empty library).
 */
export function drawLimitedToOne(game: Game, playerId: PlayerId): boolean {
  return permanents(game).some((p) =>
    dummiesOf(game, p, DRAW_LIMIT).some((d) => {
      const rule = drawLimitOf(String(d.text ?? ""));
      return rule !== null && (!rule.opponentsOnly || p.controller !== playerId);
    }),
  );
}
const DRAW_LIMIT: ReadonlySet<string> = new Set(["draw-count-limit"]);

// -- players-cant-search-libraries --------------------------------------------------------

const SEARCH_BAN_KEY = "placeholder|players-cant-search-libraries";

/**
 * "Players can't search libraries." (Mindlock Orb, while it is on the
 * battlefield) and "Players can't search libraries this turn." (Shadow of
 * Doubt, recorded in this turn's tally as it resolves). CR 101.2: when an
 * effect says something can't happen, it can't; CR 101.3: the impossible
 * part of an instruction is ignored, so the search finds nothing and the
 * rest of the effect (a shuffle) still happens.
 */
export function searchingForbidden(game: Game): boolean {
  if ((game.turnHistory.get(SEARCH_BAN_KEY) ?? 0) > 0) return true;
  return permanents(game).some((p) => dummiesOf(game, p, SEARCH_BAN).some((d) => /^players can't search libraries\.?$/i.test(String(d.text ?? "").trim())));
}
const SEARCH_BAN: ReadonlySet<string> = new Set(["players-cant-search-libraries"]);
/** As an instant or sorcery resolves: Shadow of Doubt's "this turn" (a static on the spell) takes effect. */
export function spellStaticsAsItResolves(game: Game, spell: GameObject): void {
  // Windfall, Dark Deal: the parser gives their one instruction as a static line (rules.md).
  for (const d of staticDummiesOf(game, spell, HAND_SWAP)) {
    const mode = handSwapOf(String(d.text ?? ""));
    if (mode !== null) discardHandsThenDraw(game, spell.id, mode);
  }
  // Summer Bloom: "You may play up to three additional lands this turn." (CR 305.2)
  for (const d of staticDummiesOf(game, spell, LAND_PLAYS)) {
    const rule = landPlaysOf(String(d.text ?? ""));
    if (rule !== null && "thisTurn" in rule) player(game, spell.controller).maxLands += rule.thisTurn;
  }
  // The Last Agni Kai: "Until end of turn, you don't lose unspent red mana ..."
  for (const d of staticDummiesOf(game, spell, KEEP_MANA)) {
    const rule = manaKeptOf(String(d.text ?? ""));
    if (rule === null || !rule.thisTurn) continue;
    const key = KEEP_MANA_KEY + spell.controller;
    const now = game.turnHistory.get(key) ?? 0;
    game.turnHistory.set(key, rule.colours === -1 || now === -1 ? -1 : now | rule.colours);
  }
  // Divine Light, Safe Passage, Endure: "prevent all damage ... this turn" (CR 615).
  for (const d of staticDummiesOf(game, spell, PREVENT_ALL)) {
    const read = preventAllOf(String(d.text ?? ""));
    if (read === null || !read.thisTurn) continue;
    const built = replacementFromEffect(read.effect as unknown as Effect, { source: spell.id, controller: spell.controller, duration: Duration.END_OF_TURN, createdTurn: game.turn });
    if (built !== null) {
      built.amount = -1;
      registerReplacementEffect(game, built);
    }
  }
  // Dread Charge: "... can't be blocked this turn except by ..." (CR 509.1b, 611.2b).
  for (const d of staticDummiesOf(game, spell, BLOCKER_FILTER)) {
    const read = blockerFilterOf(String(d.text ?? ""));
    if (read === null || !read.thisTurn) continue;
    registerStanding(game, {
      $: "Restriction", act: Act.BE_BLOCKED, subject: read.subject as unknown as ObjectFilter, counterpart: read.counterpart as unknown as ObjectFilter,
      source: spell.id, controller: spell.controller, text: String(d.text ?? ""), duration: Duration.END_OF_TURN, created_turn: game.turn,
    });
  }
  if (staticDummiesOf(game, spell, UNPREVENTABLE).some((d) => unpreventableOf(String(d.text ?? "")) === "this turn")) game.turnHistory.set(UNPREVENTABLE_KEY, 1);
  if (staticDummiesOf(game, spell, SEARCH_BAN).some((d) => /this turn/i.test(String(d.text ?? "")))) game.turnHistory.set(SEARCH_BAN_KEY, 1);
  // Yawgmoth's Will, Gaea's Will; the spell itself is put there as the last part of its resolution (CR 608.2n).
  if (staticDummiesOf(game, spell, GRAVEYARD_REPLACEMENT).some((d) => thisTurnExiled(d))) game.turnHistory.set(EXILED_THIS_TURN + spell.controller, 1);
  for (const d of staticDummiesOf(game, spell, FOR_DURATION)) {
    const tide = tideOf(String(d.text ?? ""));
    if (tide === null) continue;
    // CR 603.7: a delayed triggered ability, created as it resolves, firing
    // each time (until end of turn); a mana ability (CR 605.1b), so it never uses the stack.
    (game.delayedTriggers as unknown[]).push({
      trigger: {
        $: "TriggerCondition", event_kinds: { $set: [EventKind.TAPPED_FOR_MANA] },
        subject: { $: "ObjectFilter", types_all: CardType.LAND, subtypes_all: [tide.landType], count: { $: "Value", constant: 1 } },
        players: { $: "PlayerFilter", scope: tide.anyPlayer ? ir("PlayerScope.EACH_PLAYER") : ir("PlayerScope.YOU") },
        text: String(d.text ?? ""),
      },
      effects: [{ $: "Effect", kind: ir("EffectKind.ADD_MANA"), players: { $: "PlayerFilter", scope: 13002 }, amount: { $: "Value", constant: 1 }, mana_produced: [tide.mana], text: "adds an additional " + tide.mana }],
      controller: spell.controller, source: spell.id, repeating: true, expired: false, remembered: [], lastTurn: game.turn,
    });
  }
}

/**
 * "Until end of turn, whenever a player taps an Island for mana, that player
 * adds an additional {U}." (High Tide; Bubbling Muck; Molten Tide's "whenever
 * you tap a Mountain ..., add an additional {R}"). Other wordings: null.
 */
export function tideOf(text: string): { landType: string; mana: string; anyPlayer: boolean } | null {
  const t = text.trim();
  let m = /^until end of turn, whenever a player taps an? (Plains|Island|Swamp|Mountain|Forest) for mana, that player adds an additional (\{[WUBRGC]\})\.?$/i.exec(t);
  if (m !== null) return { landType: m[1]!, mana: m[2]!.toUpperCase(), anyPlayer: true };
  m = /^until end of turn, whenever you tap an? (Plains|Island|Swamp|Mountain|Forest) for mana, add an additional (\{[WUBRGC]\})\.?$/i.exec(t);
  if (m !== null) return { landType: m[1]!, mana: m[2]!.toUpperCase(), anyPlayer: false };
  return null;
}
const FOR_DURATION: ReadonlySet<string> = new Set(["delayed-trigger-for-duration"]);
const PREVENT_ALL: ReadonlySet<string> = new Set(["prevent-all-damage"]);
/** "If an opponent would search a library, that player searches the top four cards of that library instead." (Aven Mindcensor). */
const searchedTopOf = (text: string): number | null => {
  const m = /^if an opponent would search a library, that player searches the top (three|four|five) cards of that library instead\.?$/i.exec(text.trim());
  return m === null ? null : ["three", "four", "five"].indexOf(m[1]!.toLowerCase()) + 3;
};
const SEARCHES_LIMITED: ReadonlySet<string> = new Set(["library-searches-limited"]);
/** How many cards from the top a player's search of a library looks through (CR 614.1a): all, or the fewest an opponent's permanent says. */
export function searchedCards(game: Game, searcher: PlayerId): number {
  const limits = permanents(game).filter((p) => p.controller !== searcher)
    .flatMap((p) => dummiesOf(game, p, SEARCHES_LIMITED).map((d) => searchedTopOf(String(d.text ?? "")) ?? Infinity));
  return Math.min(Infinity, ...limits);
}
const searchBanOf = (text: string): boolean => /^players can't search libraries( this turn)?\.?$/i.test(text.trim());

// -- level-band, level-band-pt (levelers) --------------------------------------------------

/**
 * CR 711.2a: "{LEVEL N1-N2} [Abilities] [P/T]" means "As long as this
 * creature has at least N1 level counters on it, but no more than N2 level
 * counters on it, it has base power and toughness [P/T] and has
 * [abilities]." 711.2b: "{LEVEL N3+}" likewise with N3 or more. The card's
 * abilities in order: what comes before the first band always applies;
 * each band's P/T and abilities only while its range holds. Applied to the
 * printed characteristics before the layers run (rules/layers computeOn).
 */
export function withLevelBands(game: Game, obj: GameObject, chars: Characteristics): Characteristics {
  const abilities = chars.abilities as readonly Ability[];
  if (!abilities.some((a) => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "level-band"))) return chars;
  const level = counterCount(obj, "level");
  const kept: Ability[] = [];
  let inBand = false;
  let active = false;
  let pt: [number, number] | null = null;
  for (const a of abilities) {
    const band = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "level-band");
    if (band !== undefined) {
      const m = /^level (\d+)(?:-(\d+)|\+)$/i.exec(String(band.text ?? "").trim());
      inBand = true;
      active = m !== null && level >= Number(m[1]) && (m[2] === undefined || level <= Number(m[2]));
      continue;
    }
    const bandPt = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "level-band-pt");
    if (bandPt !== undefined) {
      const m = /^(\d+)\/(\d+)$/.exec(String(bandPt.text ?? "").trim());
      if (active && m !== null) pt = [Number(m[1]), Number(m[2])];
      continue;
    }
    if (!inBand || active) kept.push(a);
  }
  return { ...chars, abilities: kept, ...(pt !== null ? { power: pt[0], toughness: pt[1] } : {}) } as Characteristics;
}

// -- entering-doesnt-trigger, legend-rule-off, chosen names -------------------------------

/** "[Creatures] entering [or dying] don't cause abilities [of permanents your opponents control] to trigger." */
type Silence = { types: number; dying: boolean; opponentsOnly: boolean };
export function silenceOf(text: string): Silence | null {
  const m = /^(creatures|artifacts and creatures|permanents) entering( or dying)?(?: the battlefield)? don't cause abilities( of permanents your opponents control)? to trigger\.?$/i.exec(text.trim());
  if (m === null) return null;
  const what = m[1]!.toLowerCase();
  const types = what === "permanents" ? 0 : what === "creatures" ? CardType.CREATURE : CardType.ARTIFACT | CardType.CREATURE;
  return { types, dying: m[2] !== undefined, opponentsOnly: m[3] !== undefined };
}

/**
 * Torpor Orb, Hushbringer, Elesh Norn: "Creatures entering don't cause
 * abilities to trigger." CR 603.6a: an enters-the-battlefield ability
 * triggers when a permanent enters; with this on the battlefield, a
 * creature's entering triggers nothing (its own abilities and everyone
 * else's). "Or dying" is every way of being put into a graveyard from the
 * battlefield, "leaves the battlefield" included, and looks back in time with
 * them (CR 603.10a): a Hushbringer that died with the rest still counts.
 *
 * Whether an ability of `obj` (null: a delayed trigger's) stays silent; null if nothing silences this event.
 */
export function silencedBy(game: Game, e: GameEvent): ((obj: GameObject | null) => boolean) | null {
  const dying = e.kind === EventKind.DIES || (e.kind === EventKind.LEAVES_BATTLEFIELD && e.toZone === Zone.GRAVEYARD)
    || (e.kind === EventKind.PUT_INTO_GRAVEYARD && e.fromZone === Zone.BATTLEFIELD);
  if (!dying && e.kind !== EventKind.ENTERS_BATTLEFIELD) return null;
  const subject = game.objects.get(dying && e.data.length > 0 ? (e.data[0] as ObjectId) : e.objectId);
  if (subject === undefined) return null;
  const types = ((dying ? subject.lastKnownCharacteristics : null) ?? characteristicsOf(game, subject)).typeLine.types;
  const sayers: [GameObject, Characteristics][] = permanents(game).map((p) => [p, characteristicsOf(game, p)]);
  if (dying && game.departedBatch === game.eventBatch) {
    for (const id of game.departedInBatch) {
      const gone = game.objects.get(id);
      if (gone?.lastKnownCharacteristics != null && !gone.faceDown && !gone.phasedOut) sayers.push([gone, gone.lastKnownCharacteristics]);
    }
  }
  const said = sayers.flatMap(([p, chars]) =>
    (chars.abilities as readonly Ability[]).flatMap((a) => list(a.effects))
      .filter((d) => num(d.kind) === DUMMY && TORPOR.has(String(d.rule)))
      .map((d) => [p, silenceOf(String(d.text ?? ""))] as const)
      .filter((entry): entry is readonly [GameObject, Silence] => entry[1] !== null && (!dying || entry[1].dying) && (entry[1].types === 0 || (entry[1].types & types) !== 0)));
  if (said.length === 0) return null;
  return (obj) => said.some(([p, rule]) => !rule.opponentsOnly || (obj !== null && obj.zone === Zone.BATTLEFIELD && obj.controller !== p.controller));
}
const TORPOR: ReadonlySet<string> = new Set(["entering-doesnt-trigger", "described-entering-doesnt-trigger"]);

/**
 * 'The "legend rule" doesn't apply [to (permanents / tokens / creatures /
 * creature tokens / Slivers) you control]' (Mirror Box, Mirror Gallery,
 * Sliver Gravemother): which permanents, and whose. Brothers Yamazaki's
 * "exactly two" and other wordings: null.
 */
export function legendRuleOffOf(text: string): { mine: boolean; type: number; token: boolean; subtype: string } | null {
  const m = /^the "legend rule" doesn't apply(?: to (permanents|tokens|creatures|creature tokens|([A-Z][a-z]+)s) you control)?\.?$/i.exec(text.trim());
  if (m === null) return null;
  const what = (m[1] ?? "").toLowerCase();
  return {
    mine: m[1] !== undefined,
    type: what.startsWith("creature") ? CardType.CREATURE : 0,
    token: what.endsWith("tokens"),
    subtype: m[2] !== undefined && !/^(permanent|token|creature)$/i.test(m[2]) ? m[2] : "",
  };
}

/** CR 704.5j, switched off: whether some permanent's "legend rule doesn't apply" covers this one. */
export function legendRuleOff(game: Game, obj: GameObject): boolean {
  const c = characteristicsOf(game, obj);
  return permanents(game).some((giver) =>
    dummiesOf(game, giver, LEGEND_OFF).some((d) => {
      const rule = legendRuleOffOf(String(d.text ?? ""));
      if (rule === null) return false;
      if (rule.mine && giver.controller !== obj.controller) return false;
      if (rule.type !== 0 && !hasType(c, rule.type)) return false;
      if (rule.token && obj.kind !== ObjectKind.TOKEN) return false;
      return rule.subtype === "" || hasSubtype(c, rule.subtype);
    }),
  );
}
const LEGEND_OFF: ReadonlySet<string> = new Set(["legend-rule-off"]);

/** "Spells with the chosen name can't be cast" (Meddling Mage) / "Your opponents can't cast spells with the chosen name" (Alhammarret). */
export function chosenNameCastOf(text: string): { opponentsOnly: boolean } | null {
  const t = text.trim();
  if (/^spells with the chosen name can't be cast\.?$/i.test(t)) return { opponentsOnly: false };
  if (/^your opponents can't cast spells with the chosen name\.?$/i.test(t)) return { opponentsOnly: true };
  return null;
}

/** "Activated abilities of sources with the chosen name can't be activated[ unless they're mana abilities]" (Phyrexian Revoker, Pithing Needle). */
export function chosenNameActivateOf(text: string): { manaAllowed: boolean } | null {
  const m = /^activated abilities of sources with the chosen name can't be activated( unless they're mana abilities)?\.?$/i.exec(text.trim());
  return m === null ? null : { manaAllowed: m[1] !== undefined };
}

/** CR 601.3: a spell with a name some permanent's choice forbids can't be cast (by this player). */
export function castForbiddenByChosenName(game: Game, card: GameObject, caster: PlayerId, castName?: string): boolean {
  // F100, CR 601.3e: the name of the face being cast (Stomp, not Bonecrusher Giant).
  const name = castName ?? characteristicsOf(game, card).name;
  if (!name) return false;
  return permanents(game).some((p) =>
    p.chosenName === name &&
    dummiesOf(game, p, CHOSEN_CAST).some((d) => {
      const rule = chosenNameCastOf(String(d.text ?? ""));
      return rule !== null && (!rule.opponentsOnly || p.controller !== caster);
    }),
  );
}
const CHOSEN_CAST: ReadonlySet<string> = new Set(["chosen-name-cant-be-cast"]);

/** CR 602.5: an activated ability of a source with a name some permanent's choice forbids can't be activated. */
export function activationForbiddenByChosenName(game: Game, source: GameObject, isManaAbility: boolean): boolean {
  const name = characteristicsOf(game, source).name;
  if (!name) return false;
  return permanents(game).some((p) =>
    p.chosenName === name &&
    dummiesOf(game, p, CHOSEN_ACTIVATE).some((d) => {
      const rule = chosenNameActivateOf(String(d.text ?? ""));
      return rule !== null && !(rule.manaAllowed && isManaAbility);
    }),
  );
}
const CHOSEN_ACTIVATE: ReadonlySet<string> = new Set(["chosen-name-cant-be-activated"]);

// -- spell-cost-increase ------------------------------------------------------------------

/**
 * "This spell costs {1}{R} more to cast for each target beyond the first"
 * (Fireball, Harness by Force): the mana added per extra target, or null for
 * any other wording (opponents' spells that target this, chosen names, ...).
 */
export function perTargetIncreaseOf(text: string): string | null {
  return /^this spell costs ((?:\{[^}]+\})+) more to cast for each target beyond the first\.?$/i.exec(text.trim())?.[1] ?? null;
}

/** What a tax on a targeted permanent (or player) adds, and whom it protects. */
interface TargetTax {
  readonly mana: string;
  readonly life: number;
  readonly self: boolean;
  /** "you or a permanent you control". */
  readonly you: boolean;
  readonly commander: boolean;
  readonly types: number;
  readonly subtype: string;
  /** "for each target": whatever they are. */
  readonly perTarget: boolean;
}

/**
 * "Spells your opponents cast that target this [creature] cost {2} more to
 * cast" (Boreal Elemental, Charix) or "... an additional 3 life" (Terror of
 * the Peaks), "... that target a [Merfolk / creature or planeswalker] you
 * control ..." (Kopala, Kasmina), "... one or more commanders you control"
 * (Esior), "... you or a permanent you control", "... for each target"
 * (Hinata): what is added and what a target must be. Anything else: null.
 */
export function targetTaxOf(text: string): TargetTax | null {
  const none = { mana: "", life: 0, self: false, you: false, commander: false, types: 0, subtype: "", perTarget: false };
  const each = /^spells your opponents cast cost ((?:\{[^}]+\})+) more to cast for each target\.?$/i.exec(text.trim());
  if (each !== null) return { ...none, mana: each[1]!, perTarget: true };
  const m = /^spells your opponents cast that target (this(?: creature| permanent)?|one or more commanders you control|you or a permanent you control|an? ([A-Za-z]+(?: or [a-z]+)?) you control) cost (?:((?:\{[^}]+\})+) more|an additional (\d+) life) to cast\.?$/i.exec(text.trim());
  if (m === null) return null;
  const found = { ...none, mana: m[3] ?? "", life: Number(m[4] ?? 0) };
  const what = m[1]!.toLowerCase();
  if (what.startsWith("this")) return { ...found, self: true };
  if (what.startsWith("one or more")) return { ...found, commander: true };
  if (what.startsWith("you or")) return { ...found, you: true };
  const words = m[2]!.split(" or ");
  let types = 0;
  let subtype = "";
  for (const w of words) {
    const type = CARD_TYPE_WORDS[w.toLowerCase()] ?? (w.toLowerCase() === "planeswalker" ? CardType.PLANESWALKER : undefined);
    if (type !== undefined) types |= type;
    else if (/^[A-Z][a-z]+$/.test(w) && words.length === 1) subtype = w;
    else return null;
  }
  return { ...found, types, subtype };
}

/**
 * The taxes on a spell from its targets (CR 601.2f): each permanent whose
 * controller is an opponent of the caster and has such a placeholder adds
 * its mana or life once if the spell targets what it names.
 */
export function targetTaxes(game: Game, spell: GameObject, caster: PlayerId): { mana: string; life: number }[] {
  // CR 601.2f counts the targets chosen: the same one twice is two (CR 115.3).
  const chosen = spell.targets.flat();
  const targeted = new Set(chosen);
  if (targeted.size === 0) return [];
  const out: { mana: string; life: number }[] = [];
  for (const giver of permanents(game)) {
    if (giver.controller === caster) continue;
    for (const effect of dummiesOf(game, giver, SPELL_COST_INCREASE)) {
      const tax = targetTaxOf(String(effect.text ?? ""));
      if (tax === null) continue;
      if (tax.perTarget) {
        out.push(...chosen.map(() => ({ mana: tax.mana, life: 0 })));
        continue;
      }
      const hit = [...targeted].some((id) => {
        if (tax.you && id === playerTarget(giver.controller)) return true;
        const obj = game.objects.get(id);
        if (obj === undefined || obj.zone !== Zone.BATTLEFIELD) return false;
        if (tax.self) return obj.id === giver.id;
        if (obj.controller !== giver.controller) return false;
        if (tax.commander && !obj.isCommander) return false;
        const c = characteristicsOf(game, obj);
        return (tax.types === 0 || (c.typeLine.types & tax.types) !== 0) && (tax.subtype === "" || hasSubtype(c, tax.subtype));
      });
      if (hit) out.push({ mana: tax.mana, life: tax.life });
    }
  }
  return out;
}

/** A tax on spells by when, from where or how often they're cast, or by their name. */
interface StatedTax {
  readonly mana: string;
  readonly applies: (game: Game, giver: GameObject, spell: GameObject, caster: PlayerId, name: string) => boolean;
  /** How many times it is added (CR 601.2f); once if not said. */
  readonly times?: (game: Game, caster: PlayerId) => number;
}
const theirs = (giver: GameObject, caster: PlayerId): boolean => giver.controller !== caster;
const COST = "((?:\\{[^}]+\\})+) more to cast";
const STATED_TAXES: readonly (readonly [RegExp, Omit<StatedTax, "mana">])[] = [
  // Paladin Class. Defense Grid: "its controller" is whoever is casting it.
  [new RegExp(`^spells your opponents cast during your turn cost ${COST}$`, "i"), { applies: (game, giver, _s, caster) => theirs(giver, caster) && game.activePlayer === giver.controller }],
  [new RegExp(`^each spell costs ${COST} except during its controller's turn$`, "i"), { applies: (game, _g, _s, caster) => game.activePlayer !== caster }],
  // Aven Interrupter. CR 601.2a: once on the stack, from where it was.
  [new RegExp(`^spells your opponents cast from graveyards or from exile cost ${COST}$`, "i"), {
    applies: (_g, giver, spell, caster) => theirs(giver, caster) && [Zone.GRAVEYARD, Zone.EXILE].includes((spell.zone === Zone.STACK ? spell.castFrom : spell.zone) as never),
  }],
  // Disruptor Flute, Anointed Peacekeeper, Curse of Silence (an Aura on a player).
  [new RegExp(`^spells with the chosen name cost ${COST}$`, "i"), { applies: (_g, giver, _s, _c, name) => name !== "" && giver.chosenName === name }],
  [new RegExp(`^spells your opponents cast with the chosen name cost ${COST}$`, "i"), { applies: (_g, giver, _s, caster, name) => name !== "" && giver.chosenName === name && theirs(giver, caster) }],
  [new RegExp(`^spells with the chosen name enchanted player casts cost ${COST}$`, "i"), { applies: (_g, giver, _s, caster, name) => name !== "" && giver.chosenName === name && giver.attachedPlayer === caster }],
  // Damping Sphere: spells cast before this one, which isn't cast yet as its cost is worked out (CR 601.2i).
  [new RegExp(`^each spell a player casts costs ${COST} for each other spell that player has cast this turn$`, "i"), { applies: () => true, times: (game, caster) => game.turnHistory.get(turnHistoryCountKey(EventKind.CAST_SPELL, caster)) ?? 0 }],
  [new RegExp(`^each artifact spell costs ${COST} for each artifact its controller controls$`, "i"), {
    applies: (game, _g, spell) => hasType(characteristicsOf(game, spell), CardType.ARTIFACT),
    times: (game, caster) => permanents(game, caster).filter((o) => hasType(characteristicsOf(game, o), CardType.ARTIFACT)).length,
  }],
];

export function statedTaxOf(text: string): StatedTax | null {
  const t = text.trim().replace(/\.$/, "");
  for (const [said, tax] of STATED_TAXES) {
    const m = said.exec(t);
    if (m !== null) return { ...tax, mana: m[1]! };
  }
  return null;
}

/** CR 601.2f: the taxes that bear on this spell whatever it targets, as mana and how many times (total_cost.ts). */
export function statedTaxes(game: Game, spell: GameObject, caster: PlayerId): { mana: string; times: number }[] {
  const out: { mana: string; times: number }[] = [];
  for (const giver of permanents(game)) {
    for (const effect of dummiesOf(game, giver, SPELL_COST_INCREASE)) {
      const tax = statedTaxOf(String(effect.text ?? ""));
      if (tax === null || !tax.applies(game, giver, spell, caster, characteristicsOf(game, spell).name)) continue;
      out.push({ mana: tax.mana, times: tax.times === undefined ? 1 : tax.times(game, caster) });
    }
  }
  return out;
}

/** The per-extra-target increases this spell has (total_cost.ts adds them, CR 601.2f). */
export function perTargetIncreases(game: Game, spell: GameObject): string[] {
  return dummiesOf(game, spell, SPELL_COST_INCREASE).map((e) => perTargetIncreaseOf(String(e.text ?? ""))).filter((m): m is string => m !== null);
}
const SPELL_COST_INCREASE: ReadonlySet<string> = new Set(["spell-cost-increase"]);

// -- others-enter-with-additional-counters ------------------------------------------------

/** "Each other Warrior creature you control enters with an additional +1/+1 counter on it." */
export interface OthersEnteringCounters {
  readonly other: boolean;
  readonly type: number;
  readonly subtype: string;
  readonly notSubtype: string;
  readonly nontoken: boolean;
  readonly chosenType: boolean;
  readonly kind: string;
  readonly count: number;
}

/**
 * Read: "[Each] [other] [nontoken] [non-X / X] [creature / planeswalker /
 * (subtype)] you control [of the chosen type] enter(s) with [an / two]
 * additional [kind] counter(s) on it/them". Conditions ("as long as ...")
 * and counts ("for each ...") stay unread: null.
 */
export function othersEnteringCountersOf(text: string): OthersEnteringCounters | null {
  const t = text.trim().replace(/^(each|other)\b/i, (w) => w.toLowerCase());
  const m = /^(?:each )?(other )?(nontoken )?(?:(non-)?([A-Z][a-z]+))?\s*(creature|planeswalker)?s?\s+you control( of the chosen type)? enters? with (an|two|three) additional ([+\-\w/]+) counters? on (?:it|them)\.?$/.exec(t);
  if (m === null) return null;
  const [, other, nontoken, non, word, type, chosen, n, kind] = m;
  if (type === undefined && word === undefined) return null;
  return {
    other: other !== undefined, nontoken: nontoken !== undefined, chosenType: chosen !== undefined,
    type: type === undefined ? 0 : type.toLowerCase() === "planeswalker" ? CardType.PLANESWALKER : CardType.CREATURE,
    subtype: word !== undefined && non === undefined ? word : "", notSubtype: word !== undefined && non !== undefined ? word : "",
    kind: kind!.toLowerCase(), count: COUNT_WORDS[n!.toLowerCase()] ?? 1,
  };
}

/**
 * CR 614.1c, 122.6a: counters something enters with, whatever gives them, go
 * on together, by its controller: one placement for Hardened Scales to add
 * to and for "whenever counters are put on" to see.
 */
let arriving: Map<string, number> | null = null;
function giveAsItEnters(game: Game, obj: GameObject, kind: string, n: number): void {
  if (arriving === null) addCountersReplaceable(game, obj, kind, n, { source: obj.id });
  else arriving.set(kind, (arriving.get(kind) ?? 0) + n);
}

/**
 * CR 614.1c ("enters with" is a replacement): the additional counters each
 * such permanent of its controller gives the one entering (Metallic Mimic,
 * Grumgully). Put on in the enters hook, as enters-with-counters' are.
 */
function othersEnterWithCounters(game: Game, obj: GameObject): void {
  const c = characteristicsOf(game, obj);
  for (const giver of permanents(game, obj.controller)) {
    for (const effect of dummiesOf(game, giver, OTHERS_ENTER)) {
      const rule = othersEnteringCountersOf(String(effect.text ?? ""));
      if (rule === null || (rule.other && giver.id === obj.id)) continue;
      // F97, CR 614.12: only effects that already exist as it enters; a giver
      // entering with it (Living Death returning both) gives nothing.
      if (giver.id !== obj.id && giver.enteredBatch !== -1 && giver.enteredBatch === obj.enteredBatch) continue;
      if (rule.type !== 0 && !hasType(c, rule.type)) continue;
      if (rule.subtype !== "" && !hasSubtype(c, rule.subtype)) continue;
      if (rule.notSubtype !== "" && hasSubtype(c, rule.notSubtype)) continue;
      if (rule.nontoken && obj.kind === ObjectKind.TOKEN) continue;
      if (rule.chosenType && (giver.chosenType === "" || !hasSubtype(c, giver.chosenType))) continue;
      giveAsItEnters(game, obj, rule.kind, rule.count);
    }
  }
  for (const [kind, n] of countersGivenAsItEnters(game, obj)) giveAsItEnters(game, obj, kind, n);
}
const OTHERS_ENTER: ReadonlySet<string> = new Set(["others-enter-with-additional-counters"]);

// -- enters-with-counters -----------------------------------------------------------------

const COUNT_WORDS: Record<string, number> = { a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6 };

/** "This creature enters with ... counters on it": the kind, and how many for a permanent paid for this way. */
export interface EnteringCounters {
  readonly kind: string;
  readonly count: (obj: GameObject) => number;
}

/**
 * Read: "This creature enters with [a / two / N] [+1/+1 / shield / ...]
 * counter(s) on it", optionally "for each color of mana spent to cast it" or
 * "for each time it was kicked"; "a number of [kind] counters on it equal to
 * the amount of mana spent to cast it"; "your choice of a [A] counter or a
 * [B] counter" (the first is taken). Anything else (X, counts of the board):
 * null.
 */
export function enteringCountersOf(text: string): EnteringCounters | null {
  const t = text.trim().replace(/\.$/, "");
  const head = /^this(?: creature| artifact| enchantment| land| permanent)? enters with (.+?) on (?:it|him|her|them)(?: (.+))?$/i.exec(t);
  if (head === null) return null;
  const [, what, tail] = head;
  const choice = /^your choice of an? ([+\-\w/]+)(?:, an? ([+\-\w/]+))*,? or an? ([+\-\w/]+) counter$/i.exec(what!) ?? /^your choice of an? ([+\-\w/]+) counter or an? ([+\-\w/]+) counter$/i.exec(what!);
  if (choice !== null && tail === undefined) return { kind: choice[1]!.toLowerCase(), count: () => 1 };
  const spent = /^a number of ([+\-\w/]+) counters$/i.exec(what!);
  if (spent !== null) return /^equal to the amount of mana spent to cast it$/i.test(tail ?? "") ? { kind: spent[1]!.toLowerCase(), count: (o) => (o.wasCast ? o.manaSpent : 0) } : null;
  const fixed = /^(a|an|one|two|three|four|five|six|\d+) ([+\-\w/]+) counters?$/i.exec(what!);
  if (fixed === null) return null;
  const n = COUNT_WORDS[fixed[1]!.toLowerCase()] ?? Number(fixed[1]);
  const kind = fixed[2]!.toLowerCase();
  if (tail === undefined) return { kind, count: () => n };
  if (/^for each colou?r of mana spent to cast (?:it|him|her)$/i.test(tail)) return { kind, count: (o) => (o.wasCast ? n * countBits(o.manaSpentColors & ALL_COLOURS) : 0) };
  if (/^for each time (?:it|he|she) was kicked$/i.test(tail)) return { kind, count: (o) => (o.wasCast ? n * o.additionalCostsPaid.length : 0) };
  return null;
}

/**
 * CR 614.1c: "Effects that read '[This permanent] enters with ...' ... are
 * replacement effects"; the counters are on it as it enters (put on here,
 * in the enters hook, as sunburst's are).
 */
function entersWithCounters(game: Game, obj: GameObject): void {
  for (const effect of dummiesOf(game, obj, ENTERS_WITH)) {
    const rule = enteringCountersOf(String(effect.text ?? ""));
    if (rule === null) continue;
    const n = rule.count(obj);
    if (n <= 0) continue;
    giveAsItEnters(game, obj, rule.kind, n);
  }
}
const ENTERS_WITH: ReadonlySet<string> = new Set(["enters-with-counters"]);

// -- escapes-with-counters --------------------------------------------------

/**
 * "This creature escapes with two +1/+1 counters on it." (Woe Strider, Ox of
 * Agonas, ...) and "... escapes with your choice of a +1/+1 counter or a
 * flying counter on it" (Tizerus Charger; the first is taken, as for
 * enters-with-counters): the kind and how many. Others: null.
 */
export function escapeCountersOf(text: string): { kind: string; count: number } | null {
  const t = text.trim().replace(/\.$/, "");
  const head = /^this(?: creature| artifact| enchantment| permanent)? escapes with (.+) on it$/i.exec(t);
  if (head === null) return null;
  const what = head[1]!;
  const choice = /^your choice of an? ([+\-\w/]+) counter or an? ([+\-\w/]+) counter$/i.exec(what);
  if (choice !== null) return { kind: choice[1]!.toLowerCase(), count: 1 };
  const fixed = /^(a|an|one|two|three|four|five|six|\d+) ([+\-\w/]+) counters?$/i.exec(what);
  if (fixed === null) return null;
  return { kind: fixed[2]!.toLowerCase(), count: COUNT_WORDS[fixed[1]!.toLowerCase()] ?? Number(fixed[1]) };
}

/**
 * CR 702.138b: a permanent escaped if the spell that became it as it
 * resolved was cast from a graveyard with an escape ability. Escape's
 * alternative cost is only offered there (CR 702.138a), and the permanent
 * keeps the spell's payment record (zones.ts `carryPaymentRecord`).
 */
const escaped = (obj: GameObject): boolean => obj.wasCast && obj.alternativeCostPaid.toLowerCase() === "escape";

/**
 * CR 702.138c: "[This permanent] escapes with [counters]" means "If this
 * permanent escaped, it enters with [those counters]", a replacement effect
 * (CR 614.1c), so the counters are on it as it enters (put on in the enters
 * hook, as enters-with-counters' are). CR 122.6: counters it enters with are
 * "put" on it, so counter replacements (Hardened Scales, Doubling Season)
 * apply and "whenever counters are put" triggers see them.
 */
function escapesWithCounters(game: Game, obj: GameObject): void {
  if (!escaped(obj)) return;
  for (const effect of dummiesOf(game, obj, ESCAPES_WITH)) {
    const rule = escapeCountersOf(String(effect.text ?? ""));
    if (rule !== null) giveAsItEnters(game, obj, rule.kind, rule.count);
  }
}
const ESCAPES_WITH: ReadonlySet<string> = new Set(["escapes-with-counters"]);

// -- extra-tokens-instead -----------------------------------------------------------------


/** What an "if one or more tokens would be created ..., those tokens plus ..." replacement says. */
export interface ExtraTokensRule {
  /** Only tokens with this subtype set it off ("if you would create one or more Treasure tokens"); "" is any. */
  readonly onlySubtype: string;
  /** The additional token. */
  readonly extra: TokenSpec;
  /** One more, or "that many" (as many as the event creates). */
  readonly thatMany: boolean;
  /** Bilbo: one extra for each token of `onlySubtype` in the event. */
  readonly perMatching?: boolean;
  /** Academy Manufactor: these subtypes, each made up to the event's total of them. */
  readonly oneOfEach?: readonly string[];
}

/**
 * action-amount-replacement, the token wordings: Academy Manufactor ("If you
 * would create a Clue, Food, or Treasure token, instead create one of
 * each.": each of those tokens becomes one of each, so two Manufactors
 * make three of each), Bilbo ("If you would create a Food token, instead
 * create a Food token and a Treasure token."). Other texts: null.
 */
export function actionAmountTokensOf(text: string): ExtraTokensRule | null {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  if (t === "if you would create a clue, food, or treasure token, instead create one of each") {
    return { onlySubtype: "", extra: predefinedToken("Treasure"), thatMany: false, oneOfEach: ["Clue", "Food", "Treasure"] };
  }
  if (t === "if you would create a food token, instead create a food token and a treasure token") {
    return { onlySubtype: "Food", extra: predefinedToken("Treasure"), thatMany: false, perMatching: true };
  }
  return null;
}
const ACTION_AMOUNT: ReadonlySet<string> = new Set(["action-amount-replacement"]);

/** "If you would proliferate, proliferate twice instead" (Tekuthal): each such permanent doubles what's there (CR 614.5). */
const PROLIFERATES_TWICE = /^if you would proliferate, proliferate twice instead\.?$/i;
export function proliferatingFactor(game: Game, pid: PlayerId): number {
  let times = 1;
  for (const obj of permanents(game)) {
    if (obj.controller !== pid) continue;
    for (const effect of dummiesOf(game, obj, ACTION_AMOUNT)) if (PROLIFERATES_TWICE.test(String(effect.text ?? "").trim())) times *= 2;
  }
  return times;
}

/**
 * Read the wordings: Peregrin Took ("If one or more tokens would be created
 * under your control, those tokens plus an additional Food token are
 * created instead."), Xorn ("If you would create one or more Treasure
 * tokens, instead create those tokens plus an additional Treasure token."),
 * Chatterfang ("... those tokens plus that many 1/1 green Squirrel creature
 * tokens are created instead."). Anything else: null.
 */
export function extraTokensOf(text: string): ExtraTokensRule | null {
  const t = text.trim();
  let m = /^if one or more tokens would be created under your control, those tokens plus an? (?:additional )?(\w+) token are created instead\.?$/i.exec(t);
  if (m !== null) return m[1]! in PREDEFINED_TOKENS ? { onlySubtype: "", extra: predefinedToken(m[1]!), thatMany: false } : null;
  m = /^if you would create one or more (\w+) tokens, instead create those tokens plus an additional (\w+) token\.?$/i.exec(t);
  if (m !== null) return m[2]! in PREDEFINED_TOKENS ? { onlySubtype: m[1]!, extra: predefinedToken(m[2]!), thatMany: false } : null;
  m = /^if one or more tokens would be created under your control, those tokens plus that many (\d+)\/(\d+) (white|blue|black|red|green) ([A-Z][a-z]+) creature tokens are created instead\.?$/i.exec(t);
  if (m !== null) {
    const extra = {
      $: "TokenSpec", types: CardType.CREATURE, subtypes: [m[4]!], colors: ANIMATION_COLOURS[m[3]!.toLowerCase()]!,
      power: { $: "Value", constant: Number(m[1]) }, toughness: { $: "Value", constant: Number(m[2]) },
    } as unknown as TokenSpec;
    return { onlySubtype: "", extra, thatMany: true };
  }
  return null;
}

function predefinedToken(name: string): TokenSpec {
  return { $: "TokenSpec", types: PREDEFINED_TOKENS[name]!.types, subtypes: [name] } as unknown as TokenSpec;
}

/**
 * CR 614.1a: "Effects that use the word 'instead' are replacement effects."
 * The additional tokens for one token-creating event under `controller`,
 * from each permanent they control with such a replacement not yet applied
 * to this event (CR 614.5: a replacement effect applies to an event only
 * once). Order: by object id (CR 616.1 lets the affected player choose).
 */
export function extraTokensInstead(game: Game, controller: PlayerId, spec: TokenSpec, made: number, applied: ReadonlySet<ObjectId>): { source: ObjectId; spec: TokenSpec; count: number }[] {
  // CR 616.1f (F96): after one is applied, the rest are checked against the
  // modified event: Peregrin Took's extra Food is an artifact token, so a
  // replacement for artifact tokens then applies too. Each applies once.
  const event: { spec: TokenSpec; count: number }[] = [{ spec, count: made }];
  const out: { source: ObjectId; spec: TokenSpec; count: number }[] = [];
  const done = new Set(applied);
  const candidates: [GameObject, ExtraTokensRule][] = [];
  for (const obj of [...permanents(game, controller)].sort((a, b) => a.id - b.id)) {
    for (const effect of dummiesOf(game, obj, EXTRA_TOKENS)) {
      const rule = extraTokensOf(String(effect.text ?? ""));
      if (rule !== null) candidates.push([obj, rule]);
    }
    for (const effect of dummiesOf(game, obj, ACTION_AMOUNT)) {
      const rule = actionAmountTokensOf(String(effect.text ?? ""));
      if (rule !== null) candidates.push([obj, rule]);
    }
  }
  for (;;) {
    const matches = (g: { spec: TokenSpec; count: number }, rule: ExtraTokensRule): boolean =>
      g.count > 0 && (rule.oneOfEach !== undefined ? rule.oneOfEach.some((k) => tokenMatches(g.spec, k)) : tokenMatches(g.spec, rule.onlySubtype));
    const next = candidates.find(([obj, rule]) => !done.has(obj.id) && event.some((g) => matches(g, rule)));
    if (next === undefined) break;
    const [obj, rule] = next;
    done.add(obj.id);
    if (rule.oneOfEach !== undefined) {
      // CR 614.1a: each Clue, Food or Treasure becomes one of each.
      const total = event.filter((g) => matches(g, rule)).reduce((n, g) => n + g.count, 0);
      for (const kind of rule.oneOfEach) {
        const have = event.filter((g) => g.count > 0 && tokenMatches(g.spec, kind)).reduce((n, g) => n + g.count, 0);
        if (total - have <= 0) continue;
        event.push({ spec: predefinedToken(kind), count: total - have });
        out.push({ source: obj.id, spec: predefinedToken(kind), count: total - have });
      }
      continue;
    }
    const count = rule.perMatching === true ? event.filter((g) => matches(g, rule)).reduce((n, g) => n + g.count, 0) : rule.thatMany ? event.reduce((n, g) => n + g.count, 0) : 1;
    event.push({ spec: rule.extra, count });
    out.push({ source: obj.id, spec: rule.extra, count });
  }
  return out;
}

/** "If you would create one or more [Treasure / artifact] tokens": a subtype, or a card type word. */
function tokenMatches(spec: TokenSpec, only: string): boolean {
  if (only === "") return true;
  const type = CARD_TYPE_WORDS[only.toLowerCase()];
  if (type !== undefined) return (num(spec.types as never) & type) !== 0;
  return list(spec.subtypes).includes(only);
}
const CARD_TYPE_WORDS: Record<string, number> = { artifact: CardType.ARTIFACT, creature: CardType.CREATURE, enchantment: CardType.ENCHANTMENT, land: CardType.LAND };
const EXTRA_TOKENS: ReadonlySet<string> = new Set(["extra-tokens-instead"]);

/**
 * "The next time a [red | artifact | black or red] source of your choice
 * would deal damage to you this turn, prevent that damage." (Circle of
 * Protection): the source's required properties, or null for any other
 * wording (redirects, riders, "any target", "of the chosen color").
 */
export function nextTimeShieldOf(text: string): { colors: number; types: CardType } | null {
  const m = /^(?:[^:]*:\s*)?the next time an? ((?:(?:white|blue|black|red|green|artifact)(?: or )?)*)\s*source of your choice would deal damage to you this turn, prevent that damage\.?$/i.exec(text.trim());
  if (m === null) return null;
  let colors = 0;
  let types: CardType = CardType.NONE;
  for (const word of m[1]!.toLowerCase().split(/\s+|or/).filter((w) => w.length > 0)) {
    if (word === "artifact") types |= CardType.ARTIFACT;
    else colors |= ANIMATION_COLOURS[word] ?? 0;
  }
  return { colors, types };
}

// -- cast-only-restriction ----------------------------------------------------------------

type CastTest = (game: Game, caster: PlayerId) => boolean;

/** Where the turn is: the steps in order, the postcombat main phase between combat and the end. */
function turnPosition(game: Game): number {
  return game.phase === Phase.POSTCOMBAT_MAIN ? 9.5 : game.step;
}
/**
 * CR 508.6: "attacked [a player]" and "attacking [a player]" mean creatures
 * attacking that player, so an attack on their planeswalker or battle
 * (`attackingPermanent`) doesn't count. Departure: a creature put onto the
 * battlefield attacking (CR 508.4) still counts for "this step".
 */
function attackedPlayer(game: Game, caster: PlayerId): boolean {
  if (game.phase !== Phase.COMBAT) return false;
  const combat = game.combat as { attacking?: Map<ObjectId, PlayerId>; attackingPermanent?: Map<ObjectId, ObjectId> } | null;
  for (const [attacker, defender] of combat?.attacking ?? []) {
    if (defender === caster && !(combat?.attackingPermanent?.has(attacker) ?? false)) return true;
  }
  return false;
}

const CAST_PHRASES: readonly [RegExp, CastTest][] = [
  [/^during combat/, (g) => g.phase === Phase.COMBAT],
  [/^during the declare attackers step/, (g) => g.step === Step.DECLARE_ATTACKERS],
  [/^during your declare attackers step/, (g, p) => g.step === Step.DECLARE_ATTACKERS && g.activePlayer === p],
  [/^during the declare blockers step/, (g) => g.step === Step.DECLARE_BLOCKERS],
  [/^during your upkeep/, (g, p) => g.step === Step.UPKEEP && g.activePlayer === p],
  [/^during an opponent's upkeep/, (g, p) => g.step === Step.UPKEEP && g.activePlayer !== p],
  [/^during your end step/, (g, p) => g.step === Step.END_STEP && g.activePlayer === p],
  [/^(?:during|on) your turn/, (g, p) => g.activePlayer === p],
  [/^(?:during|on) an opponent's turn/, (g, p) => g.activePlayer !== p],
  [/^before blockers are declared/, (g) => turnPosition(g) < Step.DECLARE_BLOCKERS],
  [/^after blockers are declared/, (g) => turnPosition(g) >= Step.DECLARE_BLOCKERS && turnPosition(g) <= Step.END_OF_COMBAT],
  [/^before the combat damage step/, (g) => turnPosition(g) < Step.FIRST_STRIKE_COMBAT_DAMAGE],
  [/^before attackers are declared/, (g) => turnPosition(g) < Step.DECLARE_ATTACKERS],
  [/^before combat/, (g) => turnPosition(g) < Step.BEGINNING_OF_COMBAT],
  [/^after combat/, (g) => turnPosition(g) > Step.END_OF_COMBAT],
  [/^after their upkeep step/, (g) => turnPosition(g) > Step.UPKEEP],
  [/^if (?:you've been attacked this step|a creature is attacking you)/, attackedPlayer],
  [/^if you've cast another spell this turn/, (g, p) => (g.turnHistory.get(turnHistoryCountKey(EventKind.CAST_SPELL, p)) ?? 0) > 0],
];

/**
 * "Cast this spell only during combat before blockers are declared" read as
 * a test of the turn (CR 601.3: a spell can be cast only if a rule or effect
 * allows it; 307.5 for such timing words): alternatives joined by "or", each
 * a run of known phrases. Words not known: null (the card stays inactive).
 */
export function castRestrictionOf(text: string): CastTest | null {
  const body = /cast this(?: spell)? only (.+?)\.?$/i.exec(text.trim())?.[1]?.toLowerCase();
  if (body === undefined) return null;
  const alternatives: CastTest[][] = [];
  for (const alternative of body.split(/,? or (?=before|after|during|on|if)/)) {
    let rest = alternative.trim();
    const tests: CastTest[] = [];
    while (rest.length > 0) {
      const found = CAST_PHRASES.find(([re]) => re.test(rest));
      if (found === undefined) return null;
      tests.push(found[1]);
      rest = rest.replace(found[0], "").replace(/^(?:,?\s*and only\s+|,?\s*and\s+|,\s*|\s+)/, "").trim();
    }
    alternatives.push(tests);
  }
  return (game, caster) => alternatives.some((tests) => tests.every((t) => t(game, caster)));
}

/** What the parser writes for "cast this spell only if you control two or more Vampires": the words are in `condition`, not timing words. */
const CONDITION_READ = "cast this only if (condition)";

/** Whether every "cast this spell only ..." on this card allows casting it now. */
export function castRestrictionsAllow(game: Game, obj: GameObject, caster: PlayerId): boolean {
  return dummiesOf(game, obj, CAST_ONLY).every((e) =>
    String(e.text ?? "") === CONDITION_READ
      ? matchHooks().holds(game, e.condition!, { source: obj.id, controller: caster })
      : (castRestrictionOf(String(e.text ?? ""))?.(game, caster) ?? false),
  );
}
const CAST_ONLY: ReadonlySet<string> = new Set(["cast-only-restriction"]);

/** What "this land becomes a 2/2 ... creature ... until end of turn" says (Mutavault). */
export interface Animation {
  power: number;
  toughness: number;
  types: CardType;
  subtypes: string[];
  colors: number;
  keywords: string[];
}

const ANIMATION_COLOURS: Record<string, number> = { white: Color.WHITE, blue: Color.BLUE, black: Color.BLACK, red: Color.RED, green: Color.GREEN };
const ANIMATION_KEYWORDS = new Set([
  "flying", "first strike", "double strike", "deathtouch", "defender", "haste", "hexproof", "indestructible", "lifelink",
  "menace", "reach", "trample", "vigilance", "infect", "shroud", "wither", "prowess",
]);

/**
 * Read an animation's words: "[Until end of turn, ]this [land] becomes a
 * P/T [colours] [Subtypes] [artifact] creature [with K, K and K | with all
 * creature types] [until end of turn]. It's still a land." Only wordings
 * that keep the old types (CR 205.1b: "still a [type]", "artifact
 * creature") and name a number P/T and plain keywords are read; anything
 * else (a quoted ability, X, "base power") returns null.
 */
export function animationOf(text: string): Animation | null {
  const m = /becomes an? (\d+)\/(\d+) ([^."]*?)\bcreature\b(?: with ([^."]*?))?( in addition to its other types)?(?: until end of turn)?\./i.exec(text);
  if (m === null) return null;
  if (!m[5] && !/\b(?:it's|that's) still an? \w+|\bartifact creature\b/i.test(text)) return null;
  const out: Animation = { power: Number(m[1]), toughness: Number(m[2]), types: CardType.CREATURE, subtypes: [], colors: 0, keywords: [] };
  for (const word of m[3]!.split(/\s+/).filter((w) => w.length > 0)) {
    const lower = word.toLowerCase();
    if (lower === "and" || lower === "colorless") continue;
    if (lower in ANIMATION_COLOURS) out.colors |= ANIMATION_COLOURS[lower]!;
    else if (lower === "artifact") out.types |= CardType.ARTIFACT;
    else if (lower === "enchantment") out.types |= CardType.ENCHANTMENT;
    else if (/^[A-Z][A-Za-z'-]*$/.test(word)) out.subtypes.push(word);
    else return null;
  }
  let withs = (m[4] ?? "").trim().toLowerCase();
  if (/(?:^|,?\s*(?:and\s+)?)all creature types$/.test(withs)) {
    out.keywords.push("Changeling"); // CR 702.73a: every creature type
    withs = withs.replace(/(?:^|,?\s*(?:and\s+)?)all creature types$/, "").trim();
  }
  if (withs !== "") {
    for (const k of withs.split(/,\s*(?:and\s+)?|\s+and\s+/).map((w) => w.trim()).filter((w) => w.length > 0)) {
      if (!ANIMATION_KEYWORDS.has(k)) return null;
      out.keywords.push(k[0]!.toUpperCase() + k.slice(1));
    }
  }
  return out;
}

/** What "this land becomes a 3/3 ... creature with "<ability>"" says (Raging Ravine, the Genju). */
export interface QuotedAnimation {
  /** Null when the words set none: the granted ability sets them, in layer 7b (Svogthos, Chimeric Mass). */
  power: number | null;
  toughness: number | null;
  types: CardType;
  subtypes: string[];
  colors: number;
  keywords: string[];
  /** The quoted ability, as the parser reads it (quoted_abilities.ts). */
  abilities: Ability[];
  /** Until end of turn if stated; otherwise until the game ends (CR 611.2a). */
  duration: number;
  /** "this land" / "it": the source; "enchanted Plains": the permanent the source (an Aura) enchants. */
  recipient: "self" | "enchanted";
  /** "If this land isn't a creature, it becomes ...": nothing happens if it already is one. */
  onlyIfNotCreature: boolean;
}

/**
 * Read "[Until end of turn, ][If this X isn't a creature, ](this X | it |
 * enchanted W) becomes a [P/T] [colours] [Subtypes] [artifact] creature with
 * [K and ]"<ability>"[ until end of turn]. [It's still a land.]". The types
 * must be kept (CR 205.1b: "still a [type]", "artifact creature"), and the
 * quoted ability must be one the parser reads in full; anything else
 * returns null. Equipment is not read: an Equipment that becomes a creature
 * must fall off what it equips (CR 301.5c), a state-based action this engine
 * doesn't have yet (Iron Man Armor).
 */
export function quotedAnimationOf(text: string): QuotedAnimation | null {
  const m = /^(until end of turn, )?(if this (?:land|artifact|permanent) isn't a creature, )?(this (?:land|artifact|permanent)|it|enchanted [A-Z][a-z]+) becomes an? (?:(\d+)\/(\d+) )?([^."]*?)\bcreature with (?:([a-z ,]+?),? and )?"([^"]+)"( until end of turn)?\.?(?: it's still an? (?:land|artifact|enchantment)\.)?$/i.exec(text.trim());
  if (m === null) return null;
  if (!/\b(?:it's|that's) still an? \w+|\bartifact creature\b/i.test(text)) return null; // CR 205.1b
  const quoted = QUOTED_ABILITIES[m[8]!.trim()];
  if (quoted === undefined || quoted.length === 0) return null;
  const out: QuotedAnimation = {
    power: m[4] === undefined ? null : Number(m[4]),
    toughness: m[5] === undefined ? null : Number(m[5]),
    types: CardType.CREATURE,
    subtypes: [],
    colors: 0,
    keywords: [],
    // CR 604.3a (2), (4): an ability granted by another effect is no characteristic-defining
    // ability, so a quoted "power and toughness are each equal to ..." applies in layer 7b,
    // in timestamp order (CR 613.4b, 613.7a), not in 7a.
    abilities: quoted.map((a) => ({ ...a, is_characteristic_defining: false, functions_in: undefined }) as Ability),
    duration: m[1] !== undefined || m[9] !== undefined ? Duration.END_OF_TURN : Duration.PERMANENT,
    recipient: /^enchanted /i.test(m[3]!) ? "enchanted" : "self",
    onlyIfNotCreature: m[2] !== undefined,
  };
  for (const word of m[6]!.split(/\s+/).filter((w) => w.length > 0)) {
    const lower = word.toLowerCase();
    if (lower === "and" || lower === "colorless") continue;
    if (lower in ANIMATION_COLOURS) out.colors |= ANIMATION_COLOURS[lower]!;
    else if (lower === "artifact") out.types |= CardType.ARTIFACT;
    else if (/^[A-Z][A-Za-z'-]*$/.test(word)) out.subtypes.push(word);
    else return null;
  }
  for (const k of (m[7] ?? "").toLowerCase().split(/,\s*(?:and\s+)?|\s+and\s+/).map((w) => w.trim()).filter((w) => w.length > 0)) {
    if (!ANIMATION_KEYWORDS.has(k)) return null;
    out.keywords.push(k[0]!.toUpperCase() + k.slice(1));
  }
  return out;
}

export function unbuiltPlaceholders(ability: Ability, wantFlag = ""): string[] {
  const out: string[] = [];
  const seen = new Set<unknown>();
  const walk = (node: unknown): void => {
    if (node === null || typeof node !== "object" || seen.has(node)) return;
    seen.add(node);
    if (Array.isArray(node)) {
      for (const item of node) walk(item);
      return;
    }
    const obj = node as Record<string, unknown>;
    if (obj.$ === "Effect" && num(obj.kind as never) === DUMMY) {
      const rule = String(obj.rule ?? "");
      const flags = placeholderFlags(obj);
      const built = IMPLEMENTED_DUMMIES.has(rule) && (UNDERSTOOD[rule]?.(obj as unknown as Effect) ?? true);
      // Named in a trigger's, cost's or chapter's body where its builder hasn't checked it
      // (dummies.py UNCHECKED, engine/status/body_kinds.json): off, built or bonus alike.
      const unchecked = (list(obj.keywords as never) as unknown[]).includes("unchecked-context");
      if ((unchecked || (!built && !flags.has("bonus"))) && (wantFlag === "" || flags.has(wantFlag))) out.push(rule);
    }
    // A placeholder cost component (a `rule` on it), when the parser writes one.
    if (obj.$ === "CostComponent" && typeof obj.rule === "string" && obj.rule !== "" && !IMPLEMENTED_DUMMIES.has(obj.rule)) out.push(obj.rule);
    for (const value of Object.values(obj)) walk(value);
  };
  walk(ability);
  return out;
}

const INACTIVE = new WeakMap<Ability, boolean>();

/**
 * Parsed vs working (ROADMAP "Parsed vs working"): an ability holding a
 * placeholder the engine hasn't built is switched off for the game - no
 * trigger, activation, static or continuous effect, replacement or
 * prevention, and the AI never sees it - as if the card had no such
 * ability. A bonus placeholder is skipped instead (the rest runs).
 */
export function isInactive(ability: Ability): boolean {
  let known = INACTIVE.get(ability);
  if (known === undefined) INACTIVE.set(ability, (known = unbuiltPlaceholders(ability).length > 0));
  return known;
}

/** A face's abilities as the game sees them: the inactive ones left out, built keyword placeholders expanded. */
export function activeAbilities(abilities: readonly Ability[]): readonly Ability[] {
  const kept = abilities.some(isInactive) ? abilities.filter((a) => !isInactive(a)) : abilities;
  return kept.some(isExpanded)
    ? kept.map((a) => (isOneShotLine(a) ? oneShotLine(a) : isGraveyardKeyword(a) ? graveyardActivation(a) : isHarmonize(a) ? harmonizeCost(a) : isImpending(a) ? impendingCost(a) : isMiracle(a) ? miracleCost(a) : isPlot(a) ? plotActivation(a) : isBloodMoon(a) ? bloodMoonStatic(a) : isCounterReplacement(a) ? counterReplacementStatic(a) : isLace(a) ? laceSpell(a) : isDividedDamage(a) ? dividedDamageSpell(a) : isEachTargetDamage(a) ? eachTargetDamageSpell(a) : isPreventAllStatic(a) ? preventAllStatic(a) : isDescribedDamage(a) ? describedDamageAbility(a) : isCopyAbility(a) ? copyAbility(a) : isBlockerFilterStatic(a) ? blockerFilterStatic(a) : isDamageStatic(a) ? damageStatic(a) : isGainControl(a) ? gainControlAbility(a) : isPtCount(a) ? ptCountStatic(a) : isAttachedStatic(a) ? attachedStatic(a) : a))
    : kept;
}

const isHarmonize = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "keyword-harmonize");
const isPlot = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "keyword-plot");
const isImpending = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "keyword-impending");
const isMiracle = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "keyword-miracle");
const isCounterReplacement = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "counter-placement-replacement" && counterReplacementOf(String(e.text ?? "")) !== null);

/**
 * Innkeeper's Talent / Vorinclex ("If you would put one or more counters on a
 * permanent or player, put twice that many ..."), Lae'zel ("... on a creature
 * or planeswalker you control or on yourself, put that many plus one ..."),
 * Pir ("If one or more counters would be put on a permanent your team
 * controls, that many plus one ..."): as the counter replacement the engine
 * runs (REPLACEMENT, MODIFY_COUNTERS). Others (halving, energy, "you get"): null.
 */
export function counterReplacementOf(text: string): { targets: Record<string, unknown>; actorYou: boolean; multiplier: number; plus: number } | null {
  const t = text.trim().toLowerCase().replace(/\.$/, "");
  if (t === "if you would put one or more counters on a permanent or player, put twice that many of each of those kinds of counters on that permanent or player instead")
    return { targets: { $: "ObjectFilter" }, actorYou: true, multiplier: 2, plus: 0 };
  if (t === "if you would put one or more counters on a creature or planeswalker you control or on yourself, put that many plus one of each of those kinds of counters on that permanent or player instead")
    return { targets: { $: "ObjectFilter", types_any: CardType.CREATURE | CardType.PLANESWALKER, controller: ir("ControllerRelation.YOU") }, actorYou: true, multiplier: 1, plus: 1 };
  if (t === "if one or more counters would be put on a permanent your team controls, that many plus one of each of those kinds of counters are put on that permanent instead")
    return { targets: { $: "ObjectFilter", controller: ir("ControllerRelation.YOU") }, actorYou: false, multiplier: 1, plus: 1 };
  return null;
}

/**
 * CR 614.1a ("instead"), CR 122.6 (counters put on): the placeholder as the
 * static counter replacement Doubling Season and Hardened Scales are read as.
 * Departure: the "or player" / "or on yourself" half isn't covered (counters
 * on players don't go through this replacement yet).
 */
function counterReplacementStatic(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effect = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "counter-placement-replacement")!;
  const r = counterReplacementOf(String(effect.text ?? ""))!;
  out = {
    ...a,
    effects: [
      {
        $: "Effect", kind: ir("EffectKind.REPLACEMENT"), replacement_kind: 7, duration: 0,
        targets: r.targets, multiplier: r.multiplier, ...(r.plus !== 0 ? { amount: { $: "Value", constant: r.plus } } : {}),
        ...(r.actorYou ? { actor: { $: "PlayerFilter", scope: ir("PlayerScope.YOU") } } : {}),
        text: String(effect.text ?? ""),
      },
    ],
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

const isLace = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "lace-colour" && laceColourOf(String(e.text ?? "")) !== null);

/** "Target spell or permanent becomes red." (Chaoslace, ...; Moonlace: colorless): the colour, or null. */
export function laceColourOf(text: string): number | null {
  const m = /^target spell or permanent becomes (white|blue|black|red|green|colorless)\.?$/i.exec(text.trim());
  if (m === null) return null;
  const w = m[1]!.toLowerCase();
  return w === "colorless" ? 0 : ANIMATION_COLOURS[w]!;
}

/**
 * The lace cycle as the spell it is: a targeted colour-setting effect with no
 * duration (CR 105.3: an effect may change an object's colour; CR 613.1e,
 * layer 5; CR 611.2a: it lasts indefinitely). Mana symbols are unchanged.
 */
function laceSpell(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effect = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "lace-colour")!;
  out = {
    ...a,
    kind: ir("AbilityKind.SPELL"),
    effects: [
      {
        $: "Effect", kind: ir("EffectKind.SET_COLOR"), is_targeted: true, duration: 0,
        targets: { $: "ObjectFilter", zones: { $set: [Zone.STACK, Zone.BATTLEFIELD] }, is_ability: false },
        colors: laceColourOf(String(effect.text ?? ""))!, text: String(effect.text ?? ""),
      },
    ],
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

const CREATURES = { $: "ObjectFilter", types_all: CardType.CREATURE };
const IN_COMBAT = [
  { $: "ObjectFilter", attacking: true },
  { $: "ObjectFilter", blocking: true },
];

const CREATURES_PLANESWALKERS = { $: "ObjectFilter", types_any: CardType.CREATURE | CardType.PLANESWALKER };
const OPPONENTS = { controller: ir("ControllerRelation.OPPONENT") };

/** What "among ... targets" may point at, by the words after "among <how many>" (CR 115.4: "any target"). */
const DIVIDED_TARGETS: Record<string, Record<string, unknown>> = {
  targets: { $: "ObjectFilter", types_any: CardType.CREATURE | CardType.PLANESWALKER | CardType.BATTLE, includes_players: true },
  "target creatures": CREATURES,
  "target creatures your opponents control": { ...CREATURES, ...OPPONENTS },
  "target creatures and/or planeswalkers": CREATURES_PLANESWALKERS,
  "target creatures and/or planeswalkers your opponents control": { ...CREATURES_PLANESWALKERS, ...OPPONENTS },
  "target attacking creatures": { ...CREATURES, attacking: true },
  "target attacking or blocking creatures": { ...CREATURES, any_of: IN_COMBAT },
  "target attacking or blocking creatures without flying": { ...CREATURES, any_of: IN_COMBAT, lacks_keyword: ["Flying"] },
  "target creatures with flying": { ...CREATURES, has_keyword: ["Flying"] },
  "target white and/or blue creatures": { ...CREATURES, colors_any: Color.WHITE | Color.BLUE },
};

const X_VALUE = { $: "Value", kind: ir("ValueKind.X") };

/**
 * "where X is ...": the X the card defines. CR 601.2d, 608.2d: counted as
 * the division is announced (as it is cast, or the ability put on the
 * stack), and not again.
 */
const DEFINED_X: Record<string, Record<string, unknown>> = {
  "the greatest power among creatures you control as you cast this spell": {
    $: "Value", kind: ir("ValueKind.GREATEST_AMONG"),
    filter: { ...CREATURES, controller: ir("ControllerRelation.YOU") }, operands: [{ $: "Value", kind: ir("ValueKind.POWER") }],
  },
  "the number of creatures on the battlefield as you cast this spell": { $: "Value", kind: ir("ValueKind.COUNT"), filter: CREATURES },
  "the number of mountains you control as you cast this spell": {
    $: "Value", kind: ir("ValueKind.COUNT"), filter: { $: "ObjectFilter", subtypes_all: ["Mountain"], controller: ir("ControllerRelation.YOU") },
  },
  // Lukka, Bound to Ruin; Ureni (a trigger: counted as it goes on the stack, CR 603.3d).
  "the greatest power among creatures you control as you activate this ability": {
    $: "Value", kind: ir("ValueKind.GREATEST_AMONG"),
    filter: { ...CREATURES, controller: ir("ControllerRelation.YOU") }, operands: [{ $: "Value", kind: ir("ValueKind.POWER") }],
  },
  "the number of lands you control": {
    $: "Value", kind: ir("ValueKind.COUNT"), filter: { $: "ObjectFilter", types_all: CardType.LAND, controller: ir("ControllerRelation.YOU") },
  },
  // The source's power (Ravenous Gigantotherium, Vampire Champion Fury): as it is announced.
  "its power": { $: "Value", kind: ir("ValueKind.POWER") },
};

/** Who "deals" it: the source itself, by name ("this"), pronoun or noun (CR 109.5: the object the ability is on). */
const SELF_DEALER = "(?:this|it|he|she|this (?:creature|enchantment|artifact|planeswalker|permanent|vehicle))";

const DIVIDED_RE = new RegExp(
  `^${SELF_DEALER} deals (\\d+|x|x plus \\d+) damage divided as you choose among (one or two|one, two, or three|any number of|up to (?:x|\\d+|two|three|four|five|six|seven|eight)) (targets|target [a-z/ ]+?)(?:, where x is (.+?))?\\.$`,
);

/** The words as the parser's tokens give them ("one , two , or three targets ."), joined back. */
const joined = (text: string): string =>
  text.trim().toLowerCase().replace(/\s+([,.])/g, "$1").replace(/\band or\b/g, "and/or");

/**
 * divided-damage wordings read: "this (it, he, this creature ...) deals N
 * (X, X plus N) damage divided as you choose among one or two / one, two,
 * or three / up to N / any number of targets" (Electrolyze, Forked Bolt,
 * Arc Lightning, Fire Covenant, Pyrokinesis, Rolling Thunder; Inferno
 * Titan, Bogardan Hellkite, Gang of Devils, Mogg Mob, Ral ...), the targets
 * any target or the creatures (and planeswalkers) named, X the spell's own
 * or as "where X is ..." defines it. As the DAMAGE effect, divided (CR
 * 601.2d), with the number of targets: "one or two" as count 2 without
 * up_to (one at least), "up to N" with up_to, "any number of" no count
 * (targetBounds). Null for other wordings (Meteor Swarm's exact "X target
 * creatures", Impact Resonance's damage this turn, "damage equal to ...").
 */
export function dividedDamageOf(text: string): Record<string, unknown> | null {
  const m = DIVIDED_RE.exec(joined(text));
  if (m === null) return null;
  const filter = DIVIDED_TARGETS[m[3]!];
  if (filter === undefined) return null;
  let x: Record<string, unknown> = X_VALUE;
  if (m[4] !== undefined) {
    const defined = DEFINED_X[m[4]];
    if (defined === undefined || !(m[1] === "x" || m[2] === "up to x")) return null;
    x = defined;
  }
  const words = m[1]!;
  const amount = /^\d+$/.test(words)
    ? { $: "Value", constant: Number(words) }
    : words === "x"
      ? x
      : { $: "Value", kind: ir("ValueKind.SUM"), operands: [x], constant: Number(words.slice("x plus ".length)) };
  const among = m[2]!;
  let targets: Record<string, unknown>;
  if (among === "any number of") targets = { ...filter, up_to: true };
  else if (among === "one or two") targets = { ...filter, count: { $: "Value", constant: 2 } };
  else if (among === "one, two, or three") targets = { ...filter, count: { $: "Value", constant: 3 } };
  else {
    const n = among.slice("up to ".length);
    targets = { ...filter, up_to: true, count: n === "x" ? x : { $: "Value", constant: /^\d+$/.test(n) ? Number(n) : NUMBER_WORDS[n]! } };
  }
  return { $: "Effect", kind: ir("EffectKind.DAMAGE"), is_targeted: true, divided: true, amount, targets, text };
}

const EACH_COUNTS: Record<string, Record<string, unknown>> = {
  two: { $: "Value", constant: 2 },
  three: { $: "Value", constant: 3 },
  six: { $: "Value", constant: 6 },
  x: X_VALUE,
};

/**
 * damage-to-each-of-n-targets wordings read: "this deals N (X, five times
 * X) damage to each of [up to] two / three / X targets" (Crackle with
 * Power, Jaya's Immolating Inferno, Fall of the Titans, Firestorm, Meteor
 * Blast, Furious Reprisal, Shower of Coals, Pinnacle of Rage): one targeted
 * DAMAGE whose one "targets" takes that many targets (CR 115.1d, 601.2c: a
 * different object or player for each, CR 115.3), any target each (CR
 * 115.4), and each dealt the whole amount. Null for other wordings.
 */
const EACH_TARGET_RE = new RegExp(`^${SELF_DEALER} deals (\\d+|x|five times x) damage to each of (up to )?(two|three|six|x) targets\\.$`);

export function eachTargetDamageOf(text: string): Record<string, unknown> | null {
  const m = EACH_TARGET_RE.exec(joined(text));
  if (m === null) return null;
  const words = m[1]!;
  const amount = /^\d+$/.test(words)
    ? { $: "Value", constant: Number(words) }
    : words === "x"
      ? X_VALUE
      : { $: "Value", kind: ir("ValueKind.PRODUCT"), operands: [X_VALUE], constant: 5 };
  return {
    $: "Effect", kind: ir("EffectKind.DAMAGE"), is_targeted: true, amount,
    targets: { ...DIVIDED_TARGETS.targets, count: EACH_COUNTS[m[3]!]!, up_to: m[2] !== undefined },
    text,
  };
}

const isEachTargetDamage = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "damage-to-each-of-n-targets" && eachTargetDamageOf(String(e.text ?? "")) !== null);

/** The sentence as the damage it deals: a spell ability on an instant or sorcery (the parser leaves it static). */
function eachTargetDamageSpell(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  out = {
    ...a,
    ...(num(a.kind) === STATIC && a.trigger == null ? { kind: ir("AbilityKind.SPELL") } : {}),
    effects: list(a.effects).map((e) => (num(e.kind) === DUMMY && e.rule === "damage-to-each-of-n-targets" ? eachTargetDamageOf(String(e.text ?? ""))! : e)),
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

const isDividedDamage = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "divided-damage" && dividedDamageOf(String(e.text ?? "")) !== null);

/**
 * The divided-damage sentence as the damage it deals: a spell ability on an
 * instant or sorcery (the parser leaves it static), each target its share of
 * the division announced as the spell is cast (CR 601.2d, 608.2b: an illegal
 * target's share isn't dealt; casting.ts, resolve.ts).
 */
function dividedDamageSpell(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  out = {
    ...a,
    ...(num(a.kind) === STATIC && a.trigger == null ? { kind: ir("AbilityKind.SPELL") } : {}),
    effects: list(a.effects).map((e) => (num(e.kind) === DUMMY && e.rule === "divided-damage" ? dividedDamageOf(String(e.text ?? ""))! : e)),
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

/** The keyword on a GAIN_CONTROL effect that lasts "for as long as you control [its source]" (CR 611.2b). */
export const WHILE_YOU_CONTROL_SOURCE = "while-you-control-source";

const GAIN_CONTROL_TARGETS: Record<string, Record<string, unknown>> = {
  "creature": { types_all: CardType.CREATURE },
  "artifact": { types_all: CardType.ARTIFACT },
  "nonartifact, nonblack creature": { types_all: CardType.CREATURE, types_none: CardType.ARTIFACT, colors_none: Color.BLACK },
  "non-mutant creature": { types_all: CardType.CREATURE, subtypes_none: ["Mutant"] },
  "creature with a +1/+1 counter on it": { types_all: CardType.CREATURE, has_counter: "+1/+1" },
  "vampire": { subtypes_all: ["Vampire"] },
  "thrull": { subtypes_all: ["Thrull"] },
};

/**
 * gain-control wordings read: "Gain control of target <X>[ for as long as
 * <duration>]." as the engine's GAIN_CONTROL (CR 613.1b, layer 2), the
 * duration being one of
 * - none: indefinitely (CR 611.2a; Ritual of the Machine);
 * - "this [creature] remains on the battlefield": until the source leaves
 *   (Duration.WHILE_SOURCE_PERSISTS; Infernal Denizen, Cytoplast Manipulator);
 * - "you control this [creature]": until the source leaves or you lose
 *   control of it, and it stays ended even if you regain it (CR 611.2b;
 *   Olivia Voldaren, Aladdin, Thrull Champion). If you don't
 *   control the source as it resolves, the duration never starts and it does
 *   nothing (CR 611.2b).
 * "Remains tapped", "is enchanted", per-opponent, chosen-by-an-opponent and
 * conditional wordings are not read (they stay inactive). Nor is "this Saga":
 * the parser gives a Saga's chapter I no trigger (a static ability with no
 * chapter), so it could not happen at the right time (CR 714.2b).
 * A spell's effect comes in a static-kind ability (as with the lace cycle);
 * it is read as the spell ability it is (CR 113.3a).
 */
export function gainControlOf(text: string): Record<string, unknown> | null {
  const m = /^gain control of target (.+?)(?: for as long as (.+?))?\.?$/i.exec(text.trim());
  if (m === null) return null;
  const filter = GAIN_CONTROL_TARGETS[m[1]!.toLowerCase()];
  if (filter === undefined) return null;
  const until = (m[2] ?? "").toLowerCase();
  let duration: number;
  let keywords: string[] = [];
  if (until === "") duration = Duration.PERMANENT;
  else if (/^this (creature |artifact )?remains on the battlefield$/.test(until)) duration = Duration.WHILE_SOURCE_PERSISTS;
  else if (/^you control this( creature| artifact)?$/.test(until)) {
    duration = Duration.WHILE_SOURCE_PERSISTS;
    keywords = [WHILE_YOU_CONTROL_SOURCE];
  } else return null;
  return {
    $: "Effect", kind: ir("EffectKind.GAIN_CONTROL"), is_targeted: true, duration,
    targets: { $: "ObjectFilter", ...filter }, ...(keywords.length > 0 ? { keywords } : {}), text,
  };
}

const isGainControl = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "gain-control" && gainControlOf(String(e.text ?? "")) !== null);

/** The ability with its gain-control placeholder read into GAIN_CONTROL (the ability's kind, costs and trigger kept). */
function gainControlAbility(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  out = {
    ...a,
    ...(num(a.kind) === STATIC && a.trigger == null ? { kind: ir("AbilityKind.SPELL") } : {}),
    effects: list(a.effects).map((e) => (num(e.kind) === DUMMY && e.rule === "gain-control" ? gainControlOf(String(e.text ?? ""))! : e)),
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

const YOU_FILTER = { $: "PlayerFilter", scope: 0 };
const yours = (extra: Record<string, unknown>) => ({ $: "ObjectFilter", controller: 1, zones: { $set: [Zone.BATTLEFIELD] }, ...extra });

/**
 * prevent-all-damage wordings read (CR 615.1a: "prevent"), as the engine's
 * PREVENT_DAMAGE (amount 0: all of it): Divine Light, Safe Passage, Endure,
 * Chameleon Blur ("... this turn", as the spell resolves); Mark of Asylum,
 * Crystal Barricade, Blessed Sanctuary, The Wanderer, Drogskol
 * Reinforcements (noncombat damage, while on the battlefield).
 */
export function preventAllOf(text: string): { effect: Record<string, unknown>; thisTurn: boolean } | null {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  const base = { $: "Effect", kind: ir("EffectKind.PREVENT_DAMAGE"), amount: { $: "Value", constant: 0 }, text };
  if (t === "prevent all damage that would be dealt this turn to creatures you control") return { thisTurn: true, effect: { ...base, targets: yours({ types_all: CardType.CREATURE }) } };
  if (t === "prevent all damage that would be dealt to you and creatures you control this turn") return { thisTurn: true, effect: { ...base, players: YOU_FILTER, targets: yours({ types_all: CardType.CREATURE }) } };
  if (t === "prevent all damage that would be dealt to you and permanents you control this turn") return { thisTurn: true, effect: { ...base, players: YOU_FILTER, targets: yours({}) } };
  if (t === "prevent all damage that creatures would deal to players this turn") return { thisTurn: true, effect: { ...base, players: { $: "PlayerFilter", scope: ir("PlayerScope.EACH_PLAYER") }, damage_source: { $: "ObjectFilter", types_all: CardType.CREATURE } } };
  let m = /^prevent all noncombat damage that would be dealt to (other )?creatures you control$/.exec(t);
  if (m !== null) return { thisTurn: false, effect: { ...base, keywords: ["noncombat"], targets: yours({ types_all: CardType.CREATURE, other_than_source: m[1] !== undefined }) } };
  m = /^prevent all noncombat damage that would be dealt to you and (other )?(creatures|permanents) you control$/.exec(t);
  if (m !== null) return { thisTurn: false, effect: { ...base, keywords: ["noncombat"], players: YOU_FILTER, targets: yours({ ...(m[2] === "creatures" ? { types_all: CardType.CREATURE } : {}), other_than_source: m[1] !== undefined }) } };
  m = /^prevent all noncombat damage that would be dealt to ([a-z]+)s you control$/.exec(t);
  if (m !== null && !["creature", "permanent"].includes(m[1]!)) return { thisTurn: false, effect: { ...base, keywords: ["noncombat"], targets: yours({ subtypes_all: [m[1]![0]!.toUpperCase() + m[1]!.slice(1)] }) } };
  return null;
}
const isPreventAllStatic = (a: Ability): boolean => num(a.kind) === STATIC && list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "prevent-all-damage" && preventAllOf(String(e.text ?? ""))?.thisTurn === false);

/** The permanent's "prevent all noncombat damage ..." as the static prevention effect it is (CR 615). */
function preventAllStatic(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effect = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "prevent-all-damage")!;
  out = { ...a, effects: [preventAllOf(String(effect.text ?? ""))!.effect] } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

// -- prevent-damage-if-would-be-dealt, damage-redirect, damage-amount-increase -----------------

const ANY_ZONE = { $set: [] as number[] };
const COLOUR_WORDS: Record<string, number> = { white: Color.WHITE, blue: Color.BLUE, black: Color.BLACK, red: Color.RED, green: Color.GREEN };
const capitalised = (w: string): string => w[0]!.toUpperCase() + w.slice(1);
/** Card-type words, which are not subtypes ("a planeswalker you control"). */
const TYPE_WORDS: ReadonlySet<string> = new Set(["creature", "permanent", "planeswalker", "artifact", "enchantment", "land", "battle", "token", "nontoken", "spell", "source"]);

/**
 * The source a damage replacement watches (CR 609.7: the damage's source),
 * as a filter on `damage_source`; null is any source, undefined an unread
 * wording. "A source" of a colour or controller is any object in any zone
 * (a spell on the stack, a permanent, a card); "a spell" one on the stack
 * (CR 112.1); "a creature" / "an artifact" a permanent (CR 109.2).
 */
function damageSourceOf(s: string): Record<string, unknown> | null | undefined {
  if (s === "a source") return null;
  if (s === "a source an opponent controls") return { $: "ObjectFilter", controller: ir("ControllerRelation.OPPONENT"), zones: ANY_ZONE };
  if (s === "a source you control") return { $: "ObjectFilter", controller: ir("ControllerRelation.YOU"), zones: ANY_ZONE };
  if (s === "a spell") return { $: "ObjectFilter", zones: { $set: [Zone.STACK] }, is_ability: false };
  if (s === "a creature") return { $: "ObjectFilter", types_all: CardType.CREATURE };
  if (s === "an artifact") return { $: "ObjectFilter", types_all: CardType.ARTIFACT };
  const m = /^an? (white|blue|black|red|green) source$/.exec(s);
  if (m !== null) return { $: "ObjectFilter", colors_any: COLOUR_WORDS[m[1]!], zones: ANY_ZONE };
  return undefined;
}

/** Who is dealt the damage: `players` for a player, `targets` for a permanent; null if unread. */
function damageRecipientOf(r: string): { players?: Record<string, unknown>; targets?: Record<string, unknown> } | null {
  if (r === "you") return { players: YOU_FILTER };
  if (r === "equipped creature") return { targets: { $: "ObjectFilter", types_all: CardType.CREATURE, has_attached: { $: "ObjectFilter", source_only: true } } };
  let rest = r;
  let players: Record<string, unknown> | undefined;
  if (rest.startsWith("you or ")) {
    players = YOU_FILTER;
    rest = rest.slice("you or ".length);
  }
  const m = /^(a|another) ([a-z]+)(?: (creature))? you control$/.exec(rest);
  if (m === null) return null;
  const other = m[1] === "another";
  const word = m[2]!;
  let targets: Record<string, unknown>;
  if (m[3] === undefined && word === "permanent") targets = yours({ other_than_source: other });
  else if (m[3] === undefined && word === "creature") targets = yours({ types_all: CardType.CREATURE, other_than_source: other });
  else if (m[3] === undefined && word === "planeswalker") targets = yours({ types_all: CardType.PLANESWALKER, other_than_source: other });
  else if (TYPE_WORDS.has(word)) return null;
  else targets = yours({ ...(m[3] !== undefined ? { types_all: CardType.CREATURE } : {}), subtypes_all: [capitalised(word)], other_than_source: other });
  return players === undefined ? { targets } : { players, targets };
}

/**
 * prevent-damage-if-would-be-dealt (CR 615.1a, 615.6: a static prevention
 * effect, applied each time damage would be dealt), as PREVENT_DAMAGE:
 * "If [source] would deal [combat] damage to [recipient], prevent N of that
 * damage / that damage / half that damage, rounded up (Gisela) / all but N
 * of that damage (Temple Altisaur)", and Plated Pegasus's "prevent 1 damage
 * that spell would deal". Unread: "As long as ..." (Thunderstaff), X
 * amounts (Cover of Winter, Shield of the Avatar), "3 or less" (Callous Giant).
 */
export function preventSomeOf(text: string): Record<string, unknown> | null {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  const base = { $: "Effect", kind: ir("EffectKind.PREVENT_DAMAGE"), text };
  if (t === "if a spell would deal damage to a permanent or player, prevent 1 damage that spell would deal to that permanent or player") {
    return { ...base, amount: { $: "Value", constant: 1 }, damage_source: damageSourceOf("a spell"), players: { $: "PlayerFilter", scope: ir("PlayerScope.EACH_PLAYER") }, targets: { $: "ObjectFilter" } };
  }
  const m = /^if (.+?) would deal (combat )?damage to (.+?), prevent (that damage|half that damage, rounded up|all but (\d+) of that damage|(\d+) of that damage)$/.exec(t);
  if (m === null) return null;
  const source = damageSourceOf(m[1]!);
  const recipient = damageRecipientOf(m[3]!);
  if (source === undefined || recipient === null) return null;
  const how = m[4]!;
  const shape =
    how === "that damage" ? { amount: { $: "Value", constant: 0 } }
    : how.startsWith("half") ? { amount: { $: "Value", constant: 0 }, prevent_share: "half-up" }
    : m[5] !== undefined ? { amount: { $: "Value", constant: Number(m[5]) }, prevent_share: "all-but" }
    : { amount: { $: "Value", constant: Number(m[6]) } };
  if (shape.amount.constant < 0 || (m[6] !== undefined && shape.amount.constant === 0)) return null;
  return { ...base, ...shape, ...(m[2] !== undefined ? { keywords: ["combat"] } : {}), ...(source !== null ? { damage_source: source } : {}), ...recipient };
}

/**
 * damage-redirect (CR 614.9: a redirection effect, a static replacement):
 * "All [combat] damage that would be dealt to you [and other permanents you
 * control] is dealt to this creature / enchanted creature / equipped
 * creature instead" (Pariah, Pariah's Shield, Palisade Giant, Ancient
 * Adamantoise, Protector of the Crown, Empyrial Archangel, With Great
 * Power . . .), as REDIRECT_DAMAGE whose destination is read when the damage
 * would be dealt ("self": the source; "host": what the source is attached
 * to): replacement.ts checks it is still on the battlefield and a battle,
 * creature or planeswalker, or the effect does nothing (CR 614.9). Unread:
 * targeted and "this turn" spells (Mirror Strike, Kor Dirge, Harm's Way),
 * "As long as ... untapped" (Veteran Bodyguard), to a player (Treacherous
 * Link).
 */
export function damageRedirectOf(text: string): Record<string, unknown> | null {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  const m = /^all (combat )?damage that would be dealt to (you|you and other permanents you control) is dealt to (this creature|enchanted creature|equipped creature) instead$/.exec(t);
  if (m === null) return null;
  return {
    $: "Effect",
    kind: ir("EffectKind.REPLACEMENT"),
    replacement_kind: ReplacementKind.REDIRECT_DAMAGE,
    redirect_rule: m[3] === "this creature" ? "self" : "host",
    players: YOU_FILTER,
    ...(m[2] !== "you" ? { targets: yours({ other_than_source: true }) } : {}),
    ...(m[1] !== undefined ? { keywords: ["combat"] } : {}),
    text,
  };
}

/** The reading of one of the three damage-replacement kinds, or null. */
function damageStaticOf(rule: unknown, text: string): Record<string, unknown> | null {
  if (rule === "prevent-damage-if-would-be-dealt") return preventSomeOf(text);
  if (rule === "damage-redirect") return damageRedirectOf(text);
  return null;
}
const DAMAGE_STATICS: ReadonlySet<string> = new Set(["prevent-damage-if-would-be-dealt", "damage-redirect"]);
const isDamageStatic = (a: Ability): boolean => num(a.kind) === STATIC && list(a.effects).some((e) => num(e.kind) === DUMMY && DAMAGE_STATICS.has(String(e.rule)) && damageStaticOf(e.rule, String(e.text ?? "")) !== null);

/** The permanent's damage prevention / redirection / increase as the static replacement it is (CR 614, 615). */
function damageStatic(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effects = list(a.effects).map((e) => (num(e.kind) === DUMMY && DAMAGE_STATICS.has(String(e.rule)) ? (damageStaticOf(e.rule, String(e.text ?? "")) ?? e) : e));
  out = { ...a, effects } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

// -- blocker-filter-restriction (CR 509.1b) --------------------------------------------------

/** A blocking restriction read: whose attack (null: the source itself), which blockers can't block it. */
export interface BlockerFilterRule {
  readonly subject: Record<string, unknown> | null;
  readonly counterpart: Record<string, unknown>;
  readonly thisTurn: boolean;
}

/** Plural creature types as printed in these sentences, to the subtype (no guessed singulars). */
const BLOCKER_TYPES: Record<string, string> = { walls: "Wall", spirits: "Spirit", rogues: "Rogue", slivers: "Sliver", vehicles: "Vehicle", oxen: "Ox" };
const BLOCKER_COLOURS: Record<string, number> = { white: Color.WHITE, blue: Color.BLUE, black: Color.BLACK, red: Color.RED, green: Color.GREEN };
const BLOCKING_KEYWORDS: Record<string, string> = { flying: "Flying", reach: "Reach", defender: "Defender" };
const LT = 2;
const GT = 4;
/** The power of the restriction's source (the attacker, for "this creature"): matching.ts numericHolds reads it from the source. */
const powerThan = (comparison: number) => ({ $: "NumericConstraint", comparison, value: { $: "Value", kind: ir("ValueKind.POWER") } });

/** Whose attack is restricted: null for the source itself ("this creature"); undefined when not read. */
function blockedSubjectOf(words: string): Record<string, unknown> | null | undefined {
  if (words === "this creature" || words === "this" || words === "this vehicle") return null;
  const creature = { $: "ObjectFilter", types_all: CardType.CREATURE, zones: { $set: [Zone.BATTLEFIELD] } };
  if (words === "enchanted creature" || words === "equipped creature") return { ...creature, has_attached: { $: "ObjectFilter", source_only: true } };
  if (words === "creatures you control") return { ...creature, controller: ir("ControllerRelation.YOU") };
  if (words === "black creatures you control") return { ...creature, colors_all: Color.BLACK, controller: ir("ControllerRelation.YOU") };
  if (words === "slivers") return { ...creature, subtypes_all: ["Sliver"] };
  return undefined;
}

/**
 * "except by A and/or B": the blockers that can't block are those that are
 * neither A nor B, so each alternative is negated and the negations joined
 * (every field below is a "none of"). Null for a blocker description not read.
 */
function exceptBlockersOf(words: string): Record<string, unknown> | null {
  const out: { types_none: number; supertypes_none: number; colors_none: number; subtypes_none: string[]; lacks_keyword: string[] } = { types_none: 0, supertypes_none: 0, colors_none: 0, subtypes_none: [], lacks_keyword: [] };
  for (const part of words.split(" and/or ")) {
    let m: RegExpExecArray | null;
    if ((m = /^creatures with ([a-z]+)(?: or ([a-z]+))?$/.exec(part)) !== null) {
      for (const k of [m[1], m[2]]) {
        if (k === undefined) continue;
        const keyword = BLOCKING_KEYWORDS[k];
        if (keyword === undefined) return null;
        out.lacks_keyword.push(keyword);
      }
    } else if (BLOCKER_TYPES[part] !== undefined) out.subtypes_none.push(BLOCKER_TYPES[part]!);
    else if ((m = /^(white|blue|black|red|green) creatures$/.exec(part)) !== null) out.colors_none |= BLOCKER_COLOURS[m[1]!]!;
    else if (part === "artifact creatures") out.types_none |= CardType.ARTIFACT;
    else if (part === "legendary creatures") out.supertypes_none |= ir("Supertype.LEGENDARY");
    else return null;
  }
  const filter: Record<string, unknown> = { $: "ObjectFilter" };
  if (out.types_none) filter.types_none = out.types_none;
  if (out.supertypes_none) filter.supertypes_none = out.supertypes_none;
  if (out.colors_none) filter.colors_none = out.colors_none;
  if (out.subtypes_none.length) filter.subtypes_none = out.subtypes_none;
  if (out.lacks_keyword.length) filter.lacks_keyword = out.lacks_keyword;
  return filter;
}

/** "by X": the blockers named. Null for a description not read. */
function byBlockersOf(words: string): Record<string, unknown> | null {
  if (words === "creatures with greater power") return { $: "ObjectFilter", power: powerThan(GT) };
  if (BLOCKER_TYPES[words] !== undefined) return { $: "ObjectFilter", subtypes_any: [BLOCKER_TYPES[words]!] };
  const m = /^(white|blue|black|red|green) and\/or (white|blue|black|red|green) creatures$/.exec(words);
  if (m !== null) return { $: "ObjectFilter", colors_any: BLOCKER_COLOURS[m[1]!]! | BLOCKER_COLOURS[m[2]!]! };
  // CR 303.4e: "enchanted" is a permanent an Aura is attached to.
  if (words === "enchanted creatures or enchantment creatures")
    return { $: "ObjectFilter", any_of: [{ $: "ObjectFilter", has_attached: { $: "ObjectFilter", subtypes_all: ["Aura"] } }, { $: "ObjectFilter", types_all: CardType.ENCHANTMENT }] };
  return null;
}

/**
 * blocker-filter-restriction wordings read (CR 509.1b: a creature can't
 * block an attacker a restriction forbids it to block), as the engine's
 * BE_BLOCKED restriction with the forbidden blockers as its counterpart
 * (restrictions.ts, asked by combat.ts canBlock): Signal Pest, Silhana
 * Ledgewalker, Dread Warlock, Prowler's Helm, Canopy Cover, Shifting Sliver,
 * Midnight Pathlighter ("... can't be blocked except by ..."); Prehistoric
 * Pet, Ox Drover, Sacred Knight, Temple Thief ("... can't be blocked by
 * ..."); Wandering Wolf, Silumgar Assassin ("Creatures with power less /
 * greater than this creature's power can't block it", the source's power as
 * it is when blockers are declared); Dread Charge ("... this turn ...", a
 * standing restriction as the spell resolves, CR 611.2b; not locked to the
 * creatures there then, as it changes no characteristics, CR 611.2c).
 * Others (the monarch, "no abilities", "don't have a name", conditions): null.
 */
export function blockerFilterOf(text: string): BlockerFilterRule | null {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  let m = /^creatures with power (less|greater) than this creature's power can't block it$/.exec(t);
  if (m !== null) return { subject: null, counterpart: { $: "ObjectFilter", power: powerThan(m[1] === "less" ? LT : GT) }, thisTurn: false };
  m = /^(.+?) can't be blocked( this turn)? (except )?by (.+)$/.exec(t);
  if (m === null) return null;
  const subject = blockedSubjectOf(m[1]!);
  if (subject === undefined) return null;
  const thisTurn = m[2] !== undefined;
  // A "this turn" restriction from a spell names its creatures; "this creature" would be the spell.
  if (thisTurn && subject === null) return null;
  // "Greater power" is than the attacker's, and the filter compares with the source: the same object only for "this creature".
  if (subject !== null && m[4] === "creatures with greater power") return null;
  const counterpart = m[3] !== undefined ? exceptBlockersOf(m[4]!) : byBlockersOf(m[4]!);
  return counterpart === null ? null : { subject, counterpart, thisTurn };
}

const BLOCKER_FILTER: ReadonlySet<string> = new Set(["blocker-filter-restriction"]);
const isBlockerFilterDummy = (e: Effect): boolean => num(e.kind) === DUMMY && e.rule === "blocker-filter-restriction" && blockerFilterOf(String(e.text ?? ""))?.thisTurn === false;
const isBlockerFilterStatic = (a: Ability): boolean => num(a.kind) === STATIC && list(a.effects).some(isBlockerFilterDummy);

/** The permanent's blocking restriction as the static RESTRICTION it is (CR 509.1b, 604.1). */
function blockerFilterStatic(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  out = {
    ...a,
    effects: list(a.effects).map((e) => {
      if (!isBlockerFilterDummy(e)) return e;
      const r = blockerFilterOf(String(e.text ?? ""))!;
      const text = String(e.text ?? "");
      return { $: "Effect", kind: ir("EffectKind.RESTRICTION"), restrictions: [{ $: "Restriction", act: Act.BE_BLOCKED, subject: r.subject, counterpart: r.counterpart, text }], text };
    }),
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

/** A damage amount as the engine's Value: a number, or X (CR 107.3). */
function damageAmount(word: string): Record<string, unknown> {
  return word === "x" ? { $: "Value", kind: ir("ValueKind.X") } : { $: "Value", constant: Number(word) };
}
const damageEffect = (amount: string, extra: Record<string, unknown>, text: string): Record<string, unknown> => ({ $: "Effect", kind: ir("EffectKind.DAMAGE"), amount: damageAmount(amount), text, ...extra });
const ANY_TARGET = { $: "ObjectFilter", types_any: CardType.CREATURE | CardType.PLANESWALKER | CardType.BATTLE, includes_players: true };
const PLAYER_OR_PLANESWALKER = { $: "ObjectFilter", types_all: CardType.PLANESWALKER, includes_players: true };
const TARGET_CREATURE = { $: "ObjectFilter", types_all: CardType.CREATURE };
const playersIn = (scope: string) => ({ $: "PlayerFilter", scope: ir(`PlayerScope.${scope}`) });

/**
 * damage-to-described-recipients wordings read (CR 120.3: damage dealt to a
 * creature, planeswalker or player), as the engine's DAMAGE effects, or null:
 * - "each creature with[out] flying|horsemanship and each player" (Earthquake,
 *   Hurricane, Rolling Earthquake, ...): one effect, so each recipient is dealt
 *   damage once and all of it at the same time (CR 120.3, 608.2h);
 * - "each creature without flying and each planeswalker" (Magmaquake): one set,
 *   so a creature planeswalker with flying is still dealt damage once;
 * - "each opponent and each creature [and planeswalker] they control" (Tectonic
 *   Hazard, Soul Immolation, End the Festivities);
 * - two amounts to two recipients (Char, Arc Trail, Shower of Sparks, Punish the
 *   Enemy): two targeted effects in order, "other" as a distinct target (CR 115.3);
 *   "to you" untargeted;
 * - "... and N damage to that creature's / that permanent's controller".
 * Every other wording (divided, "where X is", "that player or that
 * planeswalker's controller", ...) stays rejected.
 */
export function describedDamageOf(text: string): Record<string, unknown>[] | null {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  const N = "(\\d+|x)";
  let m = new RegExp(`^this deals ${N} damage to each creature (with|without) (flying|horsemanship) and each player$`).exec(t);
  if (m !== null) {
    const kw = m[3] === "flying" ? "Flying" : "Horsemanship";
    return [damageEffect(m[1]!, { targets: { ...TARGET_CREATURE, [m[2] === "with" ? "has_keyword" : "lacks_keyword"]: [kw] }, players: playersIn("EACH_PLAYER") }, text)];
  }
  m = new RegExp(`^this deals ${N} damage to each creature without flying and each planeswalker$`).exec(t);
  if (m !== null) return [damageEffect(m[1]!, { targets: { $: "ObjectFilter", any_of: [{ ...TARGET_CREATURE, lacks_keyword: ["Flying"] }, { $: "ObjectFilter", types_all: CardType.PLANESWALKER }] } }, text)];
  m = new RegExp(`^this deals ${N} damage to each opponent and each creature( and planeswalker)? they control$`).exec(t);
  if (m !== null) {
    const types = m[2] === undefined ? { types_all: CardType.CREATURE } : { types_any: CardType.CREATURE | CardType.PLANESWALKER };
    return [damageEffect(m[1]!, { targets: { $: "ObjectFilter", ...types, controller: ir("ControllerRelation.OPPONENT") }, players: playersIn("EACH_OPPONENT") }, text)];
  }
  m = /^this deals (\d+) damage to any target and (\d+) damage to (you|any other target)$/.exec(t);
  if (m !== null) {
    const second = m[3] === "you" ? { players: playersIn("YOU") } : { targets: ANY_TARGET, is_targeted: true, distinct_from_earlier_targets: true };
    return [damageEffect(m[1]!, { targets: ANY_TARGET, is_targeted: true }, text), damageEffect(m[2]!, second, text)];
  }
  m = /^this deals (\d+) damage to target (creature|player or planeswalker) and (\d+) damage to target (creature|player or planeswalker)$/.exec(t);
  if (m !== null && m[2] !== m[4]) {
    const filter = (w: string) => (w === "creature" ? TARGET_CREATURE : PLAYER_OR_PLANESWALKER);
    return [damageEffect(m[1]!, { targets: filter(m[2]!), is_targeted: true }, text), damageEffect(m[3]!, { targets: filter(m[4]!), is_targeted: true }, text)];
  }
  // "... and N damage to that creature's / that permanent's controller" (Chandra's Outrage,
  // First Volley, Carnival // Carnage, Unleash Shell): the controller of the target the first
  // effect dealt damage to, as last known (CR 608.2h); an illegal target fizzles the spell (CR 608.2b).
  m = /^this deals (\d+) damage to target (creature|creature or planeswalker) and (\d+) damage to that (creature|permanent)'s controller$/.exec(t);
  if (m !== null && (m[2] === "creature") === (m[4] === "creature")) {
    const first = m[2] === "creature" ? TARGET_CREATURE : { $: "ObjectFilter", types_any: CardType.CREATURE | CardType.PLANESWALKER };
    return [damageEffect(m[1]!, { targets: first, is_targeted: true }, text), damageEffect(m[3]!, { players: playersIn("REMEMBERED_CONTROLLER") }, text)];
  }
  return null;
}
const isDescribedDamage = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "damage-to-described-recipients" && describedDamageOf(String(e.text ?? "")) !== null);

/**
 * The placeholder in place: its DAMAGE effects where it stood, the rest kept.
 * An instant's or sorcery's words reach the parser's fallback as a static
 * ability; they are the spell's effect (CR 113.3a), so it becomes a SPELL.
 */
function describedDamageAbility(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effects = list(a.effects).flatMap((e) =>
    num(e.kind) === DUMMY && e.rule === "damage-to-described-recipients" ? (describedDamageOf(String(e.text ?? ""))! as unknown as Effect[]) : [e],
  );
  out = { ...a, ...(num(a.kind) === STATIC ? { kind: ir("AbilityKind.SPELL") } : {}), effects } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

// -- pt-defined-by-count ---------------------------------------------------

type ValueIR = Record<string, unknown>;
const valueOf = (kind: string, extra: ValueIR = {}): ValueIR => ({ $: "Value", kind: ir(`ValueKind.${kind}`), ...extra });
const constantValue = (n: number): ValueIR => valueOf("CONSTANT", { constant: n });
const countValue = (filter: ValueIR): ValueIR => valueOf("COUNT", { filter: { $: "ObjectFilter", ...filter } });
const plusValue = (v: ValueIR, n: number): ValueIR => valueOf("SUM", { operands: [v], constant: n });
/** 1 if any object matches, else 0: one term of "the number of card types among ...". */
const anyValue = (filter: ValueIR): ValueIR => valueOf("MINIMUM", { operands: [constantValue(1), countValue(filter)] });
const PT_ZONES = (...zones: Zone[]): ValueIR => ({ zones: { $set: zones } });
const PT_YOU = ir("ControllerRelation.YOU") as number;
const PT_OPPONENT = ir("ControllerRelation.OPPONENT") as number;
const PT_PLAYERS = (scope: string): ValueIR => ({ $: "PlayerFilter", scope: ir(`PlayerScope.${scope}`) });

/** CR 205.2a: the card types a card in a graveyard, hand or exile can have. */
const PT_CARD_TYPES: readonly number[] = [CardType.ARTIFACT, CardType.BATTLE, CardType.CREATURE, CardType.ENCHANTMENT, CardType.INSTANT, CardType.KINDRED, CardType.LAND, CardType.PLANESWALKER, CardType.SORCERY];
/** CR 205.3i: the basic land types. */
const PT_BASIC_TYPES: readonly string[] = ["Plains", "Island", "Swamp", "Mountain", "Forest"];
const PT_TYPE_WORDS: Record<string, number> = { artifact: CardType.ARTIFACT, creature: CardType.CREATURE, enchantment: CardType.ENCHANTMENT, land: CardType.LAND, instant: CardType.INSTANT, sorcery: CardType.SORCERY, planeswalker: CardType.PLANESWALKER };
const PT_PLURAL_IRREGULAR: Record<string, string> = { Elves: "Elf", Dwarves: "Dwarf", Wolves: "Wolf", Fungi: "Fungus", Treefolk: "Treefolk", Mice: "Mouse", Foxes: "Fox", Sphinxes: "Sphinx", Allies: "Ally", Faeries: "Faerie" };

/** A capitalised subtype named in the plural ("Elves", "Knights", "Forests"), singular; null for other words. */
function subtypeOfPlural(word: string): string | null {
  if (!/^[A-Z][a-z]+$/.test(word)) return null;
  const irregular = PT_PLURAL_IRREGULAR[word];
  if (irregular !== undefined) return irregular;
  return word.endsWith("s") && !word.endsWith("ss") ? word.slice(0, -1) : null;
}

/** "creature", "instant and sorcery", "nonbasic land", "Elf" before "cards": the filter fields, or null. */
function cardQualifier(words: string | undefined): ValueIR | null {
  if (words === undefined) return {};
  const type = PT_TYPE_WORDS[words];
  if (type !== undefined) return { types_all: type };
  if (words === "permanent") return { types_any: PERMANENT_TYPES }; // CR 110.4b
  if (words === "instant and sorcery") return { types_any: CardType.INSTANT | CardType.SORCERY };
  if (words === "nonbasic land") return { types_all: CardType.LAND, supertypes_none: ir("Supertype.BASIC") };
  if (/^[A-Z][a-z]+$/.test(words)) return { subtypes_all: [words] };
  return null;
}

/** "creatures", "green creatures", "face-down creatures", "Forests" before "you control" / "on the battlefield". */
function permanentGroup(words: string): ValueIR | null {
  if (words === "permanents") return {};
  const plural = /^([a-z]+)s$/.exec(words);
  if (plural !== null && PT_TYPE_WORDS[plural[1]!] !== undefined) return { types_all: PT_TYPE_WORDS[plural[1]!] };
  const coloured = /^(white|blue|black|red|green) creatures$/.exec(words);
  if (coloured !== null) return { types_all: CardType.CREATURE, colors_any: ANIMATION_COLOURS[coloured[1]!] };
  if (words === "face-down creatures") return { types_all: CardType.CREATURE, face_down: true }; // CR 708.2
  const subtype = subtypeOfPlural(words);
  return subtype === null ? null : { subtypes_all: [subtype] };
}

/** Where "cards in your graveyard" etc. look: zone and owner (CR 404.1, 400.3: a card is in its owner's graveyard). */
const PT_CARD_PLACES: Record<string, ValueIR> = {
  "in your graveyard": { ...PT_ZONES(Zone.GRAVEYARD), owner: PT_YOU },
  "in your opponents' graveyards": { ...PT_ZONES(Zone.GRAVEYARD), owner: PT_OPPONENT },
  "in all graveyards": PT_ZONES(Zone.GRAVEYARD),
  "you own in exile": { ...PT_ZONES(Zone.EXILE), owner: PT_YOU },
  "you own in exile and in your graveyard": { ...PT_ZONES(Zone.EXILE, Zone.GRAVEYARD), owner: PT_YOU },
  "in your hand": { ...PT_ZONES(Zone.HAND), owner: PT_YOU },
  "in all players' hands": PT_ZONES(Zone.HAND),
};

/** What "the number of <noun>" counts, as a Value; null for nouns not read. */
function countedNoun(noun: string): ValueIR | null {
  let m = /^card types among cards (in your graveyard|in your opponents' graveyards|in all graveyards)$/.exec(noun);
  if (m !== null) {
    const place = PT_CARD_PLACES[m[1]!]!;
    return valueOf("SUM", { operands: PT_CARD_TYPES.map((t) => anyValue({ ...place, types_all: t })) });
  }
  if (noun === "basic land types among lands you control") {
    // CR 305.6 and the domain ability word (CR 207.2c).
    const yours = { ...PT_ZONES(Zone.BATTLEFIELD), controller: PT_YOU, types_all: CardType.LAND };
    return valueOf("SUM", { operands: PT_BASIC_TYPES.map((t) => anyValue({ ...yours, subtypes_all: [t] })) });
  }
  if (noun === "creatures in your party") return valueOf("PARTY_SIZE"); // CR 700.8
  if (noun === "cards in the hand of the opponent with the most cards in hand") return valueOf("CARDS_IN_HAND", { players: PT_PLAYERS("EACH_OPPONENT") });
  if (noun === "cards you've drawn this turn") return valueOf("EVENT_COUNT_THIS_TURN", { event_kinds: [EventKind.DREW_CARD], players: PT_PLAYERS("YOU") });
  m = /^([a-z]+) counters on it$/.exec(noun);
  if (m !== null) return valueOf("COUNTERS", { counter_type: m[1]! });
  m = /^(?:(.+?) )?cards (in your graveyard|in your opponents' graveyards|in all graveyards|you own in exile and in your graveyard|you own in exile|in your hand|in all players' hands)$/.exec(noun);
  if (m !== null) {
    const qualifier = cardQualifier(m[1]);
    return qualifier === null ? null : countValue({ ...PT_CARD_PLACES[m[2]!]!, ...qualifier });
  }
  const battlefield = PT_ZONES(Zone.BATTLEFIELD);
  m = /^creatures you control that are ([A-Z][a-z]+) and\/or ([A-Z][a-z]+)$/.exec(noun);
  if (m !== null) {
    const a = subtypeOfPlural(m[1]!);
    const b = subtypeOfPlural(m[2]!);
    return a === null || b === null ? null : countValue({ ...battlefield, controller: PT_YOU, types_all: CardType.CREATURE, subtypes_any: [a, b] });
  }
  m = /^permanents you control that are ([A-Z][a-z]+) and\/or ([a-z]+)s$/.exec(noun);
  if (m !== null) {
    const subtype = subtypeOfPlural(m[1]!);
    const type = PT_TYPE_WORDS[m[2]!];
    if (subtype === null || type === undefined) return null;
    return countValue({ ...battlefield, controller: PT_YOU, any_of: [{ $: "ObjectFilter", subtypes_all: [subtype] }, { $: "ObjectFilter", types_all: type }] });
  }
  m = /^(.+) (you control|on the battlefield)$/.exec(noun);
  if (m !== null) {
    const group = permanentGroup(m[1]!);
    return group === null ? null : countValue({ ...battlefield, ...(m[2] === "you control" ? { controller: PT_YOU } : {}), ...group });
  }
  return null;
}

/** One quantity: "the number of ...", "your devotion to white", "your life total". */
function ptTerm(words: string): ValueIR | null {
  const m = /^the (?:total )?number of (.+)$/.exec(words);
  if (m !== null) return countedNoun(m[1]!);
  const devotion = /^your devotion to (white|blue|black|red|green)$/.exec(words);
  if (devotion !== null) return valueOf("DEVOTION", { colors: ANIMATION_COLOURS[devotion[1]!] }); // CR 700.5
  // Not read: life totals (Malignus, Scourge of the Skyclaves, Roiling
  // Horror). A life change doesn't mark characteristics stale (actions.ts
  // gainLife/loseLife), so such a P/T would lag behind the life total.
  return null;
}

/** A whole amount: a term, "twice" one, "N plus", "N minus", "half ..., rounded up", or two terms added or subtracted. */
function ptAmount(words: string): ValueIR | null {
  let m = /^(\d+) (plus|minus) (.+)$/.exec(words);
  if (m !== null) {
    const rest = ptAmount(m[3]!);
    if (rest === null) return null;
    return m[2] === "plus" ? plusValue(rest, Number(m[1])) : valueOf("DIFFERENCE", { operands: [constantValue(Number(m[1])), rest] });
  }
  m = /^twice (.+)$/.exec(words);
  if (m !== null) {
    const rest = ptTerm(m[1]!);
    return rest === null ? null : valueOf("PRODUCT", { operands: [rest], constant: 2 });
  }
  m = /^half (.+), rounded (up|down)$/.exec(words);
  if (m !== null) {
    const rest = ptTerm(m[1]!);
    return rest === null ? null : valueOf(m[2] === "up" ? "HALF_ROUNDED_UP" : "HALF_ROUNDED_DOWN", { operands: [rest] });
  }
  const whole = ptTerm(words);
  if (whole !== null) return whole;
  for (const op of [" plus ", " minus "]) {
    for (let at = words.indexOf(op); at >= 0; at = words.indexOf(op, at + 1)) {
      const left = ptTerm(words.slice(0, at));
      const right = left === null ? null : ptTerm(words.slice(at + op.length));
      if (left !== null && right !== null) return valueOf(op === " plus " ? "SUM" : "DIFFERENCE", { operands: [left, right] });
    }
  }
  return null;
}

/**
 * pt-defined-by-count (CR 604.3, 613.4a): "its power and toughness are each
 * equal to the number of ...", "its power is equal to ... and its toughness is
 * equal to that number plus 1", "its power is equal to ...", "its toughness is
 * equal to ...": the Values the characteristic-defining ability sets power and
 * toughness to (null: that one isn't defined here). Values fixed as it entered
 * ("the life paid as it entered", layer 7b), chosen players and colours,
 * "differently named", life totals, craft and exiled-card values aren't
 * read: null.
 */
export function ptCountOf(text: string): { power: ValueIR | null; toughness: ValueIR | null } | null {
  const t = text.trim().replace(/\.$/, "");
  let m = /^its power and toughness are each equal to (.+)$/.exec(t);
  if (m !== null) {
    const v = ptAmount(m[1]!);
    return v === null ? null : { power: v, toughness: v };
  }
  m = /^its power is equal to (.+?) and its toughness is equal to that number plus (\d+)$/.exec(t);
  if (m !== null) {
    const v = ptAmount(m[1]!);
    return v === null ? null : { power: v, toughness: plusValue(v, Number(m[2])) };
  }
  m = /^its (power|toughness) is equal to (.+)$/.exec(t);
  if (m === null || / and its (power|toughness) /.test(m[2]!)) return null;
  const v = ptAmount(m[2]!);
  if (v === null) return null;
  return m[1] === "power" ? { power: v, toughness: null } : { power: null, toughness: v };
}

const isPtCountDummy = (e: Effect): boolean => num(e.kind) === DUMMY && e.rule === "pt-defined-by-count" && ptCountOf(String(e.text ?? "")) !== null;
const isPtCount = (a: Ability): boolean => num(a.kind) === STATIC && list(a.effects).some(isPtCountDummy);

/**
 * The placeholder as the characteristic-defining ability it is (CR 604.3):
 * a static ability that sets the object's own power and/or toughness
 * (SET_PT on itself, the other one UNCHANGED), applied in layer 7a (CR
 * 613.4a) and recomputed whenever characteristics are (CR 611.3a: a static
 * ability's effect isn't locked in). CR 604.3: it functions in all zones, so
 * a Tarmogoyf in hand or in a graveyard has its power and toughness too.
 */
function ptCountStatic(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const unchanged = valueOf("UNCHANGED");
  out = {
    ...a,
    is_characteristic_defining: true,
    functions_in: { $set: [Zone.LIBRARY, Zone.HAND, Zone.BATTLEFIELD, Zone.GRAVEYARD, Zone.STACK, Zone.EXILE, Zone.COMMAND] },
    effects: list(a.effects).map((e) => {
      if (!isPtCountDummy(e)) return e;
      const r = ptCountOf(String(e.text ?? ""))!;
      return {
        $: "Effect", kind: ir("EffectKind.SET_PT"), targets: { $: "ObjectFilter", source_only: true },
        amount: r.power ?? unchanged, amount2: r.toughness ?? unchanged, duration: 0, text: String(e.text ?? ""),
      };
    }),
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

const isBloodMoon = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "nonbasic-lands-are-type" && bloodMoonTypeOf(String(e.text ?? "")) !== null);
/**
 * "The next creature spell you cast this turn can't be countered" (Insist),
 * "The next time a source of your choice would deal damage ..."
 * (Invulnerability) on an instant or sorcery: an instruction followed as the
 * spell resolves (CR 113.3a, 608.2c). The parser leaves a whole line static.
 */
const ONE_SHOT_LINES: ReadonlySet<string> = new Set(["next-spell-rider", "next-time-this-turn"]);
const isOneShotLine = (a: Ability): boolean =>
  num(a.kind) === STATIC && list(a.effects).length > 0 && list(a.effects).every((e) => num(e.kind) === DUMMY && ONE_SHOT_LINES.has(String(e.rule)));

function oneShotLine(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out === undefined) EXPANDED.set(a, (out = { ...a, kind: ir("AbilityKind.SPELL") } as unknown as Ability));
  return out;
}

const isExpanded = (a: Ability): boolean => isOneShotLine(a) || isGraveyardKeyword(a) || isHarmonize(a) || isPlot(a) || isImpending(a) || isMiracle(a) || isBloodMoon(a) || isCounterReplacement(a) || isLace(a) || isDividedDamage(a) || isEachTargetDamage(a) || isPreventAllStatic(a) || isDescribedDamage(a) || isCopyAbility(a) || isBlockerFilterStatic(a) || isDamageStatic(a) || isGainControl(a) || isPtCount(a) || isAttachedStatic(a);

/** "Nonbasic lands are Mountains." (Blood Moon, Harbinger of the Seas): the basic land type, or null. */
export function bloodMoonTypeOf(text: string): string | null {
  const m = /^nonbasic lands are (plains|islands|swamps|mountains|forests)\.?$/i.exec(text.trim());
  if (m === null) return null;
  const w = m[1]!.toLowerCase();
  return w === "plains" ? "Plains" : w[0]!.toUpperCase() + w.slice(1, -1);
}

/**
 * Blood Moon as the static it is: each nonbasic land is the basic land type
 * named. CR 305.7: "If an effect sets a land's subtype to one or more of the
 * basic land types, the land no longer has its old land type. It loses all
 * abilities generated from its rules text, its old land types, and any copy
 * effects affecting that land, and it gains the appropriate mana ability for
 * each new basic land type." That is the engine's SET_TYPE with a basic land
 * type (layers.ts), applied in layer 4 (CR 613.1d).
 */
function bloodMoonStatic(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effect = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "nonbasic-lands-are-type")!;
  const type = bloodMoonTypeOf(String(effect.text ?? ""))!;
  out = {
    ...a,
    effects: [
      {
        $: "Effect", kind: ir("EffectKind.SET_TYPE"),
        targets: { $: "ObjectFilter", types_all: CardType.LAND, supertypes_none: ir("Supertype.BASIC"), zones: { $set: [Zone.BATTLEFIELD] } },
        types: CardType.LAND, keywords: [type], duration: 0, text: String(effect.text ?? ""),
      },
    ],
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

// -- attached-object-static (CR 613.1, 301.5, 303.4) ------------------------------------

/** The object an Aura or Equipment is attached to, as the parser's own readings name it. */
const ATTACHED_OBJECT = (): Record<string, unknown> => ({ $: "ObjectFilter", has_attached: { $: "ObjectFilter", source_only: true } });

/** Keywords the engine carries out when granted by name (the parser's IR for "has flying" etc.). */
const ATTACHED_KEYWORDS = new Set([
  "flying", "first strike", "double strike", "deathtouch", "defender", "haste", "hexproof", "indestructible", "lifelink",
  "menace", "reach", "trample", "vigilance", "shroud", "intimidate", "fear", "shadow", "horsemanship", "skulk", "infect", "wither",
]);

/** "ward {N}" as the parser grants it (Secret Invasion: "Enchanted creature has ward {2}."), CR 702.21a. */
function wardAbility(n: number): Record<string, unknown> {
  return {
    $: "Ability", kind: ir("AbilityKind.TRIGGERED"), keyword: "Ward", text: "Ward",
    trigger: {
      $: "TriggerCondition", event_kinds: { $set: [ir("EventKind.TARGETED")] }, subject: { $: "ObjectFilter", source_only: true },
      source: { $: "ObjectFilter", zones: { $set: [Zone.STACK] }, controller: ir("ControllerRelation.OPPONENT") },
      text: "whenever this becomes the target of a spell or ability an opponent controls",
    },
    effects: [
      {
        $: "Effect", kind: ir("EffectKind.UNLESS_PAYS"), players: { $: "PlayerFilter", scope: ir("PlayerScope.TRIGGER_SOURCE_CONTROLLER") },
        pay_cost: { $: "Cost", components: [{ $: "CostComponent", kind: ir("CostKind.MANA"), mana: { $: "ManaCost", symbols: [{ $: "ManaSymbol", kind: ir("ManaSymbolKind.GENERIC"), generic: n, text: `{${n}}` }] } }] },
        children: [{ $: "Effect", kind: ir("EffectKind.COUNTER_SPELL"), targets: { $: "ObjectFilter", trigger_source: true, zones: { $set: [Zone.STACK] } }, text: "counter that spell or ability" }],
        text: "unless that player pays the ward cost",
      },
    ],
  };
}

const ATTACHED_COLOURS: Record<string, number> = { white: Color.WHITE, blue: Color.BLUE, black: Color.BLACK, red: Color.RED, green: Color.GREEN };

/** One restriction on the attached object, as the parser writes "Enchanted creature can't block." (CR 101.2). */
function attachedRestriction(acts: readonly [string, Record<string, unknown>?][], text: string): Record<string, unknown> {
  return {
    $: "Effect", kind: ir("EffectKind.RESTRICTION"), targets: ATTACHED_OBJECT(), duration: 0, text,
    restrictions: acts.map(([act, extra]) => ({ $: "Restriction", act: ir(`Act.${act}`), subject: ATTACHED_OBJECT(), ...(extra ?? {}), text })),
  };
}

/** Words naming creature types only ("Angel", "Spider Hero"), capitalised as printed (CR 205.3m). */
function creatureTypeWords(words: string): string[] | null {
  const out = words.split(" ");
  return out.every((w) => /^[A-Z][a-z]+(?:-[a-z]+)?$/.test(w) && (subtypeKind(w) & CardType.CREATURE) !== 0) ? out : null;
}

/** The continuous effects one piece of the sentence makes, or null if the piece isn't read. */
/**
 * Clauses that are a rule the engine keeps as a placeholder on the creature itself, read as the creature's own
 * ("This creature can't be blocked by more than one creature.") while the Aura or Equipment is attached: CR 509.1b
 * (max-one-blocker), 509.1c (must-be-blocked-if-able, lure), 509.1a (block-additional-creatures), 506.5 and 508.1c
 * (attack-block-alone-restriction).
 */
const ATTACHED_AS_OWN: Readonly<Record<string, string>> = {
  "can't be blocked by more than one creature": "max-one-blocker",
  "must be blocked if able": "must-be-blocked-if-able",
  "all creatures able to block it do so": "lure",
  "can block an additional creature each combat": "block-additional-creatures",
  "can only attack alone": "attack-block-alone-restriction",
  "can't attack alone": "attack-block-alone-restriction",
};

const BASIC_LAND_TYPES = ["Plains", "Island", "Swamp", "Mountain", "Forest"] as const;

/** n times a count, as the parser writes it ("gets +2/+2 for each artifact you control"). */
function timesCount(n: number, per: Record<string, unknown>): Record<string, unknown> {
  if (n === 0) return { $: "Value", constant: 0 };
  return n === 1 ? per : { $: "Value", kind: ir("ValueKind.PRODUCT"), operands: [{ $: "Value", constant: n }, per] };
}

/** What a "for each ..." counts, for the wordings of the kind's texts; null for any other. */
function attachedCount(words: string): Record<string, unknown> | null {
  const count = (filter: Record<string, unknown>): Record<string, unknown> => ({ $: "Value", kind: ir("ValueKind.COUNT"), filter: { $: "ObjectFilter", ...filter } });
  const you = ir("ControllerRelation.YOU");
  // CR 301.5, 303.4: the Auras and/or Equipment attached to the enchanted or equipped creature, this one included.
  const onIt = /^(Aura|Equipment|Aura and Equipment) attached to it$/.exec(words);
  if (onIt !== null) return count({ subtypes_any: onIt[1]!.split(" and "), attached_to: ATTACHED_OBJECT() });
  if (words === "Aura you control that's attached to a creature") return count({ subtypes_any: ["Aura"], controller: you, attached_to: { $: "ObjectFilter", types_all: CardType.CREATURE } });
  // "for each Plains / Elf / Gate you control": the permanents with that subtype (CR 205.3).
  const typed = /^([A-Z][a-z]+) you control$/.exec(words);
  if (typed !== null && subtypeKind(typed[1]!) !== CardType.NONE) return count({ subtypes_any: [typed[1]!], controller: you });
  // CR 102.3: the source's controller's opponents still in the game.
  if (words === "opponent you have") return { $: "Value", kind: ir("ValueKind.PLAYER_COUNT"), players: { $: "PlayerFilter", scope: ir("PlayerScope.EACH_OPPONENT") } };
  // CR 700.8: the party of the source's controller.
  if (words === "creature in your party") return { $: "Value", kind: ir("ValueKind.PARTY_SIZE") };
  // CR 305.6: each basic land type is counted once, if some land you control has it ("domain").
  if (words === "basic land type among lands you control")
    return { $: "Value", kind: ir("ValueKind.SUM"), operands: BASIC_LAND_TYPES.map((t) => ({ $: "Value", kind: ir("ValueKind.MINIMUM"), operands: [{ $: "Value", constant: 1 }, count({ types_all: CardType.LAND, subtypes_any: [t], controller: you })] })) };
  // CR 105.1, 202.2: the colours the enchanted or equipped creature has (layer 5, before 7c).
  if (words === "of its colors") return { $: "Value", kind: ir("ValueKind.COLOURS_AMONG"), filter: ATTACHED_OBJECT() };
  // CR 122.1: counters of any kind on the enchanted or equipped creature.
  if (words === "counter on it") return { $: "Value", kind: ir("ValueKind.COUNTERS"), counter_type: ANY_COUNTER, filter: ATTACHED_OBJECT() };
  // CR 122.1: counters of any kind on the Aura or Equipment itself.
  if (words === "counter on this Equipment" || words === "counter on this Aura") return { $: "Value", kind: ir("ValueKind.COUNTERS"), counter_type: ANY_COUNTER };
  return null;
}

const ATTACHED_CARD_TYPES: Readonly<Record<string, CardType>> = { artifact: CardType.ARTIFACT, creature: CardType.CREATURE, enchantment: CardType.ENCHANTMENT, land: CardType.LAND };

/**
 * "is a [colour] [subtypes] [card types] [with base power and toughness N/M] [with "ability"] [in addition to its
 * other types]" with at least one card type or a base power and toughness (the plainer "is a Zombie" and "is a Ninja
 * in addition to its other types" are read below). undefined: not such a phrase; null: one not read.
 *
 * CR 205.1a: a card type set replaces the old ones, a subtype set replaces those of its kind (and the subtypes of a
 * card type it no longer has go). CR 205.1b: "in addition to its other types" keeps them all; "[creature type]
 * artifact creature" keeps the old card types and replaces only the creature types, which the engine can't express:
 * read only where the text adds that it loses all other card types (Darksteel Mutation), where it is 205.1a's.
 * CR 205.3d: a subtype must go with one of the card types it is given. Colour: 105.2c, 613.1e; base power and
 * toughness: 613.4b; a quoted ability: 613.1f.
 */
function attachedTypePhrase(p: string, read: AttachedRead, quotes: readonly string[]): Record<string, unknown>[] | null | undefined {
  const words = /^is an? (.+)$/.exec(p);
  if (words === null) return undefined;
  let rest = words[1]!;
  // CR 205.1b: "in addition to its other types", or "that's still a [type]".
  // ... and CR 105.3: "in addition to its other colors and types" keeps its colours too.
  const addition = / in addition to its other (?:creature |colors and )?types$| that's still an? (?:land|artifact|enchantment|creature)$/.exec(rest);
  const adding = addition !== null;
  const addsColours = addition !== null && addition[0].includes("colors");
  if (addition !== null) rest = rest.slice(0, addition.index);
  let quote: string | undefined;
  const q = / with QUOTE(\d+)$/.exec(rest);
  if (q !== null) {
    quote = quotes[Number(q[1])];
    rest = rest.slice(0, q.index);
  }
  let base: [number, number] | undefined;
  const b = / with base power and toughness (\d+)\/(\d+)$/.exec(rest);
  if (b !== null) {
    base = [Number(b[1]), Number(b[2])];
    rest = rest.slice(0, b.index);
  }
  const tokens = rest.split(" ");
  // "is a 5/6 green Treefolk creature": base power and toughness (CR 613.4b).
  const size = /^(\d+)\/(\d+)$/.exec(tokens[0] ?? "");
  if (size !== null) {
    if (base !== undefined) return null;
    base = [Number(size[1]), Number(size[2])];
    tokens.shift();
  }
  let colour: number | undefined;
  if (tokens[0] === "colorless") colour = Color.NONE;
  else if (tokens[0] !== undefined && ATTACHED_COLOURS[tokens[0]] !== undefined) colour = ATTACHED_COLOURS[tokens[0]];
  if (colour !== undefined) tokens.shift();
  let types: CardType = CardType.NONE;
  const subtypes: string[] = [];
  for (const w of tokens) {
    const cardType = ATTACHED_CARD_TYPES[w];
    if (cardType !== undefined) types |= cardType;
    // Subtypes come first ("Insect artifact creature").
    else if (/^[A-Z][a-z]+$/.test(w) && types === CardType.NONE && subtypeKind(w) !== CardType.NONE) subtypes.push(w);
    else return undefined;
  }
  if (types === CardType.NONE && base === undefined && quote === undefined && !addsColours) return undefined;
  // CR 305.7 when an effect makes something a land and sets a basic land type (Song of the Dryads): whether a
  // nonland permanent then also loses its abilities isn't settled here; not read.
  if ((types & CardType.LAND) !== 0 && subtypes.some((s) => (BASIC_LAND_TYPES as readonly string[]).includes(s))) return null;
  if (subtypes.some((s) => (subtypeKind(s) & (types === CardType.NONE ? CardType.CREATURE : types)) === 0)) return null;
  const artifactCreature = (types & (CardType.ARTIFACT | CardType.CREATURE)) === (CardType.ARTIFACT | CardType.CREATURE);
  if (!adding && artifactCreature && !read.losesOtherTypes) return null;
  const target = ATTACHED_OBJECT;
  const out: Record<string, unknown>[] = [];
  if (types !== CardType.NONE || subtypes.length > 0)
    out.push({ $: "Effect", kind: ir("EffectKind.ADD_TYPE"), ...(adding ? {} : { rule: "replaces-types" }), targets: target(), duration: 0, ...(types !== CardType.NONE ? { types } : {}), keywords: subtypes, text: p });
  if (colour !== undefined) out.push({ $: "Effect", kind: ir("EffectKind.SET_COLOR"), ...(addsColours ? { rule: "adds-colours" } : {}), targets: target(), duration: 0, colors: colour, text: p });
  if (base !== undefined) out.push({ $: "Effect", kind: ir("EffectKind.SET_PT"), targets: target(), amount: { $: "Value", constant: base[0] }, amount2: { $: "Value", constant: base[1] }, duration: 0, text: p });
  if (quote !== undefined) {
    const ability = ATTACHED_QUOTED[quote];
    if (ability === undefined || ability.length !== 1) return null;
    out.push({ $: "Effect", kind: ir("EffectKind.GRANT_ABILITY"), targets: target(), duration: 0, granted_abilities: [{ ...(structuredClone(ability[0]) as unknown as Record<string, unknown>), is_characteristic_defining: false, functions_in: undefined }], text: p });
  }
  return out;
}

function attachedPiece(piece: string, read: AttachedRead, quotes: readonly string[]): Record<string, unknown>[] | null {
  const p = piece.trim();
  const lower = p.toLowerCase();
  const target = ATTACHED_OBJECT;
  // "gets an additional +2/+0" (Taste for Mayhem, after the Aura's own "gets +2/+0"): one more modification.
  let m = /^gets (?:an additional )?([+-]\d+)\/([+-]\d+)$/.exec(p);
  // CR 613.4c, layer 7c.
  if (m !== null) return [{ $: "Effect", kind: ir("EffectKind.MODIFY_PT"), targets: target(), amount: { $: "Value", constant: Number(m[1]) }, amount2: { $: "Value", constant: Number(m[2]) }, duration: 0, text: p }];
  m = /^has base power and toughness (\d+)\/(\d+)$/.exec(p);
  // CR 613.4b, layer 7b.
  if (m !== null) return [{ $: "Effect", kind: ir("EffectKind.SET_PT"), targets: target(), amount: { $: "Value", constant: Number(m[1]) }, amount2: { $: "Value", constant: Number(m[2]) }, duration: 0, text: p }];
  // CR 613.4b: the base power alone; the toughness is left as it is.
  m = /^has base power (\d+)$/.exec(p);
  if (m !== null) return [{ $: "Effect", kind: ir("EffectKind.SET_PT"), targets: target(), amount: { $: "Value", constant: Number(m[1]) }, amount2: { $: "Value", kind: ir("ValueKind.UNCHANGED") }, duration: 0, text: p }];
  m = /^has (.+)$/.exec(p);
  if (m !== null) {
    // CR 613.1f, layer 6: keyword abilities granted as the parser grants them.
    const granted: Record<string, unknown>[] = [];
    for (const word of m[1]!.split("|")) {
      const w = word.trim();
      const ward = /^ward \{(\d+)\}$/.exec(w);
      const quote = /^QUOTE(\d+)$/.exec(w);
      // A quoted ability, as the parser reads it as the creature's own (CR 113.1a, 613.1f); granted, it is no
      // characteristic-defining ability (CR 604.3a).
      if (quote !== null) {
        const ability = ATTACHED_QUOTED[quotes[Number(quote[1])]!];
        if (ability === undefined || ability.length !== 1) return null;
        granted.push({ ...(structuredClone(ability[0]) as unknown as Record<string, unknown>), is_characteristic_defining: false, functions_in: undefined });
      } else if (ward !== null) granted.push(wardAbility(Number(ward[1])));
      else if (ATTACHED_KEYWORDS.has(w)) granted.push({ $: "Ability", kind: STATIC, text: w, keyword: w });
      else return null;
    }
    return [{ $: "Effect", kind: ir("EffectKind.GRANT_ABILITY"), targets: target(), duration: 0, granted_abilities: granted, text: p }];
  }
  // CR 701.15b: goaded by the Aura's or Equipment's controller while attached (`staticGoaders`, read in combat.ts).
  if (lower === "is goaded") {
    read.goaded = true;
    return [];
  }
  // CR 509.1b, 509.1c: the blocking rules the engine keeps as placeholders on the attacker (`hasPlaceholder`); here
  // they hold for the attached creature while it is attached (`attachedPlaceholders`).
  const asOwn = ATTACHED_AS_OWN[lower];
  if (asOwn !== undefined) {
    read.placeholders.push({ rule: asOwn, text: `This creature ${lower}.` });
    return [];
  }
  // CR 701.26b: an effect that says it can't become untapped, in its untap step or otherwise.
  if (lower === "can't become untapped") return [attachedRestriction([["UNTAP"]], p)];
  // CR 509.1b: "you" is the Aura's controller (the restriction's).
  // CR 509.1b: "can't block Detectives".
  const blocks = /^can't block ([A-Z][a-z]+)s$/.exec(p);
  if (blocks !== null && (subtypeKind(blocks[1]!) & CardType.CREATURE) !== 0)
    return [attachedRestriction([["BLOCK", { counterpart: { $: "ObjectFilter", types_all: CardType.CREATURE, subtypes_any: [blocks[1]!] } }]], p)];
  if (lower === "can't block creatures you control") return [attachedRestriction([["BLOCK", { counterpart: { $: "ObjectFilter", controller: ir("ControllerRelation.YOU") } }]], p)];
  // CR 613.4c, 611.3a: a count, read again whenever the power and toughness are.
  m = /^gets ([+-]\d+)\/([+-]\d+) for each (.+)$/.exec(p);
  if (m !== null) {
    const per = attachedCount(m[3]!);
    // Other counts are the parser's (ATTACHED_CLAUSES, below).
    if (per !== null) return [{ $: "Effect", kind: ir("EffectKind.MODIFY_PT"), targets: target(), amount: timesCount(Number(m[1]), per), amount2: timesCount(Number(m[2]), per), duration: 0, text: p }];
  }
  // CR 508.1d, as the parser reads "Enchanted creature attacks each combat if able." (Skin Invasion).
  if (lower === "attacks each combat if able") return [{ $: "Effect", kind: ir("EffectKind.GRANT_ABILITY"), targets: target(), duration: 0, keywords: ["Attacks each combat if able"], text: p }];
  // CR 509.1c: the requirement the engine reads from the ability (restrictions.ts BLOCKS_IF_ABLE).
  if (lower === "blocks each combat if able") return [{ $: "Effect", kind: ir("EffectKind.GRANT_ABILITY"), targets: target(), duration: 0, keywords: [BLOCKS_IF_ABLE], text: p }];
  // CR 508.1c, 509.1b, 509.1c (101.2: "can't" wins).
  if (lower === "can't attack or block") return [attachedRestriction([["ATTACK"], ["BLOCK"]], p)];
  if (lower === "can't attack") return [attachedRestriction([["ATTACK"]], p)];
  if (lower === "can't block") return [attachedRestriction([["BLOCK"]], p)];
  if (lower === "can't be blocked") return [attachedRestriction([["BE_BLOCKED"]], p)];
  if (lower === "can't attack you or planeswalkers you control")
    return [attachedRestriction([["ATTACK_PLAYER", { players: { $: "PlayerFilter" } }], ["ATTACK_PLANESWALKER", { counterpart: { $: "ObjectFilter", types_all: CardType.PLANESWALKER, controller: ir("ControllerRelation.YOU") } }]], p)];
  // CR 502.3: it isn't untapped during its controller's untap step.
  if (lower === "doesn't untap during its controller's untap step") return [attachedRestriction([["UNTAP_DURING_UNTAP_STEP"]], p)];
  // CR 602.5: its activated abilities (mana and loyalty abilities among them, CR 605.1a, 606.3) can't be activated.
  if (lower === "its activated abilities can't be activated") return [attachedRestriction([["ACTIVATE_ABILITY"], ["ACTIVATE_MANA_ABILITY"], ["ACTIVATE_LOYALTY_ABILITY"]], p)];
  if (lower === "its activated abilities can't be activated unless they're mana abilities") return [attachedRestriction([["ACTIVATE_ABILITY"], ["ACTIVATE_LOYALTY_ABILITY"]], p)];
  // CR 613.1f, layer 6: all its abilities, including ones granted earlier (CR 613.7).
  if (lower === "loses all abilities") return [{ $: "Effect", kind: ir("EffectKind.REMOVE_ABILITIES"), targets: target(), duration: 0, text: p }];
  // CR 205.4, 613.1d: a supertype added.
  // CR 613.1f: "loses all other abilities", with or without the card types and creature types (taken by the type
  // phrase, `losesOtherTypes`).
  if (/^loses all other (?:abilities|abilities, card types, and creature types|card types and abilities)$/.test(lower))
    return [{ $: "Effect", kind: ir("EffectKind.REMOVE_ABILITIES"), rule: "all-other-abilities", targets: target(), duration: 0, text: p }];
  // What a card type set by the same sentence does anyway (CR 205.1a); `losesOtherTypes` asks for that type phrase.
  if (lower === "loses all other card types") return [];
  const typed = attachedTypePhrase(p, read, quotes);
  if (typed !== undefined) return typed;
  if (lower === "is legendary") return [{ $: "Effect", kind: ir("EffectKind.ADD_TYPE"), targets: target(), duration: 0, supertypes: ir("Supertype.LEGENDARY"), text: p }];
  // CR 105.3, 613.1e: its colour is set ("is black").
  m = /^is (white|blue|black|red|green)$/.exec(p);
  if (m !== null) return [{ $: "Effect", kind: ir("EffectKind.SET_COLOR"), targets: target(), duration: 0, colors: ATTACHED_COLOURS[m[1]!], text: p }];
  // CR 205.1b, 613.1d: "is a Knight in addition to its other types" adds creature types; "is an artifact ..." a card type.
  m = /^is an? (.+) in addition to its other (?:creature )?types$/.exec(p);
  if (m !== null) {
    if (m[1] === "artifact") return [{ $: "Effect", kind: ir("EffectKind.ADD_TYPE"), targets: target(), duration: 0, types: CardType.ARTIFACT, text: p }];
    const legendary = m[1]!.startsWith("legendary ");
    const types = creatureTypeWords(legendary ? m[1]!.slice("legendary ".length) : m[1]!);
    if (types === null) return null;
    return [{ $: "Effect", kind: ir("EffectKind.ADD_TYPE"), targets: target(), duration: 0, keywords: types, ...(legendary ? { supertypes: ir("Supertype.LEGENDARY") } : {}), text: p }];
  }
  // CR 205.1a, 613.1d (and 105.3, 613.1e): "is a [colour] Zombie" sets its creature types (and colour); its card types stay.
  m = /^is an? (?:(white|blue|black|red|green) )?([A-Z][A-Za-z -]*)$/.exec(p);
  if (m !== null) {
    const types = creatureTypeWords(m[2]!);
    if (types === null) return null;
    const out: Record<string, unknown>[] = [{ $: "Effect", kind: ir("EffectKind.ADD_TYPE"), rule: "replaces-types", targets: target(), duration: 0, keywords: types, text: p }];
    if (m[1] !== undefined) out.push({ $: "Effect", kind: ir("EffectKind.SET_COLOR"), targets: target(), duration: 0, colors: ATTACHED_COLOURS[m[1]], text: p });
    return out;
  }
  // The clause as the parser reads it alone on an Aura (attached_clauses.ts: "for each" counts, blocking restrictions).
  const known = ATTACHED_CLAUSES[p];
  if (known !== undefined) return structuredClone(known) as unknown as Record<string, unknown>[];
  // CR 509.1b: "can't be blocked except by Walls / creatures with flying", as blocker-filter-restriction reads it.
  const blocked = /^can't be blocked (?:except )?by /.test(lower) ? blockerFilterOf(`enchanted creature ${lower}`) : null;
  if (blocked !== null && !blocked.thisTurn)
    return [{ $: "Effect", kind: ir("EffectKind.RESTRICTION"), targets: target(), duration: 0, text: p, restrictions: [{ $: "Restriction", act: Act.BE_BLOCKED, subject: blocked.subject, counterpart: blocked.counterpart, text: p }] }];
  return null;
}

const ATTACHED_PIECE_START = /^(?:gets|has|is|can't|can|doesn't|loses|attacks|blocks|must|its activated|all creatures able to block it)\b/;

interface AttachedRead {
  goaded: boolean;
  /** "it loses all other card types (and creature types)": a type set by "is a ... artifact creature" replaces the old ones. */
  readonly losesOtherTypes: boolean;
  /** Rules kept as placeholders that hold for the attached creature, worded as its own ("This creature can only attack alone"). */
  placeholders: AttachedPlaceholder[];
}

interface AttachedPlaceholder {
  readonly rule: string;
  readonly text: string;
}

/**
 * "Enchanted creature gets +2/+2, has menace, and is goaded." and the like:
 * the sentence split into its comma/"and" pieces, each read as the
 * continuous effect, restriction or requirement the parser builds for that
 * piece alone ("Equipped creature gets +2/+0.", "Enchanted creature can't
 * block."), all from one static ability of the Aura or Equipment, with its
 * timestamp (CR 613.7e). Null unless every piece is read.
 */
export function attachedStaticOf(text: string): { effects: Record<string, unknown>[]; goaded: boolean; placeholders: AttachedPlaceholder[]; condition?: Condition } | null {
  const either = attachedOtherwiseOf(text);
  if (either !== undefined) return either;
  // "Enchanted creature gets an additional +2/+0 as long as you have no cards in hand." (Taste for Mayhem): the condition
  // is the whole ability's, asked at every moment (CR 611.3a), as the parser reads it (attached_clauses.ts); only
  // conditions about the Aura's controller and the game, none about the creature itself.
  const standing = /^(.+?) as long as (.+?)\.?$/i.exec(text.trim());
  if (standing !== null && ATTACHED_CONDITIONS[standing[2]!] !== undefined) {
    const read = attachedStaticOf(`${standing[1]}.`);
    if (read === null || read.goaded || read.placeholders.length > 0 || read.condition !== undefined) return null;
    return { ...read, condition: ATTACHED_CONDITIONS[standing[2]!] };
  }
  // "Equipped creatures you control have flying and haste." (Dalakos): each creature you control with an Equipment
  // attached to it (CR 301.5), keywords only.
  const each = /^equipped creatures you control have ([a-z ,]+?)\.?$/i.exec(text.trim());
  if (each !== null) {
    const read = attachedStaticOf(`Equipped creature has ${each[1]}.`);
    if (read === null || read.effects.some((e) => num(e.kind as never) !== ir("EffectKind.GRANT_ABILITY") || list(e.granted_abilities as never).some((a) => !ATTACHED_KEYWORDS.has(String((a as Ability).keyword))))) return null;
    const equipped = { $: "ObjectFilter", types_all: CardType.CREATURE, controller: ir("ControllerRelation.YOU"), has_attached: { $: "ObjectFilter", subtypes_any: ["Equipment"] } };
    return { ...read, effects: read.effects.map((e) => ({ ...e, targets: equipped })) };
  }
  // "Enchanted land is a Mountain, Forest, and Plains." (Lush Growth): a land's subtypes set to basic land types (CR
  // 305.7): it loses its other land types and the abilities from its rules text and has each type's mana ability, its
  // other types kept (layer 4; SET_TYPE's basic land type form, as for Blood Moon).
  const basics = /^[Ee]nchanted land is an? ((?:Plains|Island|Swamp|Mountain|Forest)(?:,? (?:and )?(?:Plains|Island|Swamp|Mountain|Forest))*)\.?$/.exec(text.trim());
  if (basics !== null) {
    const words = basics[1]!.match(/Plains|Island|Swamp|Mountain|Forest/g)!;
    return { effects: [{ $: "Effect", kind: ir("EffectKind.SET_TYPE"), targets: ATTACHED_OBJECT(), types: CardType.LAND, keywords: words, duration: 0, text: text.trim() }], goaded: false, placeholders: [] };
  }
  // The noun only says what the Aura can enchant (CR 303.4a); the effect is on the object it's attached to.
  const m = /^(?:enchanted (?:creature|permanent|artifact|land)|equipped creature) (.+?)\.?$/i.exec(text.trim());
  if (m === null) return null;
  // "power and toughness" is one phrase; protect it from the "and" split.
  const body = m[1]!
    .replace(/power and toughness/g, "power&toughness")
    .replace(/Aura and Equipment/g, "Aura&Equipment")
    .replace(/colors and types/g, "colors&types")
    .replace(/loses all other abilities, card types, and creature types/g, "loses all other abilities&card types&creature types")
    .replace(/loses all other card types and abilities/g, "loses all other card types&abilities");
  // Quoted abilities are kept whole: "has "Whenever this creature attacks, you gain 1 life," and ...".
  const quotes: string[] = [];
  const unquoted = body
    .replace(/"([^"]*)"/g, (_, q: string) => `QUOTE${quotes.push(q.replace(/,$/, "")) - 1}`)
    // A second sentence about the same creature (Draconic Destiny: '... "{1}: ... end of turn." It's a Dragon ...').
    .replace(/(QUOTE(\d+)) It's /, (all, token: string, n: string) => (quotes[Number(n)]!.endsWith(".") ? `${token}, is ` : all));
  if (unquoted.includes('"')) return null;
  // Aspect of Wolf: "gets +X/+Y, where X is half the number of Forests you control, rounded down, and Y is half the
  // number of Forests you control, rounded up" (CR 107.1a: the text says which way to round).
  const halves = /^gets \+X\/\+Y, where X is half the number of (Plains|Islands|Swamps|Mountains|Forests) you control, rounded (down|up), and Y is half the number of \1 you control, rounded (down|up)$/.exec(unquoted);
  if (halves !== null) {
    const per = attachedCount(`${halves[1] === "Plains" ? "Plains" : halves[1]!.slice(0, -1)} you control`);
    if (per === null) return null;
    const half = (way: string) => ({ $: "Value", kind: ir(way === "down" ? "ValueKind.HALF_ROUNDED_DOWN" : "ValueKind.HALF_ROUNDED_UP"), operands: [per] });
    return { effects: [{ $: "Effect", kind: ir("EffectKind.MODIFY_PT"), targets: ATTACHED_OBJECT(), amount: half(halves[2]!), amount2: half(halves[3]!), duration: 0, text: unquoted }], goaded: false, placeholders: [] };
  }
  const pieces: string[] = [];
  for (const raw of unquoted.split(/,\s*(?:and\s+)?|\s+and\s+/)) {
    const part = raw
      .trim()
      .replace(/^it (?=loses )/, "")
      .replace("power&toughness", "power and toughness")
      .replace("Aura&Equipment", "Aura and Equipment")
      .replace("colors&types", "colors and types")
      .replace("abilities&card types&creature types", "abilities, card types, and creature types")
      .replace("card types&abilities", "card types and abilities");
    if (part === "") return null;
    if (ATTACHED_PIECE_START.test(part)) pieces.push(part);
    // A keyword list goes on ("has flying, vigilance, and lifelink").
    else if (pieces.length > 0 && /^has (?!base )/.test(pieces[pieces.length - 1]!)) pieces[pieces.length - 1] += `|${part}`;
    else return null;
  }
  if (pieces.length < 1) return null;
  const read: AttachedRead = { goaded: false, placeholders: [], losesOtherTypes: /loses all other (?:abilities, )?card types/.test(m[1]!) };
  const effects: Record<string, unknown>[] = [];
  for (const piece of pieces) {
    const out = attachedPiece(piece, read, quotes);
    if (out === null) return null;
    effects.push(...out);
  }
  // Layer 6 in one ability: a loss beside a grant of the same ability (or of all abilities) would depend on their
  // order (CR 613.7); not read. "has defender and loses flying" is the same in either order. "Loses all other
  // abilities" says the order: everything but what this ability gives is lost, so that loss goes first.
  // "loses all other card types" only beside a type phrase that sets them (CR 205.1a).
  if (read.losesOtherTypes && !effects.some((e) => e.rule === "replaces-types" && num(e.types as never) !== CardType.NONE)) return null;
  const others = effects.filter((e) => e.rule === "all-other-abilities");
  if (others.length > 0) {
    for (const e of others) delete e.rule;
    effects.splice(0, effects.length, ...others, ...effects.filter((e) => !others.includes(e)));
  }
  const removes = effects.filter((e) => num(e.kind as never) === ir("EffectKind.REMOVE_ABILITIES") && !others.includes(e));
  const grants = effects.filter((e) => num(e.kind as never) === ir("EffectKind.GRANT_ABILITY"));
  if (removes.length > 0 && grants.length > 0) {
    const lost = removes.flatMap((e) => strs(e.keywords as never).map((k) => k.toLowerCase()));
    if (removes.some((e) => strs(e.keywords as never).length === 0)) return null;
    const given = grants.flatMap((e) => [...strs(e.keywords as never), ...(list(e.granted_abilities as never) as Ability[]).map((a) => abilityKeyword(a))].map((k) => k.toLowerCase()));
    if (given.some((k) => k === "" || lost.includes(k))) return null;
  }
  return { effects, goaded: read.goaded, placeholders: read.placeholders };
}

const isAttachedStatic = (a: Ability): boolean => num(a.kind) === STATIC && list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "attached-object-static" && attachedStaticOf(String(e.text ?? "")) !== null);

/**
 * The Aura's or Equipment's static ability as the pieces it is made of. A
 * goad piece keeps the placeholder in the ability, where `staticGoaders`
 * finds it (it is no continuous effect: CR 701.15b, goaded is a designation).
 */
function attachedStatic(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effect = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "attached-object-static")!;
  const read = attachedStaticOf(String(effect.text ?? ""))!;
  const own = a.static_condition !== undefined && num(a.static_condition.kind) !== 0 ? a.static_condition : undefined;
  const condition = read.condition === undefined ? own : own === undefined ? read.condition : ({ $: "Condition", kind: ir("ConditionKind.AND"), operands: [own, read.condition] } as unknown as Condition);
  out = { ...a, ...(condition !== undefined ? { static_condition: condition } : {}), effects: [...read.effects, ...(read.goaded || read.placeholders.length > 0 ? [effect] : [])] } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

/**
 * CR 701.15b: the players goading this creature through a static "is
 * goaded" of an Aura or Equipment attached to it: that permanent's
 * controller, while it is attached and has the ability.
 */
export function staticGoaders(game: Game, obj: GameObject): PlayerId[] {
  const out: PlayerId[] = [];
  for (const [attachment, read] of attachedReads(game, obj)) if (read.goaded && !out.includes(attachment.controller)) out.push(attachment.controller);
  return out;
}

/** The attached-object statics in force on `obj`: each Aura or Equipment attached to it that has one, with its reading. */
function attachedReads(game: Game, obj: GameObject): [GameObject, NonNullable<ReturnType<typeof attachedStaticOf>>][] {
  const out: [GameObject, NonNullable<ReturnType<typeof attachedStaticOf>>][] = [];
  for (const id of obj.attachments) {
    const attachment = game.objects.get(id);
    if (attachment === undefined || attachment.zone !== Zone.BATTLEFIELD || attachment.phasedOut || attachment.attachedTo !== obj.id) continue;
    for (const ability of characteristicsOf(game, attachment).abilities as readonly Ability[]) {
      if (!functionsHere(attachment, ability) || !standingConditionHolds(game, attachment, ability)) continue;
      for (const e of list(ability.effects)) {
        if (num(e.kind) !== DUMMY || e.rule !== "attached-object-static") continue;
        const read = attachedStaticOf(String(e.text ?? ""));
        if (read !== null) out.push([attachment, read]);
      }
    }
  }
  return out;
}

/**
 * "Enchanted creature gets +2/+2 as long as it's a Human. Otherwise, it gets -2/-2." (Gift of Fangs, Serra's Boon,
 * Bonds of Faith, Burden of Proof): two halves whose conditions, about the creature itself, are opposites. Each is
 * asked at every moment (CR 611.3a) of the creature as it is in that half's layer (CR 613.1d-g; "it's a Human" is
 * its type after layer 4, "it's white" its colour after layer 5), so each half's subject is the enchanted creature
 * narrowed by the condition or by its negation. undefined: not this shape; null: this shape, not read.
 */
function attachedOtherwiseOf(text: string): ReturnType<typeof attachedStaticOf> | undefined {
  const m = /^(enchanted|equipped) creature gets ([+-]\d+)\/([+-]\d+) as long as it's (.+?)\. otherwise, it (.+?)\.?$/i.exec(text.trim());
  if (m === null) return undefined;
  const quality = attachedQuality(m[4]!);
  if (quality === null) return null;
  const otherwise = attachedStaticOf(`Enchanted creature ${m[5]}.`);
  if (otherwise === null || otherwise.goaded || otherwise.placeholders.length > 0) return null;
  const first = { $: "Effect", kind: ir("EffectKind.MODIFY_PT"), targets: { ...ATTACHED_OBJECT(), ...quality.is }, amount: { $: "Value", constant: Number(m[2]) }, amount2: { $: "Value", constant: Number(m[3]) }, duration: 0, text: `gets ${m[2]}/${m[3]}` };
  const narrowed = (filter: unknown): unknown => {
    const f = filter as Record<string, unknown> | null;
    return f !== null && typeof f === "object" && (f.has_attached as Record<string, unknown> | undefined)?.source_only === true ? { ...f, ...quality.isnt } : filter;
  };
  const second = otherwise.effects.map((e) => ({
    ...e,
    targets: narrowed(e.targets),
    ...(e.restrictions !== undefined ? { restrictions: list(e.restrictions as never).map((r) => ({ ...(r as Record<string, unknown>), subject: narrowed((r as Record<string, unknown>).subject) })) } : {}),
  }));
  return { effects: [first, ...second], goaded: false, placeholders: [] };
}

/** "a Human", "an enchantment", "white", "a Detective you control": the filter fields for it and for its negation. */
function attachedQuality(words: string): { is: Record<string, unknown>; isnt: Record<string, unknown> } | null {
  const w = words.trim();
  const colour = ATTACHED_COLOURS[w];
  if (colour !== undefined) return { is: { colors_any: colour }, isnt: { colors_none: colour } };
  const card = /^an? (artifact|enchantment|land)$/.exec(w);
  if (card !== null) {
    const t = ATTACHED_CARD_TYPES[card[1]!]!;
    return { is: { types_all: t }, isnt: { types_none: t } };
  }
  const sub = /^an? ([A-Z][a-z]+)( you control)?$/.exec(w);
  if (sub === null || (subtypeKind(sub[1]!) & CardType.CREATURE) === 0) return null;
  if (sub[2] === undefined) return { is: { subtypes_any: [sub[1]!] }, isnt: { subtypes_none: [sub[1]!] } };
  // "a Detective you control" (the Aura's controller): either half of the "and" failing is "otherwise".
  const you = ir("ControllerRelation.YOU");
  return {
    is: { subtypes_any: [sub[1]!], controller: you },
    isnt: { any_of: [{ $: "ObjectFilter", subtypes_none: [sub[1]!] }, { $: "ObjectFilter", controller: ir("ControllerRelation.OPPONENT") }] },
  };
}

/** Placeholder rules an attached Aura's or Equipment's static gives `obj` ("can't be blocked by more than one creature"). */
function attachedPlaceholders(game: Game, obj: GameObject): AttachedPlaceholder[] {
  return obj.attachments.length === 0 ? [] : attachedReads(game, obj).flatMap(([, read]) => read.placeholders);
}

/** Miracle (CR 702.94a) as an alternative cost, only while its trigger resolves (`miracleOpenFor`); the dummy stays for the trigger. */
function miracleCost(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effect = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "keyword-miracle")!;
  out = {
    ...a,
    alternative_cost: { $: "AlternativeCost", cost: effect.pay_cost ?? { $: "Cost", components: [] }, keyword: "Miracle", instant_speed: true, text: String(effect.text ?? "Miracle") },
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

/** The card whose miracle trigger is resolving: its miracle cost may be chosen now and only now. */
let miracleWindow: ObjectId = NO_OBJECT;
export const miracleOpenFor = (obj: GameObject): boolean => miracleWindow !== NO_OBJECT && obj.id === miracleWindow;

/** Impending (CR 702.176a) as the alternative cost it is, from the hand; the keyword (and its N) stay on the ability. */
function impendingCost(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effect = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "keyword-impending")!;
  out = {
    ...a,
    alternative_cost: { $: "AlternativeCost", cost: effect.pay_cost ?? { $: "Cost", components: [] }, keyword: "Impending", text: String(effect.text ?? "Impending") },
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

/**
 * Plot (CR 702.170a-b) from the hand, as a sorcery, for its plot cost; on
 * resolution the card is exiled and may be cast on a later turn without
 * paying its mana cost, as a sorcery. A special action in the rules (no
 * stack); here an activated ability, so it can be responded to.
 */
function plotActivation(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effect = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "keyword-plot")!;
  out = {
    ...a,
    kind: ir("AbilityKind.ACTIVATED"),
    functions_in: { $set: [Zone.HAND] },
    timing: ir("Timing.SORCERY"),
    cost: effect.pay_cost ?? { $: "Cost", components: [] },
    effects: [effect],
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

/**
 * Harmonize (CR 702.180a) as the alternative cost it is: cast from the
 * graveyard for its harmonize cost, exiled as it leaves the stack (zones.ts
 * knows "harmonize"). Not yet: tapping a creature to reduce the cost by its
 * power (an optional saving, so the card is never stronger than printed).
 */
function harmonizeCost(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effect = list(a.effects).find((e) => num(e.kind) === DUMMY && e.rule === "keyword-harmonize")!;
  out = {
    ...a,
    effects: [],
    alternative_cost: {
      $: "AlternativeCost",
      cost: effect.pay_cost ?? { $: "Cost", components: [] },
      from_zone: Zone.GRAVEYARD,
      keyword: "Harmonize",
      text: String(effect.text ?? "Harmonize"),
    },
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

const GRAVEYARD_KEYWORDS = new Set(["keyword-eternalize", "keyword-embalm", "keyword-encore"]);
const isGraveyardKeyword = (a: Ability): boolean => list(a.effects).some((e) => num(e.kind) === DUMMY && GRAVEYARD_KEYWORDS.has(String(e.rule)));
const EXPANDED = new WeakMap<Ability, Ability>();

/**
 * Eternalize (CR 702.129a) and embalm (702.128a) as the activated abilities
 * they are: from the graveyard, as a sorcery, "[cost], exile this card from
 * your graveyard: create a token copy of it, except ...". The placeholder is
 * the effect, carried out in resolveDummy (zombieCopy).
 */
function graveyardActivation(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const effect = list(a.effects).find((e) => num(e.kind) === DUMMY && GRAVEYARD_KEYWORDS.has(String(e.rule)))!;
  out = {
    ...a,
    kind: ir("AbilityKind.ACTIVATED"),
    functions_in: { $set: [Zone.GRAVEYARD] },
    timing: ir("Timing.SORCERY"),
    cost: {
      $: "Cost",
      components: [
        ...list(effect.pay_cost?.components),
        { $: "CostComponent", kind: ir("CostKind.EXILE_FROM_GRAVEYARD"), filter: { $: "ObjectFilter", source_only: true, zones: { $set: [Zone.GRAVEYARD] } }, amount: { $: "Value", constant: 1 }, text: "exile this card from your graveyard" },
      ],
    },
    effects: [effect],
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

/** Whether a card's faces have an inactive ability because of an unbuilt drawback placeholder. */
export function playsStrongerThanPrinted(faces: readonly (readonly Ability[])[]): boolean {
  return faces.some((abilities) => abilities.some((a) => unbuiltPlaceholders(a, "drawback").length > 0));
}

const STATIC = ir("AbilityKind.STATIC") as number;
const SEQUENCE = ir("EffectKind.SEQUENCE") as number;
const CONDITIONAL = ir("EffectKind.CONDITIONAL") as number;

/** Each static ability's dummy effects of one shape, with the object that has them. */
export function staticDummies(game: Game, rule: string, controller?: PlayerId): [GameObject, Effect][] {
  const out: [GameObject, Effect][] = [];
  for (const obj of permanents(game, controller)) {
    for (const ability of characteristicsOf(game, obj).abilities as readonly Ability[]) {
      if (num(ability.kind) !== STATIC || flag(ability.unparsed)) continue;
      for (const effect of list(ability.effects)) if (num(effect.kind) === DUMMY && effect.rule === rule) out.push([obj, effect]);
    }
  }
  return out;
}

const UNTAP_WORDS: Record<string, number> = {
  permanents: 0,
  artifacts: CardType.ARTIFACT,
  creatures: CardType.CREATURE,
  lands: CardType.LAND,
};

/**
 * What "untap ... during each other player's untap step" untaps: the
 * dummy's `targets` if the parser gave one, else its words ("untap all
 * artifacts you control ...", "untap this creature ..."). Null when the
 * words say more than that (Unwinding Clock's kind is fine; "all nonland
 * permanents" isn't read here).
 */
function untapFilter(effect: Effect): ObjectFilter | null {
  if (effect.targets != null) return effect.targets;
  const text = String(effect.text ?? "").toLowerCase();
  if (/^untap this (artifact|creature|permanent) during each other player's untap step\.?$/.test(text)) {
    return { $: "ObjectFilter", source_only: true };
  }
  const m = /^(?:[^.:"]+: )?untap (?:all|each) (permanents|artifacts|creatures|lands) you control during each other player's untap step\.?$/.exec(text);
  if (m === null) return null;
  const types = UNTAP_WORDS[m[1]!]!;
  return { $: "ObjectFilter", controller: ir("ControllerRelation.YOU"), ...(types ? { types_all: types } : {}) } as ObjectFilter;
}

/**
 * CR 502.3 with Seedborn Muse and friends: in each other player's untap
 * step, the controller of such an ability untaps what it names, at the same
 * time as the active player's permanents (and under the same "doesn't
 * untap" restrictions).
 */
export function untapDuringOthersUntapStep(game: Game, active: PlayerId): void {
  for (const p of game.players) {
    if (p.id === active || p.hasLost) continue;
    for (const [source, effect] of staticDummies(game, "untap-during-others-untap-step", p.id)) {
      const filter = untapFilter(effect);
      if (filter === null) continue;
      for (const obj of matchHooks().find(game, filter, { source: source.id, controller: p.id })) {
        if (!obj.tapped || obj.controller !== p.id) continue;
        // F67: "doesn't untap during your untap step" (Mana Vault) doesn't stop this; only "doesn't untap" does.
        const blocked = prohibited(game, Act.UNTAP, { obj });
        if (blocked !== null) continue;
        obj.tapped = false;
        endWhileSourceTapped(game, obj.id);
        logRecord(game, `${characteristicsOf(game, obj).name} untaps (${characteristicsOf(game, source).name})`, { kind: "untap", player: p.id });
      }
    }
  }
}

/** An agent that may decline a Leyline (CR 103.6 says "may"); without one, yes. */
interface OpeningHandChooser {
  chooseOptional?(game: Game, player: PlayerId, effect: unknown): boolean;
}

/**
 * CR 103.6: after mulligans, starting with the starting player and in turn
 * order, each player may put cards from their opening hand that say so onto
 * the battlefield (the Leylines). They begin the game there, so nothing
 * "enters" for triggers. Gemstone Caverns' version only for a player who
 * isn't starting: with a luck counter, exiling another card from hand (the
 * last one in hand, a fixed choice: no agent decides it yet).
 */
export function beginGameOnBattlefield(game: Game): void {
  const starting = game.activePlayer;
  const order = game.turnOrder.length > 0 ? game.turnOrder : game.players.map((p) => p.id);
  const at = Math.max(0, order.indexOf(starting));
  const seats = [...order.slice(at), ...order.slice(0, at)];
  const before = game.suppressTriggers;
  game.suppressTriggers = true;
  try {
    for (const pid of seats) {
      const p = player(game, pid);
      for (const id of p.hand.slice()) {
        const card = game.objects.get(id);
        // F66: a card exiled by Gemstone Caverns' luck rider earlier in this loop is gone from the hand.
        if (card === undefined || !isLive(card) || card.zone !== Zone.HAND) continue;
        for (const ability of printedCharacteristics(game, card).abilities as readonly Ability[]) {
          const effect = list(ability.effects).find((e) => num(e.kind) === DUMMY && e.rule === "begin-game-on-battlefield");
          if (effect === undefined) continue;
          const luck = String(effect.text ?? "").toLowerCase().includes("luck counter");
          if (luck && pid === starting) break;
          const agent = game.agents.get(pid) as OpeningHandChooser | undefined;
          if (agent?.chooseOptional !== undefined && !agent.chooseOptional(game, pid, effect)) break;
          const permanent = moveObject(game, card, Zone.BATTLEFIELD, { toPlayer: pid });
          permanent.summoningSick = false;
          if (luck) {
            addCounters(permanent, "luck", 1);
            const other = p.hand[p.hand.length - 1];
            const exiled = other === undefined ? undefined : game.objects.get(other);
            if (exiled !== undefined) exile(game, exiled);
          }
          logRecord(game, `${characteristicsOf(game, permanent).name} begins the game on the battlefield (CR 103.6)`, { kind: "setup", player: pid });
          break;
        }
      }
    }
  } finally {
    game.suppressTriggers = before;
  }
}

// -- next-spell-rider ---------------------------------------------------------------------

const RIDER_WORDS =
  /^the next (?:(instant or sorcery|creature|noncreature) )?spell you cast this turn (?:(can't be countered)|has (improvise|convoke|cascade))\.?$/;

/** A next-spell-rider dummy's words, read: which spells and what rider. Null for any other wording. */
export function spellRiderOf(effect: Effect): { spells: string; rider: string } | null {
  const m = RIDER_WORDS.exec(String(effect.text ?? "").toLowerCase().trim());
  if (m === null) return null;
  return { spells: m[1] ?? "", rider: m[2] ?? m[3]! };
}

/**
 * mana-not-lost (Birgi, Savage Ventmaw, CR 500.5): "this mana", what the
 * same resolution just added, is kept as steps and phases end until the
 * turn ends (it goes as the cleanup step ends). Mana already spent from it
 * isn't touched.
 */
function keepManaUntilEndOfTurn(game: Game, manaAdded: readonly [PlayerId, ManaKind, number][]): boolean {
  for (const [pid, kind, amount] of manaAdded) {
    if (kind.untilEndOfTurn) continue;
    const pool = player(game, pid).manaPool;
    const n = Math.min(amount, manaOfKind(pool, kind));
    if (n <= 0) continue;
    removeMana(pool, kind, n);
    addMana(pool, { ...kind, untilEndOfTurn: true }, n);
  }
  return true;
}

/**
 * Carries out a dummy effect as it resolves; false when its shape isn't one
 * done at resolution. next-spell-rider (Mistrise Village, Archway of
 * Innovation): the controller's next spell this turn that fits gets the
 * rider, when it is cast (rules/casting.ts takes it).
 */
export function resolveDummy(
  game: Game,
  controller: PlayerId,
  effect: Effect,
  manaAdded: readonly [PlayerId, ManaKind, number][] = [],
  source: ObjectId = NO_OBJECT,
  remembered: readonly ObjectId[] = [],
): boolean {
  if (effect.rule === "mana-not-lost") return keepManaUntilEndOfTurn(game, manaAdded);
  if (effect.rule === "copy-spell" && !list(effect.keywords).includes(COPY_THE_SPELL_CAST)) return copySpellLater(game, controller, source, effect);
  if (effect.rule === "discards-counted-cards") {
    const mode = handSwapOf(String(effect.text ?? ""));
    if (mode !== null) return discardHandsThenDraw(game, source, mode);
  }
  if (effect.rule === "mana-colour-limit") return true; // applied before the mana was made (withColourLimit)
  if (effect.rule === "graveyard-replacement" && thisTurnExiled(effect)) {
    game.turnHistory.set(EXILED_THIS_TURN + controller, 1);
    return true;
  }
  // Rules the engine reads off the card where they apply (combat, zones, legality, the deck): nothing at resolution.
  if (["max-one-blocker", "self-exile-instead-of-graveyard", "cast-only-during-declare-attackers", "can-be-your-commander", "attack-only-if-defender-controls", "must-be-blocked-if-able", "lure", "deck-construction-only", "cast-only-restriction", "extra-tokens-instead", "action-amount-replacement", "stated-replacement-effect", "enters-with-counters", "others-enter-with-additional-counters", "spell-cost-increase", "self-shuffle-instead-of-graveyard", "library-searches-limited", "legend-rule-off", "entering-doesnt-trigger", "described-entering-doesnt-trigger", "chosen-name-cant-be-cast", "chosen-name-cant-be-activated", "level-band", "level-band-pt", "delayed-trigger-for-duration", "activate-as-though-haste", "draw-count-limit", "triggers-additional-time", "graveyard-replacement", "would-die-instead", "spell-count-limit", "damage-cant-be-prevented", "mana-production-multiplied", "prevent-all-damage", "maximum-hand-size-change", "additional-land-plays", "mana-doesnt-empty", "draw-more-instead", "draw-replacement", "blocker-filter-restriction", "min-blockers", "block-additional-creatures", "max-attackers-blockers", "attack-as-though-no-defender", "attack-block-alone-restriction"].includes(String(effect.rule))) return true;
  if (effect.rule === "players-cant-search-libraries") {
    // Shadow of Doubt: "... this turn" as a resolving instruction (Mindlock Orb is read where searches happen).
    if (/this turn/i.test(String(effect.text ?? ""))) game.turnHistory.set(SEARCH_BAN_KEY, 1);
    return true;
  }
  if (effect.rule === "keyword-hideaway") return hideaway(game, source, controller, effect);
  if (effect.rule === "keyword-evolve") return evolve(game, source, effect);
  if (effect.rule === "keyword-soulbond") return soulbond(game, source, controller, effect);
  if (effect.rule === "keyword-living-weapon") return livingWeapon(game, source, controller);
  if (effect.rule === "keyword-for-mirrodin") return forMirrodin(game, source, controller);
  if (effect.rule === "keyword-partner-with") return partnerWith(game, controller, effect);
  if (effect.rule === "keyword-recover") return recover(game, source, controller, effect);
  if (effect.rule === "prepared") {
    // "... becomes prepared" carried out by an instruction (CR 722.3a): its source.
    const obj = game.objects.get(source);
    if (obj !== undefined) becomePrepared(game, obj);
    return true;
  }
  if (effect.rule === "keyword-training") return dethrone(game, source); // the same: a +1/+1 counter on it
  if (effect.rule === "keyword-dethrone") return dethrone(game, source);
  if (effect.rule === "keyword-eternalize" || effect.rule === "keyword-embalm") return zombieCopy(game, source, controller, effect.rule === "keyword-eternalize");
  if (effect.rule === "keyword-encore") return encore(game, source, controller);
  if (effect.rule === "keyword-plot") return plot(game, source, controller);
  if (effect.rule === "keyword-impending") return impendingTick(game, source);
  if (effect.rule === "keyword-miracle") return miracle(game, source, controller);
  if (effect.rule === "keyword-backup") return backupGrant(game, source, controller, remembered);
  if (effect.rule === "keyword-champion") return list(effect.keywords).includes("return") ? championReturns(game, source) : champion(game, source, controller, effect);
  if (effect.rule === "keyword-myriad") return myriad(game, source, controller);
  if (effect.rule === "keyword-fabricate") return fabricate(game, source, controller, effect);
  // Done elsewhere, not at resolution: nothing to log (F73).
  if (effect.rule === "activation-cost-change" || effect.rule === "untap-during-others-untap-step" || effect.rule === "begin-game-on-battlefield") return true;
  if (effect.rule === "mana-spent-trigger") return tagSpentRider(game, effect, manaAdded, source);
  if (effect.rule === "mana-spent-rider") {
    tagMana(game, manaAdded, { source, text: String(effect.text ?? ""), does: effect });
    return true;
  }
  if (effect.rule !== "next-spell-rider") return false;
  const read = spellRiderOf(effect);
  if (read === null) return false;
  game.spellRiders.push({ player: controller, spells: read.spells, rider: read.rider, turn: game.turn });
  logRecord(game, `${player(game, controller).name}'s next ${read.spells ? read.spells + " " : ""}spell this turn: ${read.rider}`, {
    kind: "effect",
    player: controller,
  });
  return true;
}

function riderFits(game: Game, card: GameObject, spells: string): boolean {
  if (spells === "") return true;
  const c = characteristicsOf(game, card);
  if (spells === "creature") return hasType(c, CardType.CREATURE);
  if (spells === "noncreature") return !hasType(c, CardType.CREATURE);
  return hasType(c, CardType.INSTANT) || hasType(c, CardType.SORCERY);
}

/** The riders this card would get if this player cast it now (this turn's, fitting it). */
export function waitingRiders(game: Game, playerId: PlayerId, card: GameObject): SpellRider[] {
  return game.spellRiders.filter((r) => r.player === playerId && r.turn === game.turn && riderFits(game, card, r.spells));
}

/** A rider as the keyword ability the spell has; cascade is a cast trigger instead (riderCascades). */
export function riderAbility(rider: SpellRider): Ability | null {
  if (rider.rider === "cascade") return null;
  const word = rider.rider === "can't be countered" ? "Can't be countered" : rider.rider.charAt(0).toUpperCase() + rider.rider.slice(1);
  return { $: "Ability", kind: STATIC as never, keyword: word, text: word };
}

/** Abilities a spell has while it is a spell, from a rider (an effect aimed at it alone). */
function grantToSpell(
  game: Game,
  spell: GameObject,
  controller: PlayerId,
  abilities: readonly Ability[],
  text: string,
  duration: number = Duration.END_OF_TURN,
): void {
  if (abilities.length === 0) return;
  const grant = {
    $: "Effect",
    kind: ir("EffectKind.GRANT_ABILITY"),
    targets: { $: "ObjectFilter", specific: [spell.id], zones: { $set: [Zone.STACK] } },
    granted_abilities: abilities,
    text,
  } as unknown as Effect;
  game.continuousEffects.push({
    effect: grant,
    source: spell.id,
    controller,
    timestamp: allocateTimestamp(game.ids),
    layer: layerFor(grant),
    duration,
    createdTurn: game.turn,
    ability: null,
    fromStaticAbility: false,
    isCda: false,
    expired: false,
  } as never);
  invalidateObjects(game, [spell.id]);
}

/**
 * CR 601.2a: as the spell goes on the stack, it takes every waiting rider
 * that fits ("the next spell": all of them, on the one spell), and has
 * their keywords while it is a spell. Stale riders (an earlier turn's) go
 * too. Returns the riders taken, and how to put things back on a rewind.
 */
export function takeSpellRiders(game: Game, playerId: PlayerId, spell: GameObject): { taken: SpellRider[]; undo: () => void } {
  const before = game.spellRiders;
  const effectsBefore = game.continuousEffects.length;
  const taken = waitingRiders(game, playerId, spell);
  game.spellRiders = before.filter((r) => r.turn === game.turn && !taken.includes(r));
  const abilities = taken.map(riderAbility).filter((a): a is Ability => a !== null);
  grantToSpell(game, spell, playerId, abilities, "the next spell you cast this turn");
  return {
    taken,
    undo: () => {
      game.spellRiders = before;
      if (game.continuousEffects.length > effectsBefore) {
        game.continuousEffects.splice(effectsBefore);
        invalidateAllCharacteristics(game);
      }
    },
  };
}

// -- mana-spent-trigger -------------------------------------------------------------------

const SPENT_WORDS =
  /^(?:when|if) that mana is spent (?:to cast|on) an? (red |dragon |multicolored )?(instant or sorcery|creature) spell( that shares a creature type with your commander)?, (scry (\d+)|that spell can't be countered|copy that spell and you may choose new targets for the copy|it gains haste( until end of turn)?)\.?$/;

/** A mana-spent-trigger dummy's words, read; null for a wording not done yet (riot, a +1/+1 counter). */
export function spentRiderOf(
  text: string,
): { quality: string; spells: string; sharesCommander: boolean; does: string; n: number; untilEndOfTurn: boolean } | null {
  const m = SPENT_WORDS.exec(text.toLowerCase().trim());
  if (m === null) return null;
  const words = m[4]!;
  const does = m[5] !== undefined ? "scry" : words.startsWith("copy") ? "copy" : words.startsWith("it gains haste") ? "haste" : "can't be countered";
  return {
    quality: (m[1] ?? "").trim(),
    spells: m[2]!,
    sharesCommander: m[3] !== undefined,
    does,
    n: Number(m[5] ?? 1),
    untilEndOfTurn: m[6] !== undefined,
  };
}

/** "That mana": what the same resolution's ADD_MANA made carries the rider until spent. */
function tagSpentRider(game: Game, effect: Effect, manaAdded: readonly [PlayerId, ManaKind, number][], source: ObjectId): boolean {
  const text = String(effect.text ?? "");
  if (spentRiderOf(text) === null) return false;
  tagMana(game, manaAdded, { source, text });
  return true;
}

/** Marks the mana just added, for when it is spent. */
export function tagMana(game: Game, manaAdded: readonly [PlayerId, ManaKind, number][], spentRider: ManaRider): void {
  for (const [pid, kind, amount] of manaAdded) {
    if (kind.spentRider !== null) continue;
    const pool = player(game, pid).manaPool;
    const n = Math.min(amount, manaOfKind(pool, kind));
    if (n <= 0) continue;
    removeMana(pool, kind, n);
    addMana(pool, { ...kind, spentRider }, n);
  }
}

/** The rider of mana that says of whatever spell it is spent on: it can't be countered (Cavern of Souls). */
export const ITS_SPELL_IS_SAFE = "that spell can't be countered";

/** Creature types of an object's characteristics; changeling is every one (CR 702.73a). Null means all. */
function creatureTypesFor(c: ReturnType<typeof characteristicsOf>): Set<string> | null {
  if (hasEveryCreatureType(c)) return null;
  return new Set(creatureTypesOf(c.typeLine));
}

/** F69: only the commander's creature types count (a planeswalker's "Ajani" isn't one); null when changeling. */
function commanderCreatureTypes(game: Game, playerId: PlayerId): Set<string> | null {
  const out = new Set<string>();
  for (const id of player(game, playerId).commanders) {
    const obj = game.objects.get(commanderIdentity(game, id)) ?? game.objects.get(id);
    if (obj === undefined || obj.card === null) continue;
    const types = creatureTypesFor(characteristicsOf(game, obj));
    if (types === null) return null;
    for (const t of types) out.add(t);
  }
  return out;
}

function spentRiderFits(game: Game, spell: GameObject, payer: PlayerId, read: NonNullable<ReturnType<typeof spentRiderOf>>): boolean {
  const c = characteristicsOf(game, spell);
  if (read.spells === "creature" ? !hasType(c, CardType.CREATURE) : !(hasType(c, CardType.INSTANT) || hasType(c, CardType.SORCERY))) return false;
  if (read.quality === "red" && (c.colors & Color.RED) === 0) return false;
  if (read.quality === "dragon" && !c.typeLine.subtypes.includes("Dragon")) return false;
  if (read.quality === "multicolored" && countBits(c.colors) < 2) return false;
  if (read.sharesCommander) {
    const theirs = commanderCreatureTypes(game, payer);
    const mine = creatureTypesFor(c);
    if (theirs === null || mine === null) {
      // Changeling on either side: shares a type whenever the other has any (CR 702.73a).
      if ((theirs === null ? mine === null || mine.size > 0 : theirs.size > 0) === false) return false;
    } else if (![...mine].some((t) => theirs.has(t))) return false;
  }
  return true;
}

const countBits = (n: number): number => {
  let k = 0;
  for (let x = n; x; x &= x - 1) k += 1;
  return k;
};

/**
 * CR 106.12, 601.2h: mana with a rider was spent on this spell, `amount`
 * units of it. Path of Ancestry: a trigger to scry 1 (each unit is "that
 * mana"); Pyromancer's Goggles, Primal Amulet: a trigger to copy the spell;
 * Boseiju, Who Shelters All: the spell can't be countered; Hall of the
 * Bandit Lord, Carnelian Orb of Dragonkind: it gains haste.
 */
export function manaSpentOn(game: Game, payer: PlayerId, spell: GameObject, rider: ManaRider, amount: number): void {
  if (rider.text === ITS_SPELL_IS_SAFE) {
    grantToSpell(game, spell, payer, [{ $: "Ability", kind: STATIC as never, keyword: "Can't be countered", text: "Can't be countered" }], rider.text);
    return;
  }
  const read = spentRiderOf(rider.text);
  if (read === null || !spentRiderFits(game, spell, payer, read)) return;
  if (read.does === "haste") {
    // Hall of the Bandit Lord, Carnelian Orb: the spell and the permanent it becomes
    // (rules/stack.ts carries an effect aimed at the spell onto it), for good or until end of turn.
    const haste = { $: "Ability", kind: STATIC as never, keyword: "Haste", text: "Haste" } as Ability;
    grantToSpell(game, spell, payer, [haste], rider.text, read.untilEndOfTurn ? Duration.END_OF_TURN : Duration.PERMANENT);
    return;
  }
  if (read.does === "can't be countered") {
    grantToSpell(game, spell, payer, [{ $: "Ability", kind: STATIC as never, keyword: "Can't be countered", text: "Can't be countered" }], rider.text);
    return;
  }
  const effect = read.does === "scry"
    ? { $: "Effect", kind: ir("EffectKind.SCRY"), amount: { $: "Value", constant: read.n }, text: `scry ${read.n}` }
    : {
        $: "Effect",
        kind: ir("EffectKind.COPY_SPELL"),
        targets: { $: "ObjectFilter", specific: [spell.id], zones: { $set: [Zone.STACK] } },
        amount: { $: "Value", constant: 1 },
        keywords: [MAY_CHOOSE_NEW_TARGETS, "copy-from-last-known-information"],
        text: "copy that spell",
      };
  const ability = {
    $: "Ability",
    kind: ir("AbilityKind.TRIGGERED"),
    trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.MANA_SPENT] }, text: "when that mana is spent" },
    effects: [effect],
    text: rider.text,
  } as unknown as Ability;
  for (let i = 0; i < amount; i += 1) {
    game.pendingTriggers.push(pendingTrigger(rider.source, ability, event(EventKind.MANA_SPENT, { player: payer, objectId: spell.id }), payer));
  }
}

// -- mana-colour-limit --------------------------------------------------------------------

const ADD_MANA = ir("EffectKind.ADD_MANA") as number;
const ALL_COLOURS = Color.WHITE | Color.BLUE | Color.BLACK | Color.RED | Color.GREEN;
const COLOUR_SYMBOLS: readonly [number, string][] = [
  [Color.WHITE, "{W}"],
  [Color.BLUE, "{U}"],
  [Color.BLACK, "{B}"],
  [Color.RED, "{R}"],
  [Color.GREEN, "{G}"],
];

/** Objects being asked what they could produce: one asked again is skipped (CR 106.7, two Exotic Orchards). */
const asking = new Set<ObjectId>();

function limitDummy(effects: readonly Effect[]): Effect | null {
  for (const e of effects) {
    if (num(e.kind) === DUMMY && e.rule === "mana-colour-limit") return e;
    if (num(e.kind) === SEQUENCE) {
      const inner = limitDummy(list(e.children));
      if (inner !== null) return inner;
    }
  }
  return null;
}

/**
 * The colours (and whether colorless) a mana-colour-limit allows, by its
 * keyword (CR 106.7): what the named permanents could produce (Exotic
 * Orchard, Fellwar Stone; Reflecting Pool's "type" includes colorless), the
 * colours among them (Mox Amber, Bloom Tender) or the exiled card's (Chrome
 * Mox's imprint).
 */
export function colourLimit(game: Game, source: GameObject, controller: PlayerId, dummy: Effect): { colours: number; colorless: boolean } {
  const how = String(list(dummy.keywords)[0] ?? "");
  if (how === "exiled-card") {
    let colours = 0;
    for (const card of linkedObjects(game, source.id)) colours |= characteristicsOf(game, card).colors as number;
    return { colours: colours & ALL_COLOURS, colorless: false };
  }
  const filter = dummy.targets == null ? null : ({ ...dummy.targets, count: null } as ObjectFilter);
  const named = filter === null ? [] : matchHooks().find(game, filter, { source: source.id, controller });
  if (how === "colours-among" || how === "one-of-each-colour-among") {
    let colours = 0;
    for (const obj of named) colours |= characteristicsOf(game, obj).colors as number;
    return { colours: colours & ALL_COLOURS, colorless: false };
  }
  // could-produce, could-produce-type
  let colours = 0;
  let colorless = false;
  asking.add(source.id);
  try {
    for (const obj of named) {
      if (asking.has(obj.id)) continue;
      const made = couldProduce(game, obj, obj.controller);
      colours |= made.colours;
      colorless ||= made.colorless;
    }
  } finally {
    asking.delete(source.id);
  }
  return { colours: colours & ALL_COLOURS, colorless: how === "could-produce-type" && colorless };
}

/**
 * A mana ability's effects with its colour limit applied: the ADD_MANA
 * offers only the allowed colours; Bloom Tender's adds one of each; with
 * none allowed it adds nothing (colorless if only that is, Reflecting Pool).
 * Effects with no limit come back as they are.
 */
export function withColourLimit(game: Game, source: GameObject, controller: PlayerId, effects: readonly Effect[]): readonly Effect[] {
  const dummy = limitDummy(effects);
  if (dummy === null) return effects;
  const limit = colourLimit(game, source, controller, dummy);
  const eachColour = String(list(dummy.keywords)[0] ?? "") === "one-of-each-colour-among";
  const rewrite = (e: Effect): Effect => {
    if (num(e.kind) === SEQUENCE) return { ...e, children: list(e.children).map(rewrite) };
    // "If this creature has a +1/+1 counter on it, add three mana of that type instead" (Incubation Druid).
    if (num(e.kind) === CONDITIONAL) return { ...e, children: list(e.children).map(rewrite), otherwise: list(e.otherwise).map(rewrite) };
    if (num(e.kind) !== ADD_MANA || list(e.mana_produced).length > 0 || !num(e.colors)) return e;
    if (eachColour) {
      const symbols = COLOUR_SYMBOLS.filter(([c]) => (limit.colours & c) !== 0).map(([, sym]) => sym);
      return symbols.length > 0
        ? { ...e, mana_produced: symbols, amount: { $: "Value", constant: 1 }, colors: 0 as never }
        : { $: "Effect", kind: ir("EffectKind.NOTHING") as never, text: e.text };
    }
    const colours = num(e.colors) & limit.colours;
    if (colours) return { ...e, colors: colours as never };
    if (limit.colorless) return { ...e, mana_produced: Array.from({ length: Math.max(1, constantOf(e.amount ?? { $: "Value" }) ?? 1) }, () => "{C}"), colors: 0 as never };
    return { $: "Effect", kind: ir("EffectKind.NOTHING") as never, text: e.text };
  };
  return effects.map(rewrite);
}

// -- protection-chosen-colour -------------------------------------------------------------

const COLOUR_ORDER: readonly number[] = [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN];

/**
 * The colour chosen as Mother of Runes' ability resolves: the agent's, if it
 * chooses colours; else the colour of the opponents' newest coloured spell
 * or ability on the stack (what the protection is usually for), else the
 * commonest colour among their permanents; ties in WUBRG order. White if
 * nothing is coloured.
 */
export function protectionColour(game: Game, controller: PlayerId): number {
  const agent = agentFor(game, controller) as { chooseQuality?(g: Game, p: PlayerId, kind: string): unknown } | null;
  const picked = agent?.chooseQuality?.(game, controller, "color");
  if (picked != null && COLOUR_ORDER.includes(Number(picked))) return Number(picked);
  for (let i = game.stack.length - 1; i >= 0; i -= 1) {
    const obj = game.objects.get(game.stack[i]!);
    if (obj === undefined || obj.controller === controller) continue;
    const from = obj.kind === ObjectKind.ABILITY ? game.objects.get(obj.source) ?? obj : obj;
    const colours = characteristicsOf(game, from).colors as number;
    const first = COLOUR_ORDER.find((c) => (colours & c) !== 0);
    if (first !== undefined) return first;
  }
  const tally = new Map<number, number>(COLOUR_ORDER.map((c) => [c, 0]));
  for (const obj of permanents(game)) {
    if (obj.controller === controller) continue;
    const colours = characteristicsOf(game, obj).colors as number;
    for (const c of COLOUR_ORDER) if (colours & c) tally.set(c, tally.get(c)! + 1);
  }
  let best = Color.WHITE as number;
  for (const c of COLOUR_ORDER) if (tally.get(c)! > tally.get(best)!) best = c;
  return best;
}

/**
 * "Protection from colorless or from the color of your choice" (Giver of Runes),
 * "from artifacts or from ..." (Apostle's Blessing): the other one, if the agent
 * picks it, or if the opponents' newest spell or ability is such a thing. "" for a colour.
 */
export function protectionOther(game: Game, controller: PlayerId, effect: Effect): "" | "colorless" | "artifacts" {
  const offered = list(effect.keywords).find((w) => w === "colorless" || w === "artifacts") as "colorless" | "artifacts" | undefined;
  if (offered === undefined) return "";
  const agent = agentFor(game, controller) as { chooseQuality?(g: Game, p: PlayerId, kind: string): unknown } | null;
  const picked = agent?.chooseQuality?.(game, controller, offered);
  if (picked === offered || picked === true) return offered;
  if (picked != null) return "";
  for (let i = game.stack.length - 1; i >= 0; i -= 1) {
    const obj = game.objects.get(game.stack[i]!);
    if (obj === undefined || obj.controller === controller) continue;
    const chars = characteristicsOf(game, obj.kind === ObjectKind.ABILITY ? game.objects.get(obj.source) ?? obj : obj);
    return (offered === "colorless" ? chars.colors === 0 : (chars.typeLine.types & CardType.ARTIFACT) !== 0) ? offered : "";
  }
  return "";
}

const PROTECTION_FROM = {
  colorless: { must_be_colorless: true },
  artifacts: { types_all: CardType.ARTIFACT },
} as const;

/** The GRANT_ABILITY a protection-chosen-colour dummy stands for, once the colour is chosen (CR 702.16). */
export function protectionGrant(effect: Effect, colour: number, other: "" | "colorless" | "artifacts" = ""): Effect {
  if (other !== "") {
    const from = { $: "Ability", kind: STATIC, keyword: "Protection", quality: { $: "ObjectFilter", ...PROTECTION_FROM[other], zones: { $set: [] } }, text: `Protection from ${other}` } as unknown as Ability;
    return { ...effect, kind: ir("EffectKind.GRANT_ABILITY") as never, rule: "", keywords: [], granted_abilities: [from], text: `gains protection from ${other}` };
  }
  const word = { [Color.WHITE]: "white", [Color.BLUE]: "blue", [Color.BLACK]: "black", [Color.RED]: "red", [Color.GREEN]: "green" }[colour] ?? "white";
  const protection = {
    $: "Ability",
    kind: STATIC,
    keyword: "Protection",
    quality: { $: "ObjectFilter", colors_any: colour, zones: { $set: [] } }, // spells on the stack too
    text: `Protection from ${word}`,
  } as unknown as Ability;
  return { ...effect, kind: ir("EffectKind.GRANT_ABILITY") as never, rule: "", granted_abilities: [protection], text: `gains protection from ${word}` };
}

// -- boast-twice, ability-limit-raised, exhaust-again ------------------------------------------

/** The keyword an activated ability is of: "Boast - {1}: ..." (CR 702.142a, 702.177a, 702.193a). */
const abilityWord = (ability: Ability): string => /^(boast|exhaust|power-up) -/i.exec(String(ability.text ?? "").trim())?.[1]?.toLowerCase() ?? "";
const LIMITS_RAISED: ReadonlySet<string> = new Set(["boast-twice", "ability-limit-raised", "exhaust-again"]);
const exhaustedKey = (pid: PlayerId): string => `exhaust|${pid}`;

/**
 * How often an ability with "only once each turn" can be activated this turn:
 * twice for a boast ability of a creature during its controller's turn with
 * Birgi ("twice ... rather than once", so a second Birgi adds nothing).
 */
export function timesEachTurn(game: Game, source: GameObject, ability: Ability): number {
  if (abilityWord(ability) !== "boast" || game.activePlayer !== source.controller) return 1;
  if (!hasType(characteristicsOf(game, source), CardType.CREATURE)) return 1;
  return permanents(game, source.controller).some((p) => dummiesOf(game, p, LIMITS_RAISED).some((e) => e.rule === "boast-twice")) ? 2 : 1;
}

/** How often an ability with "only once" can be: Wonder Man's "an additional time" for each; any number with Elvish Refueler (CR 702.177b). */
export function timesEver(game: Game, source: GameObject, ability: Ability): number {
  const word = abilityWord(ability);
  if (word === "") return 1;
  const raised = permanents(game, source.controller).flatMap((p) => dummiesOf(game, p, LIMITS_RAISED));
  if (word === "exhaust") {
    const again = raised.some((e) => e.rule === "exhaust-again") && game.activePlayer === source.controller && !game.turnHistory.has(exhaustedKey(source.controller));
    return again ? Infinity : 1;
  }
  return 1 + raised.filter((e) => e.rule === "ability-limit-raised" && abilityOfYours(String(e.text ?? "")) === word).length;
}

/** "Each power-up ability of permanents you control can be activated an additional time." */
const abilityOfYours = (text: string): string => /^each ([a-z-]+) ability of permanents you control can be activated an additional time\.?$/i.exec(text.trim())?.[1]?.toLowerCase() ?? "";

/** "As long as you haven't activated an exhaust ability this turn" (CR 702.177b): noted as one is activated. */
export function noteExhaust(game: Game, ability: Ability, playerId: PlayerId): void {
  if (abilityWord(ability) === "exhaust") game.turnHistory.set(exhaustedKey(playerId), 1);
}

// -- keyword-storm ------------------------------------------------------------------------

/**
 * CR 702.40a: "When you cast this spell, copy it for each other spell that
 * was cast before it this turn. You may choose new targets for the copies."
 * Counted as the trigger is made (CR 702.40b); each storm instance triggers
 * on its own. Called as the spell is cast (rules/casting.ts).
 */
export function putStormTriggers(game: Game, spell: GameObject): void {
  putCopyTriggers(game, spell, "keyword-storm", "Storm", Math.max(0, game.spellsCastThisTurn - 1));
  // CR 702.69a gravestorm: "copy it for each permanent put into a graveyard
  // this turn" (DIES is every battlefield-to-graveyard move, rules/zones.ts).
  const died = game.players.reduce((n, p) => n + (game.turnHistory.get(turnHistoryCountKey(EventKind.DIES, p.id)) ?? 0), 0);
  putCopyTriggers(game, spell, "keyword-gravestorm", "Gravestorm", died);
  // CR 702.60a-b: ripple, "When you cast this spell ...", each instance on its own.
  for (const effect of dummiesOf(game, spell, new Set(["keyword-ripple"]))) {
    const ability = {
      $: "Ability",
      kind: ir("AbilityKind.TRIGGERED"),
      trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.CAST_SPELL] }, functions_in: { $set: [Zone.STACK] }, text: "when you cast this spell" },
      effects: [effect],
      keyword: "Ripple",
      text: String(effect.text ?? "Ripple"),
    } as unknown as Ability;
    game.pendingTriggers.push(pendingTrigger(spell.id, ability, event(EventKind.CAST_SPELL, { objectId: spell.id, player: spell.controller }), spell.controller));
  }
}

function putCopyTriggers(game: Game, spell: GameObject, rule: string, keyword: string, before: number): void {
  const instances = (characteristicsOf(game, spell).abilities as readonly Ability[]).filter((a) =>
    list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === rule),
  ).length;
  if (instances === 0 || before === 0) return;
  const ability = {
    $: "Ability",
    kind: ir("AbilityKind.TRIGGERED"),
    trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.CAST_SPELL] }, functions_in: { $set: [Zone.STACK] }, text: "when you cast this spell" },
    effects: [
      {
        $: "Effect",
        kind: ir("EffectKind.COPY_SPELL"),
        targets: { $: "ObjectFilter", specific: [spell.id], zones: { $set: [Zone.STACK] } },
        amount: { $: "Value", constant: before },
        keywords: [MAY_CHOOSE_NEW_TARGETS, "copy-from-last-known-information"],
        text: `copy it ${before} time(s)`,
      },
    ],
    keyword,
    text: keyword,
  } as unknown as Ability;
  for (let i = 0; i < instances; i += 1) {
    game.pendingTriggers.push(pendingTrigger(spell.id, ability, event(EventKind.CAST_SPELL, { objectId: spell.id, player: spell.controller }), spell.controller));
  }
}

// -- keyword-hideaway ---------------------------------------------------------------------

const ENTERS_TRIGGER_RULES = new Set(["keyword-hideaway", "keyword-fabricate", "keyword-living-weapon", "keyword-champion", "keyword-for-mirrodin", "keyword-partner-with"]);

function entersTrigger(effect: Effect, keyword: string): Ability {
  return {
    $: "Ability",
    kind: ir("AbilityKind.TRIGGERED"),
    trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.ENTERS_BATTLEFIELD] }, text: "when this enters" },
    effects: [effect],
    keyword,
    text: String(effect.text ?? keyword),
  } as unknown as Ability;
}

function dummiesOf(game: Game, obj: GameObject, rules: ReadonlySet<string>): Effect[] {
  const out: Effect[] = [];
  for (const ability of characteristicsOf(game, obj).abilities as readonly Ability[]) {
    for (const e of list(ability.effects)) if (num(e.kind) === DUMMY && rules.has(String(e.rule))) out.push(e);
  }
  return out;
}

/** Only lines read as static: one among a spell's own instructions is carried out where it stands. */
const staticDummiesOf = (game: Game, obj: GameObject, rules: ReadonlySet<string>): Effect[] =>
  (characteristicsOf(game, obj).abilities as readonly Ability[])
    .filter((ability) => num(ability.kind) === ir("AbilityKind.STATIC"))
    .flatMap((ability) => list(ability.effects).filter((e) => num(e.kind) === DUMMY && rules.has(String(e.rule))));

const pt = (game: Game, obj: GameObject): [number, number] => {
  const c = characteristicsOf(game, obj);
  return [c.power ?? 0, c.toughness ?? 0];
};

/**
 * "When this enters" keyword triggers, each with the dummy itself as its
 * effect (it resolves in resolveDummy): Hideaway (CR 702.75a) and Fabricate
 * (702.123a) of the entering permanent; Evolve (702.100a) of each other
 * creature its controller has, when the newcomer is bigger in power or
 * toughness (checked again on resolution, 702.100b).
 */
export function putHideawayTriggers(game: Game, e: { kind: number; objectId: ObjectId }): void {
  if (e.kind === EventKind.ATTACKS) {
    putAnnihilatorTriggers(game, e.objectId);
    putMyriadTriggers(game, e.objectId);
    putDethroneTriggers(game, e.objectId);
    putTrainingTriggers(game, e.objectId);
    return;
  }
  if (e.kind === EventKind.END_STEP) {
    putImpendingTriggers(game);
    return;
  }
  if (e.kind === EventKind.DREW_CARD) {
    putMiracleTrigger(game, e.objectId);
    return;
  }
  if (LEAVE_BATTLEFIELD_KINDS.has(e.kind as never)) {
    putChampionReturn(game, e.objectId);
    if (e.kind === EventKind.DIES) putRecoverTriggers(game, e.objectId);
    return;
  }
  if (e.kind !== EventKind.ENTERS_BATTLEFIELD) return;
  const obj = game.objects.get(e.objectId);
  if (obj === undefined || obj.zone !== Zone.BATTLEFIELD) return;
  const outer = arriving;
  arriving = new Map();
  impendingEnters(game, obj);
  devourEnters(game, obj);
  sunburstEnters(game, obj);
  entersWithCounters(game, obj);
  escapesWithCounters(game, obj);
  othersEnterWithCounters(game, obj);
  const given = arriving;
  arriving = outer;
  for (const [kind, n] of given) addCountersReplaceable(game, obj, kind, n, { source: obj.id });
  // CR 722.3a: "This creature enters prepared" (Studious First-Year).
  if (hasPlaceholder(game, obj, "prepared")) becomePrepared(game, obj);
  graftEnters(game, obj);
  putBackupTrigger(game, obj);
  const enters = event(EventKind.ENTERS_BATTLEFIELD, { objectId: obj.id, player: obj.controller });
  for (const effect of dummiesOf(game, obj, ENTERS_TRIGGER_RULES)) {
    const keyword =
      effect.rule === "keyword-hideaway" ? "Hideaway" : effect.rule === "keyword-living-weapon" ? "Living weapon" : effect.rule === "keyword-champion" ? "Champion" : effect.rule === "keyword-for-mirrodin" ? "For Mirrodin!" : effect.rule === "keyword-partner-with" ? "Partner with" : "Fabricate";
    game.pendingTriggers.push(pendingTrigger(obj.id, entersTrigger(effect, keyword), enters, obj.controller));
  }
  if (!hasType(characteristicsOf(game, obj), CardType.CREATURE)) return;
  const [p, t] = pt(game, obj);
  for (const other of permanents(game, obj.controller)) {
    if (other.id === obj.id || !hasType(characteristicsOf(game, other), CardType.CREATURE)) continue;
    for (const effect of dummiesOf(game, other, new Set(["keyword-evolve"]))) {
      const [op, ot] = pt(game, other);
      if (p <= op && t <= ot) continue;
      const aimed = { ...effect, targets: { $: "ObjectFilter", specific: [obj.id] } } as Effect;
      game.pendingTriggers.push(pendingTrigger(other.id, entersTrigger(aimed, "Evolve"), enters, other.controller));
    }
  }
  soulbondEnters(game, obj, enters);
}

// -- keyword-soulbond ---------------------------------------------------------------------

const SOULBOND: ReadonlySet<string> = new Set(["keyword-soulbond"]);

const unpairedCreatures = (game: Game, controller: PlayerId): GameObject[] =>
  permanents(game, controller).filter((o) => hasType(characteristicsOf(game, o), CardType.CREATURE) && !isStillPaired(game, o));

/**
 * CR 702.95a, the two triggered abilities soulbond represents: "When this
 * creature enters, if you control both this creature and another creature
 * and both are unpaired, you may pair this creature with another unpaired
 * creature you control ..." and "Whenever another creature you control
 * enters, if you control both that creature and this one and both are
 * unpaired, you may pair that creature with this creature ...". The "if" is
 * checked here and again on resolution (CR 603.4, by `pair`).
 */
function soulbondEnters(game: Game, obj: GameObject, enters: ReturnType<typeof event>): void {
  const soulbonded = permanents(game, obj.controller).filter((o) => dummiesOf(game, o, SOULBOND).length > 0);
  if (soulbonded.length === 0 || isStillPaired(game, obj)) return;
  const unpaired = unpairedCreatures(game, obj.controller);
  if (!unpaired.some((o) => o.id === obj.id)) return;
  if (dummiesOf(game, obj, new Set(["keyword-soulbond"])).length > 0 && unpaired.some((o) => o.id !== obj.id)) {
    for (const effect of dummiesOf(game, obj, new Set(["keyword-soulbond"]))) {
      game.pendingTriggers.push(pendingTrigger(obj.id, entersTrigger(effect, "Soulbond"), enters, obj.controller));
    }
  }
  for (const other of unpaired) {
    if (other.id === obj.id) continue;
    for (const effect of dummiesOf(game, other, new Set(["keyword-soulbond"]))) {
      const aimed = { ...effect, targets: { $: "ObjectFilter", specific: [obj.id] } } as Effect;
      game.pendingTriggers.push(pendingTrigger(other.id, entersTrigger(aimed, "Soulbond"), enters, other.controller));
    }
  }
}

/**
 * Soulbond resolving: pair the source with the creature that entered, or
 * (its own enters trigger) with another unpaired creature its controller
 * controls. The "you may" is always taken and the engine picks the partner
 * (the greatest power, then the oldest): pairing is the card's bonus.
 */
function soulbond(game: Game, source: ObjectId, controller: PlayerId, effect: Effect): boolean {
  const self = game.objects.get(source);
  if (self === undefined) return true;
  const named = list(effect.targets?.specific)[0];
  let partner: GameObject | undefined;
  if (named !== undefined) partner = game.objects.get(named);
  else {
    partner = unpairedCreatures(game, controller)
      .filter((o) => o.id !== self.id)
      .sort((a, b) => pt(game, b)[0] - pt(game, a)[0] || a.id - b.id)[0];
  }
  if (partner !== undefined) pair(game, self, partner, controller); // CR 702.95c: checks both still qualify
  return true;
}

/** CR 702.100a-b: still bigger (the newcomer as it is now, or as it last existed): a +1/+1 counter on this. */
function evolve(game: Game, source: ObjectId, effect: Effect): boolean {
  const self = game.objects.get(source);
  const newcomer = game.objects.get(list(effect.targets?.specific)[0] ?? -1);
  if (self === undefined || newcomer === undefined || self.zone !== Zone.BATTLEFIELD) return true;
  const [p, t] = pt(game, newcomer);
  const [sp, st] = pt(game, self);
  if (p <= sp && t <= st) return true;
  addCountersReplaceable(game, self, "+1/+1", 1, { source: self.id });
  logRecord(game, `${characteristicsOf(game, self).name} evolves`, { kind: "effect", player: self.controller });
  return true;
}

/**
 * CR 702.123a: N +1/+1 counters on it, or N 1/1 Servo tokens. The counters
 * are chosen (no agent chooses yet; Servo tokens aren't made).
 */
function fabricate(game: Game, source: ObjectId, controller: PlayerId, effect: Effect): boolean {
  const self = game.objects.get(source);
  if (self === undefined || self.zone !== Zone.BATTLEFIELD) return true;
  const n = effect.amount == null ? 1 : Math.max(0, matchHooks().evaluate(game, effect.amount, { source, controller }));
  if (n <= 0) return true;
  addCountersReplaceable(game, self, "+1/+1", n, { source: self.id });
  logRecord(game, `${characteristicsOf(game, self).name}: fabricate ${n} (counters)`, { kind: "effect", player: controller });
  return true;
}

/**
 * CR 702.75a: look at the top N cards, exile one (linked to this, so "the
 * exiled card" finds it), the rest on the bottom in a random order. The
 * card exiled is the costliest nonland one (no agent chooses yet), and it is
 * exiled face up: a face-down card has no characteristics in this engine, so
 * it couldn't be played later; nothing here hides information anyway.
 */
function hideaway(game: Game, source: ObjectId, controller: PlayerId, effect: Effect): boolean {
  const n = effect.amount == null ? 4 : Math.max(0, matchHooks().evaluate(game, effect.amount, { source, controller }));
  const library = player(game, controller).library;
  const seen = library.slice(0, n).map((id) => game.objects.get(id)!).filter((o) => o !== undefined);
  if (seen.length === 0) return true;
  const value = (o: GameObject): number => {
    const c = characteristicsOf(game, o);
    return hasType(c, CardType.LAND) ? -1 : charsManaValue(c);
  };
  const chosen = seen.reduce((best, o) => (value(o) > value(best) ? o : best), seen[0]!);
  const rest = seen.filter((o) => o !== chosen).map((o) => o.id);
  exile(game, chosen, { source });
  // The rest to the bottom, in a random order (deterministic from the game's seed).
  const remaining = player(game, controller).library.filter((id) => !rest.includes(id));
  shuffle(game.rng, rest);
  player(game, controller).library.splice(0, player(game, controller).library.length, ...remaining, ...rest);
  logRecord(game, `Hideaway: ${characteristicsOf(game, chosen).name} is exiled; ${rest.length} to the bottom`, { kind: "effect", player: controller });
  return true;
}

// -- keyword-annihilator ------------------------------------------------------------------

const PERMANENT_TYPES = CardType.ARTIFACT | CardType.CREATURE | CardType.ENCHANTMENT | CardType.LAND | CardType.PLANESWALKER | CardType.BATTLE;

/**
 * CR 702.86a: "Whenever this creature attacks, defending player sacrifices
 * N permanents" - an ordinary per-player sacrifice, each instance on its own.
 */
function putAnnihilatorTriggers(game: Game, attacker: ObjectId): void {
  const obj = game.objects.get(attacker);
  if (obj === undefined || obj.zone !== Zone.BATTLEFIELD) return;
  for (const effect of dummiesOf(game, obj, new Set(["keyword-annihilator", "keyword-aftermath", "keyword-eternalize", "keyword-embalm", "keyword-living-weapon", "keyword-dethrone", "keyword-harmonize"]))) {
    const n = effect.amount == null ? 1 : Math.max(0, matchHooks().evaluate(game, effect.amount, { source: obj.id, controller: obj.controller }));
    if (n <= 0) continue;
    const ability = {
      $: "Ability",
      kind: ir("AbilityKind.TRIGGERED"),
      trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.ATTACKS] }, text: "whenever this creature attacks" },
      effects: [
        {
          $: "Effect",
          kind: ir("EffectKind.SACRIFICE"),
          players: { $: "PlayerFilter", scope: ir("PlayerScope.DEFENDING_PLAYER") },
          // How many: the filter's count, as the parser writes "sacrifices two permanents".
          targets: { $: "ObjectFilter", types_any: PERMANENT_TYPES, controller: ir("ControllerRelation.SPECIFIC"), count: { $: "Value", constant: n } },
          text: `defending player sacrifices ${n} permanents`,
        },
      ],
      keyword: "Annihilator",
      text: String(effect.text ?? `Annihilator ${n}`),
    } as unknown as Ability;
    game.pendingTriggers.push(pendingTrigger(obj.id, ability, event(EventKind.ATTACKS, { objectId: obj.id, player: obj.controller }), obj.controller));
  }
}

// -- keyword-eternalize, keyword-embalm ---------------------------------------------------

/**
 * The token copy (CR 707.2) of the exiled card, as it last existed: eternalize
 * makes it a black 4/4, embalm white; both have no mana cost and are Zombies
 * in addition to their other types (CR 702.129a, 702.128a).
 */
function zombieCopy(game: Game, source: ObjectId, controller: PlayerId, eternalize: boolean): boolean {
  const original = game.objects.get(source);
  if (original === undefined || original.card === null) return true;
  const card = copyTokenCard(game, original, { $: "TokenSpec" });
  const face = card.faces[0]!;
  const subtypes = face.type_line.subtypes.includes("Zombie") ? face.type_line.subtypes : [...face.type_line.subtypes, "Zombie"];
  const changed = {
    ...card,
    faces: [
      {
        ...face,
        mana_cost: { $: "ManaCost", symbols: [] },
        has_mana_cost: false,
        type_line: { ...face.type_line, subtypes },
        colors: eternalize ? Color.BLACK : Color.WHITE,
        color_indicator: eternalize ? Color.BLACK : Color.WHITE,
        ...(eternalize ? { power: "4", toughness: "4" } : {}),
      },
    ],
    mana_value: 0,
  };
  createTokens(game, { $: "TokenSpec" }, controller, 1, { source, card: changed });
  logRecord(game, `${face.name}: ${eternalize ? "eternalized" : "embalmed"}`, { kind: "effect", player: controller });
  return true;
}

// -- keyword-living-weapon, keyword-dethrone -----------------------------------------------

/** CR 702.92a: create a 0/0 black Phyrexian Germ creature token, then attach this Equipment to it. */
function livingWeapon(game: Game, source: ObjectId, controller: PlayerId): boolean {
  const equipment = game.objects.get(source);
  const [germ] = createTokens(
    game,
    {
      $: "TokenSpec",
      name: "Phyrexian Germ",
      types: CardType.CREATURE as never,
      subtypes: ["Phyrexian", "Germ"],
      colors: Color.BLACK as never,
      power: { $: "Value", constant: 0 },
      toughness: { $: "Value", constant: 0 },
    },
    controller,
    1,
    { source },
  );
  if (germ !== undefined && equipment !== undefined && equipment.zone === Zone.BATTLEFIELD) attach(game, equipment, germ);
  return true;
}

/**
 * CR 702.105a: "Whenever this creature attacks the player with the most
 * life or tied for most life, put a +1/+1 counter on it." Checked as it
 * attacks; the dummy resolves as the counter.
 */
function putDethroneTriggers(game: Game, attacker: ObjectId): void {
  const obj = game.objects.get(attacker);
  if (obj === undefined || obj.zone !== Zone.BATTLEFIELD) return;
  const effects = dummiesOf(game, obj, new Set(["keyword-dethrone"]));
  if (effects.length === 0) return;
  const defender = attackers(game).get(obj.id);
  const living = game.players.filter((p) => !p.hasLost);
  const most = Math.max(...living.map((p) => p.life));
  if (defender === undefined || !living.some((p) => p.id === defender && p.life === most)) return;
  for (const effect of effects) {
    const ability = {
      $: "Ability",
      kind: ir("AbilityKind.TRIGGERED"),
      trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.ATTACKS] }, text: "whenever this creature attacks the player with the most life" },
      effects: [effect],
      keyword: "Dethrone",
      text: "Dethrone",
    } as unknown as Ability;
    game.pendingTriggers.push(pendingTrigger(obj.id, ability, event(EventKind.ATTACKS, { objectId: obj.id, player: obj.controller }), obj.controller));
  }
}

function dethrone(game: Game, source: ObjectId): boolean {
  const obj = game.objects.get(source);
  if (obj === undefined || obj.zone !== Zone.BATTLEFIELD) return true;
  addCountersReplaceable(game, obj, "+1/+1", 1, { source: obj.id });
  return true;
}

// -- keyword-splice -----------------------------------------------------------------------

/**
 * CR 702.47a-b: as a spell of the named subtype (Arcane) is cast, each other
 * card in hand with "Splice onto <subtype>" may be revealed and its splice
 * cost paid; the spell gets that card's text (its spell abilities), the
 * spliced card stays in hand. Each card once (CR 702.47c). Spliced now, before
 * targets (601.2b), so the added text's targets are chosen with the rest.
 * Spliced when the spell's mana cost plus every splice cost so far can be
 * paid (no agent choice: `chooseSplice` may decline). Returns the costs to
 * pay after the spell's own, and how to take it back on a rewind.
 */
export function spliceOnto(game: Game, playerId: PlayerId, spell: GameObject, spellCost: ManaCost): { costs: Cost[]; undo: () => void } {
  const c = characteristicsOf(game, spell);
  const effectsBefore = game.continuousEffects.length;
  const costs: Cost[] = [];
  let total = spellCost;
  const agent = agentFor(game, playerId) as { chooseSplice?(g: Game, p: PlayerId, card: GameObject): boolean } | null;
  for (const id of player(game, playerId).hand) {
    const card = game.objects.get(id);
    if (card === undefined || card.id === spell.id) continue;
    const chars = characteristicsOf(game, card);
    for (const effect of dummiesOf(game, card, new Set(["keyword-splice"]))) {
      const onto = /^onto (.+)$/i.exec(String(list(effect.keywords)[0] ?? ""))?.[1];
      if (onto === undefined || !c.typeLine.subtypes.includes(onto) || effect.pay_cost == null) continue;
      const mana = fromIR(list(effect.pay_cost.components).find((x) => num(x.kind) === 0)?.mana);
      const next = plus(total, mana);
      if (!canProduceFor(game, playerId, next)) continue;
      if (agent?.chooseSplice !== undefined && !agent.chooseSplice(game, playerId, card)) continue;
      const text = (chars.abilities as readonly Ability[]).filter((a) => num(a.kind) === ir("AbilityKind.SPELL"));
      grantToSpell(game, spell, playerId, text, `spliced: ${chars.name}`);
      costs.push(effect.pay_cost);
      total = next;
      logRecord(game, `${chars.name} is spliced onto ${c.name}`, { kind: "effect", player: playerId });
      break;
    }
  }
  return {
    costs,
    undo: () => {
      if (game.continuousEffects.length > effectsBefore) {
        game.continuousEffects.splice(effectsBefore);
        invalidateAllCharacteristics(game);
      }
    },
  };
}

// -- keyword-encore, keyword-myriad -------------------------------------------------------

/** A token copy of `original` as it last existed, with haste if asked; the token. */
function tokenCopy(game: Game, original: GameObject, controller: PlayerId, haste: boolean): GameObject | undefined {
  const card = copyTokenCard(game, original, { $: "TokenSpec" });
  const withHaste = haste ? { ...card, abilities: [...card.abilities, { $: "Ability", kind: STATIC, keyword: "Haste", text: "Haste" } as unknown as Ability] } : card;
  return createTokens(game, { $: "TokenSpec" }, controller, 1, { source: original.id, card: withHaste })[0];
}

/** "At <when>, <sacrifice | exile> them": a delayed trigger on the tokens (CR 603.7). */
function laterRemove(game: Game, controller: PlayerId, source: ObjectId, tokens: readonly ObjectId[], when: "end step" | "end of combat", kind: "SACRIFICE" | "EXILE"): void {
  if (tokens.length === 0) return;
  const trigger =
    when === "end step"
      ? { $: "TriggerCondition", event_kinds: { $set: [EventKind.END_STEP] }, text: "at the beginning of the next end step" }
      : { $: "TriggerCondition", event_kinds: { $set: [EventKind.STEP_BEGAN] }, steps: { $set: [Step.END_OF_COMBAT] }, text: "at end of combat" };
  const effect = { $: "Effect", kind: ir(`EffectKind.${kind}`), targets: { $: "ObjectFilter", remembered: true }, text: kind === "EXILE" ? "exile them" : "sacrifice them" };
  game.delayedTriggers.push(delayedTrigger(trigger as never, [effect as unknown as Effect], controller, source, { remembered: tokens }));
}

/**
 * CR 702.141a: encore (from the graveyard, as a sorcery: its cost, exile it):
 * for each opponent, a token copy with haste that attacks that opponent this
 * turn if able; sacrifice them at the beginning of the next end step. "Attacks
 * that opponent if able" isn't enforced: the bot attacks with haste creatures
 * anyway, and may pick another defender.
 */
function encore(game: Game, source: ObjectId, controller: PlayerId): boolean {
  const original = game.objects.get(source);
  if (original === undefined || original.card === null) return true;
  const made: ObjectId[] = [];
  for (const opponent of game.players) {
    if (opponent.id === controller || opponent.hasLost) continue;
    const token = tokenCopy(game, original, controller, true);
    if (token !== undefined) made.push(token.id);
  }
  laterRemove(game, controller, source, made, "end step", "SACRIFICE");
  logRecord(game, `Encore: ${made.length} token cop${made.length === 1 ? "y" : "ies"}`, { kind: "effect", player: controller });
  return true;
}

/**
 * CR 702.116a: "Whenever this creature attacks, for each opponent other than
 * defending player, you may create a token that's a copy of this creature
 * that's tapped and attacking that player. Exile the tokens at end of
 * combat." (Each player, not a planeswalker: the copies attack players.)
 */
function putMyriadTriggers(game: Game, attacker: ObjectId): void {
  const obj = game.objects.get(attacker);
  if (obj === undefined || obj.zone !== Zone.BATTLEFIELD) return;
  for (const effect of dummiesOf(game, obj, new Set(["keyword-myriad"]))) {
    const ability = {
      $: "Ability",
      kind: ir("AbilityKind.TRIGGERED"),
      trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.ATTACKS] }, text: "whenever this creature attacks" },
      effects: [effect],
      keyword: "Myriad",
      text: "Myriad",
    } as unknown as Ability;
    game.pendingTriggers.push(pendingTrigger(obj.id, ability, event(EventKind.ATTACKS, { objectId: obj.id, player: obj.controller }), obj.controller));
  }
}

function myriad(game: Game, source: ObjectId, controller: PlayerId): boolean {
  const obj = game.objects.get(source);
  if (obj === undefined) return true;
  const defender = attackers(game).get(obj.id);
  const made: ObjectId[] = [];
  for (const opponent of game.players) {
    if (opponent.id === controller || opponent.hasLost || opponent.id === defender) continue;
    const token = tokenCopy(game, obj, controller, false);
    if (token === undefined) continue;
    token.tapped = true;
    enterAttacking(game, token, { defender: opponent.id });
    made.push(token.id);
  }
  laterRemove(game, controller, source, made, "end of combat", "EXILE");
  return true;
}

// -- keyword-plot -------------------------------------------------------------------------

/** CR 702.170a-d: exiled plotted; castable from a later turn on, free, as a sorcery (castable() reads the permission). */
function plot(game: Game, source: ObjectId, controller: PlayerId): boolean {
  const card = game.objects.get(source);
  if (card === undefined || card.zone !== Zone.HAND) return true;
  const plotted = exile(game, card, { source });
  plotted.playableFromHereBy = controller;
  plotted.playableFromTurn = game.turn + 1;
  plotted.castWithoutPaying = true;
  logRecord(game, `${characteristicsOf(game, plotted).name} is plotted`, { kind: "effect", player: controller });
  return true;
}

// -- keyword-impending --------------------------------------------------------------------

function impendingN(game: Game, obj: GameObject): number {
  const effect = dummiesOf(game, obj, new Set(["keyword-impending"]))[0];
  if (effect === undefined) return 0;
  return effect.amount == null ? 0 : Math.max(0, matchHooks().evaluate(game, effect.amount, { source: obj.id, controller: obj.controller }));
}

/** CR 702.176a: cast for its impending cost, it enters with N time counters (and so isn't a creature: layers.ts). */
function impendingEnters(game: Game, obj: GameObject): void {
  if (obj.alternativeCostPaid !== "Impending") return;
  const n = impendingN(game, obj);
  if (n <= 0) return;
  giveAsItEnters(game, obj, "time", n);
}

/** "At the beginning of your end step, remove a time counter from it": each such permanent of the active player. */
function putImpendingTriggers(game: Game): void {
  for (const obj of permanents(game, game.activePlayer)) {
    // F75: only a permanent cast for its impending cost (CR 702.176a), not any with time counters.
    if (counterCount(obj, "time") === 0 || obj.alternativeCostPaid !== "Impending") continue;
    const effect = dummiesOf(game, obj, new Set(["keyword-impending"]))[0];
    if (effect === undefined) continue;
    const ability = {
      $: "Ability",
      kind: ir("AbilityKind.TRIGGERED"),
      trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.END_STEP] }, text: "at the beginning of your end step" },
      effects: [effect],
      keyword: "Impending",
      text: "remove a time counter",
    } as unknown as Ability;
    game.pendingTriggers.push(pendingTrigger(obj.id, ability, event(EventKind.END_STEP, { player: obj.controller }), obj.controller));
  }
}

function impendingTick(game: Game, source: ObjectId): boolean {
  const obj = game.objects.get(source);
  if (obj === undefined || obj.zone !== Zone.BATTLEFIELD || counterCount(obj, "time") === 0) return true;
  removeCounters(obj, "time", 1);
  invalidateObjects(game, [obj.id]);
  return true;
}

// -- keyword-champion, keyword-compleated -------------------------------------------------

/** "Champion a Faerie" / "a creature": the kind named after "a(n)". */
function championFilter(effect: Effect): (c: ReturnType<typeof characteristicsOf>) => boolean {
  const kind = /^an? (.+)$/i.exec(String(list(effect.keywords)[0] ?? "a creature"))?.[1] ?? "creature";
  if (kind.toLowerCase() === "creature") return (c) => hasType(c, CardType.CREATURE);
  return (c) => hasSubtype(c, kind.charAt(0).toUpperCase() + kind.slice(1));
}

/**
 * CR 702.72a: "When this enters, sacrifice it unless you exile another
 * [kind] you control" (the cheapest; no agent chooses yet); the exiled card
 * is linked to it, for its return.
 */
function champion(game: Game, source: ObjectId, controller: PlayerId, effect: Effect): boolean {
  const self = game.objects.get(source);
  if (self === undefined || self.zone !== Zone.BATTLEFIELD) return true;
  const fits = championFilter(effect);
  const candidates = permanents(game, controller).filter((o) => o.id !== self.id && fits(characteristicsOf(game, o)));
  if (candidates.length === 0) {
    sacrifice(game, self, { source });
    return true;
  }
  const cheapest = candidates.reduce((a, b) => (charsManaValue(characteristicsOf(game, b)) < charsManaValue(characteristicsOf(game, a)) ? b : a));
  exile(game, cheapest, { source });
  return true;
}

/** CR 702.72a: "When this leaves the battlefield, return the exiled card to the battlefield under its owner's control." */
function putChampionReturn(game: Game, left: ObjectId): void {
  const old = game.objects.get(left);
  if (old === undefined || linkedObjects(game, old.id).length === 0) return;
  const effect = dummiesOf(game, old, new Set(["keyword-champion"]))[0];
  if (effect === undefined) return;
  const ability = {
    $: "Ability",
    kind: ir("AbilityKind.TRIGGERED"),
    trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.LEAVES_BATTLEFIELD] }, text: "when this leaves the battlefield" },
    effects: [{ ...effect, keywords: ["return"] }],
    keyword: "Champion",
    text: "return the championed card",
  } as unknown as Ability;
  game.pendingTriggers.push(pendingTrigger(old.id, ability, event(EventKind.LEAVES_BATTLEFIELD, { objectId: old.id, player: old.controller }), old.controller));
}

function championReturns(game: Game, source: ObjectId): boolean {
  for (const card of linkedObjects(game, source)) {
    if (card.zone !== Zone.EXILE) continue;
    moveObject(game, card, Zone.BATTLEFIELD, { toPlayer: card.owner });
  }
  return true;
}

/**
 * CR 702.150a: compleated, it enters with two fewer loyalty counters for each
 * Phyrexian mana symbol paid with life. Called once its loyalty counters are
 * on (rules/stack.ts).
 */
export function compleatedEnters(game: Game, permanent: GameObject): void {
  if (permanent.phyrexianPaidWithLife <= 0) return;
  if (dummiesOf(game, permanent, new Set(["keyword-compleated"])).length === 0) return;
  removeCounters(permanent, "loyalty", 2 * permanent.phyrexianPaidWithLife);
  invalidateObjects(game, [permanent.id]);
}

// -- keyword-miracle ----------------------------------------------------------------------

/** CR 702.94a: drawn as its owner's first card this turn, the miracle trigger (the dummy is its effect). */
function putMiracleTrigger(game: Game, drawn: ObjectId): void {
  const card = game.objects.get(drawn);
  if (card === undefined || card.zone !== Zone.HAND || player(game, card.owner).cardsDrawnThisTurn !== 1) return;
  const effect = dummiesOf(game, card, new Set(["keyword-miracle"]))[0];
  if (effect === undefined) return;
  const ability = {
    $: "Ability",
    kind: ir("AbilityKind.TRIGGERED"),
    trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.DREW_CARD] }, functions_in: { $set: [Zone.HAND] }, text: "when you draw this card" },
    effects: [effect],
    keyword: "Miracle",
    text: "Miracle",
  } as unknown as Ability;
  game.pendingTriggers.push(pendingTrigger(card.id, ability, event(EventKind.DREW_CARD, { objectId: card.id, player: card.owner }), card.owner));
}

/**
 * As the trigger resolves, its owner may cast the card (still in hand) for
 * its miracle cost: cast if it can be paid (an agent's `chooseMiracle` may
 * decline).
 */
function miracle(game: Game, source: ObjectId, controller: PlayerId): boolean {
  const card = game.objects.get(source);
  if (card === undefined || card.zone !== Zone.HAND) return true;
  const agent = agentFor(game, controller) as { chooseMiracle?(g: Game, p: PlayerId, c: GameObject): boolean } | null;
  if (agent?.chooseMiracle !== undefined && !agent.chooseMiracle(game, controller, card)) return true;
  miracleWindow = card.id;
  try {
    const act = legalActions(game, controller).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id && a.alternativeCost >= 0);
    if (act !== undefined) castSpell(game, controller, act);
  } catch (e) {
    if (!(e instanceof CastError)) throw e;
  } finally {
    miracleWindow = NO_OBJECT;
  }
  return true;
}

// -- keyword-devour, keyword-backup -------------------------------------------------------

/**
 * CR 702.82a: as it enters, sacrifice any number of creatures; it enters with
 * N +1/+1 counters for each. The creatures sacrificed: its controller's
 * creature tokens (no agent chooses yet; a real card isn't eaten).
 */
function devourEnters(game: Game, obj: GameObject): void {
  const effect = dummiesOf(game, obj, new Set(["keyword-devour"]))[0];
  if (effect === undefined) return;
  const n = effect.amount == null ? 1 : Math.max(0, matchHooks().evaluate(game, effect.amount, { source: obj.id, controller: obj.controller }));
  const food = permanents(game, obj.controller).filter(
    (o) => o.id !== obj.id && o.kind === ObjectKind.TOKEN && hasType(characteristicsOf(game, o), CardType.CREATURE),
  );
  let eaten = 0;
  for (const token of food) if (sacrifice(game, token, { source: obj.id })) eaten += 1;
  if (eaten > 0 && n > 0) {
    giveAsItEnters(game, obj, "+1/+1", n * eaten);
    logRecord(game, `${characteristicsOf(game, obj).name} devours ${eaten}`, { kind: "effect", player: obj.controller });
  }
}

/**
 * CR 702.165a: "When this creature enters, put N +1/+1 counters on target
 * creature. If that's another creature, it gains [this creature's other
 * abilities] until end of turn." The counters are an ordinary targeted
 * ADD_COUNTERS; the grant follows (backupGrant).
 */
function putBackupTrigger(game: Game, obj: GameObject): void {
  const effect = dummiesOf(game, obj, new Set(["keyword-backup"]))[0];
  if (effect === undefined) return;
  const ability = {
    $: "Ability",
    kind: ir("AbilityKind.TRIGGERED"),
    trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.ENTERS_BATTLEFIELD] }, text: "when this creature enters" },
    effects: [
      {
        $: "Effect",
        kind: ir("EffectKind.ADD_COUNTERS"),
        targets: { $: "ObjectFilter", types_all: CardType.CREATURE },
        is_targeted: true,
        counter_type: "+1/+1",
        amount: effect.amount ?? { $: "Value", constant: 1 },
        text: "put +1/+1 counters on target creature",
      },
      { ...effect, keywords: ["grant"] },
    ],
    keyword: "Backup",
    text: String(effect.text ?? "Backup"),
  } as unknown as Ability;
  game.pendingTriggers.push(pendingTrigger(obj.id, ability, event(EventKind.ENTERS_BATTLEFIELD, { objectId: obj.id, player: obj.controller }), obj.controller));
}

function backupGrant(game: Game, source: ObjectId, controller: PlayerId, remembered: readonly ObjectId[]): boolean {
  const self = game.objects.get(source);
  const target = remembered.length > 0 ? game.objects.get(remembered[0]!) : undefined;
  if (self === undefined || target === undefined || target.id === self.id || target.zone !== Zone.BATTLEFIELD) return true;
  const others = (characteristicsOf(game, self).abilities as readonly Ability[]).filter(
    (a) => !list(a.effects).some((e) => num(e.kind) === DUMMY && e.rule === "keyword-backup"),
  );
  if (others.length === 0) return true;
  const grant = {
    $: "Effect",
    kind: ir("EffectKind.GRANT_ABILITY"),
    targets: { $: "ObjectFilter", specific: [target.id], zones: { $set: [Zone.BATTLEFIELD] } },
    granted_abilities: others,
    text: "backup",
  } as unknown as Effect;
  game.continuousEffects.push({
    effect: grant, source, controller, timestamp: allocateTimestamp(game.ids), layer: layerFor(grant),
    duration: Duration.END_OF_TURN, createdTurn: game.turn, ability: null, fromStaticAbility: false, isCda: false, expired: false,
  } as never);
  invalidateObjects(game, [target.id]);
  return true;
}

// -- keyword-sunburst, keyword-training, keyword-for-mirrodin -----------------------------

/**
 * CR 702.44a: it enters with a +1/+1 counter (a charge counter if it isn't a
 * creature) for each colour of mana spent to cast it (the spell's record,
 * carried onto the permanent).
 */
function sunburstEnters(game: Game, obj: GameObject): void {
  if (dummiesOf(game, obj, new Set(["keyword-sunburst"])).length === 0 || !obj.wasCast) return;
  const colours = countBits(obj.manaSpentColors & ALL_COLOURS);
  if (colours === 0) return;
  giveAsItEnters(game, obj, hasType(characteristicsOf(game, obj), CardType.CREATURE) ? "+1/+1" : "charge", colours);
}

/** CR 702.149a: "Whenever this creature attacks with another creature with greater power, put a +1/+1 counter on it." */
function putTrainingTriggers(game: Game, attacker: ObjectId): void {
  const obj = game.objects.get(attacker);
  if (obj === undefined || obj.zone !== Zone.BATTLEFIELD) return;
  const effects = dummiesOf(game, obj, new Set(["keyword-training"]));
  if (effects.length === 0) return;
  const power = characteristicsOf(game, obj).power ?? 0;
  const bigger = [...attackers(game).keys()].some((id) => {
    const other = game.objects.get(id);
    return id !== obj.id && other !== undefined && (characteristicsOf(game, other).power ?? 0) > power;
  });
  if (!bigger) return;
  for (const effect of effects) {
    const ability = {
      $: "Ability",
      kind: ir("AbilityKind.TRIGGERED"),
      trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.ATTACKS] }, text: "whenever this creature attacks with another creature with greater power" },
      effects: [effect],
      keyword: "Training",
      text: "Training",
    } as unknown as Ability;
    game.pendingTriggers.push(pendingTrigger(obj.id, ability, event(EventKind.ATTACKS, { objectId: obj.id, player: obj.controller }), obj.controller));
  }
}

/** CR 702.163a: "When this Equipment enters, create a 2/2 red Rebel creature token, then attach this to it." */
function forMirrodin(game: Game, source: ObjectId, controller: PlayerId): boolean {
  const equipment = game.objects.get(source);
  const [rebel] = createTokens(
    game,
    { $: "TokenSpec", types: CardType.CREATURE as never, subtypes: ["Rebel"], colors: Color.RED as never, power: { $: "Value", constant: 2 }, toughness: { $: "Value", constant: 2 } },
    controller,
    1,
    { source },
  );
  if (rebel !== undefined && equipment !== undefined && equipment.zone === Zone.BATTLEFIELD) attach(game, equipment, rebel);
  return true;
}

// -- keyword-graft ------------------------------------------------------------------------

/**
 * CR 702.58a: it enters with N +1/+1 counters; "whenever another creature
 * enters, you may move a +1/+1 counter from this onto it" - moved only when
 * an agent's `chooseGraft` says so (a "may": by default, not; the card is
 * never stronger than printed).
 */
function graftEnters(game: Game, obj: GameObject): void {
  const own = dummiesOf(game, obj, new Set(["keyword-graft"]))[0];
  if (own !== undefined) {
    const n = own.amount == null ? 0 : Math.max(0, matchHooks().evaluate(game, own.amount, { source: obj.id, controller: obj.controller }));
    if (n > 0) addCountersReplaceable(game, obj, "+1/+1", n, { source: obj.id });
  }
  if (!hasType(characteristicsOf(game, obj), CardType.CREATURE)) return;
  for (const grafter of permanents(game)) {
    if (grafter.id === obj.id || counterCount(grafter, "+1/+1") === 0) continue;
    if (dummiesOf(game, grafter, new Set(["keyword-graft"])).length === 0) continue;
    const agent = agentFor(game, grafter.controller) as { chooseGraft?(g: Game, p: PlayerId, from: GameObject, to: GameObject): boolean } | null;
    if (agent?.chooseGraft === undefined || !agent.chooseGraft(game, grafter.controller, grafter, obj)) continue;
    removeCounters(grafter, "+1/+1", 1);
    invalidateObjects(game, [grafter.id]);
    addCountersReplaceable(game, obj, "+1/+1", 1, { source: grafter.id });
  }
}

// -- keyword-partner-with -----------------------------------------------------------------

/**
 * CR 702.124j: "When this enters, target player may search their library for
 * a card named [the partner], reveal it, put it into their hand, then
 * shuffle." The player is its controller (no other is chosen yet); they do.
 * The deck-building half (two commanders) is the deck's, not the game's.
 */
function partnerWith(game: Game, controller: PlayerId, effect: Effect): boolean {
  const wanted = String(list(effect.keywords)[0] ?? "");
  if (wanted === "") return true;
  const p = player(game, controller);
  const id = p.library.find((x) => characteristicsOf(game, game.objects.get(x)!).name === wanted);
  if (id !== undefined) {
    moveObject(game, game.objects.get(id)!, Zone.HAND, { toPlayer: controller });
    logRecord(game, `${wanted} is put into ${p.name}'s hand (partner with)`, { kind: "effect", player: controller });
  }
  shuffle(game.rng, p.library);
  return true;
}

// -- keyword-recover ----------------------------------------------------------------------

/**
 * CR 702.59a: "When a creature is put into your graveyard from the
 * battlefield, you may pay [cost]. If you do, return this card from your
 * graveyard to your hand. Otherwise, exile this card." A trigger for each
 * recover card in the dead creature's owner's graveyard.
 */
function putRecoverTriggers(game: Game, died: ObjectId): void {
  const dead = game.objects.get(died);
  if (dead === undefined) return;
  const owner = dead.owner;
  for (const id of player(game, owner).graveyard) {
    const card = game.objects.get(id);
    if (card === undefined || card.id === died || (dead.supersededBy && card.id === dead.supersededBy)) continue;
    const effect = dummiesOf(game, card, new Set(["keyword-recover"]))[0];
    if (effect === undefined) continue;
    const ability = {
      $: "Ability",
      kind: ir("AbilityKind.TRIGGERED"),
      trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.DIES] }, functions_in: { $set: [Zone.GRAVEYARD] }, text: "when a creature is put into your graveyard from the battlefield" },
      effects: [effect],
      keyword: "Recover",
      text: String(effect.text ?? "Recover"),
    } as unknown as Ability;
    game.pendingTriggers.push(pendingTrigger(card.id, ability, event(EventKind.DIES, { objectId: died, player: owner }), owner));
  }
}

/** Pay if possible (an agent's `chooseRecover` may decline) and return it to hand; otherwise exile it. */
function recover(game: Game, source: ObjectId, controller: PlayerId, effect: Effect): boolean {
  const card = game.objects.get(source);
  if (card === undefined || card.zone !== Zone.GRAVEYARD) return true;
  const agent = agentFor(game, controller) as { chooseRecover?(g: Game, p: PlayerId, c: GameObject): boolean } | null;
  const wants = agent?.chooseRecover === undefined || agent.chooseRecover(game, controller, card);
  const cost = effect.pay_cost ?? { $: "Cost", components: [] };
  if (wants && canPayCost(game, controller, cost) && payCost(game, controller, cost)) {
    moveObject(game, card, Zone.HAND, { toPlayer: card.owner });
  } else {
    exile(game, card, { source });
  }
  return true;
}

// -- static rules read where they apply ---------------------------------------------------

/** Whether an object's characteristics hold a placeholder of this kind (a static rule). */
/**
 * Lure (CR 509.1c): this attacker has "all creatures able to block this
 * creature do so", or an Aura or Equipment on it says so of "enchanted" /
 * "equipped creature".
 */
export function isLured(game: Game, attacker: GameObject): boolean {
  if (dummiesOf(game, attacker, LURE).some((e) => !/\b(enchanted|equipped) creature\b/i.test(String(e.text ?? "")))) return true;
  if (attachedPlaceholders(game, attacker).some((p) => p.rule === "lure")) return true;
  return attacker.attachments.some((id) => {
    const host = game.objects.get(id);
    return host !== undefined && dummiesOf(game, host, LURE).some((e) => /\b(enchanted|equipped) creature\b/i.test(String(e.text ?? "")));
  });
}
const LURE: ReadonlySet<string> = new Set(["lure"]);

export function hasPlaceholder(game: Game, obj: GameObject, rule: string): boolean {
  return dummiesOf(game, obj, new Set([rule])).length > 0 || attachedPlaceholders(game, obj).some((p) => p.rule === rule);
}

// -- max-attackers-blockers (CR 508.1c, 509.1b) ---------------------------------------------

/** A cap on one combat's declaration: how many may attack (anyone, the source's controller, the source) or block. */
export interface CombatLimit {
  readonly act: "attack" | "block";
  readonly count: number;
  readonly who: "any" | "you" | "this";
  readonly source: ObjectId;
  readonly controller: PlayerId;
}

/**
 * "No more than one creature can attack each combat." / "... can block each
 * combat." (Silent Arbiter, Dueling Grounds; Caverns of Despair's two),
 * "No more than two creatures can attack you each combat." (Crawlspace,
 * Judoon Enforcers), "No more than one creature can attack this each
 * combat." (The Eternal Wanderer), Mirri's "As long as this is tapped, no
 * more than one creature can attack you each combat.". Others: null.
 */
export function combatLimitOf(text: string): { act: "attack" | "block"; count: number; who: "any" | "you" | "this"; whileTapped: boolean } | null {
  const m = /^(as long as this is tapped, )?no more than ([a-z]+) creatures? can (attack|block)( you| this)? each combat\.?$/i.exec(text.trim());
  if (m === null) return null;
  const count = m[2]!.toLowerCase() === "one" ? 1 : BLOCKER_COUNT_WORDS[m[2]!.toLowerCase()];
  if (count === undefined) return null;
  const act = m[3]!.toLowerCase() as "attack" | "block";
  const who = m[4] === undefined ? "any" : (m[4].trim().toLowerCase() as "you" | "this");
  if (act === "block" && who !== "any") return null;
  return { act, count, who, whileTapped: m[1] !== undefined };
}
const COMBAT_LIMITS: ReadonlySet<string> = new Set(["max-attackers-blockers"]);

/** The caps in force on declaring attackers or blockers now, from permanents' statics (CR 604.1). */
export function combatLimits(game: Game, act: "attack" | "block"): CombatLimit[] {
  const out: CombatLimit[] = [];
  for (const p of permanents(game)) {
    if (p.phasedOut) continue;
    for (const d of dummiesOf(game, p, COMBAT_LIMITS)) {
      const read = combatLimitOf(String(d.text ?? ""));
      if (read === null || read.act !== act || (read.whileTapped && !p.tapped)) continue;
      out.push({ act, count: read.count, who: read.who, source: p.id, controller: p.controller });
    }
  }
  return out;
}

// -- min-blockers (CR 509.1b; menace's model, CR 702.111b) ----------------------------------

const BLOCKER_COUNT_WORDS: Record<string, number> = { two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7 };

/**
 * "This creature can't be blocked except by three or more creatures."
 * (Troll of Khazad-dûm, Pathrazer of Ulamog; Hexmark Destroyer's six), and
 * Sonorous Howlbonder's "Each creature you control with menace can't be
 * blocked except by three or more creatures.": the minimum, and whose
 * (null: the source itself). Others: null.
 */
export function minBlockersOf(text: string): { count: number; subject: Record<string, unknown> | null } | null {
  const m = /^(this creature|each creature you control with menace) can't be blocked except by ([a-z]+) or more creatures\.?$/i.exec(text.trim());
  if (m === null) return null;
  const count = BLOCKER_COUNT_WORDS[m[2]!.toLowerCase()];
  if (count === undefined) return null;
  const subject = m[1]!.toLowerCase() === "this creature" ? null : { $: "ObjectFilter", types_all: CardType.CREATURE, controller: ir("ControllerRelation.YOU"), has_keyword: ["Menace"] };
  return { count, subject };
}
const MIN_BLOCKERS: ReadonlySet<string> = new Set(["min-blockers"]);

/**
 * CR 509.1b: the fewest creatures that may block this attacker under the
 * min-blockers restrictions on it (its own, and other permanents' that name
 * it); 1 when none. Every restriction is obeyed, so the largest wins.
 */
export function minimumBlockers(game: Game, attacker: GameObject): number {
  let least = 1;
  for (const d of dummiesOf(game, attacker, MIN_BLOCKERS)) {
    const read = minBlockersOf(String(d.text ?? ""));
    if (read !== null && read.subject === null) least = Math.max(least, read.count);
  }
  const hooks = matchHooks();
  for (const p of permanents(game)) {
    if (p.phasedOut) continue;
    for (const d of dummiesOf(game, p, MIN_BLOCKERS)) {
      const read = minBlockersOf(String(d.text ?? ""));
      if (read === null || read.subject === null) continue;
      if (hooks.matches(game, attacker, read.subject as unknown as ObjectFilter, { source: p.id, controller: p.controller })) least = Math.max(least, read.count);
    }
  }
  return least;
}

/**
 * CR 508.1c: "This creature can't attack unless defending player controls
 * an Island" (Dandân); with the description read by the parser (`targets`),
 * "... unless defending player controls a creature with flying" (Lurking
 * Green Dragon), and with the keyword "if", "can't attack if defending player
 * controls an untapped land" (Veteran Brawlers). With `defending`, whether it
 * may attack that player (or a permanent that player controls or protects),
 * asked of each player it could attack (CR 802.2a). Without, whether it may
 * attack at all: for some opponent it may.
 */
export function attackConditionHolds(game: Game, obj: GameObject, defending?: PlayerId): boolean {
  const effects = dummiesOf(game, obj, new Set(["attack-only-if-defender-controls"]));
  const mayAttack = (pid: PlayerId): boolean => prohibited(game, Act.ATTACK_DEFENDING_PLAYER, { obj, player: pid }) === null && effects.every((effect) => {
    const controls = defenderControls(game, obj, effect, pid);
    if (controls === null) return false;
    return strs(effect.keywords).includes("if") ? !controls : controls;
  });
  if (defending !== undefined) return mayAttack(defending);
  return game.players.some((p) => p.id !== obj.controller && !p.hasLost && mayAttack(p.id));
}

/** Whether `pid` controls a permanent of the kind the restriction names; null when it names none the engine reads. */
function defenderControls(game: Game, obj: GameObject, effect: Effect, pid: PlayerId): boolean | null {
  const spec = (effect.targets ?? null) as ObjectFilter | null;
  if (spec !== null) {
    const hooks = matchHooks();
    return permanents(game).some((p) => p.controller === pid && !p.phasedOut && hooks.matches(game, p, spec, { source: obj.id, controller: obj.controller }));
  }
  const kind = /controls an? ([A-Za-z]+)/.exec(String(effect.text ?? ""))?.[1];
  if (kind === undefined) return null;
  const types: Record<string, number> = { artifact: CardType.ARTIFACT, creature: CardType.CREATURE, enchantment: CardType.ENCHANTMENT, land: CardType.LAND, planeswalker: CardType.PLANESWALKER };
  const t = types[kind.toLowerCase()];
  return permanents(game).some((p) => {
    if (p.controller !== pid || p.phasedOut) return false;
    const c = characteristicsOf(game, p);
    return t !== undefined ? hasType(c, t) : hasSubtype(c, kind);
  });
}

// -- block-additional-creatures, attack-as-though-no-defender, attack-block-alone-restriction ---

/** Who a combat permission is about, read off its words. */
type CombatSubject = "self" | "yours" | "enchanted" | "equipped" | "walls" | "enchanted-wall";

const COMBAT_SUBJECTS: Record<string, CombatSubject> = {
  "this creature": "self",
  "each creature you control": "yours",
  "creatures you control": "yours",
  "enchanted creature": "enchanted",
  "equipped creature": "equipped",
  "wall creatures": "walls",
  "enchanted wall": "enchanted-wall",
};

/**
 * Whether `creature` is what the permission on `source` speaks of. An Aura's
 * or Equipment's "enchanted / equipped creature" is the permanent it is
 * attached to (CR 301.5, 303.4); "creatures you control", the source
 * controller's; "Wall creatures", every Wall.
 */
function combatSubjectCovers(game: Game, source: GameObject, who: CombatSubject, creature: GameObject): boolean {
  switch (who) {
    case "self":
      return creature.id === source.id;
    case "yours":
      return creature.controller === source.controller;
    case "enchanted":
    case "equipped":
      return source.attachedTo === creature.id;
    case "enchanted-wall":
      return source.attachedTo === creature.id && hasSubtype(characteristicsOf(game, creature), "Wall");
    case "walls":
      return hasSubtype(characteristicsOf(game, creature), "Wall");
  }
}

const BLOCK_NUMBERS: Record<string, number> = { two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10 };

/** One "can block an additional creature" or "can block any number of creatures" permission. */
export interface BlockAdditional {
  readonly who: CombatSubject;
  /** Attackers it may block beyond the one CR 509.1a allows; Infinity for "any number". */
  readonly extra: number;
  /** Only while the creature has a +1/+1 counter (Cenn's Tactician). */
  readonly withPlusOneCounter: boolean;
  /** Once for each Equipment attached to the creature (Kemba's Legion). */
  readonly perEquipment: boolean;
  /** Only while the source's controller is the monarch (Entourage of Trest, CR 725). */
  readonly whileMonarch: boolean;
}

/**
 * The block-additional-creatures wordings read: "This creature / Enchanted
 * creature can block any number of creatures."; "This creature / Equipped
 * creature / Each creature you control [with a +1/+1 counter on it] can
 * block an additional [seven] creature[s] each combat [for each Equipment
 * attached to this creature | as long as you're the monarch]."; Foriysian
 * Totem's "As long as this artifact is a creature, it can block an
 * additional creature each combat." (only a creature blocks, CR 509.1a, so
 * the condition always holds when it matters). Not read: a spell's "this
 * turn" grant (Valor Made Real).
 */
export function blockAdditionalOf(text: string): BlockAdditional | null {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  const base = { withPlusOneCounter: false, perEquipment: false, whileMonarch: false };
  const any = /^(this creature|enchanted creature|equipped creature) can block any number of creatures$/.exec(t);
  if (any !== null) return { ...base, who: COMBAT_SUBJECTS[any[1]!]!, extra: Infinity };
  if (t === "as long as this artifact is a creature, it can block an additional creature each combat") return { ...base, who: "self", extra: 1 };
  const m =
    /^(this creature|equipped creature|enchanted creature|each creature you control)( with a \+1\/\+1 counter on it)? can block an additional (?:creature|(two|three|four|five|six|seven|eight|nine|ten) creatures) each combat( for each equipment attached to this creature| as long as you're the monarch)?$/.exec(
      t,
    );
  if (m === null) return null;
  const who = COMBAT_SUBJECTS[m[1]!]!;
  const rider = m[4] ?? "";
  if (rider.includes("equipment") && who !== "self") return null;
  return {
    who,
    extra: m[3] === undefined ? 1 : BLOCK_NUMBERS[m[3]]!,
    withPlusOneCounter: m[2] !== undefined,
    perEquipment: rider.includes("equipment"),
    whileMonarch: rider.includes("monarch"),
  };
}

const BLOCK_ADDITIONAL = "block-additional-creatures";

/** Equipment attached to this creature (CR 301.5). */
function equipmentOn(game: Game, creature: GameObject): number {
  return permanents(game).filter((p) => p.attachedTo === creature.id && hasSubtype(characteristicsOf(game, p), "Equipment")).length;
}

/**
 * CR 509.1a: how many attackers this creature may block. One, unless an
 * effect lets it block more: each "can block an additional creature" adds
 * its number (they add up), "any number" lifts the limit. Read as blockers
 * are declared, which is when the permission matters.
 */
export function blockCapacity(game: Game, blocker: GameObject): number {
  let capacity = 1;
  for (const [source, effect] of staticDummies(game, BLOCK_ADDITIONAL)) {
    const rule = blockAdditionalOf(String(effect.text ?? ""));
    if (rule === null || !combatSubjectCovers(game, source, rule.who, blocker)) continue;
    if (rule.withPlusOneCounter && counterCount(blocker, "+1/+1") === 0) continue;
    if (rule.whileMonarch && monarch(game) !== source.controller) continue;
    capacity += rule.perEquipment ? rule.extra * equipmentOn(game, blocker) : rule.extra;
  }
  // An Aura's or Equipment's "Equipped creature can block an additional creature each combat." (attached-object-static).
  for (const p of attachedPlaceholders(game, blocker)) if (p.rule === BLOCK_ADDITIONAL) capacity += blockAdditionalOf(p.text)?.extra ?? 0;
  return capacity;
}

// -- copy-spell, create-token-copy (CR 707.10, 707.2, 707.9) ------------------------------

const INSTANT_OR_SORCERY = CardType.INSTANT | CardType.SORCERY;
/** A permanent spell: one of the permanent card types (CR 110.4; a land is never a spell, CR 305.9). */
const PERMANENT_SPELL_TYPES = CardType.ARTIFACT | CardType.BATTLE | CardType.CREATURE | CardType.ENCHANTMENT | CardType.PLANESWALKER;
/** The keyword on the copy a "when you next cast" trigger makes: it copies the spell its event was about. */
export const COPY_THE_SPELL_CAST = "copy the spell that was cast";

export type CopySpellRead =
  | { next: true; count: number; manaValueMax: number | null }
  | { next: false; count: number; filter: Record<string, unknown>; newTargets: boolean };

/**
 * copy-spell wordings read. "When you next cast an instant or sorcery spell
 * [with mana value N or less] this turn, copy that spell [twice]. You may
 * choose new targets for the cop(y|ies)." (Galvanic Iteration, Doublecast,
 * Ral, Storm Conduit, Complete the Circuit, Dual Strike, Gadwick's First
 * Duel, Rimefire Torque, ...); "Copy target instant or sorcery spell twice.
 * ..." (Echo Mage); "Copy target permanent spell you control three times."
 * (Myojin of Cryptic Dreams). Others (copy counts from the game, "X times",
 * "except ...", "that targets you", "that wasn't cast"): null.
 */
export function copySpellOf(text: string): CopySpellRead | null {
  const t = text.trim().toLowerCase().replace(/\s+/g, " ");
  const times = (w: string | undefined): number => (w === undefined ? 1 : w === "twice" ? 2 : 3);
  let m = /^when you next cast an instant or sorcery spell(?: with mana value (\d+) or less)? this turn, copy (?:that spell|it)(?: (twice))?\. you may choose new targets for the cop(?:y|ies)\.?$/.exec(t);
  if (m !== null) return { next: true, count: times(m[2]), manaValueMax: m[1] === undefined ? null : Number(m[1]) };
  m = /^copy target instant or sorcery spell(?: (twice|three times))?\. you may choose new targets for the cop(?:y|ies)\.?$/.exec(t);
  if (m !== null) return { next: false, count: times(m[1]), newTargets: true, filter: { $: "ObjectFilter", types_any: INSTANT_OR_SORCERY, zones: { $set: [Zone.STACK] }, is_ability: false } };
  m = /^copy target permanent spell you control(?: (twice|three times))?\.?$/.exec(t);
  if (m !== null) return { next: false, count: times(m[1]), newTargets: false, filter: { $: "ObjectFilter", types_any: PERMANENT_SPELL_TYPES, controller: ir("ControllerRelation.YOU"), zones: { $set: [Zone.STACK] }, is_ability: false } };
  return null;
}

export type TokenCopyRead = {
  filter: Record<string, unknown>;
  tapped: boolean;
  notLegendary: boolean;
  keywords: string[];
  /** "At the beginning of the end step, sacrifice / exile this token." as an ability of the token (CR 707.9a). */
  endStep: "SACRIFICE" | "EXILE" | null;
};

/**
 * create-token-copy wordings read (CR 707.2, 707.9, 111.1): "Create a
 * [tapped] token that's a copy of target creature [you control] | target
 * token you control[, except <exceptions>]." The exceptions read: "it isn't
 * legendary", "the token has flying and it isn't legendary", "it has haste
 * and \"At the beginning of the end step, sacrifice|exile this token.\""
 * (Quantum Misalignment, Multiversal Recruitment, Irenicus's Vile
 * Duplication, Electroduplicate, Kindle the Inner Flame, Chandra,
 * Flameshaper, Heat Shimmer, Replicator). Others: null.
 */
export function tokenCopyOf(text: string): TokenCopyRead | null {
  const t = text.trim().toLowerCase().replace(/[“”]/g, '"').replace(/\s+/g, " ");
  const m = /^create a (tapped )?token that's a copy of target (creature you control|creature|token you control)(?:, except (.+?))?\.?$/.exec(t);
  if (m === null) return null;
  const what = m[2]!;
  const filter =
    what === "creature"
      ? { $: "ObjectFilter", types_all: CardType.CREATURE, zones: { $set: [Zone.BATTLEFIELD] } }
      : what === "creature you control"
        ? { $: "ObjectFilter", types_all: CardType.CREATURE, controller: ir("ControllerRelation.YOU"), zones: { $set: [Zone.BATTLEFIELD] } }
        : { $: "ObjectFilter", is_token: true, controller: ir("ControllerRelation.YOU"), zones: { $set: [Zone.BATTLEFIELD] } };
  const out: TokenCopyRead = { filter, tapped: m[1] !== undefined, notLegendary: false, keywords: [], endStep: null };
  const except = m[3];
  if (except === undefined) return out;
  if (except === "it isn't legendary") return { ...out, notLegendary: true };
  if (except === "the token has flying and it isn't legendary") return { ...out, notLegendary: true, keywords: ["Flying"] };
  const e = /^it has haste and "at the beginning of the end step, (sacrifice|exile) this token\.?"$/.exec(except);
  if (e !== null) return { ...out, keywords: ["Haste"], endStep: e[1] === "exile" ? "EXILE" : "SACRIFICE" };
  return null;
}

const isReadCopy = (e: Effect): boolean =>
  num(e.kind) === DUMMY && ((e.rule === "copy-spell" && copySpellOf(String(e.text ?? "")) !== null) || (e.rule === "create-token-copy" && tokenCopyOf(String(e.text ?? "")) !== null));
const holdsReadCopy = (effects: readonly Effect[]): boolean => effects.some((e) => isReadCopy(e) || holdsReadCopy(list(e.children)) || holdsReadCopy(list(e.otherwise)));
const isCopyAbility = (a: Ability): boolean => holdsReadCopy(list(a.effects));

/**
 * The copy placeholder as IR the engine runs. "Copy target ... spell": the
 * engine's COPY_SPELL (CR 707.10; "you may choose new targets", 707.10c).
 * "Create a token that's a copy of target ...": the placeholder, now
 * targeted (CR 115.1), carried out as it resolves (resolveTokenCopy). "When
 * you next cast ...": the placeholder, which creates the delayed trigger as
 * it resolves (copySpellLater). An instant's or sorcery's ability is its
 * spell ability (CR 113.3a).
 */
function copyAbility(a: Ability): Ability {
  let out = EXPANDED.get(a);
  if (out !== undefined) return out;
  const expand = (e: Effect): Effect => {
    const rebuilt = { ...e, children: list(e.children).map(expand), otherwise: list(e.otherwise).map(expand) } as Effect;
    if (!isReadCopy(e)) return list(e.children).length || list(e.otherwise).length ? rebuilt : e;
    const text = String(e.text ?? "");
    if (e.rule === "create-token-copy") return { ...e, targets: tokenCopyOf(text)!.filter, is_targeted: true } as unknown as Effect;
    const read = copySpellOf(text)!;
    if (read.next) return e;
    return {
      $: "Effect", kind: ir("EffectKind.COPY_SPELL"), targets: read.filter, is_targeted: true,
      amount: { $: "Value", constant: read.count }, keywords: read.newTargets ? [MAY_CHOOSE_NEW_TARGETS] : [], text,
    } as unknown as Effect;
  };
  out = {
    ...a,
    ...(num(a.kind) === ir("AbilityKind.STATIC") ? { kind: ir("AbilityKind.SPELL") } : {}),
    effects: list(a.effects).map(expand),
  } as unknown as Ability;
  EXPANDED.set(a, out);
  return out;
}

/**
 * "When you next cast an instant or sorcery spell this turn, copy that
 * spell": a delayed triggered ability (CR 603.7a), triggering once, the next
 * time (CR 603.7b), and only this turn. Its copy is made even if the spell
 * has left the stack by then, from the spell as it last existed (Doublecast's
 * and Galvanic Iteration's rulings).
 */
export function copySpellLater(game: Game, controller: PlayerId, source: ObjectId, effect: Effect): boolean {
  const read = copySpellOf(String(effect.text ?? ""));
  if (read === null || !read.next) return false;
  const subject: Record<string, unknown> = { $: "ObjectFilter", types_any: INSTANT_OR_SORCERY, zones: { $set: [Zone.STACK] }, is_ability: false };
  if (read.manaValueMax !== null) subject.mana_value = { $: "NumericConstraint", comparison: ir("Comparison.LE"), value: { $: "Value", constant: read.manaValueMax } };
  const trigger = {
    $: "TriggerCondition", event_kinds: { $set: [EventKind.CAST_SPELL] }, players: { $: "PlayerFilter", scope: ir("PlayerScope.YOU") }, subject,
    text: "when you next cast an instant or sorcery spell this turn",
  };
  const copy = { $: "Effect", kind: DUMMY, rule: "copy-spell", keywords: [COPY_THE_SPELL_CAST], amount: { $: "Value", constant: read.count }, text: String(effect.text ?? "") };
  const delayed = delayedTrigger(trigger as never, [copy as unknown as Effect], controller, source);
  delayed.lastTurn = game.turn;
  game.delayedTriggers.push(delayed);
  return true;
}

/**
 * CR 707.2, 707.9b, 111.1: a token copy of each target, with the read
 * exceptions as part of its copiable values: no longer legendary, with the
 * added keywords, and with the end-step ability (CR 707.9a). The tokens.
 */
export function makeTokenCopies(game: Game, controller: PlayerId, source: ObjectId, effect: Effect, originals: readonly GameObject[]): ObjectId[] {
  const read = tokenCopyOf(String(effect.text ?? ""));
  if (read === null) return [];
  const made: ObjectId[] = [];
  for (const original of originals) {
    const card = copyTokenCard(game, original, { $: "TokenSpec" } as TokenSpec);
    const faces = card.faces.map((f) => (read.notLegendary ? { ...f, type_line: { ...f.type_line, supertypes: f.type_line.supertypes & ~ir("Supertype.LEGENDARY") } } : f));
    const added: Ability[] = read.keywords.map((k) => ({ $: "Ability", kind: ir("AbilityKind.STATIC"), keyword: k, text: k }) as unknown as Ability);
    if (read.endStep !== null) {
      const verb = read.endStep === "EXILE" ? "exile" : "sacrifice";
      added.push({
        $: "Ability",
        kind: ir("AbilityKind.TRIGGERED"),
        trigger: { $: "TriggerCondition", event_kinds: { $set: [EventKind.END_STEP] }, text: "at the beginning of the end step" },
        effects: [{ $: "Effect", kind: ir(`EffectKind.${read.endStep}`), targets: { $: "ObjectFilter", source_only: true }, text: `${verb} this token` }],
        text: `At the beginning of the end step, ${verb} this token.`,
      } as unknown as Ability);
    }
    const spec = { $: "TokenSpec", enters_tapped: read.tapped } as TokenSpec;
    for (const token of createTokens(game, spec, controller, 1, { source, card: { ...card, faces, abilities: [...card.abilities, ...added] } })) made.push(token.id);
  }
  return made;
}

/** What must hold for an "attack as though it didn't have defender" permission (read as attackers are declared). */
type DefenderCondition =
  | { kind: "always" }
  | { kind: "modified" }
  | { kind: "counters"; counter: string; atLeast: number }
  | { kind: "power"; atLeast: number }
  | { kind: "control-power"; atLeast: number }
  | { kind: "empty-hand" }
  | { kind: "control-subtype"; subtype: string }
  | { kind: "attached"; auras: boolean; equipment: boolean }
  | { kind: "graveyard-subtype"; subtype: string }
  | { kind: "counters-among-yours"; atLeast: number }
  | { kind: "graveyard-card-types"; atLeast: number };

export interface AttackDespiteDefender {
  readonly who: CombatSubject;
  readonly condition: DefenderCondition;
}

const DEFENDER_NUMBERS: Record<string, number> = { a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7 };

/** "as long as ..." on a creature's own permission; null for one not read (anything about "this turn"). */
function defenderConditionOf(clause: string): DefenderCondition | null {
  let m: RegExpExecArray | null;
  if ((m = /^this creature has (a|three or more) (?:(\+1\/\+1|judgment) )?counters? on it$/.exec(clause)) !== null) {
    return { kind: "counters", counter: m[2] ?? ANY_COUNTER, atLeast: m[1] === "a" ? 1 : 3 };
  }
  if ((m = /^this creature's power is (\d+) or greater$/.exec(clause)) !== null) return { kind: "power", atLeast: Number(m[1]) };
  if ((m = /^you control a creature with power (\d+) or greater$/.exec(clause)) !== null) return { kind: "control-power", atLeast: Number(m[1]) };
  if (clause === "you have no cards in hand") return { kind: "empty-hand" };
  if ((m = /^you control an? (gate)$/.exec(clause)) !== null) return { kind: "control-subtype", subtype: "Gate" };
  if (clause === "this creature is enchanted") return { kind: "attached", auras: true, equipment: false };
  if (clause === "this creature is enchanted or equipped") return { kind: "attached", auras: true, equipment: true };
  if ((m = /^there is an? (lesson) card in your graveyard$/.exec(clause)) !== null) return { kind: "graveyard-subtype", subtype: "Lesson" };
  if ((m = /^there are (two|three|four) or more counters among creatures you control$/.exec(clause)) !== null) return { kind: "counters-among-yours", atLeast: DEFENDER_NUMBERS[m[1]!]! };
  if ((m = /^there are (two|three|four|five) or more card types among cards in your graveyard$/.exec(clause)) !== null) return { kind: "graveyard-card-types", atLeast: DEFENDER_NUMBERS[m[1]!]! };
  return null;
}

/**
 * The attack-as-though-no-defender wordings read (CR 702.3b: a creature
 * with defender can't attack; these let it, CR 609.4): "Creatures you
 * control / Modified creatures you control / Wall creatures can attack as
 * though they didn't have defender."; "Enchanted Wall can ..."; "As long as
 * equipped creature has defender, it can ..." (only one with defender needs
 * the permission, so that condition always holds when it matters); and this
 * creature's own permission "as long as" it has (three or more) counters,
 * its power is N or greater, you control a creature with power N or
 * greater, you have no cards in hand, you control a Gate, it is enchanted
 * (or equipped), there is a Lesson card in your graveyard, there are N or
 * more counters among creatures you control, or N or more card types among
 * cards in your graveyard. Not read: conditions on what happened this turn.
 */
export function attackDespiteDefenderOf(text: string): AttackDespiteDefender | null {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  let m = /^(creatures you control|modified creatures you control|wall creatures) can attack as though they didn't have defender$/.exec(t);
  if (m !== null) {
    if (m[1] === "modified creatures you control") return { who: "yours", condition: { kind: "modified" } };
    return { who: COMBAT_SUBJECTS[m[1]!]!, condition: { kind: "always" } };
  }
  if (t === "enchanted wall can attack as though it didn't have defender") return { who: "enchanted-wall", condition: { kind: "always" } };
  if (t === "as long as equipped creature has defender, it can attack as though it didn't have defender") return { who: "equipped", condition: { kind: "always" } };
  m = /^as long as (.+?), (?:it|this creature) can attack as though it didn't have defender$/.exec(t) ?? /^this creature can attack as though it didn't have defender as long as (.+)$/.exec(t);
  if (m === null) return null;
  const condition = defenderConditionOf(m[1]!);
  return condition === null ? null : { who: "self", condition };
}

/** CR 700.9: counters on it, equipped, or enchanted by an Aura its controller controls. */
function isModified(game: Game, obj: GameObject): boolean {
  if (counterCount(obj, ANY_COUNTER) > 0) return true;
  return permanents(game).some((p) => {
    if (p.attachedTo !== obj.id) return false;
    const c = characteristicsOf(game, p);
    return hasSubtype(c, "Equipment") || (hasSubtype(c, "Aura") && p.controller === obj.controller);
  });
}

const GRAVEYARD_CARD_TYPES = SPELL_TYPES | CardType.LAND;

function defenderConditionHolds(game: Game, source: GameObject, creature: GameObject, c: DefenderCondition): boolean {
  const you = source.controller;
  switch (c.kind) {
    case "always":
      return true;
    case "modified":
      return isModified(game, creature);
    case "counters":
      return counterCount(source, c.counter) >= c.atLeast;
    case "power":
      return (characteristicsOf(game, source).power ?? 0) >= c.atLeast;
    case "control-power":
      return permanents(game, you).some((p) => {
        const pc = characteristicsOf(game, p);
        return hasType(pc, CardType.CREATURE) && (pc.power ?? 0) >= c.atLeast;
      });
    case "empty-hand":
      return player(game, you).hand.length === 0;
    case "control-subtype":
      return permanents(game, you).some((p) => hasSubtype(characteristicsOf(game, p), c.subtype));
    case "attached":
      return permanents(game).some((p) => {
        if (p.attachedTo !== source.id) return false;
        const pc = characteristicsOf(game, p);
        return (c.auras && hasSubtype(pc, "Aura")) || (c.equipment && hasSubtype(pc, "Equipment"));
      });
    case "graveyard-subtype":
      return player(game, you).graveyard.some((id) => {
        const card = game.objects.get(id);
        return card !== undefined && hasSubtype(characteristicsOf(game, card), c.subtype);
      });
    case "counters-among-yours": {
      let total = 0;
      for (const p of permanents(game, you)) if (hasType(characteristicsOf(game, p), CardType.CREATURE)) total += counterCount(p, ANY_COUNTER);
      return total >= c.atLeast;
    }
    case "graveyard-card-types": {
      let types = 0;
      for (const id of player(game, you).graveyard) {
        const card = game.objects.get(id);
        if (card !== undefined) types |= characteristicsOf(game, card).typeLine.types & GRAVEYARD_CARD_TYPES;
      }
      return cardTypesOf(types as CardType).length >= c.atLeast;
    }
  }
}

/**
 * CR 702.3b with a permission (CR 609.4): whether something lets this
 * creature attack as though it didn't have defender, checked as attackers
 * are declared (CR 508.1a).
 */
export function attacksDespiteDefender(game: Game, creature: GameObject): boolean {
  for (const [source, effect] of staticDummies(game, "attack-as-though-no-defender")) {
    const rule = attackDespiteDefenderOf(String(effect.text ?? ""));
    if (rule === null || !combatSubjectCovers(game, source, rule.who, creature)) continue;
    if (defenderConditionHolds(game, source, creature, rule.condition)) return true;
  }
  return permitted(game, Act.ATTACK_DESPITE_DEFENDER, { obj: creature }) !== null;
}

/** "This creature can't attack [or block] alone", "... can't block alone", "... can only attack alone" (CR 506.5). */
export interface AloneRestriction {
  /** "not-alone": can't attack alone; "only-alone": can only attack alone. */
  readonly attack: "not-alone" | "only-alone" | null;
  readonly block: boolean;
  /** Pipsqueak: "... unless he has a +1/+1 counter on him." */
  readonly unlessPlusOneCounter: boolean;
}

/**
 * The attack-block-alone-restriction wordings read: "This creature can't
 * attack or block alone.", "This creature can't attack alone.", "This
 * creature can't block alone.", "This creature can only attack alone." and
 * Pipsqueak's "... can't attack alone unless he has a +1/+1 counter on him."
 */
export function aloneRestrictionOf(text: string): AloneRestriction | null {
  const t = text.trim().replace(/\.$/, "").toLowerCase();
  const plain = { unlessPlusOneCounter: false };
  if (t === "this creature can't attack or block alone") return { ...plain, attack: "not-alone", block: true };
  if (t === "this creature can't attack alone") return { ...plain, attack: "not-alone", block: false };
  if (t === "this creature can't block alone") return { ...plain, attack: null, block: true };
  if (t === "this creature can only attack alone") return { ...plain, attack: "only-alone", block: false };
  if (t === "this can't attack alone unless he has a +1/+1 counter on him") return { attack: "not-alone", block: false, unlessPlusOneCounter: true };
  return null;
}

const ALONE_RESTRICTION: ReadonlySet<string> = new Set(["attack-block-alone-restriction"]);

function aloneRestrictions(game: Game, obj: GameObject): AloneRestriction[] {
  return [...dummiesOf(game, obj, ALONE_RESTRICTION).map((e) => String(e.text ?? "")), ...attachedPlaceholders(game, obj).filter((p) => ALONE_RESTRICTION.has(p.rule)).map((p) => p.text)]
    .map((t) => aloneRestrictionOf(t))
    .filter((r): r is AloneRestriction => r !== null);
}

/** CR 506.5, 508.1c: this creature can't be the only creature declared as an attacker. */
export function cantAttackAlone(game: Game, obj: GameObject): boolean {
  return aloneRestrictions(game, obj).some((r) => r.attack === "not-alone" && !(r.unlessPlusOneCounter && counterCount(obj, "+1/+1") > 0));
}

/** CR 506.5, 508.1c: if this creature attacks, it must be the only creature declared as an attacker. */
export function attacksOnlyAlone(game: Game, obj: GameObject): boolean {
  return aloneRestrictions(game, obj).some((r) => r.attack === "only-alone");
}

/** CR 506.5, 509.1b: this creature can't be the only creature declared as a blocker. */
export function cantBlockAlone(game: Game, obj: GameObject): boolean {
  return aloneRestrictions(game, obj).some((r) => r.block);
}
