/**
 * "Protection from the chosen color", "from the chosen player", "from each of
 * your opponents" (CR 702.16a, k), given to something else: the quality is
 * what the giver recorded, not what the object that has the protection did.
 * So it is written out with that choice as it is given: each time a static
 * ability's effect applies, or once as a spell or ability resolves (CR 608.2h).
 */

import type { Ability, ObjectFilter } from "../ir";
import { CardType } from "../kernel/enums";
import type { Game } from "../kernel/game";
import { NO_PLAYER, type ObjectId, type PlayerId } from "../kernel/ids";
import { flag, ir, list, num } from "./ir_read";
import { ControllerRelation, ValueKind } from "./match/enums";
import { commanderColorIdentity } from "./match/values";

const CHOSEN_PARITY: number = ir("Comparison.CHOSEN_PARITY");
const isFilter = (q: unknown): q is ObjectFilter => (q as { $?: string } | null | undefined)?.$ === "ObjectFilter";
const asksWhose = (spec: ObjectFilter): boolean =>
  num(spec.controller) === ControllerRelation.CHOSEN_PLAYER || num(spec.controller) === ControllerRelation.OPPONENT || num(spec.controller) === ControllerRelation.YOU;
const byNumber = (spec: ObjectFilter): boolean =>
  spec.mana_value != null && (num(spec.mana_value.comparison) === CHOSEN_PARITY || num(spec.mana_value.value.kind) === ValueKind.CHOSEN_NUMBER);
/** "Each color that's not in your commander's color identity" (Commander's Plate). */
const OUTSIDE_IDENTITY = "outside your commander's color identity";
const EVERY_COLOUR = 31;
const unsettled = (spec: ObjectFilter): boolean =>
  flag(spec.of_chosen_type) || flag(spec.of_chosen_color) || flag(spec.of_chosen_name) || flag(spec.source_only) || spec.designated === OUTSIDE_IDENTITY || asksWhose(spec) || byNumber(spec) || list(spec.any_of).some(unsettled);

/** Matches nothing: both coloured and colourless. */
const NOTHING = { must_be_coloured: true, must_be_colorless: true };

const WRITTEN = new WeakMap<Ability, Map<string, Ability>>();

/** `ability` as `source`, controlled by `controller`, gives it. */
export function withChoiceOf(game: Game, source: ObjectId, controller: PlayerId, ability: Ability): Ability {
  const asked = [ability.quality, ability.leaves_attached].filter(isFilter);
  if (!asked.some(unsettled)) return ability;
  const giver = game.objects.get(source);
  const choices = [source, giver?.chosenType ?? "", giver?.chosenColor ?? 0, giver?.chosenName ?? "", giver?.chosenPlayer ?? NO_PLAYER, giver?.chosenNumber ?? null, giver?.chosenWord ?? ""];
  const opponents = game.players.filter((p) => p.id !== controller).map((p) => p.id);
  // CR 903.4f: undefined with no commander, and then it is protection from nothing.
  const identity = asked.some((spec) => spec.designated === OUTSIDE_IDENTITY) ? commanderColorIdentity(game, controller) : null;
  const outside = identity === null ? 0 : EVERY_COLOUR & ~identity;
  const key = JSON.stringify([choices, controller, outside]);
  let written = WRITTEN.get(ability);
  if (written === undefined) WRITTEN.set(ability, (written = new Map()));
  const before = written.get(key);
  if (before !== undefined) return before;

  const theirs = (spec: ObjectFilter, pid: PlayerId): ObjectFilter => ({ ...spec, controller: ControllerRelation.SPECIFIC as never, controller_specific: pid });
  const settle = (spec: ObjectFilter): ObjectFilter => {
    if (!unsettled(spec)) return spec;
    let out: ObjectFilter = spec;
    if (flag(spec.of_chosen_type)) {
      const type = giver?.chosenType ?? "";
      const card = (CardType as unknown as Record<string, number>)[type.toUpperCase()];
      out = { ...out, of_chosen_type: false, ...(type === "" ? NOTHING : card !== undefined ? { types_any: card as never } : { subtypes_all: [...list(spec.subtypes_all), type] }) };
    }
    if (flag(spec.of_chosen_color)) out = { ...out, of_chosen_color: false, ...(giver?.chosenColor ? { colors_any: giver.chosenColor as never } : NOTHING) };
    if (spec.designated === OUTSIDE_IDENTITY) out = { ...out, designated: "", ...(outside === 0 ? NOTHING : { colors_any: outside as never }) };
    if (flag(spec.of_chosen_name)) out = { ...out, of_chosen_name: false, ...(giver?.chosenName ? { named: [giver.chosenName] } : NOTHING) };
    if (flag(spec.source_only)) out = { ...out, source_only: false, specific: [source] };
    if (byNumber(spec)) {
      const parity = num(spec.mana_value!.comparison) === CHOSEN_PARITY;
      const comparison = parity ? ir(giver?.chosenWord === "odd" ? "Comparison.ODD" : "Comparison.EVEN") : num(spec.mana_value!.comparison);
      const none = parity ? !giver?.chosenWord : giver?.chosenNumber == null;
      out = none ? { ...out, mana_value: undefined, ...NOTHING } : { ...out, mana_value: { ...spec.mana_value!, comparison: comparison as never, value: { $: "Value", constant: parity ? 0 : giver!.chosenNumber! } as never } };
    }
    if (list(spec.any_of).length > 0) out = { ...out, any_of: list(spec.any_of).map(settle) };
    const whose = num(spec.controller);
    if (whose === ControllerRelation.YOU) return theirs(out, controller);
    if (whose === ControllerRelation.CHOSEN_PLAYER) return giver === undefined || giver.chosenPlayer === NO_PLAYER ? { ...out, controller: 0 as never, ...NOTHING } : theirs(out, giver.chosenPlayer);
    if (whose === ControllerRelation.OPPONENT) return { ...out, controller: 0 as never, any_of: opponents.map((pid) => theirs({ $: "ObjectFilter" } as ObjectFilter, pid)) };
    return out;
  };
  const made: Ability = Object.freeze({
    ...ability,
    ...(isFilter(ability.quality) ? { quality: settle(ability.quality) as never } : {}),
    ...(isFilter(ability.leaves_attached) ? { leaves_attached: settle(ability.leaves_attached) as never } : {}),
  });
  written.set(key, made);
  return made;
}
