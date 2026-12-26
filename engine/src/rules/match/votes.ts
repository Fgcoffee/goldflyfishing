/** What is asked about the last vote (CR 701.38), which `cr700_additional_rules/voting.ts` holds. */
import type { Game } from "../../kernel/game";
import type { PlayerId } from "../../kernel/ids";

/** Who voted for `choice`, in the order they did, once per vote. */
export function votersFor(game: Game, choice: string): PlayerId[] {
  const voters: PlayerId[] = [];
  for (const [pid, votes] of game.lastVote) for (const vote of votes) if (vote === choice) voters.push(pid);
  return voters;
}

/** "With the most votes or tied for most votes": nothing, if nobody voted. */
export function mostVoted(game: Game): string[] {
  const tally = new Map<string, number>();
  for (const votes of game.lastVote.values()) for (const vote of votes) tally.set(vote, (tally.get(vote) ?? 0) + 1);
  const most = Math.max(0, ...tally.values());
  return [...tally].filter(([, n]) => n === most).map(([vote]) => vote);
}

/** Whether `other` voted for a choice `pid` voted for too; or, not `alike`, for one `pid` didn't. */
export function votedLike(game: Game, pid: PlayerId, other: PlayerId, alike: boolean): boolean {
  const mine = game.lastVote.get(pid) ?? [];
  return (game.lastVote.get(other) ?? []).some((vote) => mine.includes(vote) === alike);
}
