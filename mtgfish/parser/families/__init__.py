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


def _modules():
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        yield importlib.import_module(f"{__name__}.{info.name}")


def family_dummies() -> tuple:
    return tuple(d for module in _modules() for d in getattr(module, "DUMMIES", ()))


def family_flags() -> dict:
    out: dict = {}
    for module in _modules():
        out.update(getattr(module, "FLAGS", {}))
    return out
