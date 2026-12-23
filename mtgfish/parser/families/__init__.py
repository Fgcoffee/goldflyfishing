"""Named placeholder kinds by family (ROADMAP "Parsed vs working").

Each module here defines ``DUMMIES`` (a tuple of ``dummies.Dummy``) and,
optionally, ``FLAGS`` (name -> frozenset of ``dummies.DRAWBACK`` / ``BONUS`` /
``REPLACEMENT``). ``mtgfish.parser.dummies`` appends them to its registry, so
a family is one file: its kinds, each with the ``needs`` line the rules
session builds from and its CR section, and anchored patterns
(``Dummy.whole``) for the words of an ability, or of a stretch the mesh
(prototypes/bricks/mesh.py) can't read, that are exactly that kind.

The modules are imported while ``dummies`` is still being built (after
``Dummy`` and ``COST`` exist), in name order.
"""

from __future__ import annotations

import importlib
import pkgutil
from dataclasses import replace


def _modules():
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        yield importlib.import_module(f"{__name__}.{info.name}")


def family_declarations() -> tuple:
    """Every family's declarations in name order, a kind's name possibly in
    several: the order patterns are tried in."""
    return tuple(d for module in _modules() for d in getattr(module, "DUMMIES", ()))


def merged(declared: tuple) -> tuple:
    """The declarations as kinds, each name once. A family that names a
    kind another one declared adds its patterns to that kind: one mechanic, one
    kind, whichever family met the wording. Its ``needs`` and rule come from
    the declaration that states them; one that only adds patterns leaves both
    empty."""
    kinds: dict = {}
    for d in declared:
        known = kinds.get(d.name)
        if known is not None:
            d = replace(
                known,
                needs=known.needs or d.needs,
                rule=known.rule or d.rule,
                whole=(*known.whole, *(p for p in d.whole if p not in known.whole)),
                rider=(*known.rider, *(p for p in d.rider if p not in known.rider)),
                broad=known.broad or d.broad,
            )
        kinds[d.name] = d
    return tuple(kinds.values())


def family_flags() -> dict:
    out: dict = {}
    for module in _modules():
        out.update(getattr(module, "FLAGS", {}))
    return out
