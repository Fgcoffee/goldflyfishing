"""Every phrase placeholder in the mesh's full reading of the pool, in parallel.

Writes a TSV: card, rank, ability placeheld (strict), ability placeheld (loose),
card strict, hole rule, hole text, ability text."""

import sys
from multiprocessing import Pool

sys.path.insert(0, "prototypes/bricks")


def init():
    global mesh, EffectKind
    import mesh as m

    from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind as EK

    mesh, EffectKind = m, EK


def one(args):
    rank, card = args
    try:
        _old, full, _state = mesh.parse_full(card)
    except Exception as exc:  # noqa: BLE001
        return [f"{card.name}\t{rank}\tERR\t\t\t\t{exc!r}\t"]
    abs_ = [a for f in full.faces for a in f.abilities]
    lost = [
        x for f in full.faces for x in f.failures if x.text not in {a.text for a in f.abilities}
    ]
    card_ok = not lost and all(mesh.placeheld(a) for a in abs_)
    rows = []
    for a in abs_:
        s, loose = mesh.placeheld(a), mesh.placeheld(a, outlines=True)
        for e in a.effects:
            for n in e.walk():
                if n.kind is EffectKind.DUMMY and (n.rule or "").startswith("phrase-"):
                    rows.append(
                        f"{card.name}\t{rank}\t{int(s)}\t{int(loose)}\t{int(card_ok)}\t{n.rule}\t{(n.text or '').replace(chr(9), ' ')}\t{a.text.replace(chr(10), ' ').replace(chr(9), ' ')}"
                    )
                if n.condition.is_unparsed:
                    rows.append(
                        f"{card.name}\t{rank}\t{int(s)}\t{int(loose)}\t{int(card_ok)}\tphrase-condition\t{n.condition.text}\t{a.text.replace(chr(10), ' ').replace(chr(9), ' ')}"
                    )
    return rows


if __name__ == "__main__":
    from mtgfish.data.db import CardDatabase

    db = CardDatabase()
    db.registry()
    cards = list(enumerate(db.iter_by_play_rate()))
    with open(sys.argv[1], "w", encoding="utf-8") as out, Pool(4, initializer=init) as pool:
        for rows in pool.imap(one, cards, chunksize=50):
            out.writelines(r + "\n" for r in rows)
