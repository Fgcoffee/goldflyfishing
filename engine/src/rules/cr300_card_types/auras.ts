/**
 * An Aura entering the battlefield other than by resolving as an Aura spell
 * (CR 303.4f-g, 303.4i), and Equipment put there attached (CR 301.5e).
 * Python: mtgfish/rules/cr300_card_types/cr303_auras.py.
 *
 * Nothing here is targeted, so hexproof and shroud don't matter; the enchant
 * ability and protection (CR 702.16c) do.
 */
import type { Ability, ObjectFilter, PlayerFilter } from "../../ir";
import { Zone } from "../../kernel/enums";
import { agentFor, livingPlayers, permanents, type Game } from "../../kernel/game";
import type { GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { isPlayerTarget, playerTarget, targetPlayer, type PlayerId } from "../../kernel/ids";
import { attach, attachToPlayer } from "../cr100_game_concepts/actions";
import { playerProtectedFrom, protectedFrom } from "../cr100_game_concepts/protection";
import { abilityKeyword, hasSubtype } from "../cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "../cr600_spells_and_abilities/layers";
import { installReplacementHooks } from "../cr600_spells_and_abilities/replacement_hooks";
import { enchantableScope } from "../cr600_spells_and_abilities/targeting";
import { mayBeAttachedTo } from "../cr700_additional_rules/sba";
import { PlayerScope } from "../match/enums";

/** What the Aura's enchant ability says; null for what isn't an Aura, or one whose enchant ability wasn't read. */
function enchantQuality(game: Game, obj: GameObject): ObjectFilter | PlayerFilter | null {
  const chars = characteristicsOf(game, obj);
  if (!hasSubtype(chars, "Aura")) return null;
  const enchant = (chars.abilities as readonly Ability[]).find((a) => abilityKeyword(a).toLowerCase() === "enchant" && a.quality != null);
  return (enchant?.quality as unknown as ObjectFilter | PlayerFilter | undefined) ?? null;
}

/** What the Aura could enchant as it enters under this player's control, as target ids. */
export function legalHosts(game: Game, aura: GameObject, playerId: PlayerId): number[] {
  const quality = enchantQuality(game, aura);
  if (quality === null) return [];
  if (quality.$ === "PlayerFilter") {
    const opponentsOnly = enchantableScope(quality as PlayerFilter) === PlayerScope.TARGET_OPPONENT;
    return livingPlayers(game)
      .filter((p) => !(opponentsOnly && p.id === playerId) && !playerProtectedFrom(game, p.id, aura))
      .map((p) => playerTarget(p.id));
  }
  return permanents(game)
    .filter((host) => host.id !== aura.id && host.zone === Zone.BATTLEFIELD) // CR 303.4d
    .filter((host) => matchHooks().matches(game, host, quality as ObjectFilter, { source: aura.id, controller: playerId }) && !protectedFrom(game, host, aura))
    .map((host) => host.id);
}

/** The one of these its controller picks (CR 303.4f): chosen as a target is, though nothing is targeted. */
function picked(game: Game, obj: GameObject, hosts: readonly number[]): number {
  const agent = agentFor(game, obj.controller) as { chooseTargets?(g: Game, p: PlayerId, source: number, groups: number[][]): number[][] | null } | null;
  const said = hosts.length > 1 ? agent?.chooseTargets?.(game, obj.controller, obj.id, [[...hosts]])?.find((group) => group.length > 0)?.[0] : undefined;
  return said !== undefined && hosts.includes(said) ? said : hosts[0]!;
}

function putOn(game: Game, obj: GameObject, hosts: readonly number[]): void {
  if (hosts.length === 0) return;
  const on = picked(game, obj, hosts);
  if (isPlayerTarget(on)) attachToPlayer(game, obj, targetPlayer(on));
  else attach(game, obj, game.objects.get(on)!);
}

installReplacementHooks({
  auraGovernsEntry: (game, obj) => enchantQuality(game, obj) !== null,
  auraLegalHosts: legalHosts,
  auraAttachAsItEnters: putOn,
  // CR 301.5e, 303.4h: Equipment told to enter attached to what it can't be on enters unattached, as does anything else.
  attachedAsItEnters: (game, obj, onto) => {
    const chars = characteristicsOf(game, obj);
    if (!hasSubtype(chars, "Equipment") && !hasSubtype(chars, "Fortification")) return;
    putOn(game, obj, onto.filter((id) => !isPlayerTarget(id) && game.objects.has(id) && mayBeAttachedTo(game, obj, game.objects.get(id)!)));
  },
});
