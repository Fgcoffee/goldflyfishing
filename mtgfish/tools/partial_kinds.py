"""F95: which wordings of the partly built placeholder kinds the engine reads.

Some kinds are built for some wordings only (the ``UNDERSTOOD`` table in
engine/src/rules/dummies.ts). This collects every placeholder text of those
kinds in the card pool, asks the engine (engine/scripts/understood.ts, bundled
with esbuild and run with node) which it reads, and writes
engine/status/partial_kinds.json, which ``dummies.is_working`` reads so the
"working" count is honest. engine/test/rules/partial_kinds.test.ts keeps the
file in step with the engine.

    python -m mtgfish.tools.partial_kinds --write
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
OUT = ENGINE / "status" / "partial_kinds.json"


def engine_verdicts(texts: dict[str, list[str]]) -> dict:
    """The engine's answer for each kind's wordings (needs node and engine/node_modules)."""
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp) / "understood.cjs"
        subprocess.run(
            [str(ENGINE / "node_modules" / ".bin" / "esbuild"), str(ENGINE / "scripts" / "understood.ts"),
             "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=warning"],
            check=True,
        )
        done = subprocess.run(["node", str(bundle)], input=json.dumps(texts), capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def collect(records, kinds: set[str] | None = None) -> dict[str, list[str]]:
    """Every placeholder text per kind, from census records (rows with ``dummies``)."""
    out: dict[str, set[str]] = defaultdict(set)
    for row in records:
        for ability in row["abilities"]:
            for entry in ability.get("dummies", []):
                if len(entry) > 2 and entry[2] and (kinds is None or entry[0] in kinds):
                    out[entry[0]].add(entry[2])
    return {k: sorted(v) for k, v in out.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help=f"write {OUT.relative_to(ROOT)}")
    parser.add_argument("--jobs", type=int, default=None)
    args = parser.parse_args(argv)
    from .census import run_census

    texts = collect(run_census(jobs=args.jobs))
    verdicts = engine_verdicts(texts)
    for kind, entry in verdicts.items():
        print(f"{kind}: {len(entry['accepted'])} read, {len(entry['rejected'])} not")
    if args.write:
        OUT.write_text(json.dumps(verdicts, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
