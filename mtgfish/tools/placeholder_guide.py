"""A readable guide to every placeholder, for people writing the engine rules.

    python -m mtgfish.tools.placeholder_guide --run --write   # census now, write docs/PLACEHOLDERS.md
    python -m mtgfish.tools.placeholder_guide CENSUS.jsonl.gz  # print it from a census file

A placeholder is part of a card the parser has read but the engine can't do
yet (EffectKind.DUMMY, ``mtgfish.parser.dummies``). An ability containing an
unbuilt placeholder is switched off in games until its kind is built. This
guide lists every kind with what it means, the cards waiting on it, the
fields it carries and where to build it, so a contributor can pick one and
make it work. ``engine/status/dummy_backlog.md`` stays the agents' terse
backlog; this is the human-friendly version of the same data.
"""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

from ..parser.dummies import DUMMIES, ENGINE_IMPLEMENTED, VERIFIED, flags_of, is_unread_placeholder

REPO = Path(__file__).resolve().parents[2]
GUIDE = REPO / "docs" / "PLACEHOLDERS.md"


def _rows(path: str):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def collect(path: str) -> dict:
    """Per placeholder kind: the cards using it, examples, parameters seen, unlocks."""
    kinds: dict[str, dict] = defaultdict(lambda: {"cards": {}, "examples": [], "params": Counter(), "unlock": set()})
    from ..parser.dummies import is_working

    for row in _rows(path):
        if row.get("status") == "notext":
            continue
        rank = row.get("rank") or 10**9
        missing: set[str] = set()
        not_parsed = False
        for ab in row["abilities"]:
            if not ab.get("parsed", ab.get("ok")):
                not_parsed = True
            for entry in ab.get("dummies", []):
                rule, keywords, text = entry[0], entry[1], (entry[2] if len(entry) > 2 else None)
                k = kinds[rule]
                k["cards"][row["name"]] = rank
                for kw in keywords:
                    k["params"][str(kw)] += 1
                if len(k["examples"]) < 40:
                    k["examples"].append((rank, row["name"], ab.get("text", ""), ab.get("ir", "")))
                if not is_working(rule, tuple(keywords), text):
                    missing.add(rule)
        if len(missing) == 1 and not not_parsed:
            kinds[next(iter(missing))]["unlock"].add((row["name"], rank))
    return kinds


def _counts(cards: dict) -> tuple[int, int, int]:
    ranks = cards.values()
    return (sum(1 for r in ranks if r <= 1000), sum(1 for r in ranks if r <= 5000), len(cards))


def _unlock(k: dict) -> tuple[int, int, int]:
    ranks = [r for _, r in k["unlock"]]
    return (sum(1 for r in ranks if r <= 1000), sum(1 for r in ranks if r <= 5000), len(ranks))


def _status(name: str) -> str:
    if name in VERIFIED:
        return "built, verified"
    if name in ENGINE_IMPLEMENTED:
        return "built"
    return "not built"


def _flags(name: str) -> str:
    f = sorted(flags_of(name))
    return ", ".join(f) if f else "-"


HOWTO = """\
## How placeholders work

- The parser reads every ability's outline: its kind (triggered, activated, static, spell), when it fires and what it costs.
- A part the engine can't do yet becomes a **placeholder**: an effect with `kind` 998 (EffectKind.DUMMY), a `rule` naming its kind, the card's words in `text`, and any parameters it read (often in `keywords`, `targets`, `amount`).
- **In games, an ability with an unbuilt placeholder is switched off:** it never fires, can't be activated and has no effect, as if the card didn't have it. So a placeholder can never make a card stronger than printed. There is one exception: kinds flagged `bonus` (pure benefits) are skipped while the rest of the ability runs.
- **`drawback`** kinds are the dangerous ones: switching them off makes the card *stronger* than printed (enters tapped, sacrifice at end of turn, upkeep costs...). Those cards are reported as "plays stronger than printed". Building drawback kinds early makes results more honest.
- When a kind is **built**, every card waiting on it starts working at once, with no re-parsing.

**Parsed vs working:** a card is *parsed* when every ability is read (placeholders included), and *working* when nothing it needs is unbuilt. **Unlock** is the number of cards for which a kind is the *only* thing missing, so building it makes them fully working. Build in unlock order for the biggest gain.

## How to build a placeholder kind

1. Pick a kind below, ideally a high unlock count, or a `drawback`. Read its examples and what the engine needs.
2. Implement it in the TypeScript engine, `engine/src/rules/dummies.ts`, reading the placeholder's own fields. Follow the existing kinds there (e.g. `mana-spent-trigger`, `next-spell-rider`); `resolveDummy` and the hooks it is called from show where each sort of kind plugs in.
3. Add its name to `IMPLEMENTED_DUMMIES` in `engine/src/rules/dummies.ts` **and** to `ENGINE_IMPLEMENTED` in `mtgfish/parser/dummies.py` (a test checks they match).
4. Test it on 2-3 real cards. Copy a `*_real.test.ts` file in `engine/test/rules/` (e.g. `annihilator_real.test.ts`); the cards' IR comes from `engine/test/fixtures` (see `schema/fixtures.txt` to add a card).
5. Check:
   - `cd engine && npm test && npm run typecheck`;
   - `python -m pytest -n 4` from the repo root;
   - the bench: no crashes or new runaways.

   Building a kind switches on many cards at once.
6. Regenerate the backlog and this guide: `python -m mtgfish.tools.dummy_report --run --write` and `python -m mtgfish.tools.placeholder_guide --run --write`. Then commit on the shared branch (`git pull --rebase` first; never force-push).

Kinds named `unread-...` aren't engine work yet: the parser read the ability's outline but not its words. They're listed at the end, for the parser agents (or anyone writing wording rules).
"""


def markdown(kinds: dict, numbers: str = "") -> str:
    named = {d.name: d for d in DUMMIES}
    rule_kinds = [n for n in kinds if not is_unread_placeholder(n)]
    for n in named:
        if n not in kinds and not is_unread_placeholder(n):
            rule_kinds.append(n)
            kinds[n]  # empty entry
    unread_kinds = [n for n in kinds if is_unread_placeholder(n)]

    def order(n: str):
        u = _unlock(kinds[n])
        c = _counts(kinds[n]["cards"])
        return (_status(n) != "not built", -u[0], -u[1], -u[2], -c[0], -c[1], -c[2], n)

    rule_kinds.sort(key=order)
    out = ["# Placeholders: what the engine still needs to build", ""]
    out.append("*Generated by `python -m mtgfish.tools.placeholder_guide --run --write`; regenerate it after each batch.*")
    out.append("")
    if numbers:
        out += [numbers, ""]
    out += [HOWTO, "## All placeholder kinds", ""]
    out.append("Unbuilt kinds first, by unlock. Counts are cards: top 1,000 / top 5,000 / all, by play rank.")
    out.append("")
    out.append("| kind | status | flags | unlock | cards using it | CR |")
    out.append("|---|---|---|---|---|---|")
    for n in rule_kinds:
        k = kinds[n]
        u = _unlock(k)
        c = _counts(k["cards"])
        cr = named[n].rule if n in named else ""
        out.append(f"| [`{n}`](#{n}) | {_status(n)} | {_flags(n)} | {u[0]} / {u[1]} / {u[2]} | {c[0]} / {c[1]} / {c[2]} | {cr} |")
    out.append("")
    out.append("## Each kind")
    out.append("")
    for n in rule_kinds:
        k = kinds[n]
        d = named.get(n)
        u = _unlock(k)
        c = _counts(k["cards"])
        out.append(f"### {n}")
        out.append("")
        out.append(f"- **Status:** {_status(n)}. **Flags:** {_flags(n)}. **CR:** {d.rule if d and d.rule else '-'}")
        out.append(f"- **What the engine needs:** {d.needs if d else '(not described in the registry yet)'}")
        out.append(f"- **Cards using it:** {c[0]} in the top 1,000, {c[1]} in the top 5,000, {c[2]} in all.")
        out.append(f"- **Unlock:** building it makes {u[2]} cards fully working ({u[0]} in the top 1,000, {u[1]} in the top 5,000).")
        if k["params"]:
            common = ", ".join(f"`{p}` ({m})" for p, m in k["params"].most_common(8))
            out.append(f"- **Parameters seen** (the placeholder's `keywords`): {common}")
        if k["unlock"]:
            top = sorted(k["unlock"], key=lambda x: x[1])[:8]
            out.append("- **Cards it would switch on:** " + ", ".join(name for name, _ in top))
        if k["examples"]:
            out.append("")
            out.append("Examples (most played first):")
            out.append("")
            seen = set()
            for rank, name, text, ir in sorted(k["examples"], key=lambda e: e[0]):
                if name in seen:
                    continue
                seen.add(name)
                r = f"#{rank}" if rank < 10**9 else "unranked"
                out.append(f"- **{name}** ({r}): {text}")
                if ir:
                    out.append(f"  - parser's reading: {ir}")
                if len(seen) >= 5:
                    break
        out.append("")
    out.append("## Outline-only placeholders (`unread-...`): parser work, not engine work")
    out.append("")
    out.append("The parser read these abilities' outlines (kind, timing, cost) but not their words. Each name is the wording cluster. They need a wording rule (or a named kind above) before the engine can do anything with them. `approximate-trigger` and `approximate-target` mark a trigger or target the parser read only roughly; the ability stays off until the reading is exact. The biggest clusters, by cards in the top 5,000:")
    out.append("")
    out.append("| cluster | cards (top 1,000 / 5,000 / all) | example |")
    out.append("|---|---|---|")
    unread_kinds.sort(key=lambda n: tuple(-x for x in _counts(kinds[n]["cards"])[1::-1]) + (-len(kinds[n]["cards"]),))
    for n in unread_kinds[:60]:
        k = kinds[n]
        c = _counts(k["cards"])
        ex = min(k["examples"], key=lambda e: e[0]) if k["examples"] else None
        example = f"{ex[1]}: {ex[2][:110]}" if ex else ""
        example = example.replace("|", "/")
        out.append(f"| `{n}` | {c[0]} / {c[1]} / {c[2]} | {example} |")
    out.append("")
    out.append(f"{len(unread_kinds)} outline-only clusters in all.")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("census", nargs="?", help="a census file (python -m mtgfish.tools.census --out FILE)")
    ap.add_argument("--run", action="store_true", help="run a fresh census first")
    ap.add_argument("--write", action="store_true", help=f"write {GUIDE.relative_to(REPO)}")
    args = ap.parse_args(argv)
    path = args.census
    numbers = ""
    if args.run:
        import subprocess
        import sys
        import tempfile

        path = str(Path(tempfile.mkdtemp()) / "census.jsonl.gz")
        done = subprocess.run(
            [sys.executable, "-m", "mtgfish.tools.census", "--jobs", "4", "--out", path],
            capture_output=True, text=True, check=True,
        )
        summary = done.stdout.strip().split("\n\n")[0]
        if summary:
            numbers = "**Coverage at generation time** (`python -m mtgfish.tools.census`):\n\n```\n" + summary + "\n```"
    if not path:
        ap.error("give a census file or --run")
    text = markdown(collect(path), numbers)
    if args.write:
        GUIDE.parent.mkdir(parents=True, exist_ok=True)
        GUIDE.write_text(text, encoding="utf-8")
        print(f"wrote {GUIDE.relative_to(REPO)}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
