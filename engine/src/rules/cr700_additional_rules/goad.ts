/**
 * Goaded (CR 701.15b): who is goading a creature. A designation, so nothing
 * that takes its abilities away ends it.
 */

import { ir, num } from "../ir_read";
import { matchHooks } from "../../kernel/hooks";
import { Zone } from "../../kernel/enums";
import type { Game } from "../../kernel/game";
import type { GameObject } from "../../kernel/gameobject";
import type { PlayerId } from "../../kernel/ids";
import { staticGoaders } from "../dummies";
import { setGoadersOf } from "../match/matching";
import { staticEffects } from "../static_effects";

const GOAD = num(ir("EffectKind.GOAD"));

/**
 * The players goading it: by goad effects (`goadedBy`), by an Aura or
 * Equipment on it whose static ability says it "is goaded" (Shiny Impetus),
 * and by one that says so of the creatures it describes (Baeloth Barrityl).
 */
export function goadersOf(game: Game, obj: GameObject): ReadonlySet<PlayerId> {
  const out = new Set([...obj.goadedBy, ...staticGoaders(game, obj)]);
  if (obj.zone !== Zone.BATTLEFIELD) return out;
  for (const { source, effect } of staticEffects(game, GOAD)) {
    if (out.has(source.controller) || effect.targets == null) continue;
    if (matchHooks().matches(game, obj, effect.targets, { source: source.id, controller: source.controller })) out.add(source.controller);
  }
  return out;
}
setGoadersOf(goadersOf);
