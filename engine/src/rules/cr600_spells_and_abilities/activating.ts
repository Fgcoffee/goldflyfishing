/** Who activates an ability, where that needn't be its source's controller (CR 602.2, 602.2a). */
import type { Ability } from "../../ir";
import type { GameObject } from "../../kernel/gameobject";
import type { ObjectId, PlayerId } from "../../kernel/ids";
import { str } from "../ir_read";

/** The player activating an ability of another's permanent ("any player may activate this ability"), while they do. */
let activating: { source: ObjectId; player: PlayerId } | null = null;

/** Who pays for and controls the ability being activated (CR 602.2a): its source's controller, but for those. */
export const activatorOf = (source: GameObject): PlayerId => (activating !== null && activating.source === source.id ? activating.player : source.controller);

/** `body`, with this player activating an ability that says who may. */
export function activatedBy<T>(source: GameObject, ability: Ability, playerId: PlayerId, body: () => T): T {
  if (!str(ability.activators)) return body();
  const before = activating;
  activating = { source: source.id, player: playerId };
  try {
    return body();
  } finally {
    activating = before;
  }
}
