"""Double-faced cards, transforming, and copying (CR 707, 712).

Two rules here run directly against instincts formed elsewhere in the engine.

**CR 712.18: transforming does not create a new object.** Everywhere else, an
object that changes what it is becomes a new object with no memory (CR 400.7).
A transforming permanent is the exception - it keeps its id, its counters, its
damage, its auras, and every effect that was applying to it. Implementing
transform as "make a new object with the other face" would silently drop all of
that, and the card would look fine.

**CR 707.2: a copy takes only *copiable values*.** Those are the printed
characteristics as modified by other copy effects and by text-changing effects,
and nothing else (CR 613.2). Not counters, not +1/+1 from an Anthem, not the
type change from Opalescence. A copy of a pumped creature is not pumped. Since
copiable values are exactly what ``printed_characteristics`` returns, copying
is a matter of pointing at the right face rather than of filtering a result.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..kernel.enums import CardType, Layout, Zone
from ..kernel.events import Event, EventKind
from ..kernel.gameobject import GameObject, ObjectKind
from ..kernel.ids import NO_OBJECT

if TYPE_CHECKING:
    from ..kernel.game import Game


#: CR 712.9: only these can transform. A meld card's back is half an oversized
#: face and is reached by melding, not by turning over.
TRANSFORMABLE_LAYOUTS = frozenset(
    {Layout.TRANSFORM, Layout.MODAL_DFC, Layout.DOUBLE_FACED_TOKEN}
)


def layout_of(obj: GameObject) -> Layout:
    return getattr(obj.card, "layout", Layout.NORMAL)


def face_count(obj: GameObject) -> int:
    faces = getattr(obj.card, "faces", ())
    return len(faces)


def can_transform(game: Game, obj: GameObject) -> bool:
    """CR 712.9, 712.10, 712.16.

    Three separate refusals: the card must be a kind that transforms at all, it
    must have another face, and that face must not be an instant or sorcery -
    an MDFC with a spell on the back does not transform into a permanent that
    cannot exist on the battlefield.
    """
    if obj.zone is not Zone.BATTLEFIELD:
        return False
    if layout_of(obj) not in TRANSFORMABLE_LAYOUTS:
        return False
    if face_count(obj) < 2:
        return False
    if obj.face_down:
        # CR 712.16: a double-faced permanent cannot be face down in the first
        # place, so there is nothing to turn over.
        return False

    other = other_face(obj)
    if other is None:
        return False
    if other.type_line.types & (CardType.INSTANT | CardType.SORCERY):
        return False
    return True


def can_enter_transformed(obj: GameObject) -> bool:
    """CR 712.14a: whether this card can be put onto the battlefield
    transformed - a double-faced card whose back face is a permanent."""
    if layout_of(obj) not in TRANSFORMABLE_LAYOUTS or face_count(obj) < 2:
        return False
    back = obj.card.faces[1]
    return not back.type_line.types & (CardType.INSTANT | CardType.SORCERY)


def other_face(obj: GameObject):
    faces = getattr(obj.card, "faces", ())
    if len(faces) < 2:
        return None
    return faces[1 - obj.face_index] if obj.face_index < 2 else faces[0]


def transform(game: Game, obj: GameObject, *, bound: bool = False) -> bool:
    """Turn a double-faced permanent over (CR 701.27, 712.18).

    Deliberately mutates the object in place. CR 712.18 says a transforming
    permanent does *not* become a new object, so everything attached to it,
    every counter on it, and every continuous effect targeting it carries
    straight over. This is the one place in the engine where changing what
    something is does not allocate a new id.
    """
    if not can_transform(game, obj):
        return False
    if not bound and any(game.characteristics(obj).has_keyword(k) for k in ("Daybound", "Nightbound")):
        return False  # CR 702.145b, 702.145e: only due to that ability

    obj.face_index = 1 - obj.face_index
    game.invalidate_characteristics()
    game.log.record(
        game,
        f"{obj} transforms into {game.characteristics(obj).name}",
        kind="transform",
        player=obj.controller,
    )
    game.emit(
        Event(EventKind.TRANSFORMED, object_id=obj.id, player=obj.controller)
    )
    return True


# ---------------------------------------------------------------------------
# Which face is played, and how (CR 712.11 - 712.14)
# ---------------------------------------------------------------------------


def castable_face_indices(game: Game, obj: GameObject) -> list[int]:
    """Faces of a card in hand that may be *cast* (as opposed to played).

    CR 712.11: a double-faced spell is cast front face up by default. A modal
    double-faced card offers both, minus any face that is a land - those are
    played, not cast (CR 712.12).
    """
    card = obj.card
    faces = getattr(card, "faces", ())
    if not faces:
        return [0]
    # CR 722.3: a preparation card is never cast as its prepare spell; only
    # the copy a prepared permanent makes is, and only as that spell.
    if obj.prepare_copy_of != NO_OBJECT:
        return [1]

    layout = layout_of(obj)
    if layout is Layout.MODAL_DFC:
        return [
            index
            for index, face in enumerate(faces)
            if not (face.type_line.types & CardType.LAND) and face.has_mana_cost
        ]
    if layout is Layout.SPLIT or layout is Layout.ADVENTURE:
        return [
            index for index, face in enumerate(faces) if face.has_mana_cost
        ]
    if layout is Layout.PROTOTYPE:
        # CR 718.3: cast normally, or prototyped - index 1 being the
        # prototype characteristics the card data prints no face for.
        from ..cr300_card_types.cr300_card_types import card_face

        return [0, 1] if card_face(card, 1)[0] is not None else [0]
    # Transforming and meld cards are cast with their front face (CR 712.11).
    return [0]


def playable_land_face_indices(game: Game, obj: GameObject) -> list[int]:
    """Faces that may be played as a land (CR 712.12).

    An MDFC with a land on the back is a land drop, not a cast, and it enters
    with that face up.
    """
    faces = getattr(obj.card, "faces", ())
    if not faces:
        return []
    if layout_of(obj) is Layout.MODAL_DFC:
        return [
            index
            for index, face in enumerate(faces)
            if face.type_line.types & CardType.LAND
        ]
    return [0] if faces[0].type_line.types & CardType.LAND else []


def default_battlefield_face(obj: GameObject) -> int:
    """CR 712.14: entering from anywhere but the stack means front face up."""
    return 0


# ---------------------------------------------------------------------------
# Copying (CR 707)
# ---------------------------------------------------------------------------


def copiable_characteristics(game: Game, obj: GameObject):
    """The values a copy of this object takes (CR 707.2, 613.2).

    The printed characteristics of the face that is currently up (CR 707.8),
    as modified by other copy effects and text-changing effects - and nothing
    from layers 2 through 7. That is why a copy of a creature carrying three
    +1/+1 counters and a Giant Growth is just a plain copy of the card.

    CR 708.2 and 707.2: a face-down permanent's copiable values are the ones
    listed by whatever turned it face down, so its copy is a nameless 2/2 and
    never the card underneath.
    """
    if obj.face_down:
        from .cr708_face_down import face_down_characteristics

        return face_down_characteristics(obj)
    printed = game.printed_characteristics(obj)
    if printed.mana_value_from_front is not None:
        # CR 712.8e: a copy of a back face has mana value 0, the back face's
        # own mana cost being none.
        printed = printed.replace(mana_value_from_front=None)
    return printed


def copy_permanent(
    game: Game, copier: GameObject, original: GameObject
) -> bool:
    """Make one permanent a copy of another (CR 707.1).

    Registered as a layer 1 continuous effect rather than written into the
    object, because copying is a continuous effect and has to be re-applied
    every time characteristics are computed - and because a later copy effect
    must be able to override this one by timestamp.
    """
    from ..cr600_spells_and_abilities.cr613_layers import layer_for
    from ..cr600_spells_and_abilities.effects import Effect, EffectKind
    from ..kernel.game import ContinuousEffect

    effect = Effect(
        EffectKind.COPY_PERMANENT,
        copy_source=original.id,
        text=f"copy of {game.characteristics(original).name}",
    )
    game.continuous_effects.append(
        ContinuousEffect(
            effect=effect,
            source=copier.id,
            controller=copier.controller,
            timestamp=game.ids.timestamp(),
            layer=int(layer_for(effect)),
            duration=0,
        )
    )
    game.invalidate_characteristics()
    game.emit(
        Event(EventKind.COPIED, object_id=copier.id, source=original.id)
    )
    return True


#: CR 707.10c: the ``Effect.keywords`` entry on a COPY_SPELL whose text says
#: the copy's controller "may choose new targets for the copy". Without it the
#: copy keeps the original's targets (CR 707.10).
MAY_CHOOSE_NEW_TARGETS = "may choose new targets"


def copy_spell(
    game: Game, original: GameObject, controller=None, may_choose_new_targets: bool = False
) -> GameObject | None:
    """Put a copy of a spell or ability onto the stack (CR 707.10).

    CR 707.10: the copy is *not cast*. Nothing that triggers on casting sees
    it, which is the entire reason storm and cascade copies do not chain.
    The copy takes both the characteristics and the choices - modes, targets,
    the value of X - made for the original.
    """
    if original.zone is not Zone.STACK:
        return None

    # CR 707.10, 112.2: a copy of a spell is owned, as well as controlled, by
    # the player under whose control it is put on the stack - not by the
    # original's owner. It keeps that owner as the token it may become.
    owner = controller if controller is not None else original.controller
    copy = GameObject(
        id=game.ids.object_id(),
        kind=ObjectKind.COPY if original.ability is None else ObjectKind.ABILITY,
        owner=owner,
        controller=owner,
        zone=Zone.STACK,
        card=original.card,
        face_index=original.face_index,
        timestamp=game.ids.timestamp(),
        ability=original.ability,
        source=original.source,
        # CR 707.2: choices made when casting are copied too.
        targets=original.targets,
        chosen_modes=original.chosen_modes,
        x_value=original.x_value,
        # CR 715.3c, 718.3c, 720.3c: a copy of an Adventure, a prototyped
        # spell or an Omen is one too - the face above gives it the same
        # characteristics, and the mode says how it was cast.
        cast_mode=original.cast_mode,
    )
    game.objects[copy.id] = copy
    game.stack.append(copy.id)
    game.invalidate_characteristics()
    if may_choose_new_targets:
        choose_new_targets(game, copy, owner)
    game.log.record(
        game, f"A copy of {original} is put onto the stack", kind="copy", player=owner
    )
    game.emit(Event(EventKind.COPIED, object_id=copy.id, source=original.id, player=owner))
    return copy


def choose_new_targets(game: Game, copy: GameObject, controller) -> None:
    """CR 707.10c: the copy's controller may choose new targets for it.

    Asked of the agent's ``choose_new_targets``; one without it keeps the
    original's targets, which is always a legal answer. A choice is settled
    against the copy's own legal candidates, as targets chosen on casting are.
    """
    if not copy.targets:
        return
    agent = game.agent_for(controller)
    chooser = getattr(agent, "choose_new_targets", None)
    if chooser is None:
        return
    from ..cr600_spells_and_abilities.cr601_casting import (
        _candidates_for,
        ability_targeting_effects,
        settle_target_choices,
        targeting_effects,
    )

    if copy.ability is not None:
        effects = ability_targeting_effects(copy.ability, copy.chosen_modes or None)
    else:
        effects = targeting_effects(game, copy)
    if len(effects) != len(copy.targets):
        return
    candidates = [_candidates_for(game, copy, effect, controller) for effect in effects]
    picked = chooser(game, controller, copy.id, copy.targets, candidates)
    if picked is None or tuple(picked) == tuple(copy.targets):
        return
    copy.targets = settle_target_choices(effects, candidates, picked, fill_required=True)
    game.log.record(game, f"New targets are chosen for {copy}", kind="copy", player=controller)
