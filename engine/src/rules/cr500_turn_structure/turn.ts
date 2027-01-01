/**
 * Turn structure and turn-based actions (CR 500-514). Ported from
 * mtgfish/rules/cr500_turn_structure/cr500_turn.py.
 *
 * A turn is five phases, some with steps. Turn-based actions happen as a step
 * begins, without the stack (CR 703.2). Untap and cleanup grant no priority
 * (CR 502.4, 514.3) - unless, in cleanup, an SBA or trigger happens, and then
 * another cleanup step follows (CR 514.3a).
 */

import { manaKeptAtStepEnd, maximumHandSize } from "../dummies";
import { staticDummies, untapDuringOthersUntapStep } from "../dummies";
import type { Ability, Effect } from "../../ir";
import { Phase, Step } from "../../kernel/enums";
import { event, EventKind } from "../../kernel/events";
import {
  agentFor,
  COMBAT_PHASES_KEY,
  drawStepStartKey,
  extraPhase,
  invalidateAllCharacteristics,
  turnHistoryCountKey,
  logRecord,
  nextPlayer,
  permanents,
  player,
  releasePlayer,
  type ExtraPhase,
  type Game,
} from "../../kernel/game";
import type { GameObject } from "../../kernel/gameobject";
import type { ObjectId, PlayerId } from "../../kernel/ids";
import { clearPool } from "../cr100_game_concepts/mana_pool";
import { beginPlayerTurn } from "../cr100_game_concepts/player";
import { discard, draw } from "../cr100_game_concepts/actions";
import { runPriority, settle, type Agent } from "../cr100_game_concepts/priority";
import { charsManaValue, hasKeyword } from "../cr200_parts_of_a_card/characteristics";
import { sagaLoreCounters } from "../cr300_card_types/card_types";
import { ir, num } from "../ir_read";
import { isAbout, staticEffects } from "../static_effects";
import { endWhileSourcePersists, endWhileSourceTapped, expireAsEndStepBegins, expireAtCleanup, expireAtEndOfCombat, expireAtStartOfTurn, somethingLastsWhileTapped } from "../cr600_spells_and_abilities/durations";
import { characteristicsOf } from "../cr600_spells_and_abilities/layers";
import { execute, newResolution } from "../cr600_spells_and_abilities/resolve";
import type { DelayedTrigger } from "../cr600_spells_and_abilities/triggers";
import { controlsAnAttraction, rollToVisit } from "../cr700_additional_rules/attractions";
import {
  checkDayNightTransition,
  initiativeUpkeep,
  monarchEndStepDraw,
  radCounterMilling,
} from "../cr700_additional_rules/designations";
import { checkStateBasedActions } from "../cr700_additional_rules/sba";
import { emit } from "../emit";
import { randrange } from "../../kernel/random";
import { setUpGame, type SetupDeck } from "../cr100_game_concepts/setup";
import { cardCatalog, setCardCatalog } from "../cr700_additional_rules/digital_mechanics";
import { attackers, dealCombatDamage, declareAttackers, declareBlockers, endCombat } from "./combat";
import { Act, permitted, prohibited, untapLimits } from "./restrictions";

export const TURN_SEQUENCE: readonly (readonly [Phase, Step])[] = [
  [Phase.BEGINNING, Step.UNTAP],
  [Phase.BEGINNING, Step.UPKEEP],
  [Phase.BEGINNING, Step.DRAW],
  [Phase.PRECOMBAT_MAIN, Step.MAIN],
  [Phase.COMBAT, Step.BEGINNING_OF_COMBAT],
  [Phase.COMBAT, Step.DECLARE_ATTACKERS],
  [Phase.COMBAT, Step.DECLARE_BLOCKERS],
  [Phase.COMBAT, Step.COMBAT_DAMAGE],
  [Phase.COMBAT, Step.END_OF_COMBAT],
  [Phase.POSTCOMBAT_MAIN, Step.MAIN],
  [Phase.ENDING, Step.END_STEP],
  [Phase.ENDING, Step.CLEANUP],
];

/** Rules that vary by format or house rule. */
export interface TurnOptions {
  readonly firstPlayerSkipsFirstDraw: boolean;
  readonly maxRounds: number;
}

export const DEFAULT_TURN_OPTIONS: TurnOptions = Object.freeze({ firstPlayerSkipsFirstDraw: false, maxRounds: 25 });

/** Play a game to its end, or until the turn cap. Returns the game finished. */
export function runGame(game: Game, options: TurnOptions = DEFAULT_TURN_OPTIONS, depth = 0): Game {
  const limit = options.maxRounds * Math.max(1, game.players.length);
  while (!game.gameOver && game.turn < limit) {
    takeTurn(game, options);
    if (game.restartRequested) {
      logRecord(game, "Game restarted; no player won or lost", { kind: "restart" });
      game.gameOver = true;
      game.winners = [];
      break;
    }
    if (game.gameOver) break;
    game.activePlayer = nextActivePlayer(game);
  }
  if (game.restartRequested) return restart(game, options, depth);
  if (game.runaway.startsWith("TOKEN SWARM") || game.runaway.startsWith("WORK BUDGET")) {
    logRecord(game, `Game stopped as a runaway: ${game.runaway}. Too much to simulate in reasonable time.`, { kind: "runaway" });
  } else if (game.runaway) {
    logRecord(
      game,
      `Game stopped as a runaway: ${game.runaway}. This is a bug in a card, not a property of the deck - the ability had no cost the engine could charge.`,
      { kind: "runaway" },
    );
  } else if (!game.gameOver) {
    logRecord(game, "Turn cap reached; game is a stall-out", { kind: "stall" });
  }
  return game;
}

/** CR 727: a cap on restarts restarting; two in a row is already beyond what goldfishing models. */
export const MAX_RESTARTS = 4;

/**
 * CR 727.1: build the replacement game and play it. Every card of the old
 * game is in the new one (727.2), the player who restarted it goes first
 * (727.1a), and the seed comes from the old game's PRNG, so one run seed
 * still reproduces everything. As in Python, the new game has no agents or
 * observer of its own: they were seated on the old one.
 */
function restart(game: Game, options: TurnOptions, depth: number): Game {
  if (depth >= MAX_RESTARTS) {
    logRecord(game, "Restart cap reached", { kind: "cap" });
    game.gameOver = true;
    return game;
  }
  const decks = game.sourceDecks as SetupDeck[];
  if (decks.length === 0) {
    logRecord(game, "Restart requested but the decks are unknown", { kind: "unsupported" });
    return game;
  }
  const starting = game.restartStartingPlayer ?? 0;
  const fresh = setUpGame(decks, {
    seed: randrange(game.rng, 1 << 30),
    logEnabled: game.log.enabled,
    abilityProvider: game.abilityProvider,
    randomizeTurnOrder: false,
  });
  // Python passes card_catalog=game.card_catalog; digital_mechanics.ts keeps it on the game.
  setCardCatalog(fresh, cardCatalog(game));
  fresh.sourceDecks = decks.slice();
  // CR 727.1a
  fresh.activePlayer = starting;
  logRecord(fresh, "Game restarted (CR 727)", { kind: "restart" });
  // Python's run_game calls _restart without the depth, so its cap never
  // counts and a restart that keeps restarting never ends. A hang, so
  // fixed here: the depth is carried.
  return runGame(fresh, options, depth + 1);
}

/** Whose turn is next. CR 500.7: the most recent extra turn is taken first. */
export function nextActivePlayer(game: Game): PlayerId {
  let extra = game.extraTurns.pop();
  // CR 614.1b: "that player skips that turn instead" (Stranglehold). It never happens, so nothing waits for it.
  while (extra !== undefined && prohibited(game, Act.BEGIN_EXTRA_TURN, { player: extra }) !== null) {
    for (const delayed of game.delayedTriggers as DelayedTrigger[]) if (delayed.extraTurnAt === game.extraTurns.length) delayed.expired = true;
    extra = game.extraTurns.pop();
  }
  if (extra === undefined) return nextPlayer(game, game.activePlayer);
  // "At the beginning of that turn's end step" (Final Fortune): this is that turn.
  for (const delayed of game.delayedTriggers as DelayedTrigger[]) {
    if (delayed.extraTurnAt !== game.extraTurns.length) continue;
    delayed.extraTurnAt = undefined;
    delayed.onlyTurn = game.turn + 1;
  }
  return extra;
}

/** CR 505.1a-b: main phases counted within the turn. */
interface TurnProgress {
  mainPhases: number;
}

/** CR 602.5b, 606.3: "only once each turn" is counted per turn. */
export function clearTurnActivations(game: Game): void {
  for (const obj of game.objects.values()) if (obj.activationsThisTurn.size > 0) obj.activationsThisTurn.clear();
}

/** Run one complete turn. */
export function takeTurn(game: Game, options: TurnOptions = DEFAULT_TURN_OPTIONS): void {
  game.turn += 1;
  const active = player(game, game.activePlayer);
  active.turnsBegun += 1;
  game.lastTurnHistory = new Map(game.turnHistory);
  game.turnHistory.clear();
  game.lastTurnObjects = game.turnObjects;
  game.turnObjects = [];
  // "This turn" starts over for whatever the board asks about it.
  invalidateAllCharacteristics(game);
  game.triggeredOnceThisTurn.clear();
  game.modesChosenThisTurn.clear();
  game.exhaustedLoopSteps.clear();
  game.continuingLoopSteps.clear();
  for (const p of game.players) beginPlayerTurn(p);
  clearTurnActivations(game);
  checkDayNightTransition(game, game.activePlayer);
  game.spellsCastLastTurn = game.spellsCastThisTurn;
  game.spellsCastThisTurn = 0;
  expireAtStartOfTurn(game);
  logRecord(game, `--- Turn ${game.turn}: ${active.name} ---`, { kind: "turn", player: active.id });
  emit(game, event(EventKind.TURN_BEGAN, { player: game.activePlayer }));
  const progress: TurnProgress = { mainPhases: 0 };
  for (const [i, [phase, step]] of TURN_SEQUENCE.entries()) {
    if (game.gameOver) return;
    const ending = game.endTurnRequested && step !== Step.CLEANUP;
    if (!ending && !game.skippedSteps.has(step) && !skippedByStaticAbility(game, step)) {
      runStep(game, phase, step, options, progress);
      runExtraSteps(game, options, progress);
    }
    // CR 500.8: directly after the phase, so not until its last step has ended.
    if (TURN_SEQUENCE[i + 1]?.[0] !== phase) runExtraPhases(game, options, progress);
  }
  emit(game, event(EventKind.TURN_ENDED, { player: game.activePlayer }));
  releasePlayer(game, game.activePlayer);
  game.endTurnRequested = false;
  game.skippedSteps.clear();
  game.extraPhases = []; // one still waiting for a main phase that never came
  endOfTurnCleanup(game);
}

/** More extra steps, or phases, than any turn has: a loop with nothing to stop it. */
const MOST_EXTRAS = 100;

function capExtras(game: Game): void {
  logRecord(game, "Extra phase/step loop capped", { kind: "cap" });
  game.extraSteps = [];
  game.extraPhases = [];
}

/** CR 500.9: extra steps, directly after the step that made them, the most recently created first; one can create another. */
function runExtraSteps(game: Game, options: TurnOptions, progress: TurnProgress): void {
  for (let guard = 0; game.extraSteps.length > 0 && !game.gameOver && !game.endTurnRequested; guard += 1) {
    if (guard === MOST_EXTRAS) return capExtras(game);
    runStep(game, game.phase, game.extraSteps.pop()!, options, progress);
  }
}

/**
 * CR 500.8: extra phases, directly after the phase that made them, the most
 * recently created first. Drained in a loop: one can create another, which
 * comes before those still waiting.
 */
function runExtraPhases(game: Game, options: TurnOptions, progress: TurnProgress): void {
  if (game.step === Step.MAIN) {
    // "After the second main phase this turn, there's an additional combat phase": here it is.
    game.extraPhases = game.extraPhases.map((e) => (extraPhase(e).afterMain === progress.mainPhases ? { ...extraPhase(e), afterMain: 0 } : e));
  }
  const next = (): number => game.extraPhases.map((e) => extraPhase(e).afterMain).lastIndexOf(0);
  for (let guard = 0; next() >= 0; guard += 1) {
    if (guard === MOST_EXTRAS) return capExtras(game);
    const [{ phase, riders }] = game.extraPhases.splice(next(), 1).map(extraPhase) as [ExtraPhase];
    // "At the beginning of that combat, ...": waiting for this beginning only.
    for (const { effects, source, controller, remembered } of riders) execute(newResolution(game, source, controller, { remembered: [...remembered] }), effects as readonly Effect[]);
    for (const [sequencePhase, step] of TURN_SEQUENCE) {
      if (game.gameOver || game.endTurnRequested) return;
      if (sequencePhase !== phase || skippedByStaticAbility(game, step)) continue;
      runStep(game, phase, step, options, progress);
      runExtraSteps(game, options, progress);
    }
  }
}

const FIRST_STEP_OF_PHASE: ReadonlySet<Step> = new Set([Step.UNTAP, Step.MAIN, Step.BEGINNING_OF_COMBAT, Step.END_STEP]);

function runStep(game: Game, phaseIn: Phase, step: Step, options: TurnOptions, progress: TurnProgress): void {
  if (skippedForWantOfAttackers(game, step)) return;
  const phase = mainPhaseKind(phaseIn, step, progress);
  game.phase = phase;
  game.step = step;
  if (step === Step.END_STEP) expireAsEndStepBegins(game);
  if (step === Step.BEGINNING_OF_COMBAT) game.turnHistory.set(COMBAT_PHASES_KEY, (game.turnHistory.get(COMBAT_PHASES_KEY) ?? 0) + 1);
  if (FIRST_STEP_OF_PHASE.has(step)) emit(game, event(EventKind.PHASE_BEGAN, { player: game.activePlayer, amount: phase }));
  emit(game, event(EventKind.STEP_BEGAN, { player: game.activePlayer, amount: step }));
  turnBasedActions(game, step, options);
  if (step === Step.CLEANUP) {
    cleanupStep(game);
    return;
  }
  if (step === Step.UNTAP) return;
  runPriority(game);
  if (step === Step.END_OF_COMBAT) endOfCombat(game); // CR 511.3: as the step ends
  emptyManaPools(game, step);
  emit(game, event(EventKind.STEP_ENDED, { player: game.activePlayer, amount: step }));
}

const SKIP_STEP: number = ir("EffectKind.SKIP_STEP");

/** "Skip your draw step" (Necropotence): CR 614.10, asked as the step would begin (CR 614.10a). */
function skippedByStaticAbility(game: Game, step: Step): boolean {
  for (const standing of staticEffects(game, SKIP_STEP)) {
    if (num(standing.effect.amount?.constant) === step && isAbout(game, standing, game.activePlayer)) return true;
  }
  return false;
}

/** CR 505.1a: only the turn's first main phase is precombat. */
function mainPhaseKind(phase: Phase, step: Step, progress: TurnProgress): Phase {
  if (step !== Step.MAIN) return phase;
  progress.mainPhases += 1;
  return progress.mainPhases === 1 ? Phase.PRECOMBAT_MAIN : Phase.POSTCOMBAT_MAIN;
}

/** CR 508.8: with nobody attacking there are no blockers or damage steps. */
function skippedForWantOfAttackers(game: Game, step: Step): boolean {
  if (step !== Step.DECLARE_BLOCKERS && step !== Step.COMBAT_DAMAGE) return false;
  return attackers(game).size === 0;
}

function emptyManaPools(game: Game, step: Step | null = null): void {
  if (game.relaxations.manaPoolsPersist) return;
  // CR 702.189a: combat mana survives the combat phase's step ends.
  const keepCombatMana = step !== null && game.phase === Phase.COMBAT && step !== Step.END_OF_COMBAT;
  // Mana kept until end of turn goes as the cleanup step ends (called with no step).
  const keepTurnMana = step !== null;
  for (const p of game.players) {
    const lost = clearPool(p.manaPool, keepCombatMana, keepTurnMana, manaKeptAtStepEnd(game, p.id)); // Upwelling (CR 500.5)
    if (lost > 0) emit(game, event(EventKind.MANA_EMPTIED, { player: p.id, amount: lost }));
  }
}

/** CR 703.1, 703.3: what a step does as it begins, before priority. */
export function turnBasedActions(game: Game, step: Step, options: TurnOptions): void {
  if (step === Step.UNTAP) {
    untapStep(game);
  } else if (step === Step.MAIN && game.phase === Phase.PRECOMBAT_MAIN) {
    radCounterMilling(game, game.activePlayer);
    sagaLoreCounters(game);
    if (controlsAnAttraction(game, game.activePlayer)) rollToVisit(game, game.activePlayer);
  } else if (step === Step.UPKEEP) {
    emit(game, event(EventKind.UPKEEP, { player: game.activePlayer }));
    initiativeUpkeep(game);
  } else if (step === Step.END_STEP) {
    emit(game, event(EventKind.END_STEP, { player: game.activePlayer }));
    monarchEndStepDraw(game);
  } else if (step === Step.DRAW) {
    drawStep(game, options);
  } else if (step === Step.DECLARE_ATTACKERS) {
    declareAttackers(game);
  } else if (step === Step.DECLARE_BLOCKERS) {
    declareBlockers(game);
  } else if (step === Step.COMBAT_DAMAGE) {
    dealCombatDamage(game);
  }
}

/** CR 502: phasing, then untapping. */
/** What agents may implement to keep a permanent tapped in their untap step. */
/**
 * Which permanents untap where a player "can't untap more than one land
 * during their untap step" (Winter Orb, Static Orb, Smoke; CR 502.3): the
 * active player's choice, among those nothing else keeps tapped, so that
 * each limit holds. With no agent: the creatures and lands worth most first.
 */
function withinUntapLimits(game: Game, active: PlayerId): (obj: GameObject) => boolean {
  const limits = untapLimits(game, active);
  if (limits.length === 0) return () => true;
  const room = limits.map((l) => l.most);
  const covering = (obj: GameObject): number[] => limits.flatMap((l, i) => (l.covers(obj) ? [i] : []));
  const tapped = permanents(game, active).filter((obj) => obj.tapped && !obj.skipsNextUntap
    && prohibited(game, Act.UNTAP_DURING_UNTAP_STEP, { obj }) === null && prohibited(game, Act.UNTAP, { obj }) === null);
  const held = tapped.filter((obj) => covering(obj).length > 0);
  const agent = agentFor(game, active) as UntapChooser | undefined;
  const wanted = agent?.chooseToUntap?.(game, active, held) ?? [];
  const worth = (obj: GameObject): number => {
    const chars = characteristicsOf(game, obj);
    return (chars.abilities as readonly Ability[]).filter((a) => a.is_mana_ability === true).length + charsManaValue(chars);
  };
  const order = [...wanted.filter((o) => held.includes(o)), ...held.filter((o) => !wanted.includes(o)).sort((a, b) => worth(b) - worth(a) || a.id - b.id)];
  const untaps = new Set<ObjectId>();
  for (const obj of order) {
    const under = covering(obj);
    if (!under.every((i) => room[i]! > 0)) continue;
    for (const i of under) room[i]! -= 1;
    untaps.add(obj.id);
  }
  return (obj) => covering(obj).length === 0 || untaps.has(obj.id);
}

interface UntapChooser {
  /** Which of these to untap first, where only so many of them can be (Winter Orb). */
  chooseToUntap?(game: Game, player: PlayerId, among: GameObject[]): GameObject[];
  chooseNotToUntap?(game: Game, player: PlayerId, permanent: GameObject): boolean;
}

/**
 * "You may choose not to untap this artifact during your untap step."
 * (Vedalken Shackles, Rubinia Soulsinger): the active player settles it as
 * they work out what untaps (CR 502.3). With no agent it stays tapped while
 * something lasts for as long as it does, and untaps otherwise.
 */
function staysTapped(game: Game, active: PlayerId, obj: GameObject): boolean {
  const agent = agentFor(game, active) as UntapChooser | undefined;
  return agent?.chooseNotToUntap?.(game, active, obj) ?? somethingLastsWhileTapped(game, obj.id);
}

function untapStep(game: Game): void {
  const active = game.activePlayer;
  for (const p of game.players) p.speedIncreasedThisTurn = false;
  // CR 701.15b: goad lasts until the goading player's next turn.
  for (const id of game.battlefield) {
    const obj = game.objects.get(id);
    if (obj !== undefined && !obj.goadedForGood.has(active)) obj.goadedBy.delete(active);
  }
  for (const id of [...game.battlefield]) {
    const obj = game.objects.get(id);
    if (obj === undefined || obj.controller !== active) continue;
    if (obj.phasedOut) {
      obj.phasedOut = false;
      obj.phasingScheduled = false;
      emit(game, event(EventKind.PHASED_IN, { objectId: obj.id, player: active }));
    } else if (hasKeyword(characteristicsOf(game, obj), "Phasing")) {
      obj.phasedOut = true;
      obj.phasingScheduled = true;
      endWhileSourcePersists(game, obj.id); // CR 702.26f
      emit(game, event(EventKind.PHASED_OUT, { objectId: obj.id, player: active }));
    }
  }
  invalidateAllCharacteristics(game);
  const limited = withinUntapLimits(game, active);
  const mayStay = new Set(staticDummies(game, "may-choose-not-to-untap", active).map(([source]) => source.id));
  for (const obj of permanents(game, active)) {
    // CR 502.3: "effects can keep one or more of a player's permanents from
    // untapping"; a one-turn freeze is used up by this untap step, tapped or not.
    if (obj.skipsNextUntap) {
      obj.skipsNextUntap = false;
      if (obj.tapped) {
        logRecord(game, `${characteristicsOf(game, obj).name} does not untap (its controller's next untap step)`, { kind: "restriction" });
        continue;
      }
    }
    if (!obj.tapped) continue;
    const blocked = prohibited(game, Act.UNTAP_DURING_UNTAP_STEP, { obj }) ?? prohibited(game, Act.UNTAP, { obj });
    if (blocked !== null) {
      logRecord(game, `${characteristicsOf(game, obj).name} does not untap (${String(blocked)})`, { kind: "restriction" });
      continue;
    }
    if (!limited(obj)) {
      logRecord(game, `${characteristicsOf(game, obj).name} does not untap (its controller untaps others)`, { kind: "restriction" });
      continue;
    }
    if (mayStay.has(obj.id) && staysTapped(game, active, obj)) {
      logRecord(game, `${characteristicsOf(game, obj).name} stays tapped (its controller's choice)`, { kind: "restriction" });
      continue;
    }
    obj.tapped = false;
    endWhileSourceTapped(game, obj.id);
  }
  untapDuringOthersUntapStep(game, active); // Seedborn Muse (rules/dummies.ts)
  emit(game, event(EventKind.UNTAP_STEP, { player: active }));
  // CR 302.6: summoning sickness ends; CR 702.30a reads what arrived.
  for (const obj of permanents(game, active)) {
    obj.arrivedSinceLastTurn = obj.newlyControlled;
    obj.newlyControlled = false;
    obj.summoningSick = false;
  }
  invalidateAllCharacteristics(game);
}

/** CR 504.1: the active player draws (CR 103.8a in some formats skips it). */
function drawStep(game: Game, options: TurnOptions): void {
  const drawn = game.turnHistory.get(turnHistoryCountKey(EventKind.DREW_CARD, game.activePlayer)) ?? 0;
  game.turnHistory.set(drawStepStartKey(game.activePlayer), drawn);
  if (options.firstPlayerSkipsFirstDraw && game.turn === 1 && game.activePlayer === game.turnOrder[0]) {
    logRecord(game, "First player skips their first draw step");
    return;
  }
  draw(game, game.activePlayer, 1);
  emit(game, event(EventKind.DRAW_STEP, { player: game.activePlayer }));
}

function endOfCombat(game: Game): void {
  endCombat(game);
  expireAtEndOfCombat(game);
}

export const MAX_CLEANUP_ROUNDS = 20;

/**
 * CR 514: discard to hand size and clear damage, without priority - unless
 * that caused an SBA or trigger, and then priority and another cleanup.
 */
function cleanupStep(game: Game): void {
  for (let i = 0; i < MAX_CLEANUP_ROUNDS; i += 1) {
    game.endTurnRequested = false; // here already; ended during this step, a new one begins (CR 724.1d)
    discardToHandSize(game);
    clearDamageAndExpireEffects(game);
    emit(game, event(EventKind.CLEANUP, { player: game.activePlayer }));
    let needsPriority = game.pendingTriggers.length > 0;
    if (checkStateBasedActions(game)) needsPriority = true;
    if (!needsPriority) {
      emptyManaPools(game);
      return;
    }
    settle(game);
    runPriority(game);
    emptyManaPools(game);
    if (game.gameOver) return;
  }
}

/** CR 514.1: the active player discards down to their maximum hand size. */
export function discardToHandSize(game: Game): void {
  const p = player(game, game.activePlayer);
  if (permitted(game, Act.DISCARD_TO_HAND_SIZE, { player: p.id }) !== null) return;
  const agent = agentFor(game, p.id) as Agent | undefined;
  const maxHand = maximumHandSize(game, p.id, p.maxHandSize); // Reliquary-style changes (rules/dummies.ts)
  while (p.hand.length > maxHand) {
    const choice = agent !== undefined ? agent.chooseDiscard(game, p.id) : (p.hand[p.hand.length - 1] as number);
    const obj = game.objects.get(choice) ?? (game.objects.get(p.hand[p.hand.length - 1] as number) as GameObject);
    discard(game, obj);
  }
}

/** CR 514.2: damage wears off and until-end-of-turn effects end, together. */
export function clearDamageAndExpireEffects(game: Game): void {
  for (const obj of permanents(game)) {
    obj.damage = 0;
    obj.dealtDeathtouchDamage = false;
    obj.regenerationShields = 0;
  }
  expireAtCleanup(game);
  invalidateAllCharacteristics(game);
}

/** Per-turn state outside the cleanup step itself. */
function endOfTurnCleanup(game: Game): void {
  for (const p of game.players) p.maxLands = 1;
  for (const obj of permanents(game)) {
    obj.attackedThisTurn = false;
    obj.attacksThisTurn = 0;
    obj.exertedThisTurn = false;
    obj.blockedThisTurn = false;
  }
}
