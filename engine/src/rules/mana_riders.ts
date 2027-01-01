/** What mana does when it is spent on a spell (CR 106.6): the ability its "mana-spent-rider" carries, about the spell it paid for. */
import type { Ability, ObjectFilter } from "../ir";
import { event, EventKind } from "../kernel/events";
import type { Game } from "../kernel/game";
import type { GameObject } from "../kernel/gameobject";
import { matchHooks } from "../kernel/hooks";
import type { PlayerId } from "../kernel/ids";
import { execute, newResolution } from "./cr600_spells_and_abilities/resolve";
import { pendingTrigger } from "./cr600_spells_and_abilities/triggers";
import { list } from "./ir_read";
import type { ManaRider } from "./mana/pool";

/** What the mana paid for each spell being cast will do, once it is cast. */
const waiting = new WeakMap<GameObject, [PlayerId, ManaRider, number][]>();

/** Noted as it is paid; a cast that is rewound did nothing (CR 733.1). */
export function noteSpent(spell: GameObject, payer: PlayerId, rider: ManaRider, amount: number): void {
  waiting.set(spell, [...(waiting.get(spell) ?? []), [payer, rider, amount]]);
}

/** The spell is cast (CR 601.2i), and its commander's casts counted: what its mana does, it does. */
export function spentManaDoes(game: Game, spell: GameObject): void {
  const noted = waiting.get(spell) ?? [];
  waiting.delete(spell);
  for (const [payer, rider, amount] of noted) manaDoes(game, payer, spell, rider, amount);
}

/**
 * "When you spend this mana to cast ..." triggers once for each mana so spent,
 * and goes on the stack over the spell (CR 603.3). "If this mana is spent on
 * ..." is said of the spell as it is paid for, however many of them it took.
 */
function manaDoes(game: Game, payer: PlayerId, spell: GameObject, rider: ManaRider, amount: number): void {
  const ability = list(rider.does?.granted_abilities)[0] as Ability | undefined;
  const which = ability?.trigger?.subject as ObjectFilter | undefined;
  if (ability === undefined || which === undefined) return;
  if (!matchHooks().matches(game, spell, which, { source: rider.source, controller: payer })) return;
  const cast = event(EventKind.CAST_SPELL, { player: payer, objectId: spell.id });
  if (list(rider.does!.keywords).includes("if")) {
    execute(newResolution(game, rider.source, payer, { remembered: [spell.id], triggerEvent: cast } as never), list(ability.effects));
    return;
  }
  for (let i = 0; i < amount; i += 1) game.pendingTriggers.push(pendingTrigger(rider.source, ability, cast, payer));
}
