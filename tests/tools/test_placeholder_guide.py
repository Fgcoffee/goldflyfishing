"""The placeholder guide: built from census rows, every named kind listed."""

import gzip
import json

from mtgfish.parser.dummies import DUMMIES, ENGINE_IMPLEMENTED, is_unread_placeholder
from mtgfish.tools.placeholder_guide import collect, markdown


def _census(tmp_path, rows):
    path = tmp_path / "census.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    return str(path)


def _row(name, rank, *dummies):
    ability = {"text": f"{name} text", "ok": False, "parsed": True, "dummies": [[d, []] for d in dummies], "ir": "reading"}
    return {"name": name, "oracle_id": name, "rank": rank, "status": "ok", "abilities": [ability]}


def test_unlock_counts_cards_waiting_on_one_kind_only(tmp_path):
    unbuilt = next(d.name for d in DUMMIES if d.name not in ENGINE_IMPLEMENTED and d.name.startswith("keyword-"))
    other = next(d.name for d in DUMMIES if d.name not in ENGINE_IMPLEMENTED and d.name != unbuilt)
    path = _census(tmp_path, [_row("Alone", 10, unbuilt), _row("Both", 2000, unbuilt, other), _row("Outline", 50, "unread-triggered-x")])
    kinds = collect(path)
    assert {n for n, _ in kinds[unbuilt]["unlock"]} == {"Alone"}
    assert set(kinds[unbuilt]["cards"]) == {"Alone", "Both"}
    text = markdown(kinds)
    assert f"### {unbuilt}" in text
    assert "**Alone** (#10): Alone text" in text
    assert "`unread-triggered-x`" in text.split("Outline-only")[1]
    for d in DUMMIES:
        if not is_unread_placeholder(d.name):
            assert f"[`{d.name}`]" in text
