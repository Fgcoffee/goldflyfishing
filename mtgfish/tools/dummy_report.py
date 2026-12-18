"""The dummy-ability backlog, with how much play each shape would unlock.

    python -m mtgfish.tools.dummy_report CENSUS.jsonl.gz      # print it
    python -m mtgfish.tools.dummy_report --run --write        # census now, write the backlog

A dummy is a shape the parser recognises and the engine can't do yet
(``mtgfish.parser.dummies``). This lists every registered shape with the
cards that use it: all of them, and those in the top 1,000 and 5,000 by play
rate, and its status:

- ``recognised``: the parser emits it, the engine skips it;
- ``implemented``: the browser engine carries it out (``IMPLEMENTED_DUMMIES``
  in engine/src/rules/dummies.ts, mirrored by ``dummies.ENGINE_IMPLEMENTED``);
- ``verified``: the correctness agent checked it on real cards
  (``dummies.VERIFIED``).

``--write`` regenerates ``engine/status/dummy_backlog.md``, the one backlog
the parser and rules sessions share, sorted by top-1,000 weight. The parser
regenerates it with every batch; the rules session works from the top.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
from pathlib import Path

from ..parser.dummies import DUMMIES, ENGINE_IMPLEMENTED, VERIFIED

_MARK = re.compile(r"\(recognised, (?:not implemented yet|done by the engine): ([a-z0-9-]+)\)")

BACKLOG = Path(__file__).resolve().parents[2] / "engine" / "status" / "dummy_backlog.md"


def _empty() -> dict:
    return {"cards": {}, "top1000": set(), "top5000": set(), "unlock": {}}


def _dummies_of(ability: dict) -> list[tuple[str, tuple[str, ...], str | None]]:
    if "dummies" in ability:
        return [(d[0], tuple(d[1]), d[2] if len(d) > 2 else None) for d in ability["dummies"]]
    return [(name, (), None) for name in _MARK.findall(ability.get("ir", ""))]


#: A card's missing kind when part of it is not even parsed.
UNPARSED = "(not parsed)"


def _missing(row: dict) -> set[str]:
    """The kinds a card waits on: unbuilt, non-bonus placeholders, plus
    ``UNPARSED`` if some ability isn't parsed at all."""
    from ..parser.dummies import is_working

    out: set[str] = set()
    for ability in row["abilities"]:
        if not ability.get("parsed", ability["ok"]):
            out.add(UNPARSED)
        for rule, keywords, text in _dummies_of(ability):
            if not is_working(rule, keywords, text):
                out.add(rule)
    return out


def _add(entry: dict, key: str, row: dict) -> None:
    rank = row.get("rank")
    entry[key][row["name"]] = rank


def tally_records(records) -> dict[str, dict]:
    """Per dummy name: cards using it (name -> rank), overall and by depth,
    and ``unlock``: the cards for which it is the only missing kind (ROADMAP
    "Parsed vs working": building it makes them fully working)."""
    out: dict[str, dict] = {d.name: _empty() for d in DUMMIES}
    for row in records:
        rank = row.get("rank")
        for ability in row["abilities"]:
            for name, _, _text in _dummies_of(ability):
                entry = out.setdefault(name, _empty())
                entry["cards"][row["name"]] = rank
                if rank is not None and rank <= 1000:
                    entry["top1000"].add(row["name"])
                if rank is not None and rank <= 5000:
                    entry["top5000"].add(row["name"])
        missing = _missing(row)
        if len(missing) == 1 and UNPARSED not in missing:
            (only,) = missing
            out.setdefault(only, _empty())["unlock"][row["name"]] = rank
    return out


def _unlock(entry: dict) -> tuple[int, int, int]:
    ranks = entry["unlock"].values()
    return (
        sum(1 for r in ranks if r is not None and r <= 1000),
        sum(1 for r in ranks if r is not None and r <= 5000),
        len(entry["unlock"]),
    )


def tally(path: str) -> dict[str, dict]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return tally_records(json.loads(line) for line in handle)


def status(name: str) -> str:
    if name in VERIFIED:
        return "verified"
    if name in ENGINE_IMPLEMENTED:
        return "implemented"
    return "recognised"


def _order(counts: dict) -> list[str]:
    """By unlock count (top 1,000, top 5,000, all), then by use."""
    return sorted(
        counts,
        key=lambda n: (
            tuple(-x for x in _unlock(counts[n])),
            -len(counts[n]["top1000"]), -len(counts[n]["top5000"]), -len(counts[n]["cards"]), n,
        ),
    )


def _samples(entry: dict, k: int = 3) -> list[str]:
    ranked = sorted(entry["cards"].items(), key=lambda item: (item[1] is None, item[1] or 0, item[0]))
    return [name for name, _ in ranked[:k]]


#: How many ``unread-*`` placeholder kinds the backlog lists (there are
#: thousands; the rest are counted in one line).
UNREAD_ROWS = 60


def markdown(counts: dict, numbers: str = "") -> str:
    from ..parser.dummies import FLAGS, UNREAD_PREFIX

    needs = {d.name: d for d in DUMMIES}
    lines = [
        "# Dummy backlog (shared by the parser and rules sessions)",
        "",
        "Generated by `python -m mtgfish.tools.dummy_report --run --write` (parser sessions, with every",
        "batch). Each row is a placeholder kind (`mtgfish/parser/dummies.py`) with what the engine needs to",
        "carry it out. **Unlock** is the cards for which it is the only missing kind: building it makes",
        "them fully working (ROADMAP \"Parsed vs working\"). Sorted by unlock (top 1,000, top 5,000, all);",
        "the rules session builds from the top. Status: `recognised` (inactive), `implemented`",
        "(`IMPLEMENTED_DUMMIES`), `verified` (checked on real cards). Flags: `drawback` (off, the card",
        "plays stronger than printed), `bonus` (skipped while the rest runs).",
        "",
    ]
    if numbers:
        lines += ["```", numbers, "```", ""]
    lines += [
        "## Named kinds",
        "",
        "| dummy | status | flags | unlock 1k / 5k / all | top 1,000 | top 5,000 | all | samples | what the engine needs |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    ordered = _order(counts)
    for name in ordered:
        if name.startswith(UNREAD_PREFIX):
            continue
        entry = counts[name]
        dummy = needs.get(name)
        what = (dummy.needs + (f" (CR {dummy.rule})" if dummy.rule else "")) if dummy else "(not in the registry)"
        u = _unlock(entry)
        lines.append(
            f"| `{name}` | {status(name)} | {', '.join(sorted(FLAGS.get(name, ()))) or '-'} | {u[0]} / {u[1]} / {u[2]} |"
            f" {len(entry['top1000'])} | {len(entry['top5000'])} |"
            f" {len(entry['cards'])} | {', '.join(_samples(entry))} | {what} |"
        )
    unread = [n for n in ordered if n.startswith(UNREAD_PREFIX)]
    lines += [
        "",
        f"## Unread outlines (`{UNREAD_PREFIX}*`: the body didn't read; top {min(UNREAD_ROWS, len(unread))} of {len(unread)})",
        "",
        "Kind = failing rule + the first words where the grammar stopped (the census cluster). These",
        "are grammar work for the parsers first: each turns into a named kind or real IR.",
        "",
        "| placeholder | unlock 1k / 5k / all | top 1,000 | top 5,000 | all | samples |",
        "|---|---|---|---|---|---|",
    ]
    for name in unread[:UNREAD_ROWS]:
        entry = counts[name]
        u = _unlock(entry)
        lines.append(
            f"| `{name}` | {u[0]} / {u[1]} / {u[2]} | {len(entry['top1000'])} | {len(entry['top5000'])} |"
            f" {len(entry['cards'])} | {', '.join(_samples(entry))} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("census", nargs="?", help="a census .jsonl.gz (else --run)")
    parser.add_argument("--run", action="store_true", help="run the census now")
    parser.add_argument("--write", action="store_true", help=f"write {BACKLOG.name}")
    parser.add_argument("--jobs", type=int, default=None)
    args = parser.parse_args(argv)
    if args.run:
        from .census import run_census

        records = run_census(jobs=args.jobs)
    elif args.census:
        with gzip.open(args.census, "rt", encoding="utf-8") as handle:
            records = [json.loads(line) for line in handle]
    else:
        parser.error("give a census file or --run")
    from .census import parsed_working

    counts = tally_records(records)
    text = markdown(counts, parsed_working(records))
    if args.write:
        BACKLOG.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {BACKLOG}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
