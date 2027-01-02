"""Oracle text to abilities: the top level, and the AbilityProvider the engine uses.

This is where full consumption is enforced. Every path that produces an
``Ability`` goes through ``_finish``, and ``_finish`` returns an unreadable
ability whenever the token stream was not fully consumed. There is deliberately
no way to get a partially-parsed ability out of this module.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields, is_dataclass
from dataclasses import replace as _dc_replace

from ..rules.cr300_card_types.cr300_card_types import chapter_ability
from ..rules.cr600_spells_and_abilities.abilities import BATTLEFIELD_ONLY, STACK_ONLY, Ability, AbilityKind
from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.cr700_additional_rules.keywords import lookup as keyword_lookup
from ..rules.kernel.enums import Timing, Zone
from ..rules.kernel.events import EventKind
from ..rules.kernel.query import ALWAYS, Condition, ConditionKind, NumericConstraint, ObjectFilter, PlayerFilter, PlayerScope, Value, ValueKind
from .counter_moves import so_many_paid
from .clauses import AS_IT_ENTERS, TAP_OR_UNTAP_IT, _THE_COPIES, parse_effects, pile_references_ok
from .errors import ParseFailure
from .normalize import normalize
from .permissions import standing
from .split import Line, LineKind, split_abilities
from .nouns import OWN_NAME, REVEALED_AS_A_COST
from .tokens import as_outer_quotes, Stream
from .triggers import parse_trigger


def understood(ability: Ability, *, placeholders: bool = False) -> bool:
    """Whether an ability will actually do what its card says.

    Three ways it can fail, and only the first used to be checked:

    * the ability itself is unreadable;
    * one of its effects is ``UNPARSED`` - a keyword whose builder produced a
      placeholder, say, which leaves no ``ParseFailure`` behind because the
      tokens were all consumed and only the behaviour is missing;
    * a **condition** guarding it is unreadable. An ``UNPARSED`` condition
      never holds, so the ability is inert - safe, and silent. Ward is the
      example that matters: ``Ward {2}`` builds a triggered ability that
      counters the spell "if the cost was not paid", the cost half is not
      read, and the whole keyword parses into something that never fires.
      Counted as understood, a Ward creature looked completely read while
      warding nothing.

    All three are the same question - will the engine do what the card says -
    and the answer belongs in one place, because the coverage report, the deck
    view and the UI all ask it separately.
    """
    if ability.unparsed:
        return False
    if not placeholders and has_unread_placeholder(ability):
        # An outline kept around an unread body is parsed, not read.
        return False
    if _unread_cost(ability):
        # A placeholder cost (never payable) or an unread activation
        # restriction (never holds): parsed with placeholders, never read.
        if not placeholders:
            return False
    elif ability.activation_condition is not None and ability.activation_condition.is_unparsed:
        if not placeholders:
            return False
    if ability.static_condition is not None and ability.static_condition.is_unparsed:
        return False
    trigger = ability.trigger
    if trigger is not None:
        gate = getattr(trigger, "intervening_if", None)
        if gate is not None and gate.is_unparsed:
            return False
    for effect in ability.effects:
        for node in effect.walk():
            if node.is_unparsed or node.condition.is_unparsed:
                return False
    return True


@dataclass(slots=True)
class ParsedFace:
    """One card face's abilities, with everything that failed."""

    abilities: tuple[Ability, ...] = ()
    failures: list[ParseFailure] = field(default_factory=list)
    #: Whether a line read so far is a mandatory additional cost that
    #: consumes an object (CR 601.2h), whose record the spell's own text may
    #: go on to read ("the sacrificed creature's power").
    pays_with_objects: bool = field(default=False, repr=False, compare=False)

    @property
    def total(self) -> int:
        return len(self.abilities)

    @property
    def understood(self) -> int:
        """Abilities that will actually do what the card says."""
        return sum(1 for ability in self.abilities if understood(ability))

    @property
    def fully_parsed(self) -> bool:
        """Read completely - which is not the same as "nothing failed".

        A keyword whose builder produces an UNPARSED effect leaves no failure
        behind: the *shape* was built, the tokens were all consumed, and only
        the behaviour is missing. Counting that as fully parsed is how a card
        like Djinn of Fool's Fall - flying, plus a Plot ability that does
        nothing - was scored as understood.
        """
        if not self.abilities or self.failures:
            return False
        return all(understood(ability) for ability in self.abilities)


@dataclass(slots=True)
class ParsedCard:
    """A whole card, face by face."""

    name: str
    faces: tuple[ParsedFace, ...] = ()

    @property
    def fully_parsed(self) -> bool:
        return all(face.fully_parsed or not face.abilities for face in self.faces)

    @property
    def failures(self) -> list[ParseFailure]:
        return [failure for face in self.faces for failure in face.failures]


def parse_card(card) -> ParsedCard:
    """Parse every face of a card."""
    faces = tuple(parse_face(card, index) for index in range(len(card.faces)))
    return ParsedCard(name=card.name, faces=faces)


def parse_face(card, face_index: int = 0) -> ParsedFace:
    """Parse one face's text box."""
    try:
        face = card.faces[face_index]
    except (AttributeError, IndexError):
        return ParsedFace()

    text = normalize(face.oracle_text or "", card_name=face.name, **_self_names(face))
    if not text:
        return ParsedFace()

    is_permanent = _is_permanent(face)
    result = ParsedFace()
    abilities: list[Ability] = []

    anchors: set[str] = set()
    REVEALED_AS_A_COST.set(False)
    OWN_NAME.set(face.name)
    #: The last spell paragraph read whole, and where its ability is.
    spell_line: tuple[Line, int] | None = None
    for line in _with_results_tables(split_abilities(text, is_permanent=is_permanent), is_permanent):
        failed = len(result.failures)
        header = re.fullmatch(r"as this(?: [a-z]+)? enters, choose ([A-Za-z']+) or ([A-Za-z']+)\.", line.text, re.I)
        if header:
            anchors.update(word.lower() for word in header.groups())
        anchored = _anchored_line(line, anchors, result, is_permanent=is_permanent) if anchors else None
        if anchored is not None:
            abilities.extend(anchored)
            continue
        ability = _parse_line(line, result, is_permanent=is_permanent)
        exiled_and = _exiled_instead_and(line) if is_permanent else None
        if exiled_and is not None:
            del result.failures[failed:]
            ability = [exiled_and]
        if line.lost_table:
            # Its rows are named beside it; until they are read with it, the
            # roll is named too and isn't run (Lae'zel's Acrobatics would
            # exile your creatures for good).
            row = Effect(EffectKind.DUMMY, rule="die-result-row", text="the results table")
            ability = [_dc_replace(a, effects=(*a.effects, row)) for a in ability]
        if line.chapters and any(a.unparsed or has_unread_placeholder(a) for a in ability):
            named = _named_chapters(line, is_permanent=is_permanent)
            if named is not None:
                del result.failures[failed:]
                ability = named
        elif len(ability) == 1 and (ability[0].unparsed or has_unread_placeholder(ability[0])):
            joined = _spell_instead(spell_line, line, is_permanent=is_permanent)
            if joined is not None:
                # One spell ability, now read as one (CR 608.2c).
                del result.failures[failed:]
                abilities[spell_line[1]] = joined
                spell_line = (Line(spell_line[0].text + " " + line.text, LineKind.SPELL), spell_line[1])
                continue
            recognised = _dummy(line, is_permanent=is_permanent) or _named_body(ability[0], is_permanent=is_permanent)
            if recognised is not None:
                # Recognised, not implemented: no longer a parse failure.
                del result.failures[failed:]
                ability = [recognised]
        elif len(ability) == 1 and any(n.kind is EffectKind.UNPARSED for e in ability[0].effects for n in e.walk()):
            # Read but for one sentence ("If this land would enter, sacrifice
            # a Plains instead. If you do, ..."): a kind that names it whole says more.
            ability = [_dummy(line, is_permanent=is_permanent) or ability[0]]
        if is_permanent and len(ability) == 1 and not line.chapters and ability[0].kind is AbilityKind.STATIC and not working(ability[0]):
            several = _several_statics(line)
            if several is not None:
                del result.failures[failed:]
                ability = several
        read_spell = (
            line.kind is LineKind.SPELL
            and len(ability) == 1
            and ability[0].kind is AbilityKind.SPELL
            and not ability[0].unparsed
            and not has_unread_placeholder(ability[0])
        )
        spell_line = (line, len(abilities)) if read_spell else None
        abilities.extend(ability)

    abilities = [
        _on_the_stack(_bind_cast(_bind_named_in_if(_bind_it(_bind_gate(ability, result), result)), result))
        for ability in abilities
    ]
    abilities = [_static_that_acts(_inert_to_placeholders(ability)) for ability in abilities]
    if not is_permanent:
        abilities = [_sets_up_a_delayed_trigger(ability, result) for ability in abilities]
    result.abilities = tuple(_refuse_borrowed_kicker(abilities, result))
    return result


def _several_statics(line: Line) -> list[Ability] | None:
    """The static abilities one sentence stands for (``compound_statics``),
    if every one of them is read and works."""
    from .compound_statics import sentences

    out: list[Ability] = []
    for said in sentences(line.text) or ():
        alone = ParsedFace()
        for read in _parse_line(Line(said, line.kind), alone, is_permanent=True):
            if read.kind is not AbilityKind.STATIC or read.unparsed or not working(_static_that_acts(_inert_to_placeholders(read))):
                return None
            out.append(_dc_replace(read, text=line.text))
        if alone.failures:
            return None
    return out or None


#: "Whenever you cast a creature spell this turn, ...": when, then what.
_WHEN_THIS_TURN = re.compile(r"^(when|whenever)\b[^,.]*\bthis turn,", re.IGNORECASE)

#: What a delayed trigger is asked about as it watches (both engines'
#: ``collectDelayed``); a condition that says more isn't read here.
_DELAYED_ASKS = frozenset({"event_kinds", "subject", "source", "to_player", "players", "uses_last_known_information", "text"})


def _sets_up_a_delayed_trigger(ability: Ability, result: ParsedFace) -> Ability:
    """"Whenever you cast a creature spell this turn, draw a card" on an
    instant or sorcery (Glimpse of Nature) is an instruction followed as the
    spell resolves: it creates a delayed triggered ability (CR 603.7) that
    lasts until the turn ends (CR 603.7b-c). Read as a triggered ability of
    the card it could never trigger, the card being in no zone it works from
    (CR 113.6). "When target creature dies this turn" (Graceful Reprieve)
    names its target in the condition, which isn't read."""
    from dataclasses import fields

    from ..rules.cr600_spells_and_abilities.abilities import TriggerCondition
    from ..rules.kernel.enums import Duration

    if ability.kind is not AbilityKind.TRIGGERED or ability.unparsed or ability.trigger is None:
        return ability
    said = _WHEN_THIS_TURN.match(ability.text or "")
    if said is None:
        return ability
    trigger = ability.trigger
    plain = TriggerCondition(event_kinds=trigger.event_kinds)
    if " target " in said.group(0) or any(
        f.name not in _DELAYED_ASKS and getattr(trigger, f.name) != getattr(plain, f.name) for f in fields(trigger)
    ):
        result.failures.append(ParseFailure(ability.text, "a delayed trigger's condition", rule="delayed-this-turn"))
        return Ability.unreadable(ability.text)
    return Ability(
        kind=AbilityKind.SPELL,
        effects=(
            Effect(
                EffectKind.DELAYED_TRIGGER,
                trigger=trigger,
                children=ability.effects,
                repeats=said.group(1).lower() == "whenever",
                duration=Duration.END_OF_TURN,
                text="until end of turn, whenever",
            ),
        ),
        text=ability.text,
    )


#: "If a creature an opponent controls would die, instead exile it and ..."
#: / "..., exile it instead. When you do, ...".
_EXILED_AND = re.compile(
    r"^(if an? (?:nontoken )?creature an opponent controls would die), (?:instead (exile (?:it|that card)) and (.+)|(exile it) instead\. (when you do, .+))$",
    re.IGNORECASE,
)


def _exiled_instead_and(line: Line) -> Ability | None:
    """An exile "instead" that does something more (The Darkness Crystal,
    Kalitas, Head of the Hunt): the ``would-die-instead`` kind, with what
    else is done as its ``children``, about the exiled card (CR 614.1a)."""
    from .clauses import parse_effects

    said = _EXILED_AND.match(line.text.strip())
    if said is None:
        return None
    exile, more = said[2] or said[4], said[3] or said[5]
    counter = re.match(r"put (an?|two|three) ([a-z]+ counters?) on it\.$", more, re.IGNORECASE)
    if counter is not None:
        # Ravenloft Adventurer.
        instead = Effect(EffectKind.DUMMY, rule="would-die-instead", text=f"{said[1]}, exile it instead with {counter[1]} {counter[2]} on it.")
        return Ability(AbilityKind.STATIC, effects=(instead,), text=line.text)
    stream = Stream.of(f"{exile}{' and ' if said[2] else '. '}{more}")
    effects = parse_effects(stream)
    stream.skip_punct(".")
    if not stream.done or len(effects) < 2 or effects[0].kind is not EffectKind.EXILE or any(n.kind in (EffectKind.UNPARSED, EffectKind.DUMMY) for e in effects for n in e.walk()):
        return None
    instead = Effect(EffectKind.DUMMY, rule="would-die-instead", text=f"{said[1]}, exile it instead.", children=tuple(effects[1:]))
    return Ability(AbilityKind.STATIC, effects=(instead,), text=line.text)


def _spell_instead(spell_line: tuple[Line, int] | None, line: Line, *, is_permanent: bool) -> Ability | None:
    """"Galvanic Blast deals 2 damage to any target. / Metalcraft - Galvanic
    Blast deals 4 damage instead if you control three or more artifacts."

    An instant's or sorcery's paragraphs are one spell ability, followed in
    order as it resolves (CR 113.3a, 608.2c), so an ability-word paragraph
    that does something "instead" changes the instruction in the paragraph
    before it: the two are read as one, and the "instead" folds the earlier
    instruction into its otherwise branch. Only for a paragraph unread on its
    own, after a spell paragraph read whole, and only when the joined text
    reads whole with that fold; ``None`` otherwise. "Destroy target creature.
    / Infusion - If you gained life this turn, that creature's controller
    loses 3 life." (Foolish Fate) is joined the same way: "that creature" is
    the one the paragraph before it targets."""
    said = line.text.lower()
    refers = re.search(r"\bthat (?:creature|permanent|planeswalker|artifact|player|opponent)(?:'s)?\b", said) is not None
    if spell_line is None or is_permanent or line.kind is not LineKind.SPELL or not ("instead" in said or refers):
        return None
    scratch = ParsedFace()
    joined = _parse_line(Line(spell_line[0].text + " " + line.text, LineKind.SPELL), scratch, is_permanent=is_permanent)
    if scratch.failures or len(joined) != 1:
        return None
    ability = joined[0]
    if ability.kind is not AbilityKind.SPELL or ability.unparsed or has_unread_placeholder(ability):
        return None
    if "instead" in said and not any(node.kind is EffectKind.CONDITIONAL and node.otherwise for effect in ability.effects for node in effect.walk()):
        return None
    return ability


#: "10 - 19 | Create two Treasure tokens.", "15+ | ...", "20 | ...".
_RESULTS_ROW = re.compile(r"\d+(?: ?- ?\d+|\+| or less)? \| .")
#: "1 or 2 - Draw a card.", "3 - Destroy it." (Comet; Six-Sided Die): the
#: same rows as the ones with a bar, under a roll of a six-sided die.
_DASHED_ROW = re.compile(r"(\d+)(?: or (\d+))? - (?=[A-Z\[])")
_LAST_ACTIVATE_ONLY = re.compile(r"(.*[.\"])( Activate only [^.]*\.)$", re.S)


def _with_results_tables(lines: list[Line], is_permanent: bool) -> list[Line]:
    """The rows under "roll a d20" joined to it: the roll and its table are
    one ability (CR 706.3b). Only where the whole can be read; otherwise each
    row stays a line of its own, named as such."""
    out: list[Line] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        rows = index + 1
        rolls = re.search(r"\broll\b", line.text, re.I) is not None
        while rows < len(lines) and (_RESULTS_ROW.match(lines[rows].text) or rolls and _DASHED_ROW.match(lines[rows].text)):
            rows += 1
        table = _table_rows([row.text for row in lines[index + 1 : rows]])
        index = rows
        if not table:
            out.append(line)
            continue
        only = _LAST_ACTIVATE_ONLY.match(line.text)
        said, tail = only.groups() if only else (line.text, "")
        whole = Line(f"{said} | {' | '.join(table)} |{tail}", line.kind, chapters=line.chapters)
        read = _parse_line(whole, ParsedFace(), is_permanent=is_permanent)
        if len(read) == 1 and not read[0].unparsed and not has_unread_placeholder(read[0]):
            out.append(whole)
        else:
            out.append(_dc_replace(line, lost_table=rolls))
            out.extend(lines[rows - len(table) : rows])
    return out


def _table_rows(rows: list[str]) -> list[str]:
    """The rows in one form, "low - high | effect". "Create two of those
    tokens" is said of the token the first row describes (Swarming Goblins);
    "Trapped! - You lose 3 life" has a name before it that means nothing."""
    out, token = [], None
    for row in rows:
        dashed = _DASHED_ROW.match(row)
        if dashed:
            low, high = dashed.groups()
            row = f"{low}{f' - {high}' if high else ''} | {row[dashed.end():]}"
        row = re.sub(r"\| [A-Z][a-z]+! - ", "| ", row)
        first = re.search(r"\bCreate an? ([^.\"]*?\btoken)(?=\.)", row)
        if first and token is None:
            token = first.group(1)
        if token is not None:
            row = re.sub(r"\b(two|three|four|five) of those tokens\b", rf"\1 {token}s", row)
        out.append(row)
    return out


def _anchored_line(line: Line, anchors: set[str], result: ParsedFace, *, is_permanent: bool):
    """"• Khans - At the beginning of your draw step, ..." after "As this
    enchantment enters, choose Khans or Dragons." (the Sieges): an ability
    preceded by an anchor word, linked to that choice (CR 607.2m). It is an
    ability this permanent has if that word was chosen. Declined (None) for
    a keyword or an ability with no instructions, and when the rest doesn't
    read."""
    from dataclasses import replace as _replace

    from ..rules.kernel.query import Condition, ConditionKind, ObjectFilter

    match = re.fullmatch(r"•\s*([A-Za-z']+)\s+-\s+(.+)", line.text)
    if match is None or match.group(1).lower() not in anchors:
        return None
    word, rest = match.groups()
    failed = len(result.failures)
    lines = list(split_abilities(rest, is_permanent=is_permanent))
    if len(lines) != 1:
        return None
    abilities = _parse_line(lines[0], result, is_permanent=is_permanent)
    if len(abilities) == 1 and (abilities[0].unparsed or has_unread_placeholder(abilities[0])):
        # As ``parse_face`` does: a whole-line kind ("Spells your opponents
        # cast that target you ... cost {2} more", Monastery Siege's
        # Dragons) stands for the ability. Without the gate it applied
        # whichever word was chosen.
        recognised = _dummy(lines[0], is_permanent=is_permanent)
        if recognised is not None:
            del result.failures[failed:]
            abilities = [recognised]
    if len(result.failures) > failed or not abilities or any(
        a.unparsed or a.keyword or not a.effects or has_unread_placeholder(a) for a in abilities
    ):
        del result.failures[failed:]
        return None
    this = ObjectFilter(source_only=True)
    if not all(working(_static_that_acts(_inert_to_placeholders(a))) for a in abilities):
        gate = Effect(EffectKind.DUMMY, rule="anchor-word-ability", text=f"only if {word} was chosen")
        return [_replace(a, effects=(gate, *a.effects), text=line.text) for a in abilities]
    chosen = Condition(kind=ConditionKind.WORD_WAS_CHOSEN, filter=this, counter_type=word, text=f"{word} was chosen")
    return [
        Ability.static(
            Effect(EffectKind.GRANT_ABILITY, targets=this, granted_abilities=(_replace(a, text=rest),)),
            condition=chosen,
            text=line.text,
        )
        for a in abilities
    ]


#: What a static ability of a spell says of it while it is on the stack.
_SAID_OF_THE_SPELL = re.compile(
    r"(?:this spell can't be (?:countered|copied)(?: and the damage can't be prevented)?|the damage can't be prevented)$"
)


def _on_the_stack(ability: Ability) -> Ability:
    """"This spell can't be countered." (Dovin's Veto, Carnage Tyrant): a
    static ability of the spell, working while it's on the stack (CR
    113.6g). On an instant it was read as a spell effect, which runs on
    resolution, too late; on a permanent, as working on the battlefield."""
    from dataclasses import replace as _replace

    words = ability.text.strip().lower().rstrip(".")
    said = _SAID_OF_THE_SPELL.search(words)
    if ability.unparsed or said is None:
        return ability
    if ability.kind not in (AbilityKind.SPELL, AbilityKind.STATIC):
        return ability
    if said.start() == 0:
        return _replace(ability, kind=AbilityKind.STATIC, functions_in=STACK_ONLY)
    # "If there are two or more instant and/or sorcery cards in your
    # graveyard, this spell can't be countered" (Exquisite Firecraft): the
    # same, for as long as that is so.
    (only, *more) = ability.effects or (None,)
    if (
        only is None
        or more
        or only.kind is not EffectKind.CONDITIONAL
        or only.otherwise
        or any(child.kind is not EffectKind.RESTRICTION for child in only.children)
        or ability.static_condition.kind is not ConditionKind.ALWAYS
    ):
        return ability
    return _replace(
        ability,
        kind=AbilityKind.STATIC,
        effects=only.children,
        static_condition=only.condition,
        functions_in=STACK_ONLY,
    )


def _named_static(ability: Ability) -> Ability | None:
    """The registered whole-ability kind for a static ability ("if this would
    be put into a graveyard from anywhere, exile it instead"): the shape the
    rules session builds, as if the grammar hadn't read the words at all."""
    from . import dummies as _dummies

    named = _dummies.whole(ability.text) if ability.kind is AbilityKind.STATIC else None
    if named is None:
        return None
    return Ability(
        AbilityKind.STATIC, effects=(Effect(EffectKind.DUMMY, rule=named.name, text=ability.text),), text=ability.text
    )


def _bind_it(ability: Ability, result: ParsedFace) -> Ability:
    """"It" where nothing has been acted on yet.

    "As long as this creature is equipped, it has double strike": "it" is read
    as whatever the resolution acted on last, and a static ability has no
    resolution. Left so, the filter has no constraint and the bonus reaches
    every permanent. The same goes for a trigger at a step ("At the
    beginning of your end step, if this creature is equipped, transform
    it"), where nothing has been acted on when it resolves.

    When the ability's condition is about the source itself, "it" is the
    source. Otherwise the reading names nothing, and the ability is left
    unread rather than applied to everything.
    """
    from dataclasses import replace as _replace

    stepwise = (
        ability.kind is AbilityKind.TRIGGERED
        and ability.trigger is not None
        and ability.trigger.subject is None
        and ability.trigger.source is None
    )
    if ability.kind is AbilityKind.TRIGGERED and not stepwise and not ability.unparsed:
        return _bind_named_in_trigger_if(ability)
    if ability.unparsed or not (ability.kind is AbilityKind.STATIC or stepwise):
        return ability
    # Only when "it" is the first thing acted on: after "reveal the top card",
    # "its mana value" is that card (Dark Confidant).
    if not _opens_with_a_back_reference(ability.effects):
        return ability
    conditions = [ability.static_condition]
    if ability.trigger is not None:
        conditions.append(ability.trigger.intervening_if)
    conditions += [node.condition for effect in ability.effects for node in effect.walk()]
    subjects = {_one_object(c) for c in conditions} - {None}
    if len(subjects) == 1:
        subject = subjects.pop()
        return _replace(ability, effects=tuple(_bind_to(e, subject) for e in ability.effects))
    if ability.kind is AbilityKind.TRIGGERED:
        # "deals 1 damage to them" (the player the trigger is about), "a
        # token copy of it" inside a for-each: the engine binds those.
        return ability
    named = _named_static(ability)
    if named is not None:
        return named
    result.failures.append(
        ParseFailure(ability.text, '"it" names nothing here', rule="static-it")
    )
    # Still not read; the outline (kind, condition, trigger) is kept with one
    # placeholder for the whole body, as for an unread body, so the ability
    # is parsed and named (``unread-static-it``) rather than lost.
    from .dummies import UNREAD_PREFIX, placeholder_flags

    placeholder = Effect(
        EffectKind.DUMMY,
        rule=UNREAD_PREFIX + "static-it",
        text=ability.text,
        keywords=placeholder_flags(ability.text),
    )
    return _replace(ability, effects=(placeholder,))


def _bind_named_in_trigger_if(ability: Ability) -> Ability:
    """"When an opponent casts a creature spell, if this permanent is an
    enchantment, *it* becomes a 3/3 Knight creature" (Opal Champion), "When
    this Aura enters, if enchanted creature is red, tap *it*" (Ray of Frost):
    the object the condition has just named, not the one the event was about,
    unless the words after it say which ("exile that creature")."""
    from dataclasses import replace as _replace

    if ability.trigger is None or not _opens_with_a_back_reference(ability.effects):
        return ability
    subject = _one_object(ability.trigger.intervening_if)
    said = re.split(r",\s*if\b", ability.text, maxsplit=1, flags=re.IGNORECASE)
    if subject is None or len(said) != 2:
        return ability
    body = said[1].partition(", ")[2]
    # "..., it becomes an Illusion creature with power and toughness each
    # equal to that spell's mana value" (Veiled Sentry): "it" comes first,
    # whatever else the sentence goes on to name.
    about_it = body.startswith("it becomes ")
    if subject == "source" and not about_it and (
        _NAMES_ANOTHER.search(said[1]) or not re.search(r"\bit\b", said[1], re.IGNORECASE)
    ):
        return ability
    if body.startswith("it ") and "." not in body.rstrip(".") and not _NAMES_ANOTHER.search(body):
        # "It loses defender and gains trample" (Guardian of the Ages): one
        # sentence about it, in several instructions.
        return _replace(ability, effects=tuple(_bind_to(each, subject) for each in ability.effects))
    first, *rest = ability.effects
    return _replace(ability, effects=(_bind_to(first, subject), *rest))


def _bind_named_in_if(ability: Ability) -> Ability:
    """"If there are no mining counters on this land, sacrifice it" (Gemstone
    Mine), "Then if this enchantment has no hope counters on it, sacrifice
    it": the condition has just named the source, and "it" is the source,
    not what an earlier instruction acted on (which may be nothing)."""
    from dataclasses import replace as _replace

    from .object_referents import REMEMBERS

    def first_bound(effects, subject: str) -> tuple:
        out = list(effects)
        for index, effect in enumerate(out):
            if effect.kind is EffectKind.SEQUENCE and effect.text == "becomes":
                # "it becomes a Kithkin Spirit with base power and toughness
                # 4/4": one instruction in several changes.
                out[index] = _bind_to(effect, subject)
                break
            if effect.children or effect.otherwise:
                break
            out[index] = _bind_to(effect, subject)
            if effect.kind in REMEMBERS:
                break  # "exile it, then return it": the card exiled
        return tuple(out)

    def bind(effect):
        children = tuple(bind(child) for child in effect.children)
        if effect.kind is EffectKind.CONDITIONAL and effect.text == "if" and _opens_with_a_back_reference(children):
            subject = _one_object(effect.condition)
            if subject is not None:
                children = first_bound(children, subject)
        otherwise = tuple(bind(child) for child in effect.otherwise)
        if children == effect.children and otherwise == effect.otherwise:
            return effect
        return _replace(effect, children=children, otherwise=otherwise)

    if ability.unparsed:
        return ability
    effects = tuple(bind(effect) for effect in ability.effects)
    return ability if effects == ability.effects else _replace(ability, effects=effects)


def _while_it_has(ability: Ability, gate) -> Ability | None:
    """"This creature has indestructible as long as it has defender" (Manor
    Gargoyle): which creature it applies to, so that an effect taking
    defender away is applied first (CR 613.8a). Asked as a standing condition
    it would be answered before either effect applied."""
    from dataclasses import replace as _replace

    subjects = [effect.targets or ObjectFilter(source_only=True) for effect in ability.effects]
    narrowed = [_narrowed(s, _gate_filter(gate)) for s in subjects]
    if None in narrowed:
        return None
    return _replace(
        ability,
        static_condition=ALWAYS,
        effects=tuple(_replace(effect, targets=spec) for effect, spec in zip(ability.effects, narrowed, strict=True)),
    )


def _bind_gate(ability: Ability, result: ParsedFace) -> Ability:
    """"It" in the condition of a static ability: "This creature has hexproof
    as long as it's untapped", "Each land gets +2/+2 as long as it's a
    creature".

    A static ability never resolves, so nothing has been acted on and a
    condition about "whatever was acted on" never holds: the bonus was read,
    counted as working and never applied. "It" is what the ability's own
    effect is about: the source, the permanent the source is attached to, or
    each object of a described group, for which the condition is one more
    part of the description (CR 604.4: such an effect applies to whatever its
    text indicates at the moment).
    """
    from dataclasses import replace as _replace

    gate = ability.static_condition
    if ability.unparsed or ability.kind is not AbilityKind.STATIC:
        return ability
    if all(effect.kind is not EffectKind.MODIFY_COST for effect in ability.effects):
        # "This spell costs {2} less to cast if it targets a legendary
        # creature" (Price of Fame) is about its targets, as it is cast.
        gate = _counted_as_matched(gate)
    subjects = [effect.targets for effect in ability.effects]
    # "Each spell you cast has split second if mana from an artifact was
    # spent to cast it" (Shadow the Hedgehog): asked of each spell, which a
    # standing condition can't be.
    of_each = (
        _asks_how_it_was_cast(gate)
        and "to cast it" in ability.text
        and any(s is not None and not s.source_only for s in subjects)
    )
    if not of_each and not _asks_about_it(gate):
        return ability
    if of_each:
        pass
    elif subjects and gate.filter is not None and not gate.operands and gate.filter.has_keyword and (
        by_keyword := _while_it_has(ability, gate)
    ):
        return by_keyword
    elif subjects and all(s is None or s.source_only for s in subjects):
        bound = _gate_about(gate, ObjectFilter(source_only=True))
        if bound is not None:
            return _replace(ability, static_condition=bound)
    elif subjects and None not in subjects and all(
        s.has_attached is not None and s.has_attached.source_only for s in subjects
    ):
        bound = _gate_about(gate, subjects[0])
        if bound is not None:
            return _replace(ability, static_condition=bound)
    elif subjects and None not in subjects and gate.filter is not None and not gate.operands:
        narrowed = [_narrowed(s, _gate_filter(gate)) for s in subjects]
        if None not in narrowed:
            return _replace(
                ability,
                static_condition=ALWAYS,
                effects=tuple(
                    _replace(effect, targets=spec)
                    for effect, spec in zip(ability.effects, narrowed, strict=True)
                ),
            )
    named = _named_static(ability)
    if named is not None:
        return named
    result.failures.append(
        ParseFailure(ability.text, '"it" in the condition names nothing here', rule="static-it")
    )
    from .dummies import UNREAD_PREFIX, placeholder_flags

    placeholder = Effect(
        EffectKind.DUMMY,
        rule=UNREAD_PREFIX + "static-it",
        text=ability.text,
        keywords=placeholder_flags(ability.text),
    )
    return _replace(ability, static_condition=ALWAYS, effects=(placeholder,))


def _bind_cast(ability: Ability, result: ParsedFace) -> Ability:
    """"It" in a question about how something was cast, in an ability that
    triggers on another object: "Whenever a player casts a spell, if no mana
    was spent to cast it, counter that spell" asks about that spell, not
    about the permanent with the ability.

    Such a condition asks about the ability's own source unless its filter is
    the remembered object, which is what this writes. Only the trigger's own
    object can be meant, so the question is refused once an earlier
    instruction has acted on something else.
    """
    from dataclasses import replace as _replace

    trigger = ability.trigger
    if ability.unparsed or trigger is None or trigger.subject is None or trigger.subject.source_only:
        return ability
    if not re.search(r"\bcast it\b|\bit (?:was|wasn't|were) (?:cast|kicked|bargained)\b", ability.text, re.I):
        return ability
    gate = _cast_about_it(trigger.intervening_if)
    effects = tuple(
        _replace(effect, condition=_cast_about_it(effect.condition)) for effect in ability.effects
    )
    if any(_asks_how_it_was_cast(node.condition) for e in effects[1:] for node in e.walk()) or any(
        _asks_how_it_was_cast(node.condition)
        for e in ability.effects
        for child in e.children
        for node in child.walk()
    ):
        result.failures.append(
            ParseFailure(ability.text, '"it" was cast: which object is not known', rule="cast-it")
        )
        from .dummies import UNREAD_PREFIX, placeholder_flags

        placeholder = Effect(
            EffectKind.DUMMY,
            rule=UNREAD_PREFIX + "cast-it",
            text=ability.text,
            keywords=placeholder_flags(ability.text),
        )
        return _replace(ability, effects=(placeholder,))
    return _replace(ability, trigger=_replace(trigger, intervening_if=gate), effects=effects)


#: Questions about how a spell was cast, answered from the record the spell
#: and the permanent it becomes carry (CR 400.7d).
_CAST_QUESTIONS = frozenset(
    {
        ConditionKind.WAS_CAST,
        ConditionKind.CAST_FROM,
        ConditionKind.NO_MANA_SPENT,
        ConditionKind.MANA_WAS_SPENT,
        ConditionKind.WAS_KICKED,
        ConditionKind.ALTERNATIVE_COST_PAID,
    }
)


def _asks_how_it_was_cast(condition) -> bool:
    if condition.kind in _CAST_QUESTIONS:
        return condition.filter is None  # "that spell" is told already
    return any(map(_asks_how_it_was_cast, condition.operands))


def _cast_about_it(condition):
    """The condition with every question about a cast asked of the object the
    trigger was about."""
    from dataclasses import replace as _replace

    if condition.operands:
        return _replace(condition, operands=tuple(map(_cast_about_it, condition.operands)))
    if condition.kind in _CAST_QUESTIONS:
        return _replace(condition, filter=ObjectFilter(remembered=True))
    return condition


def _asks_about_it(condition) -> bool:
    """Whether a condition asks about "it", "that creature": the object just
    acted on."""
    from ..rules.kernel.query import ConditionKind

    return (
        condition.kind is ConditionKind.REMEMBERED_MATCHES
        or (condition.filter is not None and condition.filter.remembered)
        or any(_asks_about_it(each) for each in condition.operands)
    )


def _counted_as_matched(condition):
    """"As long as it has defender", read as a count of "it" with the keyword
    that is at least one: whether it matches."""
    from dataclasses import replace as _replace

    from ..rules.kernel.query import ConditionKind, NumericConstraint

    value = condition.value
    if (
        condition.kind is ConditionKind.VALUE_COMPARE
        and value is not None
        and value.kind is ValueKind.COUNT
        and value.filter is not None
        and value.filter.remembered
        and condition.constraint == NumericConstraint.at_least(1)
    ):
        return _replace(condition, kind=ConditionKind.REMEMBERED_MATCHES, filter=value.filter, value=None, constraint=None)
    return condition


def _gate_filter(condition) -> ObjectFilter:
    """What a condition on "it" asks of it, as a description."""
    from dataclasses import replace as _replace

    spec = _replace(condition.filter, remembered=False, count=None, zones=ObjectFilter().zones)
    if condition.counter_type:
        spec = _replace(
            spec, has_counter=condition.counter_type, counter_constraint=condition.constraint
        )
    return spec


def _gate_about(condition, subject):
    """The condition with "it" as the one object ``subject`` names, or None
    where the two descriptions can't be told as one."""
    from dataclasses import replace as _replace

    from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint

    if condition.operands:
        operands = tuple(_gate_about(each, subject) for each in condition.operands)
        return None if None in operands else _replace(condition, operands=operands)
    if not _asks_about_it(condition):
        return condition
    if condition.kind is ConditionKind.COUNTER_COUNT and subject.source_only:
        return _replace(condition, filter=subject)
    if condition.kind not in (ConditionKind.COUNTER_COUNT, ConditionKind.REMEMBERED_MATCHES):
        return None
    spec = _narrowed(_replace(subject, count=None), _gate_filter(condition))
    if spec is None:
        return None
    return Condition(
        kind=ConditionKind.CONTROLS_MATCHING,
        filter=spec,
        constraint=NumericConstraint.at_least(1),
        text=condition.text,
    )


#: Parts of a description that add up when two descriptions of one object are
#: told as one; any other part may be stated by only one of them.
_ADDITIVE = {
    "types_all", "types_none", "supertypes_all", "supertypes_none",
    "colors_none", "subtypes_all", "subtypes_none", "has_keyword", "lacks_keyword",
}


def _narrowed(spec: ObjectFilter, also: ObjectFilter) -> ObjectFilter | None:
    """``spec`` with everything ``also`` asks as well, or None where both
    state the same part."""
    from dataclasses import fields
    from dataclasses import replace as _replace

    plain = ObjectFilter()
    changes = {}
    for f in fields(ObjectFilter):
        wanted, default = getattr(also, f.name), getattr(plain, f.name)
        if f.name == "zones" or wanted == default:
            continue
        have = getattr(spec, f.name)
        if have in (default, wanted):
            changes[f.name] = wanted
        elif f.name in _ADDITIVE:
            changes[f.name] = have + wanted if isinstance(have, tuple) else have | wanted
        else:
            return None
    return _replace(spec, **changes)


def _one_object(condition):
    """The one object a condition is about, when it's the source ("this
    creature is equipped") or what the source is attached to ("enchanted
    creature is untapped"): "source" or "attached". None otherwise."""
    if condition is None:
        return None
    value = getattr(condition, "value", None)
    # "If this creature has defender": whether the count of it with the
    # keyword is one.
    counted = value.filter if value is not None and value.kind is ValueKind.COUNT else None
    spec = getattr(condition, "filter", None) or counted
    if spec is not None:
        if spec.source_only:
            return "source"
        if spec.has_attached is not None and spec.has_attached.source_only:
            return "attached"
    found = {_one_object(op) for op in (getattr(condition, "operands", ()) or ())} - {None}
    return found.pop() if len(found) == 1 else None


def _bind_to(effect, subject: str):
    """"It" in ``effect`` (and its branches) as the condition's object."""
    from dataclasses import replace as _replace

    targets = effect.targets
    if targets is not None and targets.remembered:
        if subject == "source":
            targets = _replace(targets, remembered=False, source_only=True)
        else:
            targets = _replace(
                targets, remembered=False, has_attached=ObjectFilter(source_only=True)
            )
    return _replace(
        effect,
        targets=targets,
        children=tuple(_bind_to(c, subject) for c in effect.children),
        otherwise=tuple(_bind_to(c, subject) for c in effect.otherwise),
    )


def _named_body(ability: Ability, *, is_permanent: bool = True) -> Ability | None:
    """A triggered or activated ability whose trigger or cost read whole and
    whose body is one unread placeholder in a known shape the engine can't
    do yet ("At the beginning of combat on each opponent's turn, separate
    all creatures that player controls into two piles ..."): that kind for
    the body, with the trigger or cost kept, as ``_dummy`` does for a whole
    line. None otherwise."""
    from dataclasses import replace as _replace

    from . import dummies
    from .dummies import UNREAD_PREFIX

    if ability.kind not in (AbilityKind.TRIGGERED, AbilityKind.ACTIVATED) or len(ability.effects) != 1:
        return None
    body = ability.effects[0]
    if body.kind is not EffectKind.DUMMY or not body.rule.startswith(UNREAD_PREFIX):
        return None
    # The unread words were kept token by token ("piles . Only"); joined
    # back as written before matching.
    words = re.sub(r"\s+([,.:;])", r"\1", body.text)
    found = dummies.whole(words)
    if found is None:
        return None
    before = _read_before(ability, words, is_permanent=is_permanent)
    if before is None:
        return None
    # A kind the engine already builds was built for the line on its own; in
    # a trigger's or cost's body it would run in a context its builder hasn't
    # seen. And a bonus would be skipped, leaving the ability doing nothing
    # while counted as working. Named, but flagged so the ability stays off.
    flags = dummies.body_flags(found.name, words)
    return _replace(ability, effects=(*before, _replace(body, rule=found.name, text=words, keywords=flags)))


def _read_before(ability: Ability, words: str, *, is_permanent: bool) -> tuple[Effect, ...] | None:
    """The instructions of a body that come before its unread ``words``. An
    outline keeps only the words the grammar stopped at, so naming them alone
    dropped the rest: Legion Warboss ("create a 1/1 red Goblin creature token.
    That token gains haste until end of turn and attacks this combat if able.")
    was an attack requirement that made no Goblin. Empty when nothing comes
    before them, None when something does and it doesn't read."""

    def flat(text: str) -> str:
        return re.sub(r"\W+", "", text).lower()

    full, tail = ability.text, flat(words)
    start = next(
        (i for i in range(len(full)) if full[i].isalnum() and (i == 0 or not full[i - 1].isalnum()) and flat(full[i:]) == tail),
        None,
    )
    if start is None:
        return None
    # the opening quote or brace of the first word belongs to the words
    head = full[:start].rstrip("\"{(")

    def read(text: str) -> Ability | None:
        scratch = ParsedFace()
        lines = list(split_abilities(text, is_permanent=is_permanent))
        if len(lines) != 1 or lines[0].modes or lines[0].chapters:
            return None
        found = _parse_line(lines[0], scratch, is_permanent=is_permanent)
        if scratch.failures or len(found) != 1 or found[0].unparsed or found[0].kind is not ability.kind:
            return None
        if any(n.kind in (EffectKind.DUMMY, EffectKind.UNPARSED) for e in found[0].effects for n in e.walk()):
            return None
        return found[0]

    # With an instruction that can't be mistaken in the words' place, the
    # trigger or cost alone leaves just that instruction.
    probe = read(f"{head.rstrip()} you gain 97 life.")
    if probe is not None and len(probe.effects) == 1 and probe.effects[0].kind is EffectKind.GAIN_LIFE:
        return ()
    done = re.sub(r"(?:, then|\. Then)$", ".", head.rstrip())
    if not done.endswith((".", '."')):
        return None  # cut inside a sentence: "you may ...", "... and ..."
    earlier = read(done)
    return None if earlier is None else earlier.effects


def _named_chapters(line: Line, *, is_permanent: bool) -> list[Ability] | None:
    """A chapter whose instructions are a known shape the engine can't do yet:
    still one chapter ability per number on the line (CR 714.2c), the kind as
    its effect. As a plain ability it would drop out of the Saga's chapters,
    and the Saga would be sacrificed at the last one left (CR 714.2d, 714.4).
    None if it's no known shape. One the engine builds for a line on its own
    is flagged, as in ``_named_body``."""
    from dataclasses import replace as _replace

    from . import dummies

    named = _dummy(line, is_permanent=is_permanent)
    if named is None:
        return None

    def checked(node: Effect) -> Effect:
        if node.kind is EffectKind.DUMMY and node.rule and not dummies.is_unread_placeholder(node.rule):
            return _replace(node, keywords=dummies.body_flags(node.rule, node.text))
        return _replace(
            node,
            children=tuple(checked(c) for c in node.children),
            otherwise=tuple(checked(c) for c in node.otherwise),
        )

    effects = tuple(checked(e) for e in named.effects)
    return [chapter_ability(chapter, *effects, text=line.text) for chapter in line.chapters]


def _dummy(line: Line, *, is_permanent: bool) -> Ability | None:
    """An unread ability that is a known shape the engine can't do yet
    (``mtgfish.parser.dummies``): the whole of it, or a rider after a part
    the grammar reads. None if it's neither."""
    from dataclasses import replace as _replace

    from . import dummies

    found = dummies.whole(line.text)
    if found is not None:
        cost_text, colon, effect_text = line.text.partition(":")
        if colon and line.kind is LineKind.ACTIVATED:
            # "{2}, {T}, Sacrifice a creature: The next creature spell you
            # cast this turn has cascade": still an activated ability with
            # its cost, the dummy as its effect - the shape whoever
            # implements it needs (readings_queue.md).
            from .costs import parse_cost

            cost, _ = parse_cost(cost_text)
            if cost is not None:
                return Ability(
                    AbilityKind.ACTIVATED,
                    effects=(Effect(EffectKind.DUMMY, rule=found.name, text=effect_text.strip()),),
                    cost=cost,
                    functions_in=_zones_paid_from(cost),
                    text=line.text,
                )
        return Ability(
            AbilityKind.STATIC,
            effects=(Effect(EffectKind.DUMMY, rule=found.name, text=line.text),),
            text=line.text,
        )
    split = dummies.rider(line.text)
    if split is None:
        return None
    found, head, tail = split
    heads = list(split_abilities(head, is_permanent=is_permanent))
    if len(heads) != 1:
        return None
    scratch = ParsedFace()
    parsed = _parse_line(heads[0], scratch, is_permanent=is_permanent)
    if len(parsed) != 1 or parsed[0].unparsed or scratch.failures:
        return None
    marker = Effect(EffectKind.DUMMY, rule=found.name, text=tail)
    return _replace(parsed[0], effects=(*parsed[0].effects, marker), text=line.text)


#: The keywords whose payment "it was kicked / bargained" can report about
#: the card itself (CR 702.33b, 702.33d, 702.166b).
_PAID_KEYWORDS = frozenset({"kicker", "multikicker", "bargain"})


def _refuse_borrowed_kicker(abilities: list[Ability], result: ParsedFace) -> list[Ability]:
    """"Counter target spell if it was kicked" (Ertai's Trickery): "it" is the
    target, not the card - a card without kicker or bargain of its own has no
    payment of its own to ask about. The condition grammar reads "it was
    kicked" as the card's own payment, so on such a face the ability is
    refused rather than read about the wrong spell (auditor's F25).
    """
    if any(
        a.keyword.lower() in _PAID_KEYWORDS or (a.additional_cost is not None and a.additional_cost.optional)
        for a in abilities
    ):
        return abilities
    out = []
    for ability in abilities:
        if _asks_own_payment(ability):
            result.failures.append(
                ParseFailure(
                    ability.text,
                    "'it was kicked' names another spell; this card has no such cost",
                    rule="condition",
                )
            )
            ability = Ability.unreadable(ability.text)
        out.append(ability)
    return out


def _asks_own_payment(ability: Ability) -> bool:
    from ..rules.kernel.query import ConditionKind

    if ability.keyword:
        # Built by a keyword (squad, offspring): its condition names its own
        # cost, which the card has by definition.
        return False

    def kicked(condition) -> bool:
        if condition is None:
            return False
        if condition.kind is ConditionKind.WAS_KICKED and (condition.keyword or "") in ("", "bargain"):
            return True
        return any(kicked(c) for c in getattr(condition, "operands", ()) or ())

    if kicked(getattr(ability.trigger, "intervening_if", None)):
        return True
    if kicked(ability.static_condition) or kicked(ability.activation_condition):
        return True
    return any(kicked(node.condition) for effect in ability.effects for node in effect.walk())



def _self_names(face) -> dict:
    """What normalization needs to know to find a face's shortened name.

    CR 201.5c: a legendary card may call itself by a shortened name, and a
    planeswalker's shortened name is also its own planeswalker type - so a
    face's type line decides which forms of its name are self-references.
    """
    from ..rules.kernel.enums import CardType, Supertype

    type_line = getattr(face, "type_line", None)
    if type_line is None:
        return {}
    legendary = bool(type_line.supertypes & Supertype.LEGENDARY)
    walker = bool(type_line.types & CardType.PLANESWALKER)
    return {
        "legendary": legendary,
        "planeswalker_types": tuple(type_line.subtypes) if walker else (),
    }


def _is_permanent(face) -> bool:
    from ..rules.kernel.enums import CardType

    type_line = getattr(face, "type_line", None)
    if type_line is None:
        return True
    nonpermanent = CardType.INSTANT | CardType.SORCERY
    return not bool(type_line.types & nonpermanent)


def _parse_line(
    line: Line, result: ParsedFace, *, is_permanent: bool
) -> list[Ability]:
    known = len(result.failures)
    abilities = _parse_line_body(line, result, is_permanent=is_permanent)
    if "instead" in line.text and not (abilities and all(map(understood, abilities))):
        # "..., target player mills three cards. If five or more mana was
        # spent to cast that spell, that player mills ten cards instead"
        # (Exhibition Tidecaller): read whole with each (``either_way``).
        from .clauses import either_way_first

        fresh = ParsedFace(pays_with_objects=result.pays_with_objects)
        with either_way_first():
            again = _parse_line_body(line, fresh, is_permanent=is_permanent)
        if again and not fresh.failures and all(map(understood, again)):
            abilities = again
            del result.failures[known:]
    if line.station:
        abilities = [_gate_on_station(ability, line.station) for ability in abilities]
    if not line.max_speed:
        return abilities
    return [_gate_on_max_speed(ability) for ability in abilities]


def _gate_on_station(ability: Ability, threshold: int) -> Ability:
    """CR 721.2a: "12+ | ..." on a Spacecraft or Planet - the ability
    functions only while this permanent has ``threshold`` or more charge
    counters on it. Gated as max speed is: as a triggered ability would
    trigger, a static condition on anything else (an activated ability can't
    be activated without it)."""
    from dataclasses import replace

    from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint, ObjectFilter

    if ability.unparsed:
        return ability
    gate = Condition(
        kind=ConditionKind.COUNTER_COUNT,
        filter=ObjectFilter(source_only=True),
        counter_type="charge",
        constraint=NumericConstraint.at_least(threshold),
        text=f"this has {threshold} or more charge counters on it",
    )
    if ability.kind is AbilityKind.TRIGGERED and ability.trigger is not None:
        # It has the ability as the event happens (CR 603.2); once triggered,
        # losing the ability, or the permanent, changes nothing (CR 113.7a).
        return replace(ability, trigger=replace(ability.trigger, trigger_if=_both_hold(gate, ability.trigger.trigger_if)))
    if ability.kind is AbilityKind.ACTIVATED:
        # Asked when it is activated (CR 602.5b), as "Activate only if".
        return replace(ability, activation_condition=_both_hold(gate, ability.activation_condition))
    if ability.keyword and ability.kind is AbilityKind.STATIC:
        # A keyword is had or not had: the engine asks for "flying" by name
        # and never reads a condition on the keyword itself, so a gated one
        # is a grant to this permanent while the gate holds, as "As long as
        # this creature is equipped, it has double strike" is read.
        from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind

        grant = Effect(
            EffectKind.GRANT_ABILITY,
            targets=ObjectFilter(source_only=True),
            granted_abilities=(ability,),
            text="gains " + ability.keyword,
        )
        return Ability.static(grant, condition=gate, text=ability.text)
    return replace(ability, static_condition=_both_hold(gate, ability.static_condition))


def _gate_on_max_speed(ability: Ability) -> Ability:
    """CR 702.178a: the ability functions only while its controller is at
    maximum speed.

    A triggered ability is asked as its event happens (CR 603.2), and not
    again: once triggered it no longer needs its source to have it (CR
    113.7a). Anything else takes it as a static condition.
    """
    from dataclasses import replace

    from ..rules.kernel.query import Condition, ConditionKind

    if ability.unparsed:
        return ability
    gate = Condition(kind=ConditionKind.AT_MAX_SPEED, text="at max speed")

    if ability.kind is AbilityKind.TRIGGERED and ability.trigger is not None:
        written = ability.trigger.trigger_if
        if not written.is_always:
            gate = Condition(
                kind=ConditionKind.AND,
                operands=(gate, written),
                text=f"at max speed and {written.text}",
            )
        return replace(
            ability, trigger=replace(ability.trigger, trigger_if=gate)
        )
    if ability.kind is AbilityKind.ACTIVATED:
        # Asked when it is activated (CR 602.5b), as station's is.
        return replace(ability, activation_condition=_both_hold(gate, ability.activation_condition))
    return replace(ability, static_condition=gate)


def _cleave(line: Line, result: ParsedFace) -> Ability | None:
    """"Destroy target [attacking] creature.": both texts, the one without
    what is in brackets for a spell whose cleave cost was paid (CR 702.148a)."""
    whole = line.text.replace("[", "").replace("]", "")
    cleaved = re.sub(r"\[[^\]]*\] ?", "", line.text)
    cleaved = re.sub(r" +([.,])", r"\1", cleaved).strip()
    read = []
    for text in (cleaved, whole):
        abilities = _parse_line_body(_dc_replace(line, text=text), result, is_permanent=False)
        if len(abilities) != 1 or abilities[0].kind is not AbilityKind.SPELL or not understood(abilities[0]):
            return None
        read.append(abilities[0])
    either = Effect(
        EffectKind.CONDITIONAL,
        condition=Condition(ConditionKind.ALTERNATIVE_COST_PAID, keyword="Cleave", text="its cleave cost was paid"),
        children=read[0].effects,
        otherwise=read[1].effects,
        text="as its cleave cost was paid or not",
    )
    return _dc_replace(read[1], effects=(either,), text=line.text)


def _parse_line_body(
    line: Line, result: ParsedFace, *, is_permanent: bool
) -> list[Ability]:
    if not is_permanent and "[" in line.text and "]" in line.text:
        either = _cleave(line, result)
        if either is not None:
            return [either]
    if line.text.lower().startswith(("to solve - ", "to solve -- ")):
        return _to_solve(line, result)
    if ("equal to the difference" in line.text or " of that type instead." in line.text or ": Choose a color of a " in line.text) and not line.chapters:
        again = _said_again(line, is_permanent)
        if again is not None:
            return again
    if is_permanent and ("The same is true for " in line.text or "This effect doesn't remove " in line.text or line.text.startswith("All cards that aren't ")):
        again = _said_again(line, is_permanent)
        if again is not None:
            return again
    if not is_permanent and line.kind is LineKind.SPELL and line.text.endswith(_UNPREVENTABLE):
        # CR 615.12: true of the damage as it is dealt, so said while the spell is on the stack.
        deals = _parse_line_body(Line(line.text.removesuffix(_UNPREVENTABLE), line.kind), result, is_permanent=False)
        never = _plain(Line(_UNPREVENTABLE.strip(), LineKind.STATIC), result, is_permanent=False)
        return [_dc_replace(ability, text=line.text) for ability in deals] + never
    if line.kind is LineKind.KEYWORD:
        return _keyword(line, result, is_permanent=is_permanent)
    priced = _EQUIP_AND_ITS_PRICE.fullmatch(line.text)
    if priced is not None:
        return _equip_and_its_price(line, priced, result)
    exerting = _EXERT_AS_IT_ATTACKS.fullmatch(line.text)
    if exerting is not None and is_permanent:
        return _exert_as_it_attacks(line, exerting, result)
    if line.kind is LineKind.TRIGGERED:
        return _triggered(line, result, is_permanent=is_permanent)
    if line.kind is LineKind.ACTIVATED:
        return _activated(line, result)
    if line.kind is LineKind.MODAL:
        return _modal(line, result)
    return _plain(line, result, is_permanent=is_permanent)


def _said_again(line: Line, is_permanent: bool) -> list[Ability] | None:
    """A line that goes on to say the same of more (``said_again``)."""
    from .said_again import said_again

    def read(lines: list[str]) -> list[Ability] | None:
        out: list[Ability] = []
        for text in lines:
            scratch = ParsedFace()
            out += _parse_line_body(Line(text, line.kind), scratch, is_permanent=is_permanent)
            if scratch.failures:
                return None
        return out if all(working(ability) for ability in out) else None

    found = said_again(line.text, read)
    return None if found is None else [_dc_replace(ability, text=line.text) for ability in found]


_UNPREVENTABLE = " The damage can't be prevented."

#: "Equip {4}. This ability costs {1} less to activate for each ...".
_EQUIP_AND_ITS_PRICE = re.compile(r"(Equip [^.\"]+)\. (This ability costs [^.\"]+\.)", re.IGNORECASE)


def _equip_and_its_price(line: Line, said: re.Match, result: ParsedFace) -> list[Ability]:
    """The equip ability, with what the line says of its own cost in it (CR
    602.2b, 601.2f), as an activated ability written out says it."""
    from dataclasses import replace

    from .clauses import parse_effects

    equip = _keyword(Line(text=said.group(1), kind=LineKind.KEYWORD), result)
    change = parse_effects(Stream.of(said.group(2)))
    if len(equip) != 1 or equip[0].unparsed or not change or any(e.kind not in (EffectKind.DUMMY, EffectKind.CONDITIONAL) for e in change):
        return _plain(line, result, is_permanent=True)
    return [replace(equip[0], effects=(*equip[0].effects, *change), text=line.text)]


_EXERT_AS_IT_ATTACKS = re.compile(
    r"(If this(?: creature)? hasn't been exerted this turn, )?"
    r"you may exert (?:this(?: creature)?|it) as (?:it|this(?: creature)?) attacks\."
    r"(?: When you do, (.+))?",
    re.IGNORECASE | re.DOTALL,
)


def _exert_as_it_attacks(line: Line, said: re.Match, result: ParsedFace) -> list[Ability]:
    """"You may exert this creature as it attacks. When you do, ..." (CR
    701.43d): an optional cost to attack, a static ability, and the triggered
    ability linked to it (CR 607.2h)."""
    keyword = "Exert as it attacks, once each turn" if said.group(1) else "Exert as it attacks"
    may = Ability(kind=AbilityKind.STATIC, keyword=keyword, text=line.text)
    if not said.group(2):
        return [may]
    does = said.group(2)
    linked = Line(text=f"Whenever you exert this creature, {does}", kind=LineKind.TRIGGERED)
    abilities = _triggered(linked, result, is_permanent=True)
    from dataclasses import replace

    return [may, *(replace(ability, text=f"When you do, {does}") for ability in abilities)]


# ---------------------------------------------------------------------------
# Keywords
# ---------------------------------------------------------------------------


def _keyword(line: Line, result: ParsedFace, *, is_permanent: bool = True) -> list[Ability]:
    """A keyword ability, expanded by the registry the engine already owns.

    The parser does not implement keywords - it recognises them and hands the
    name and parameter to ``keyword_impl``. That is what keeps one definition
    of "flying" in the codebase instead of two that can drift apart.
    """
    from ..rules.cr700_additional_rules.cr702_keyword_impl import build

    name, argument = _split_keyword(line.text)
    if name is None:
        result.failures.append(
            ParseFailure(line.text, "unknown keyword", rule="keyword")
        )
        return [Ability.unreadable(line.text)]

    if name.lower() in _BODY_KEYWORDS:
        return [_keyword_with_body(name, argument, line, result)]

    if name.lower() in _WRAPPING_KEYWORDS:
        return _keyword_around_abilities(name, argument, line, result, is_permanent=is_permanent)

    if name.lower() in ("protection", "hexproof from"):
        return _protection_keyword(name, argument, line, result)

    instance = _keyword_instance(name, argument, line.text)
    instance = _keyword_fallback(name, argument, line.text, instance)
    if instance is None:
        result.failures.append(
            ParseFailure(line.text, "a keyword argument that cannot be read whole", rule="keyword")
        )
        return [Ability.unreadable(line.text)]
    if not is_permanent:
        from dataclasses import replace

        instance = replace(instance, permanent=False)
    return list(build(instance))


#: Keywords whose argument is deck-building text or a variant's name
#: ("Partner - Friends forever", "Companion - Each permanent card in your
#: starting deck has mana value 2 or less"): read as the bare keyword, the
#: argument kept as the ability's text.
_DECK_BUILDING_KEYWORDS = frozenset({"partner", "companion"})


def _keyword_fallback(name: str, argument: str, text: str, instance):
    """A keyword whose argument the reader refused, when it is one of these:
    a deck-building keyword (bare), "Partner with [name]" (its dummy, with
    the name), or another keyword dummy (with any trailing mana as its cost
    and the rest of the words in the dummy) - "Splice onto Arcane {1}{R}",
    "Devour land 3". Anything else stays refused."""
    from dataclasses import replace

    from ..rules.cr700_additional_rules.cr702_keyword_impl import KEYWORD_DUMMIES, KeywordInstance

    key = name.lower()
    if key == "partner with":
        return KeywordInstance(name, text=text, filter=None)
    if instance is not None:
        return instance
    if key in _DECK_BUILDING_KEYWORDS:
        return KeywordInstance(name, text=text)
    if key not in KEYWORD_DUMMIES:
        return None
    symbols = re.search(r"((?:\{[^}]+\})+)\s*$", argument)
    cost = _keyword_cost(symbols.group(1)) if symbols else None
    number = re.search(r"(\d+)\s*$", argument.strip())
    return KeywordInstance(name, text=text, cost=cost, amount=int(number.group(1)) if number else 0)


def _protection_keyword(name: str, argument: str, line: Line, result: ParsedFace) -> list[Ability]:
    """"Protection from black", "Hexproof from blue", "Protection from red
    and from white" (CR 702.16a, 702.11d), one ability per quality.

    Read by the same quality reader as a granted protection. The general
    keyword argument reader could not read a bare colour, so every printed
    "protection from <colour>" reached the engine with no quality - which is
    protection from everything (auditor's F27): Lightning Bolt could not
    target White Knight. A quality the reader cannot express is refused.
    """
    from ..rules.cr700_additional_rules.cr702_keyword_impl import KeywordInstance, build
    from .clauses import _protection_qualities

    text = argument.strip()
    if name.lower() == "hexproof from":
        text = "from " + text
    stream = Stream.of(text)
    qualities = _protection_qualities(stream)
    stream.accept(".")
    if qualities is None or not stream.done:
        result.failures.append(
            ParseFailure(line.text, "a protection quality that cannot be read", rule="keyword")
        )
        return [Ability.unreadable(line.text)]
    out: list[Ability] = []
    for quality in qualities:
        out.extend(build(KeywordInstance(name, filter=quality, text=line.text)))
    return out


#: Keywords whose argument is ordinary effect text rather than a number, a
#: cost or a quality. CR 702.159a: "Visit - [Effect]".
_BODY_KEYWORDS = frozenset({"visit"})


def _to_solve(line: Line, result: ParsedFace) -> list[Ability]:
    """CR 719.3a: "To solve - [Condition]" means "At the beginning of your end
    step, if [condition] and this Case is not solved, this Case becomes
    solved" (``to_solve``). The condition goes through the condition grammar
    whole, or the line is unread."""
    from ..rules.cr300_card_types.cr300_card_types import to_solve
    from .clauses import parse_condition_text

    text = line.text.split("-", 1)[1].lstrip("-").strip()
    stream = Stream.of(text)
    condition = parse_condition_text(stream)
    stream.accept(".")
    if condition is None or not stream.done:
        result.failures.append(ParseFailure(line.text, "an unreadable solve condition", rule="keyword"))
        return [Ability.unreadable(line.text)]
    from dataclasses import replace

    from ..rules.kernel.query import PlayerFilter, PlayerScope

    ability = to_solve(condition, text=line.text)
    # "At the beginning of *your* end step": ``to_solve`` names no player, so
    # it would check at every player's end step.
    return [replace(ability, trigger=replace(ability.trigger, players=PlayerFilter(PlayerScope.YOU)))]


#: Keywords wrapped around whole abilities: "Solved - [ability]" (CR
#: 702.169a), "∞ - [ability]" (CR 702.186b). The ability after the dash is
#: read as a line of its own and the keyword gates it.
_WRAPPING_KEYWORDS = frozenset({"solved", "∞"})


def _keyword_around_abilities(
    name: str, argument: str, line: Line, result: ParsedFace, *, is_permanent: bool
) -> list[Ability]:
    from ..rules.cr300_card_types.cr300_card_types import solved_ability
    from ..rules.cr700_additional_rules.cr702_keyword_impl import KeywordInstance, build
    from .split import split_abilities

    body = argument.strip()
    if body.startswith("-"):
        body = body[1:].strip()
    inner: list[Ability] = []
    for sub in split_abilities(body, is_permanent=is_permanent):
        inner.extend(_parse_line(sub, result, is_permanent=is_permanent))
    if not inner or any(a.unparsed or has_unread_placeholder(a) for a in inner):
        return inner or [Ability.unreadable(line.text)]
    if name.lower() == "solved":
        return list(solved_ability(*inner))
    return list(build(KeywordInstance(name, abilities=tuple(inner), text=line.text)))


def _keyword_with_body(name: str, argument: str, line: Line, result: ParsedFace) -> Ability:
    """A keyword wrapped around effect text: the text after the dash is read
    by the effect grammar and handed to the keyword's builder as its body.

    It goes through ``_finish`` like any other ability, so a body the grammar
    cannot read completely leaves the whole keyword unreadable rather than
    triggering with half an effect.
    """
    from ..rules.cr700_additional_rules.cr702_keyword_impl import KeywordInstance, build

    body_text = argument.strip()
    if body_text.startswith("-"):
        body_text = body_text[1:].strip()
    stream = Stream.of(body_text)
    effects = parse_effects(stream)

    def build_body(body) -> Ability:
        (ability,) = build(KeywordInstance(name, text=line.text, effects=tuple(body)))
        return ability

    return _finish(line.text, stream, effects, result, rule="keyword", build=build_body)


def _split_keyword(text: str) -> tuple[str | None, str]:
    """The longest leading prefix that names a keyword, and the rest."""
    from ..rules.cr700_additional_rules.keywords import is_known

    words = text.split()
    for length in range(len(words), 0, -1):
        candidate = " ".join(words[:length])
        if is_known(candidate) and keyword_lookup(candidate) is not None:
            return candidate, " ".join(words[length:])
    return None, text


def _keyword_instance(name: str, argument: str, text: str):
    """Turn "Ward {2}" or "Annihilator 2" into a parameterised instance, or
    None when its argument names a quality that cannot be read whole."""
    from ..rules.cr700_additional_rules.cr702_keyword_impl import KeywordInstance
    from .nouns import parse_object_filter

    amount = 0
    cost = None
    spec = None

    argument = argument.strip().lstrip("-").strip()
    if name.lower() == "suspend" and argument.startswith("X - "):
        # "Suspend X - {X}{W}{W}. X can't be 0.": as the card is exiled, the
        # X paid is how many time counters it gets (CR 702.62a).
        price, _, rest = argument[4:].partition(". ")
        if rest.lower().rstrip(".") != "x can't be 0":
            return None
        return KeywordInstance(name, cost=_keyword_cost(price), amount_is_x=True, text=text)
    if name.lower() == "craft":
        return _craft_instance(name, argument, text)
    if name.lower() == "enchant" and argument.lower().rstrip(".") in ("player", "opponent"):
        # CR 303.4a: an Aura that enchants a player carries a player filter
        # as its quality.
        from ..rules.kernel.query import PlayerFilter, PlayerScope

        scope = (
            PlayerScope.EACH_PLAYER
            if argument.lower().startswith("player")
            else PlayerScope.EACH_OPPONENT
        )
        return KeywordInstance(name, players=PlayerFilter(scope), text=text)
    if argument:
        stream = Stream.of(argument)
        number = stream.accept_number()
        if number is not None:
            amount = number
            # "Awaken 4 - {4}{W}", "Reinforce 1 - {1}{R}": a number, then the
            # cost. Only the number was read, so Ondu Rising's awaken cost was
            # empty - and an empty alternative cost is a free spell.
            if stream.accept("-", "--"):
                words = []
                while not stream.done:
                    words.append(stream.next().text)
                if words:
                    cost = _keyword_cost(" ".join(words))
        elif stream.peek().kind.name == "SYMBOL":
            cost = _keyword_cost(argument)
        else:
            # "Cycling - Pay 2 life", "Echo - Discard a card": a cost with no
            # mana in it. Only mana symbols were read, so these costs vanished
            # and Street Wraith's cycling cost nothing but the card.
            from .costs import parse_cost

            parsed, _ = parse_cost(argument)
            if parsed is not None:
                cost = parsed
            else:
                stream.accept("from")
                # "Affinity for snow lands": the quality, after "for". Read
                # as no quality, every affinity counted artifacts.
                affinity = name.lower() == "affinity" and stream.accept("for")
                spec = parse_object_filter(stream)
                if affinity and spec is not None:
                    # CR 702.41a: "for each [quality] you control".
                    from dataclasses import replace

                    from ..rules.kernel.query import ControllerRelation

                    spec = replace(spec, controller=ControllerRelation.YOU)
                if name.lower() == "equip" and spec is not None:
                    # "Equip legendary creature {3}", "Equip Hero {3}": the
                    # quality, then the cost (CR 702.6c). Both or neither.
                    spec = _equip_quality(spec)
                    if spec is None or stream.peek().kind.name != "SYMBOL":
                        return None
                    rest = []
                    while not stream.done:
                        rest.append(stream.next().text)
                    cost = _keyword_cost(" ".join(rest))
                    if cost is None:
                        return None
                # "Enchant creature *or Vehicle*": a quality read only in part
                # would be built as the part ("Enchant creature"), the rest
                # silently dropped. Not read at all instead.
                stream.accept(".")
                if spec is not None and not stream.done:
                    return None
                if spec is None and name.lower() != "ward":
                    # No cost and no quality could be read. Built bare, a
                    # morph or cumulative upkeep would cost nothing. Ward is
                    # the exception: its builder takes a cost it cannot charge
                    # and builds an honestly inert ward from it.
                    return None

    return KeywordInstance(
        name, amount=amount, cost=cost, filter=spec, text=text
    )


def _craft_instance(name: str, argument: str, text: str):
    """"Craft with artifact {3}{W}", "Craft with two creatures {2}{B}",
    "Craft with one or more {5}" (CR 702.167a).

    The materials go in as the filter, without zones or controller - the
    engine looks among your permanents and your graveyard itself - and
    their number as the amount ("one or more" is one). Materials the filter
    cannot say ("a Dinosaur, a Merfolk, a Pirate, and a Vampire", "two that
    share a card type") leave the keyword unread.
    """
    from dataclasses import replace

    from ..rules.cr700_additional_rules.cr702_keyword_impl import KeywordInstance
    from ..rules.kernel.query import ControllerRelation, ObjectFilter
    from .nouns import parse_object_filter

    stream = Stream.of(argument)
    if not stream.accept("with"):
        return None
    amount = 1
    if not stream.accept_phrase("one or more"):
        number = stream.accept_number()
        if number is not None:
            amount = number
            stream.accept_phrase("or more")
    if stream.peek().kind.name == "SYMBOL":
        # "Craft with one or more {5}": any permanent or card at all.
        spec = ObjectFilter(zones=frozenset())
    else:
        spec = parse_object_filter(stream)
        if spec is None or spec.source_only or spec.remembered:
            return None
        if spec.controller is not ControllerRelation.ANY:
            return None
        spec = replace(spec, count=None, up_to=False, zones=frozenset())
    symbols = []
    while stream.peek().kind.name == "SYMBOL":
        symbols.append(stream.next().text)
    stream.accept(".")
    if not symbols or not stream.done:
        return None
    cost = _keyword_cost("".join(symbols))
    if cost is None:
        return None
    return KeywordInstance(name, amount=amount, cost=cost, filter=spec, text=text)


def _equip_quality(spec):
    """The quality of "Equip [quality] [cost]" as the equip builder takes it:
    an extra condition on a creature you control, so "creature" itself and
    the default battlefield zone are dropped. None for a quality that names
    something other than a creature - Luxior's "Equip planeswalker" attaches
    to a planeswalker, which a condition on a creature cannot say."""
    from dataclasses import replace

    from ..rules.kernel.enums import CardType
    from ..rules.kernel.query import ControllerRelation

    if spec.types_all & ~CardType.CREATURE or spec.types_any or spec.any_of:
        return None
    if spec.controller not in (ControllerRelation.ANY, ControllerRelation.YOU):
        return None
    if spec.count is not None or spec.up_to:
        return None
    return replace(
        spec,
        types_all=CardType.NONE,
        controller=ControllerRelation.ANY,
        zones=frozenset(),
    )


def _keyword_cost(text: str):
    """A keyword's cost, which is more than its mana symbols as often as not.

    "Escape - {3}{B}{B}, Exile five other cards from your graveyard" was read
    as its symbols and nothing else, so Uro escaped without exiling a card. The
    whole text is a cost now. If it goes on past a comma into something the
    grammar cannot read, the cost fails rather than charging only the part it
    could. Anything else after the symbols is not a cost - "Prototype {1}{B} -
    1/1", "Kicker {B} and/or {R}" - and the symbols stay the cost they were.
    """
    from ..rules.cr100_game_concepts.cr106_mana import ManaCost
    from ..rules.cr100_game_concepts.cr118_costs import Cost, CostComponent, CostKind
    from .costs import parse_cost

    stream = Stream.of(text)
    symbols = []
    while stream.peek().kind.name == "SYMBOL":
        symbols.append(stream.next().text)
    mana = Cost((CostComponent(CostKind.MANA, mana=ManaCost.parse("".join(symbols))),))
    if symbols and stream.done:
        return mana
    parsed, _ = parse_cost(text)
    if parsed is not None:
        return parsed
    if symbols and stream.peek().text != ",":
        return mana
    return Cost((CostComponent(CostKind.UNPARSED, text=text),))


# ---------------------------------------------------------------------------
# Triggered, activated, static
# ---------------------------------------------------------------------------


def _chapter(line: Line, result: ParsedFace) -> list[Ability]:
    """CR 714.2b: "{rN} - [Effect]" is a triggered ability whose trigger is
    the chapter symbol itself - the text after the symbol is only the effect,
    so it is read with the effect grammar, never as a trigger condition.

    CR 714.2c: "I, II - [Effect]" is one ability per chapter number, each with
    the same effect.
    """
    stream = Stream.of(line.text)
    effects = _modal_effects(line, stream, result) if line.modes else parse_effects(stream)
    ability = _finish(
        line.text,
        stream,
        effects,
        result,
        rule="chapter",
        build=lambda body: chapter_ability(line.chapters[0], *body, text=line.text),
    )
    if ability.unparsed:
        return _unread_chapters(line)
    if _opens_with_a_back_reference(ability.effects):
        # "III - Return the exiled card to the battlefield": the card is the
        # one chapter I exiled, a link between two abilities (CR 607) that
        # the reading "whatever this ability just acted on" does not make. A
        # chapter ability has no triggering object to fall back on either,
        # so it would do nothing.
        result.failures.append(
            ParseFailure(line.text, "refers back to another chapter", rule="chapter")
        )
        return _unread_chapters(line)
    return [
        chapter_ability(chapter, *ability.effects, text=line.text)
        for chapter in line.chapters
    ]


def _unread_chapters(line: Line) -> list[Ability]:
    """The outline of a chapter whose instructions can't be read: it triggers
    and does nothing, and the Saga keeps its final chapter number (CR 714.2d)."""
    held = _unread_placeholder("chapter", re.findall(r"[^\s]+", line.text), line.text)
    return [chapter_ability(chapter, held, text=line.text) for chapter in line.chapters]


def _opens_with_a_back_reference(effects) -> bool:
    """Whether the first thing an ability acts on is "whatever was just
    referred to" - which, first thing in a resolution, is nothing."""
    for effect in effects:
        for node in _standing_nodes(effect):
            if (node.children or node.otherwise) and node.kind is not EffectKind.PREVENT_DAMAGE:
                continue
            return node.targets is not None and node.targets.remembered
    return False


def _triggered(line: Line, result: ParsedFace, *, is_permanent: bool = True) -> list[Ability]:
    """A triggered ability. "Becomes blocked by a creature" is read whole
    (``triggers._becomes_blocked_by_a_creature``) only when its body reads
    with "that creature" as the blocker and nothing else fails; otherwise
    the line is read again as it was before, with the trigger stopping at
    "becomes blocked" ("it deals 2 damage to that creature" names the
    attacker with "it", which the referents can't yet bind there)."""
    from . import triggers as _triggers
    from ..rules.kernel.events import EventKind as _EK

    before = len(result.failures)
    abilities = _triggered_once(line, result, is_permanent=is_permanent)
    blocked_by = any(
        a.trigger is not None and a.trigger.event_kinds & {_EK.BECOMES_BLOCKED_BY, _EK.BLOCKS_CREATURE}
        for a in abilities
    ) or "becomes blocked by a" in line.text.lower()
    if blocked_by and len(result.failures) == before:
        abilities = [_carry_other_creature(a) if _blocker_in_delayed(a) else a for a in abilities]
    if blocked_by and (
        len(result.failures) > before
        or any(a is None or _unread_ability(a) or a.unparsed or _blocker_in_delayed(a) for a in abilities)
    ):
        del result.failures[before:]
        _triggers.READ_BLOCKED_BY = False
        try:
            abilities = _triggered_once(line, result, is_permanent=is_permanent)
        finally:
            _triggers.READ_BLOCKED_BY = True
    if any(
        a.trigger is not None
        and a.trigger.batched
        and a.trigger.attacked
        and (
            _names_in(a.effects, lambda n: isinstance(n, ObjectFilter) and n.remembered)
            # An attack event's amount is the player attacked, so "that
            # many" has nothing to count.
            or _names_in(a.effects, _event_amount)
        )
        for a in abilities
    ):
        # "One or more creatures attack you, those creatures get -1/-0": the
        # batch isn't kept, so "those creatures" can't be named - the old
        # (partly read, off) reading.
        del result.failures[before:]
        _triggers.READ_BATCHED_ATTACKED = False
        try:
            abilities = _triggered_once(line, result, is_permanent=is_permanent)
        finally:
            _triggers.READ_BATCHED_ATTACKED = True
    abilities = [_count_the_milled(_bind_enchanted_controller_step(a)) for a in abilities]
    if any(
        a is not None
        and a.trigger is not None
        and a.trigger.players is not None
        and a.trigger.players.scope is PlayerScope.ENCHANTED_PERMANENT_CONTROLLER
        and _names_in(a.effects, _unbound_in_enchanted_step)
        for a in abilities
    ):
        # "that creature" somewhere the enchanted permanent couldn't be put,
        # or a body that doesn't read whole: the old (off) reading.
        del result.failures[before:]
        _triggers.READ_ENCHANTED_CONTROLLER_STEP = False
        try:
            abilities = _triggered_once(line, result, is_permanent=is_permanent)
        finally:
            _triggers.READ_ENCHANTED_CONTROLLER_STEP = True
    return abilities


def _count_the_milled(ability):
    """"Whenever one or more nonland cards are milled, ... the number of
    nonland cards milled this way": as many as the event had."""
    from ..rules.kernel.events import EventKind
    from ..rules.kernel.query import Value, ValueKind

    trigger = ability.trigger if ability is not None else None
    if trigger is None or not trigger.batched or trigger.event_kinds != {EventKind.CARD_MILLED}:
        return ability

    def counted(node):
        if isinstance(node, Value) and node.kind is ValueKind.COUNT and node.filter.this_way == "milled":
            asked = _dc_replace(node.filter, this_way="", remembered=False)
            return _dc_replace(node, kind=ValueKind.EVENT_AMOUNT, filter=None) if asked == trigger.subject else node
        if isinstance(node, tuple):
            return tuple(counted(n) for n in node)
        if is_dataclass(node):
            changed = {f.name: new for f in fields(node) if (new := counted(old := getattr(node, f.name))) != old}
            return _dc_replace(node, **changed) if changed else node
        return node

    return _dc_replace(ability, effects=counted(ability.effects))


def _bind_enchanted_controller_step(ability):
    """"At the beginning of the upkeep of enchanted creature's controller,
    put a -1/-1 counter on that creature": "that creature" is the enchanted
    permanent (``_bind_to`` "attached"), the only object the trigger names."""
    if ability is None or ability.trigger is None or ability.trigger.players is None:
        return ability
    if ability.trigger.players.scope is not PlayerScope.ENCHANTED_PERMANENT_CONTROLLER:
        return ability
    from dataclasses import replace as _replace

    return _replace(ability, effects=tuple(_bind_to(e, "attached") for e in ability.effects))


def _unbound_in_enchanted_step(node) -> bool:
    """What keeps "the upkeep of enchanted creature's controller" unread: a
    remembered object or its player left unbound, or a body that doesn't read
    whole (off either way; the old reading keeps its named placeholder,
    Soul Tithe's ``unless-pays-described-amount``)."""
    if isinstance(node, Effect) and node.kind in (EffectKind.DUMMY, EffectKind.UNPARSED):
        return True
    if isinstance(node, (ObjectFilter, Value)) and getattr(node, "remembered", False):
        return True
    return isinstance(node, PlayerFilter) and node.scope in _REMEMBERED_PLAYERS


#: Players read off a remembered or triggering object ("that creature's
#: controller"), which a step trigger hasn't got.
_REMEMBERED_PLAYERS = (
    PlayerScope.REMEMBERED_CONTROLLER,
    PlayerScope.REMEMBERED_OWNER,
    PlayerScope.TRIGGER_OBJECT_CONTROLLER,
    PlayerScope.TRIGGER_OBJECT_OWNER,
)


def _event_amount(node) -> bool:
    """A Value reading the trigger event's amount ("that many")."""
    from ..rules.kernel.query import Value, ValueKind

    return isinstance(node, Value) and node.kind is ValueKind.EVENT_AMOUNT


def _names_in(value, test) -> bool:
    """Whether ``test`` holds for any dataclass anywhere inside ``value``."""
    from dataclasses import fields, is_dataclass

    if isinstance(value, (tuple, list, frozenset, set)):
        return any(_names_in(item, test) for item in value)
    if not is_dataclass(value) or isinstance(value, type):
        return False
    if test(value):
        return True
    return any(_names_in(getattr(value, f.name), test) for f in fields(value))


def _carry_other_creature(ability: Ability) -> Ability | None:
    """"Whenever this creature blocks or becomes blocked by a creature,
    destroy that creature at end of combat": the delayed trigger is about
    the other creature, fixed as the block trigger resolves (CR 603.7c) -
    its DELAYED_TRIGGER effect names it (``targets`` = the trigger source),
    and inside it "that creature" is what the delayed ability remembers and
    "that creature's controller" that object's controller. None, so the
    ability stays unread, when the delayed body already remembers something
    else ("it", "its controller") or names the other creature some other
    way than as what an instruction acts on."""
    from dataclasses import replace

    from ..rules.kernel.query import PlayerFilter, PlayerScope

    def other(node) -> bool:
        return isinstance(node, ObjectFilter) and node.trigger_source

    def remembered(node) -> bool:
        return (isinstance(node, ObjectFilter) and (node.remembered or getattr(node, "of_affected", False))) or (
            isinstance(node, PlayerFilter)
            and node.scope in (PlayerScope.REMEMBERED_CONTROLLER, PlayerScope.REMEMBERED_OWNER)
        )

    def rebind(effect: Effect) -> Effect:
        changes = {}
        if effect.targets is not None and effect.targets.trigger_source:
            changes["targets"] = replace(effect.targets, trigger_source=False, remembered=True)
        if effect.players is not None and effect.players.scope is PlayerScope.TRIGGER_SOURCE_CONTROLLER:
            changes["players"] = PlayerFilter(PlayerScope.REMEMBERED_CONTROLLER)
        kids = tuple(rebind(c) for c in effect.children)
        if kids != effect.children:
            changes["children"] = kids
        if effect.otherwise:
            changes["otherwise"] = tuple(rebind(c) for c in effect.otherwise)
        return replace(effect, **changes) if changes else effect

    def carry(effect: Effect):
        if effect.kind is EffectKind.DELAYED_TRIGGER and any(
            _names_in(c, other) for c in effect.children
        ):
            if effect.targets is not None or any(_names_in(c, remembered) for c in effect.children):
                return None
            kids = tuple(rebind(c) for c in effect.children)
            if any(_names_in(c, other) for c in kids) or any(
                _names_in(c, lambda n: isinstance(n, PlayerFilter) and n.scope is PlayerScope.TRIGGER_SOURCE_CONTROLLER)
                for c in kids
            ):
                return None
            return replace(effect, targets=ObjectFilter(trigger_source=True), children=kids)
        kids = []
        for c in effect.children:
            done = carry(c)
            if done is None:
                return None
            kids.append(done)
        return replace(effect, children=tuple(kids)) if tuple(kids) != effect.children else effect

    effects = []
    for effect in ability.effects:
        done = carry(effect)
        if done is None:
            return None
        effects.append(done)
    return replace(ability, effects=tuple(effects))


def _blocker_in_delayed(ability: Ability | None) -> bool:
    """Whether the blocker (``trigger_source``) is named inside a delayed
    trigger ("gain control of that creature at end of combat"): there the
    trigger source would be the delayed trigger's own event, not the
    blocker, unless ``_carry_other_creature`` carried it across (CR
    603.7c). A delayed trigger whose own ``targets`` names it is carried."""
    if ability is None:
        return False
    for effect in ability.effects:
        for node in effect.walk():
            if node.kind is EffectKind.DELAYED_TRIGGER and any(
                _names_in(child, lambda n: isinstance(n, ObjectFilter) and n.trigger_source)
                for child in node.children
            ):
                return True
    return False


def _unread_ability(ability: Ability) -> bool:
    from ..ir.codec import _unread

    return bool(_unread(ability))


#: Vampiric Embrace: the one that died can't have counters put on it, so "that
#: creature" is the enchanted one.
_COUNTER_ON_THE_ENCHANTED = re.compile(
    r"^(whenever a creature dealt damage by enchanted creature this turn dies, put an? [^ ]+ counter on )that creature", re.IGNORECASE
)


def _triggered_once(line: Line, result: ParsedFace, *, is_permanent: bool = True) -> list[Ability]:
    if line.chapters:
        return _chapter(line, result)
    from .asked_more import the_nth_time, what_was_asked

    stream = Stream.of(_COUNTER_ON_THE_ENCHANTED.sub(r"\1enchanted creature", line.text))
    trigger = the_nth_time(parse_trigger(stream), stream)
    if trigger is None:
        result.failures.append(
            ParseFailure(
                line.text,
                "unreadable trigger condition",
                remaining=stream.unreached(),
                rule="trigger",
            )
        )
        # On an instant or sorcery, or "your *next* upkeep", the words are a
        # delayed trigger the spell creates (CR 603.7), not an ability of the
        # card: no outline, unread as before.
        if not is_permanent or re.search(r"\bnext\b", line.text.partition(",")[0], re.I):
            if not is_permanent:
                # "At the beginning of your next upkeep, pay {3}{U}{U}. If you
                # don't, you lose the game." (the Pacts)
                delayed = Stream.of(line.text)
                effects = parse_effects(delayed)
                if effects and delayed.done and len(effects) == 1 and effects[0].kind is EffectKind.DELAYED_TRIGGER:
                    result.failures.pop()
                    return [Ability(kind=AbilityKind.SPELL, effects=tuple(effects), text=line.text)]
            return [Ability.unreadable(line.text)]
        return [_unread_trigger_outline(line)]

    # The trigger reader returns at the first point it can stop; read whole,
    # it ends on its comma. If it stopped short ("whenever you cast" + "a
    # noncreature or Otter spell"), its condition is only partly read.
    whole_trigger = stream.mark() > 0 and stream.tokens[stream.mark() - 1].text == ","
    from ..rules.kernel.query import PlayerScope

    if not whole_trigger and trigger.players is not None and trigger.players.scope is PlayerScope.YOU:
        # "At the beginning of combat on your turn, ...": the trigger reader
        # records the owner and leaves "on your turn" for the effect grammar
        # (triggers.py); with only those words before the comma the trigger
        # is read whole.
        rest = [t.lower for t in stream.tokens[stream.mark() : stream.mark() + 4]]
        whole_trigger = rest == ["on", "your", "turn", ","]
    from ..rules.kernel.events import EventKind as _EK

    # "that creature": the other creature in the block, the event's source
    # (BECOMES_BLOCKED_BY: the blocker; BLOCKS_CREATURE: the attacker).
    stream.blocker_is_trigger_source = bool(trigger.event_kinds & {_EK.BECOMES_BLOCKED_BY, _EK.BLOCKS_CREATURE}) or (
        # "Whenever this Equipment becomes attached to a creature, tap that
        # creature": what it was attached to, the ATTACHED event's source.
        trigger.event_kinds == frozenset({_EK.ATTACHED}) and trigger.source is not None and not trigger.alternatives
    )
    stream.spell_is_trigger_source = trigger.event_kinds == frozenset({_EK.TARGETED})
    stream.trigger_body = stream.mark()
    effects = _modal_effects(line, stream, result) if line.modes else parse_effects(stream)
    stream.blocker_is_trigger_source = stream.spell_is_trigger_source = False
    if effects is not None and trigger.subject is not None and trigger.subject.source_only:
        effects = _end_of_combat_it_is_source(effects)
    effects = _that_card_was_milled(_it_is_this(effects, line.text), line.text)
    if effects is not None:
        effects = what_was_asked(trigger, effects)
    if effects is not None and trigger.batched:
        from .asked import among_those_that_came

        trigger, effects = among_those_that_came(trigger, effects)
    if effects is not None and trigger.alternatives:
        effects, it_read = _compound_it(trigger, effects)
        whole_trigger = whole_trigger and it_read
    if effects is not None:
        effects = _done_only_once(effects)
    if effects is not None and _has_once_each_turn(effects):
        # CR 603.2f: the limit belongs to the trigger, not to the effect that
        # carried the words.
        from dataclasses import replace as _replace

        trigger = _replace(trigger, once_each_turn=True)
    ability = _finish(
        line.text,
        stream,
        effects,
        result,
        rule="triggered",
        build=lambda body: Ability(
            AbilityKind.TRIGGERED,
            effects=tuple(body),
            trigger=_trigger_zones(trigger, body),
            text=line.text,
        ),
        approximate=None if whole_trigger else "approximate-trigger",
    )
    return [ability]


def _compound_it(trigger, effects):
    """"It" in the body of a trigger with two halves (CR 603.2): ``(effects,
    read)``. "It" is what the resolution remembers, the object the event
    names, which is right only if every half's event names one. "When this
    enchantment enters and whenever you expend 4, put a stash counter on it"
    (Hoarder's Overflow): expending names no object, and "it" is this
    enchantment in both halves, so it is bound to the source. When a half
    names another object and another names none, "it" can't be read:
    ``read`` is False and the ability stays approximate.

    Only a body of one instruction: after an earlier one ("exile the top
    four cards ..., then put it onto the battlefield", Deep Space 9), "it"
    is what that instruction remembered, which nothing here tells apart."""
    nodes = [node for effect in effects for node in effect.walk()]
    if len(nodes) != 1 or not _refers_back(nodes[0]):
        return effects, True
    names = set()
    for half in trigger.alternatives:
        if half.subject is not None:
            names.add("this" if half.subject.source_only else "event")
        elif half.source is not None and half.source.source_only:
            names.add("this, not the event's")  # "whenever it deals combat damage"
        else:
            names.add("nothing")
    if names <= {"this", "event"}:
        return effects, True
    if "event" in names or not names & {"this", "this, not the event's"}:
        return effects, False
    bound = tuple(_bind_to(effect, "source") for effect in effects)
    if any(_refers_back(node) for effect in bound for node in effect.walk()):
        return effects, False
    return bound, True


def _unread_placeholder(rule: str, remaining, text: str) -> Effect:
    """An ``unread-<rule>-<first words>`` placeholder for unread words."""
    from .dummies import UNREAD_PREFIX, placeholder_flags

    tokens = list(remaining)
    words = [w.lower().replace("'", "") for w in tokens if re.fullmatch(r"[A-Za-z][A-Za-z']*", w)][:3]
    return Effect(
        EffectKind.DUMMY,
        rule=UNREAD_PREFIX + "-".join([rule, *words]),
        text=" ".join(tokens) or text,
        keywords=placeholder_flags(text),
    )


def _unread_trigger_outline(line: Line) -> Ability:
    """A triggered ability whose trigger condition can't be read (ROADMAP
    "Parsed vs working"): its outline is a trigger watching no event, so it
    never fires, with an ``unread-trigger-<first words>`` placeholder first
    in its body - followed by the body itself when that reads whole after
    the trigger's comma, so building the trigger is all it waits on."""
    from ..rules.cr600_spells_and_abilities.abilities import TriggerCondition
    from .dummies import UNREAD_PREFIX, placeholder_flags

    head, comma, rest = line.text.partition(",")
    words = [w.lower().replace("'", "") for w in re.findall(r"[A-Za-z][A-Za-z']*", head)][1:4]
    placeholder = Effect(
        EffectKind.DUMMY,
        rule=UNREAD_PREFIX + "-".join(["trigger", *words]),
        text=head.strip(),
        keywords=placeholder_flags(line.text),
    )
    body: tuple[Effect, ...] = ()
    if comma and not line.modes:
        stream = Stream.of(rest.strip())
        effects = parse_effects(stream)
        if effects is not None and stream.done and pile_references_ok(effects):
            body = tuple(effects)
    return Ability(
        AbilityKind.TRIGGERED,
        effects=(placeholder, *body),
        trigger=TriggerCondition(text=head.strip()),
        text=line.text,
    )


def _trigger_zones(trigger, effects):
    """CR 113.6m: a triggered ability whose effect moves this card out of the
    graveyard works in the graveyard. "Whenever a land you control enters,
    you may return this card from your graveyard to the battlefield"
    (Bloodghast), "When you cast your commander, return this card from your
    graveyard" (Skyfire Phoenix): left at the battlefield, the card in the
    graveyard never heard the event, and a card on the battlefield had no
    graveyard card to return.

    Not when the trigger is about this card itself ("When this creature dies,
    return it from your graveyard") or what it enchants: that one triggers on
    the battlefield and looks back in time (CR 603.10a)."""
    from dataclasses import replace as _replace

    if trigger.functions_in != BATTLEFIELD_ONLY:
        return trigger
    said = _where_it_says(trigger.intervening_if)
    if said is not None:
        # "At the beginning of your upkeep, if this card is in your
        # graveyard, ...", "... if this is in the command zone or on the
        # battlefield": it says where it functions (CR 113.6b).
        return _replace(trigger, functions_in=said)
    subject = trigger.subject
    if subject is not None and subject.source_only:
        # "When this is put into a graveyard from anywhere" (Kozilek, Butcher
        # of Truth) is never a leaves-the-battlefield ability (CR 603.6c), and
        # "from your library" (Narcomoeba) isn't either: it triggers in the
        # graveyard. "When you discard this card" triggers from the hand.
        for kind, zones in _WHERE_IT_GOES.items():
            if trigger.event_kinds == {kind}:
                return _replace(trigger, functions_in=zones, uses_last_known_information=False)
    if subject is not None and (
        subject.source_only
        or (subject.has_attached is not None and subject.has_attached.source_only)
    ):
        # "When enchanted creature dies, return this card from your
        # graveyard" (Screams from Within, Genju of the Realm): the Aura
        # goes to the graveyard with it, and the trigger looks back too.
        return trigger
    from ..rules.cr100_game_concepts.cr118_costs import Cost

    if _zones_paid_from(Cost(), effects) != GRAVEYARD_ONLY:
        return trigger
    return _replace(trigger, functions_in=GRAVEYARD_ONLY)


def _activated(line: Line, result: ParsedFace) -> list[Ability]:
    from ..rules.cr100_game_concepts.cr118_costs import CostKind
    from .costs import parse_cost

    cost_text, _, effect_text = line.text.partition(":")
    cost, cost_failure = parse_cost(cost_text)
    if cost is None:
        result.failures.append(
            ParseFailure(line.text, cost_failure or "unreadable cost", rule="cost")
        )
        # ROADMAP safeguard 2: the cost is a placeholder component the engine
        # can never pay (CostKind.UNPARSED), so the ability is never
        # activated; the rest is still read, for its outline.
        from ..rules.cr100_game_concepts.cr118_costs import Cost, CostComponent

        cost = Cost((CostComponent(CostKind.UNPARSED, text=cost_text.strip()),))

    activators, effect_text = _who_may_activate(effect_text)
    stream = Stream.of(effect_text)
    # CR 606.3: loyalty abilities are sorcery-speed and once per turn per
    # permanent, regardless of what the ability itself says.
    loyalty = any(c.kind is CostKind.LOYALTY for c in cost.components)
    timing = (
        Timing.SORCERY
        if loyalty or _sorcery_only(effect_text)
        else Timing.INSTANT
    )
    activation = _activation_condition(effect_text)
    if not activation.understood:
        # CR 602.5b: the restriction is part of the ability. An ability read
        # without the sentence limiting it is a different, better ability, so
        # the whole thing fails and the report names the phrase.
        result.failures.append(
            ParseFailure(
                line.text,
                f"unreadable activation restriction: {activation.condition}",
                rule="activation-restriction",
            )
        )
        # Kept as an outline whose activation condition is the unread
        # restriction: an UNPARSED condition never holds, so it can't be
        # activated (ROADMAP safeguard 2's reasoning).

    effects = _modal_effects(line, stream, result) if line.modes else parse_effects(stream)
    paid, _, body_text = line.text.partition(":")
    effects = _that_card_was_milled(_it_is_this(effects, body_text, paid), body_text)
    if effects is not None:
        effects = so_many_paid(cost, effects)

    def build(body) -> Ability:
        # Which zones the ability works in depends on the effects as well as
        # the cost, so it is known only once the body is read.
        zones = _zones_paid_from(cost, body)
        if zones == BATTLEFIELD_ONLY and _only_in_graveyard(activation.condition):
            zones = GRAVEYARD_ONLY
        return Ability(
            AbilityKind.ACTIVATED,
            effects=tuple(body),
            cost=cost,
            timing=timing,
            # CR 605.1a excludes loyalty abilities by name: Chandra's
            # "+1: Add {R}{R}" uses the stack and can be responded to.
            is_mana_ability=not loyalty and _is_mana_ability(body),
            is_loyalty_ability=loyalty,
            once_each_turn=loyalty or activation.once_each_turn,
            only_once=activation.only_once,
            functions_in=zones,
            activation_condition=activation.condition,
            activators=activators,
            text=line.text,
        )

    def said_by_keyword(body) -> Ability:
        return _as_the_keyword_says(cost_text, build(body))

    return [_finish(line.text, stream, effects, result, rule="activated", build=said_by_keyword)]


_ABILITY_KEYWORD = re.compile(r"\s*(Boast|Exhaust|Power-up|Forecast) -", re.IGNORECASE)


def _as_the_keyword_says(cost_text: str, ability: Ability) -> Ability:
    """A keyword before the cost carries rules the printed text leaves to it:

    * "Boast - [Cost]: [Effect]": only if this creature attacked this turn,
      and only once each turn (CR 702.142a);
    * "Exhaust - ...": only once (CR 702.177a);
    * "Power-up - ...": only once, and for this permanent's mana cost less if
      it entered this turn (CR 702.193a-b);
    * "Forecast - ...": from a hand, only during its owner's upkeep and only
      once each turn (CR 702.57a-b)."""
    found = _ABILITY_KEYWORD.match(cost_text)
    if found is None:
        return ability
    word = found.group(1).lower()
    if word == "exhaust":
        return _dc_replace(ability, only_once=True)
    if word == "power-up":
        return _dc_replace(ability, only_once=True, reduced_by_own_mana_cost_on_entry=True)
    asked = _activation_condition(
        "Activate only if this creature attacked this turn." if word == "boast" else "Activate only during your upkeep."
    ).condition
    return _dc_replace(ability, once_each_turn=True, activation_condition=_both_hold(asked, ability.activation_condition))


def _both_hold(gate, written):
    """One condition, or both of them."""
    if written is None or written.is_always:
        return gate
    return Condition(kind=ConditionKind.AND, operands=(gate, written), text=f"{gate.text} and {written.text}")


_ACTIVATORS = re.compile(r"\s*(Any player|Only your opponents) may activate this ability(?:,? (?:but|and) only ([^.]+))?\.$")
#: When, as it is said of whoever activates it, and as it is said of you: "you" is whoever does (CR 602.2a, 109.5).
_THEIR_WINDOW = {
    None: "", "as a sorcery": " Activate only as a sorcery.", "during their turn": " Activate only during your turn.",
    "during any upkeep step": " Activate only during any upkeep step.", "during their draw step": " Activate only during your draw step.",
}


def _who_may_activate(effect_text: str) -> tuple[str, str]:
    """"Any player may activate this ability" (CR 602.2): who besides its controller, and the rest of the text with any
    window said of them as it is said of you."""
    found = _ACTIVATORS.search(effect_text)
    if found is None or found.group(2) not in _THEIR_WINDOW:
        return "", effect_text
    who = "any player" if found.group(1) == "Any player" else "opponents"
    return who, effect_text[: found.start()] + _THEIR_WINDOW[found.group(2)]


GRAVEYARD_ONLY = frozenset({Zone.GRAVEYARD})

#: Where an ability about this card itself triggers, by what happened to it.
_WHERE_IT_GOES = {
    EventKind.PUT_INTO_GRAVEYARD: GRAVEYARD_ONLY,
    EventKind.DISCARDED: frozenset({Zone.HAND, Zone.GRAVEYARD, Zone.EXILE}),
}


def _zones_paid_from(cost, effects=()) -> frozenset[Zone]:
    """CR 113.6m: a cost or effect that moves this card out of a zone makes
    the ability function only in that zone.

    "Discard this card" and "Exile this card from your hand" cannot be paid on
    the battlefield (CR 113.6j), so the channel lands and the Spirit Guides are
    activated from hand. Left at the default, Otawara's channel ability was an
    ability of the land in play and never of the card in hand. "Exile this card
    from your graveyard" is the same rule in another zone: Ghoulcaller's
    Accomplice offered it from play, and paid with some other graveyard card.

    An *effect* says it just as plainly: "Return this card from your graveyard
    to your hand" is an ability of the card in the graveyard, and Eternal
    Dragon's was read as an ability of the Dragon on the battlefield - where
    there is no card in a graveyard to return, so it did nothing at all. The
    rule's own exception is an ability that puts the card there first, as
    "Sacrifice this creature: Return it from your graveyard" does; that one
    works where the creature is.
    """
    from ..rules.cr100_game_concepts.cr118_costs import EXILE_ZONES, CostKind

    put_there_first = False
    for component in cost.components:
        if component.filter is None or not component.filter.source_only:
            continue
        if component.kind in (CostKind.DISCARD, CostKind.REVEAL):
            return frozenset({Zone.HAND})
        zone = EXILE_ZONES.get(component.kind)
        if zone is not None:
            return frozenset({zone})
        if component.kind is CostKind.SACRIFICE:
            put_there_first = True

    for effect in effects:
        for node in effect.walk():
            if _puts_this_card_into_graveyard(node):
                put_there_first = True
            elif not put_there_first and _moves_this_card_out_of_graveyard(node):
                return GRAVEYARD_ONLY
    return BATTLEFIELD_ONLY


def _only_in_graveyard(condition) -> bool:
    """"Activate only if this card is in your graveyard" (Glory): an ability
    that says where it works works there (CR 113.6b), not on the battlefield,
    where its condition could never hold."""
    if condition is None:
        return False
    if any(_only_in_graveyard(each) for each in condition.operands) and condition.kind is ConditionKind.AND:
        return True
    spec = condition.filter
    return spec is not None and spec.source_only and spec.zones == GRAVEYARD_ONLY


def _this_card(spec) -> bool:
    """A filter that means this card. ``None`` is the effect's own source."""
    return spec is None or spec.source_only


def _moves_this_card_out_of_graveyard(node) -> bool:
    """"Return this card from your graveyard to your hand", and its kin."""
    spec = node.targets
    if spec is None or not spec.source_only:
        return False
    return node.from_zone is Zone.GRAVEYARD or spec.zones == GRAVEYARD_ONLY


def _puts_this_card_into_graveyard(node) -> bool:
    if node.kind in (EffectKind.SACRIFICE, EffectKind.DESTROY):
        return _this_card(node.targets)
    return (
        node.kind is EffectKind.MOVE_ZONE
        and node.zone is Zone.GRAVEYARD
        and _this_card(node.targets)
    )


#: "Activate only during your upkeep.", "Activate only as a sorcery and only
#: if you control a Forest." Everything up to the full stop is the restriction.
_ONLY_RE = re.compile(r"activate (?:this ability )?only ([^.]*)", re.IGNORECASE)

#: "Activate only during the declare blockers step": the step, any player's.
_STEP_ONLY = {
    "during any upkeep step": 1,
    "during an upkeep step": 1,
    "during the declare attackers step": 5,
    "during the declare blockers step": 6,
    "during the end of combat step": 9,
    "during the end step": 10,
}

#: Restrictions that are the ability's *timing*, read off the line separately.
_TIMING_ONLY = frozenset({"as a sorcery", "any time you could cast a sorcery"})


@dataclass(frozen=True, slots=True)
class _Activation:
    """What an "Activate only ..." sentence said, once read.

    ``understood`` is the load-bearing field. An activation restriction the
    grammar cannot model is not a detail to skip: it is the sentence that says
    how often, and how early, the card may be used.
    """

    condition: object
    once_each_turn: bool = False
    understood: bool = True
    #: "Activate only once" - ever, for this object (CR 602.5b).
    only_once: bool = False


def _activation_condition(effect_text: str) -> _Activation:
    """CR 602.5b: "Activate only ..." is part of the ability, not advice.

    Four shapes are modelled. The sorcery-speed one is the ability's timing
    and is read off the line elsewhere; "only during your upkeep" and "only
    during your turn" become conditions checked whenever the ability would be
    offered; "only once each turn" becomes the limit the engine already keeps
    for loyalty abilities; and "only if <condition>" goes through the ordinary
    condition grammar.

    Anything left is reported as not understood, and the caller fails the
    whole ability. Previously an unreadable restriction was *ignored* on the
    battlefield - the ability was offered every time priority came round,
    whatever the card demanded, which makes a once-a-turn engine into an
    arbitrarily repeatable one. That is the direction of error this parser is
    built to refuse: the cost of failing is a card that does nothing and says
    so in the coverage report, and the cost of ignoring is a simulation that
    is quietly faster than the deck.
    """
    from ..rules.kernel.enums import Step
    from ..rules.kernel.events import EventKind
    from ..rules.kernel.query import (
        ALWAYS,
        Comparison,
        Condition,
        ConditionKind,
        NumericConstraint,
        PlayerFilter,
        PlayerScope,
        Value,
    )
    from .clauses import parse_condition_text

    match = _ONLY_RE.search(effect_text)
    if match is None:
        return _Activation(ALWAYS)

    restriction = match.group(1).strip()
    conditions: list[object] = []
    once_each_turn = False
    only_once = False
    understood = True

    def step(comparison, which, players=None, text=""):
        return Condition(
            kind=ConditionKind.IS_STEP,
            players=players,
            constraint=NumericConstraint(comparison, Value.of(int(which))),
            text=text,
        )

    def before_attackers(whose):
        # "Before attackers are declared": the declare-attackers event (sent
        # even when nobody attacks) hasn't happened yet this turn.
        return Condition(
            kind=ConditionKind.NOT,
            operands=(
                Condition(
                    kind=ConditionKind.EVENT_THIS_TURN,
                    event_kinds=(EventKind.ATTACKERS_DECLARED,),
                    players=whose,
                    text="attackers were declared this turn",
                ),
            ),
            text="before attackers are declared",
        )

    for part in re.split(r"\band only\b", restriction, flags=re.IGNORECASE):
        # Compared in lower case, but *parsed* in the case it was printed: the
        # subtype registry knows "Forest" and not "forest", so lowercasing
        # before the condition grammar ran failed every "only if you control
        # a <type>" there is.
        part = part.strip().strip(",").strip()
        lowered = part.lower()
        if not part or lowered in _TIMING_ONLY:
            continue
        if lowered == "during your upkeep":
            conditions.append(
                Condition(
                    kind=ConditionKind.IS_STEP,
                    players=PlayerFilter(PlayerScope.YOU),
                    constraint=NumericConstraint.exactly(int(Step.UPKEEP)),
                    text="only during your upkeep",
                )
            )
        elif lowered == "during your draw step":
            conditions.append(step(Comparison.EQ, Step.DRAW, PlayerFilter(PlayerScope.YOU), "only during your draw step"))
        elif lowered in ("during your turn", "on your turn"):
            conditions.append(
                Condition(
                    kind=ConditionKind.IS_YOUR_TURN, text="only during your turn"
                )
            )
        elif lowered in ("during an opponent's turn", "on an opponent's turn"):
            # Lavinia, Foil to Conspiracy: dropped before, so the ability could be
            # activated on your own turn too
            conditions.append(
                Condition(
                    kind=ConditionKind.NOT,
                    operands=(Condition(kind=ConditionKind.IS_YOUR_TURN, text="during your turn"),),
                    text="only during an opponent's turn",
                )
            )
        elif lowered == "once each turn":
            once_each_turn = True
        elif lowered == "once":
            only_once = True
        elif lowered == "as an instant":
            pass  # the default timing of an activated ability (CR 602.1)
        elif lowered in ("during your turn, before attackers are declared",
                         "during your turn before attackers are declared"):
            conditions.append(Condition(kind=ConditionKind.IS_YOUR_TURN, text="only during your turn"))
            conditions.append(before_attackers(PlayerFilter(PlayerScope.YOU)))
        elif lowered == "before attackers are declared":
            conditions.append(before_attackers(PlayerFilter(PlayerScope.ACTIVE_PLAYER)))
        elif lowered == "during combat":
            conditions.append(step(Comparison.GE, Step.BEGINNING_OF_COMBAT, text="during combat"))
            conditions.append(step(Comparison.LE, Step.END_OF_COMBAT, text="during combat"))
        elif lowered in _STEP_ONLY:
            conditions.append(step(Comparison.EQ, _STEP_ONLY[lowered], text="only " + lowered))
        elif lowered.startswith("if "):
            stream = Stream.of(part[3:])
            parsed = parse_condition_text(stream)
            if parsed is None or not stream.done:
                understood = False
            else:
                conditions.append(parsed)
        else:
            understood = False

    if not understood:
        return _Activation(
            Condition(kind=ConditionKind.UNPARSED, text="activate only " + restriction),
            once_each_turn=once_each_turn,
            understood=False,
        )
    if not conditions:
        return _Activation(ALWAYS, once_each_turn=once_each_turn, only_once=only_once)
    if len(conditions) == 1:
        return _Activation(conditions[0], once_each_turn=once_each_turn, only_once=only_once)
    return _Activation(
        Condition(
            kind=ConditionKind.AND,
            operands=tuple(conditions),
            text="activate only " + restriction,
        ),
        once_each_turn=once_each_turn,
        only_once=only_once,
    )


def _sorcery_only(text: str) -> bool:
    lower = text.lower()
    return "activate only as a sorcery" in lower or "activate this ability only any time you could cast a sorcery" in lower


def _is_mana_ability(effects) -> bool:
    """CR 605.1a: adds mana, does not target, and is not a loyalty ability.

    All three conditions, because an ability that adds mana *and* targets is
    not a mana ability and does use the stack.
    """
    adds_mana = any(
        node.kind is EffectKind.ADD_MANA
        for effect in effects
        for node in effect.walk()
    )
    targets = any(
        node.is_targeted for effect in effects for node in effect.walk()
    )
    return adds_mana and not targets


def _modal_effects(line: Line, stream: Stream, result: ParsedFace):
    """The modes of an ability whose *effect* is modal (CR 700.2).

    Distinct from a wholly modal line: "When this creature enters, choose one
    -" is a triggered ability that happens to choose a mode, so the trigger is
    read normally and this supplies the body.

    Returns ``None`` if any mode is unreadable, which fails the whole ability.
    A modal spell that offers three modes and understands two is not
    two-thirds right - it is a card that can make a choice the engine cannot
    carry out.
    """
    # The header is read, not skipped. Skipping to the dash made every
    # "choose two", "choose one or both" and "choose up to one" a "choose
    # one", and swallowed whatever else stood between the trigger and the
    # dash ("you may pay {1}. When you do, choose one").
    # "At the beginning of combat on your turn, choose one -" (Glorious Sunrise,
    # Vannifar, Glissa): the trigger reader leaves "on your turn" for the effect
    # grammar, which reads it as the condition it wraps the body in. The header
    # reader starts at "choose", so the condition is read here, the same way.
    from ..rules.kernel.query import Condition, ConditionKind

    turn = None
    mark = stream.mark()
    if stream.accept("on", "during") and stream.accept_phrase("your turn") and stream.at(","):
        stream.skip_punct(",")
        turn = Condition(kind=ConditionKind.IS_YOUR_TURN, text="during your turn")
    else:
        stream.reset(mark)
    header = _mode_header(stream, len(line.modes))
    if header is not None and line.kind is LineKind.ACTIVATED:
        # CR 602.5b: "Choose one. Activate only once each turn." The
        # restriction was already read off the effect text by
        # ``_activation_condition``, which fails the ability when it cannot.
        _activation_sentence(stream)
    if header is None or not stream.done:
        result.failures.append(
            ParseFailure(
                line.text,
                "unreadable modal header",
                consumed=stream.pos,
                remaining=stream.remaining(),
                rule="modal",
            )
        )
        return None

    children: list[Effect] = []
    for mode in line.modes:
        inner = Stream.of(mode)
        parsed = parse_effects(inner)
        if parsed is None or not inner.done:
            result.failures.append(
                ParseFailure(
                    mode,
                    "unreadable mode",
                    consumed=inner.blocked,
                    remaining=inner.unreached(),
                    rule="modal",
                )
            )
            return None
        children.append(
            Effect(EffectKind.SEQUENCE, children=tuple(parsed), text=mode)
        )

    choose = Effect(
        EffectKind.CHOOSE_MODE,
        children=tuple(children),
        text=line.text,
        **header,
    )
    if turn is not None:
        # as `_only_during` wraps an instruction after "on your turn,"
        return [Effect(EffectKind.CONDITIONAL, condition=turn, children=(choose,), text=turn.text)]
    return [choose]


def _activation_sentence(stream: Stream) -> None:
    """Consume an "Activate only ..." sentence, which compile reads itself."""
    mark = stream.mark()
    if not stream.accept("activate"):
        return
    stream.accept_phrase("this ability")
    if not stream.accept("only"):
        stream.reset(mark)
        return
    while not stream.done and stream.peek().text != ".":
        stream.next()
    stream.skip_punct(".")


def _mode_header(
    stream: Stream, modes: int, *, is_spell: bool = False
) -> dict | None:
    """How many modes the instruction asks for (CR 700.2, 700.2d).

    Returns the CHOOSE_MODE fields the header sets, or ``None`` for a header
    the engine cannot honour. Every word is accounted for: "choose one that
    hasn't been chosen this turn" is not "choose one", and a header read as
    something it does not say chooses modes the card does not allow.

    - then optionally "that hasn't been chosen [this turn]"
    - "choose one" / "choose two" / "choose three": exactly that many
    - "choose up to N": at most N, possibly none
    - "choose one or both" / "choose one or more": at least one, at most all
    - "choose any number": at most all, possibly none (Rankle's rulings)
    - then optionally "You may choose the same mode more than once." (700.2d)
    - or an upgrade: "If <condition>, [you may] choose both instead."
    """
    from ..rules.kernel.query import Value

    if not stream.accept("choose"):
        return None
    counted = _mode_count(stream, modes)
    if counted is None:
        return None
    count, fields = counted
    if stream.accept_phrase("that hasn't been chosen"):
        fields["modes_unchosen"] = 2 if stream.accept_phrase("this turn") else 1
    if count != 1 or fields:
        fields["amount"] = Value.of(count)
    if stream.at(".") and stream.peek(1).lower == "you":
        stream.next()
        if not stream.accept_phrase("you may choose the same mode more than once"):
            return None
        fields["modes_may_repeat"] = True
    elif stream.at(".") and stream.peek(1).lower == "if":
        stream.next()
        instead = _mode_upgrade(stream, modes, count, fields, is_spell=is_spell)
        if instead is None:
            return None
        fields["modes_instead"] = instead
    stream.skip_punct(".", "-", "--")
    if not fields.get("modes_may_repeat") and count > modes:
        # More modes demanded than printed, with no licence to repeat one.
        return None
    return fields


def _mode_count(stream: Stream, modes: int) -> tuple[int, dict] | None:
    """The number in a modal header, as a budget and the fields it sets."""
    fields: dict = {}
    if stream.accept_phrase("up to"):
        count = stream.accept_number()
        if count is None or count < 1:
            return None
        fields.update(modes_up_to=True)
    elif stream.accept_phrase("one or both"):
        if modes != 2:
            return None
        count = 2
        fields.update(modes_up_to=True, modes_at_least=1)
    elif stream.accept_phrase("one or more"):
        count = modes
        fields.update(modes_up_to=True, modes_at_least=1)
    elif stream.accept_phrase("any number"):
        count = modes
        fields.update(modes_up_to=True)
    elif stream.accept("both"):
        if modes != 2:
            return None
        count = 2
    else:
        count = stream.accept_number()
        if count is None or count < 1:
            return None
    return count, fields


def _mode_upgrade(
    stream: Stream, modes: int, count: int, fields: dict, *, is_spell: bool
) -> tuple | None:
    """"If <condition>, [you may] choose both instead." (CR 700.2).

    Returns ``(condition, budget, up_to, at_least)`` for the header that
    replaces the printed one when the condition holds as the modes are
    chosen - which for a spell is as it is cast, the moment "as you cast this
    spell" names. "You may choose both instead" keeps the printed count as a
    floor: the player may still choose one.

    Only conditions this grammar reads exactly are accepted. The general
    condition reader turns "you control an artifact and an enchantment"
    into "... or ...", and a mode choice widened on the wrong condition is
    a card doing something it does not allow.
    """
    from ..rules.kernel.query import Condition, ConditionKind
    from .clauses import parse_condition_text

    if not stream.accept("if"):
        return None
    if stream.accept_phrase("this spell was kicked") or stream.accept_phrase("this spell's additional cost was paid"):
        if not is_spell:
            return None
        condition = Condition(
            kind=ConditionKind.WAS_KICKED, text="this spell was kicked"
        )
    elif stream.accept_phrase("this spell was cast using teamwork"):
        if not is_spell:
            return None
        condition = Condition(kind=ConditionKind.WAS_KICKED, keyword="teamwork", text="it was cast using teamwork")  # CR 702.194b
    elif stream.at_phrase("you control a commander"):
        condition = parse_condition_text(stream)
        if condition is None:
            return None
        if stream.at_phrase("as you cast this spell"):
            if not is_spell:
                return None
            stream.accept_phrase("as you cast this spell")
    else:
        # Any other single condition the grammar reads ("you control a
        # Wizard", "you descended this turn", "an opponent has eight or more
        # cards in their graveyard"). No "and" or "or" inside it: the
        # condition reader turns "an artifact and an enchantment" into
        # either one. Checked as the modes are chosen (CR 700.2a, 601.2b).
        from .clauses import _single_condition

        start = stream.mark()
        condition = _single_condition(stream)
        if condition is None or condition.kind is ConditionKind.WAS_KICKED:
            # Not "if it was kicked" outside "this spell was kicked" above:
            # Depth Defiler asks it from a cast trigger, which isn't
            # checked in either engine.
            return None
        if condition.kind is not ConditionKind.AS_IT_WAS_CAST and any(t.lower in ("and", "or") for t in stream.tokens[start : stream.mark()]):
            return None
        if stream.at_phrase("as you cast this spell"):
            if not is_spell:
                return None
            stream.accept_phrase("as you cast this spell")
        if not stream.at(","):
            return None
    stream.skip_punct(",")
    optional = stream.accept_phrase("you may")
    if not stream.accept("choose"):
        return None
    counted = _mode_count(stream, modes)
    if counted is None or not stream.accept("instead"):
        return None
    upgraded, upgraded_fields = counted
    if fields or upgraded > modes or upgraded <= count:
        return None
    if optional:
        if upgraded_fields:
            # "you may choose any number instead" does not say whether the
            # printed one is still owed; nothing prints it.
            return None
        return (condition, upgraded, True, count)
    return (
        condition,
        upgraded,
        upgraded_fields.get("modes_up_to", False),
        upgraded_fields.get("modes_at_least", 0),
    )


def _modal(line: Line, result: ParsedFace) -> list[Ability]:
    """CR 700.2: a modal spell, whose modes are chosen on announcement."""
    stream = Stream.of(line.text)
    if line.mode_costs:
        # CR 702.172a: spree is "choose one or more modes" and the costs of
        # those; CR 702.183a: tiered is "choose one" and its cost.
        from .costs import parse_cost

        stream.next()
        header = {"mode_costs": tuple(parse_cost(cost)[0] for cost in line.mode_costs)}
        if line.text == "Spree":
            header.update(amount=Value.of(len(line.modes)), modes_up_to=True, modes_at_least=1)
    else:
        header = _mode_header(stream, len(line.modes), is_spell=True)
    if header is None or not stream.done:
        result.failures.append(
            ParseFailure(
                line.text,
                "unreadable modal header",
                consumed=stream.pos,
                remaining=stream.remaining(),
                rule="modal",
            )
        )
        return [Ability.unreadable(line.text)]
    children: list[Effect] = []
    for mode in line.modes:
        stream = Stream.of(mode)
        effects = parse_effects(stream)
        if effects is None or not stream.done:
            result.failures.append(
                ParseFailure(
                    mode,
                    "unreadable mode",
                    consumed=stream.pos,
                    remaining=stream.remaining(),
                    rule="modal",
                )
            )
            # ROADMAP "Parsed vs working": the mode is a placeholder, the
            # header and the other modes are kept; the spell is inactive
            # until the placeholder is built.
            effects = [_unread_placeholder("modal", stream.remaining() or (mode,), mode)]
        children.append(
            Effect(EffectKind.SEQUENCE, children=tuple(effects), text=mode)
        )

    return [
        _bound(
            line.text,
            Ability.spell(
                Effect(
                    EffectKind.CHOOSE_MODE,
                    children=tuple(children),
                    text=line.text,
                    **header,
                ),
                text=line.text,
            ),
            result,
            rule="modal",
        )
    ]


def _plain(line: Line, result: ParsedFace, *, is_permanent: bool) -> list[Ability]:
    additional = _additional_cost_line(line.text)
    if additional is not None:
        # CR 601.2f-h: "As an additional cost to cast this spell, sacrifice a
        # creature" is paid while the spell is cast, alongside its mana
        # cost - not carried out on resolution, where a countered spell kept
        # its creature. The engine pays ``Ability.additional_cost`` at CR
        # 601.2h and records on the spell what the payment consumed.
        if _consumes_an_object(additional.cost):
            result.pays_with_objects = True
        if any(c.kind.name == "REVEAL" for c in additional.cost.components):
            REVEALED_AS_A_COST.set(True)
        return [
            Ability(
                AbilityKind.STATIC,
                additional_cost=additional,
                functions_in=frozenset({Zone.HAND, Zone.STACK}),
                text=line.text,
            )
        ]
    alternative = _alternative_cost_line(line.text)
    if alternative is not None:
        # CR 118.9: an alternative cost is a property of the *ability*, not an
        # effect it produces, so it cannot come out of a clause. The engine
        # already gathers Ability.alternative_cost and offers the cast; the
        # only missing piece was reading the sentence.
        return [
            Ability(
                AbilityKind.STATIC,
                alternative_cost=alternative,
                functions_in=frozenset(Zone),
                text=line.text,
            )
        ]

    stream = Stream.of(line.text)
    with standing(is_permanent):
        effects = parse_effects(stream)
    if effects and not is_permanent:
        effects = _it_is_this_spell(effects)
    if effects and any(map(_flash_permission, _leaves(effects))) and _x_decides(effects):
        effects = None
    kind = AbilityKind.STATIC if is_permanent or _about_this_spell(effects) else AbilityKind.SPELL

    def build_plain(body) -> Ability:
        gate = ALWAYS
        if kind is AbilityKind.STATIC:
            gate, body = _lift_static_condition([_no_choice(effect) for effect in body])
        return Ability(
            kind,
            effects=tuple(body),
            static_condition=gate,
            is_characteristic_defining=_is_cda(body),
            # CR 604.3: a CDA functions in every zone, not just on the
            # battlefield. Tarmogoyf has to be 0/1 in a graveyard.
            functions_in=(
                frozenset(Zone)
                if _is_cda(body)
                else GRAVEYARD_ONLY
                if _from_the_graveyard(gate)
                else _playable_from(body) or _while_cast(line.text, body, is_permanent=is_permanent) or BATTLEFIELD_ONLY
            ),
            text=line.text,
        )

    return [
        _finish(line.text, stream, effects, result, rule="plain", build=build_plain)
    ]


def _about_this_spell(effects) -> bool:
    """"This spell costs {1} less to cast for each creature on the
    battlefield" (Blasphemous Act), "this spell has flash as long as you
    control a Merfolk" (Crashing Tide), "you may cast this spell as though it
    had flash if ..." (Swift Reckoning), "if this spell was kicked, it has
    split second" (Molten Disaster): static abilities of an instant or
    sorcery too (CR 113.6d, 113.6e, 604.5). Read as instructions they were
    followed as the spell resolved, which is too late to change anything."""

    def about_it(effect: Effect) -> bool:
        if effect.kind in (EffectKind.CONDITIONAL, EffectKind.SEQUENCE):
            return not effect.otherwise and _about_this_spell(effect.children)
        if effect.duration or effect.is_targeted:
            return False
        if effect.kind is EffectKind.DUMMY and effect.rule == "cast-only-restriction":
            return True  # "Cast this spell only if you control two or more Vampires."
        if effect.kind is EffectKind.PERMISSION:
            return _flash_permission(effect)
        return (
            effect.kind in (EffectKind.MODIFY_COST, EffectKind.GRANT_ABILITY)
            and effect.targets is not None
            and effect.targets.source_only
        )

    return bool(effects) and all(map(about_it, effects))


def _it_is_this_spell(effects):
    """"If this spell was kicked, it has split second" (Molten Disaster), "as
    long as ... this card is in your graveyard, it has flashback {2}{G}"
    (Viral Spawning): with no other instruction, "it" is what the condition
    is about, this card. Only for what lasts: "it gains haste until end of
    turn" is something else."""
    from dataclasses import replace as _replace

    if len(effects) != 1 or effects[0].kind is not EffectKind.CONDITIONAL or effects[0].otherwise:
        return effects
    (only,) = effects
    if not all(
        child.kind is EffectKind.GRANT_ABILITY and child.targets == ObjectFilter(remembered=True) and not child.duration
        for child in only.children
    ):
        return effects
    its_own = tuple(_replace(child, targets=ObjectFilter(source_only=True)) for child in only.children)
    return [_replace(only, children=its_own)]


def _flash_permission(effect: Effect) -> bool:
    """"You may cast this spell as though it had flash"."""
    from ..rules.cr500_turn_structure.restrictions import Act

    return (
        effect.kind is EffectKind.PERMISSION
        and bool(effect.restrictions)
        and all(
            r.act == Act.CAST_AS_THOUGH_FLASH and r.subject is not None and r.subject.source_only
            for r in effect.restrictions
        )
    )


#: Where a card may be cast from.
_CAST_FROM = frozenset(Zone) - {Zone.BATTLEFIELD, Zone.STACK}


def _while_cast(text: str, body, *, is_permanent: bool) -> frozenset[Zone]:
    """Where "this spell has ..." works: flash wherever the card may be cast
    from (CR 702.8a, 113.6e), anything else on the stack ("this spell has
    cascade as long as ...", CR 702.85a). Empty for an ability that isn't
    about this card as a spell."""
    parts = _opened(body)
    if parts and all(map(_flash_permission, parts)):
        return _CAST_FROM
    if not parts or not all(
        part.kind is EffectKind.GRANT_ABILITY and part.targets is not None and part.targets.source_only for part in parts
    ):
        return frozenset()
    granted = {word.lower() for part in parts for word in (*part.keywords, *(a.keyword or "" for a in part.granted_abilities))}
    if granted == {"flash"}:
        return _CAST_FROM
    if is_permanent and "this spell has" not in text.lower():
        return frozenset()
    return STACK_ONLY


def _leaves(effects):
    """The instructions themselves, out of every IF and AND around them."""
    for effect in effects:
        if effect.kind in (EffectKind.CONDITIONAL, EffectKind.SEQUENCE):
            yield from _leaves(effect.children)
        else:
            yield effect


def _x_decides(gate) -> bool:
    """"... if X is 3 or less" (Silver Scrutiny): X isn't chosen yet when a
    player asks whether the spell may be cast (CR 601.2b, 601.3)."""
    from ..rules.kernel.query import ValueKind

    return _names_in(gate, lambda node: getattr(node, "kind", None) is ValueKind.X)


def _where_it_says(gate):
    """The zones "if this card is in ..." names (CR 113.6b), or None."""
    if gate is None:
        return None
    if gate.kind is ConditionKind.AND:
        return next((zones for zones in map(_where_it_says, gate.operands) if zones is not None), None)
    if gate.kind is ConditionKind.CARDS_ABOVE:
        return GRAVEYARD_ONLY  # "if this card is in your graveyard with three or more creature cards above it"
    spec = gate.filter
    there = gate.kind is ConditionKind.OBJECT_COUNT and spec is not None and spec.source_only and gate.constraint == NumericConstraint.at_least(1)
    return spec.zones if there and spec.zones and spec.zones != BATTLEFIELD_ONLY else None


def _from_the_graveyard(gate) -> bool:
    """"As long as this card is in your graveyard, ..." (Anger, Wonder): the
    ability says where it functions, and that is the only place it does (CR
    113.6b)."""
    if gate.kind is ConditionKind.AND:
        return any(_from_the_graveyard(each) for each in gate.operands)
    return (
        gate.kind is ConditionKind.OBJECT_COUNT
        and gate.filter is not None
        and gate.filter.source_only
        and gate.filter.zones == GRAVEYARD_ONLY
        and gate.constraint == NumericConstraint.at_least(1)
    )


def _lift_static_condition(body):
    '''Move a whole-ability condition off the effect and onto the ability.

    "Creatures you control get +1/+1 as long as you control a Forest" parses
    to a CONDITIONAL wrapping a MODIFY_PT. That is the right shape for a
    resolving spell and the wrong one for a static ability: the layer system
    gathers continuous effects by walking SEQUENCEs and never looks inside a
    CONDITIONAL, so *both* halves were dropped and the anthem did nothing -
    while parsing cleanly, which is the worst way to be wrong.

    ``Ability.static_condition`` is the mechanism the engine already has for
    exactly this (``layers._static_condition_holds``), and it is re-checked
    every time characteristics are recomputed, which is what a continuously
    checked condition needs. So the condition is lifted and the continuous
    effects come back to the top level where the layer system can see them.

    Only for a condition wrapping continuous effects, and only with no
    "otherwise" branch: a static ability that does one thing or else another
    is not a gate, and a CONDITIONAL around a one-shot effect is not one
    either.
    '''
    from ..rules.cr600_spells_and_abilities.effects import CONTINUOUS_KINDS

    if len(body) != 1:
        return ALWAYS, body
    node = body[0]
    if node.kind is not EffectKind.CONDITIONAL or node.otherwise:
        return ALWAYS, body
    if node.condition.is_always or node.condition.is_unparsed:
        return ALWAYS, body
    parts = _opened(node.children)
    if not parts:
        return ALWAYS, body
    if len(parts) == 1 and parts[0].kind is EffectKind.CONDITIONAL:
        # "During your turn, as long as this is equipped, it has ...".
        inner, parts = _lift_static_condition(parts)
        if inner.is_always:
            return ALWAYS, body
        both = Condition(
            kind=ConditionKind.AND,
            operands=(node.condition, inner),
            text=f"{node.condition.text} and {inner.text}",
        )
        return both, parts
    standing_too = CONTINUOUS_KINDS | _STANDING_KINDS
    if not any(part.kind in standing_too for part in parts):
        return ALWAYS, body
    # "..., prevent all combat damage it would deal *and it has defender*": a replacement or prevention
    # effect is read with the ability's condition too (``replacement.ts``), and the rest only with that.
    if not all(part.kind in standing_too or part.kind in _INSTEAD_KINDS for part in parts):
        return ALWAYS, body
    return node.condition, parts


_INSTEAD_KINDS = frozenset({EffectKind.REPLACEMENT, EffectKind.PREVENT_DAMAGE})

#: More of what a static ability may say, which the engine reads off the
#: ability with its condition.
_STANDING_KINDS = frozenset(
    {EffectKind.EXTRA_LAND_DROP, EffectKind.SKIP_STEP, EffectKind.EXTRA_TRIGGER, EffectKind.EXTRA_VOTE}
)


def _no_choice(effect: Effect) -> Effect:
    """"You may play an additional land on each of your turns" as a static
    ability: the "may" is the permission itself, not a choice made as
    something resolves, and a static ability never resolves (CR 604.1)."""
    from dataclasses import replace as _replace

    if (
        effect.kind is EffectKind.OPTIONAL
        and len(effect.children) == 1
        and effect.children[0].kind in (EffectKind.EXTRA_LAND_DROP, EffectKind.PERMISSION)
    ):
        return effect.children[0]
    if effect.kind in (EffectKind.CONDITIONAL, EffectKind.SEQUENCE):
        return _replace(effect, children=tuple(map(_no_choice, effect.children)))
    return effect


def _playable_from(body) -> frozenset[Zone]:
    """The zones this card says it may be played from: the ability functions
    there (CR 113.6), and says nothing on the battlefield."""
    zones: set[Zone] = set()
    for effect in body:
        if effect.kind is not EffectKind.PERMISSION:
            return frozenset()
        for allowed in effect.restrictions:
            if allowed.subject is None or not allowed.subject.source_only:
                return frozenset()
            zones |= allowed.subject.zones
    return frozenset(zones)


def _opened(effects) -> list[Effect]:
    """The effects with every SEQUENCE opened up: "gets +5/+5 and has flying"
    is two effects under one condition. Asking the SEQUENCE itself whether it
    was continuous left the condition in place, and the bonus with it."""
    out: list[Effect] = []
    for effect in effects:
        out.extend(_opened(effect.children) if effect.kind is EffectKind.SEQUENCE else (effect,))
    return out


#: Cost components the engine records the object of (``cr601_casting``), so
#: that "the sacrificed creature's power" can be read off the spell.
_CONSUMING_COSTS = frozenset(
    {
        "SACRIFICE",
        "DISCARD",
        "DISCARD_AT_RANDOM",
        "EXILE_FROM_GRAVEYARD",
        "EXILE_FROM_HAND",
        "EXILE_FROM_LIBRARY",
        "EXILE_FROM_BATTLEFIELD",
        "REVEAL",
        "RETURN_TO_HAND",
        "TAP_OTHER",
    }
)


def _consumes_an_object(cost) -> bool:
    if cost.choices:
        # "Sacrifice a creature or pay {3}": there may be no such object.
        return False
    return any(component.kind.name in _CONSUMING_COSTS for component in cost.components)


def _mentions_x(thing, depth: int = 0) -> bool:
    """Whether a cost component anywhere asks for X.

    A cost component's amount is evaluated against the board alone when it
    is paid, so "pay X life" or "sacrifice X creatures" would be charged as
    zero. Such a line stays with the clause grammar.
    """
    from dataclasses import fields, is_dataclass

    from ..rules.kernel.query import Value, ValueKind

    if depth > 6:
        return False
    if isinstance(thing, Value) and thing.kind is ValueKind.X:
        return True
    if isinstance(thing, (tuple, list)):
        return any(_mentions_x(item, depth + 1) for item in thing)
    if is_dataclass(thing) and not isinstance(thing, type):
        return any(_mentions_x(getattr(thing, f.name), depth + 1) for f in fields(thing))
    return False


#: The verbs a cost can start with: where "sacrifice a creature or enchantment
#: or pay {2}" goes from one alternative to the next.
_NEXT_ALTERNATIVE = re.compile(
    r"(?:, or|,| or) (?=(?:sacrifice|discard|pay|reveal|behold|blight|forage|collect|exile|tap|put|return)\b)", re.I
)


def _additional_cost_line(text: str):
    """"As an additional cost to cast this spell, sacrifice a creature."

    An additional cost (CR 118.8), read with the cost grammar so it is
    charged exactly as an activated ability's cost is: mandatory, a choice
    ("sacrifice a creature or pay {3}", ``Cost.choices``, CR 601.2b), or
    optional ("you may collect evidence 6", CR 118.8b), whose keyword is what
    "if evidence was collected" asks about. ``None`` for anything else. An
    amount of X is the spell's announced X.
    """
    from ..rules.cr100_game_concepts.cr118_costs import AdditionalCost, Cost, CostKind
    from .costs import parse_cost

    stream = Stream.of(text)
    if not (
        stream.accept("as")
        and stream.accept_phrase("an additional cost to cast this spell")
    ):
        return None
    stream.skip_punct(",")
    optional = stream.accept_phrase("you may")
    words: list[str] = []
    while not stream.done:
        token = stream.next()
        if token.text in (".", ";"):
            break
        words.append(token.text)
    if not stream.done or not words:
        return None
    said = " ".join(words).replace(" ,", ",")
    parts = _NEXT_ALTERNATIVE.split(said) if re.search(r" or \w+", said) else [said]
    alternatives = []
    for part in parts:
        cost, _reason = parse_cost(part)
        if cost is None:
            # "Sacrifice any number of creatures", "choose a creature type"
            # and the like: read as an effect, the spell would do it as it
            # resolved, and be cast for free (F126).
            return None
        alternatives.append(cost)
    # "Pay X life", "discard X cards", "sacrifice X creatures": X is the
    # spell's own, announced as it is cast (CR 601.2b, 107.3a) and then
    # paid here (601.2h). Read as the cost it is; offering the X is the
    # engine's job. (It used to stay with the clause grammar, which read it
    # as an effect on resolution - F37, Toxic Deluge.)
    if any(
        component.kind in (CostKind.TAP_SELF, CostKind.UNTAP_SELF)
        or getattr(component.filter, "source_only", False)
        for cost in alternatives
        for component in cost.components
    ):
        # "{T}" or "sacrifice this" names nothing a spell on the stack can
        # pay with.
        return None
    cost = alternatives[0] if len(alternatives) == 1 else Cost(choices=tuple(alternatives))
    keyword = ""
    if optional and len(alternatives) == 1 and len(cost.components) == 1:
        keyword = _OPTIONAL_COST_KEYWORDS.get(cost.components[0].kind.name, "")
    return AdditionalCost(cost=cost, optional=optional, keyword=keyword, text="as an additional cost")


#: What a rider about an optional additional cost calls it: "if evidence was
#: collected", "if a Dragon was beheld" (CR 607.1, 701.4b, 701.59c).
_OPTIONAL_COST_KEYWORDS = {"COLLECT_EVIDENCE": "collect evidence", "BEHOLD": "behold"}


def _alternative_cost_line(text: str):
    """"You may pay {B} rather than pay this spell's mana cost."

    And its free cousin, "If you control a commander, you may cast this spell
    without paying its mana cost" - the Force cycle and the free-spell cycle,
    which between them are some of the most played cards in the format.

    Returns ``None`` for anything that is not one of these shapes, so an
    ordinary sentence falls through to the clause grammar untouched.
    """
    from ..rules.cr100_game_concepts.cr118_costs import AlternativeCost, Cost
    from .clauses import parse_condition_text
    from .costs import parse_cost

    stream = Stream.of(text)

    condition = None
    if stream.at("if"):
        stream.next()
        condition = parse_condition_text(stream)
        if condition is None:
            return None
        stream.skip_punct(",")

    if not stream.accept("you"):
        return None
    if not stream.accept("may"):
        return None

    # "you may cast this spell without paying its mana cost"
    look = stream.mark()
    if stream.accept("cast") and (
        stream.accept_phrase("this spell")
        or stream.accept("this")
        # "If this spell is the first spell you've cast this game, you may cast *it* ..." (Once Upon a Time)
        or condition is not None and text.lower().startswith("if this spell is") and stream.accept("it")
    ):
        if stream.accept_phrase("without paying its mana cost"):
            stream.skip_punct(".")
            if stream.done:
                return AlternativeCost(
                    cost=Cost(()),
                    condition=condition,
                    text="cast without paying its mana cost",
                )
        if condition is None and stream.accept_phrase("as though it had flash"):
            return _flash_for_more(stream)
        return None
    stream.reset(look)

    # "you may pay {B} ... rather than pay this spell's mana cost"
    words: list[str] = []
    while not stream.done and not stream.at_phrase("rather than pay"):
        if stream.peek().text in (".", ";"):
            return None
        words.append(stream.next().text)
    # The cost is everything before "rather than pay"; anything after it is
    # the condition, read below.
    if stream.done or not words:
        return None

    cost, _reason = parse_cost(" ".join(words))
    if cost is None:
        return None

    stream.accept_phrase("rather than pay")
    if not (
        stream.accept_phrase("this spell's mana cost")
        or stream.accept_phrase("its mana cost")
    ):
        return None
    # "... rather than pay this spell's mana cost *if there are thirteen or
    # more creatures on the battlefield*." Half the cycle puts its condition
    # after the cost rather than before it, and requiring the sentence to end
    # here failed every one of them.
    if stream.accept("if") and condition is None:
        condition = parse_condition_text(stream)
        if condition is None:
            return None

    stream.skip_punct(".")
    if not stream.done:
        return None
    return AlternativeCost(
        cost=cost, condition=condition, text="alternative cost"
    )


def _flash_for_more(stream: Stream):
    """"You may cast this spell as though it had flash *if you pay {2} more to
    cast it*" (Rout), "*by tapping three untapped creatures you control with
    flying in addition to paying its other costs*": its mana cost and that on
    top, at any time an instant could be cast (CR 601.2b, 601.2f)."""
    from ..rules.cr100_game_concepts.cr118_costs import AlternativeCost
    from .costs import parse_cost

    for before, after, verb in (
        ("if you", "more to cast it", ""),
        ("if you", "as an additional cost to cast it", ""),
        ("by", "in addition to paying its other costs", "ing"),
    ):
        look = stream.mark()
        words: list[str] = []
        if stream.accept_phrase(before):
            while not stream.done and not stream.at_phrase(after):
                words.append(stream.next().text)
        if words and stream.accept_phrase(after) and stream.accept(".") and stream.done:
            if verb:
                words[0] = {"tapping": "tap", "sacrificing": "sacrifice", "discarding": "discard"}.get(words[0].lower(), "")
            cost, _reason = parse_cost(" ".join(words))
            if cost is None:
                return None
            return AlternativeCost(cost=cost, pays_mana_cost=True, instant_speed=True, text="cast as though it had flash for more")
        stream.reset(look)
    return None


def _done_only_once(effects):
    """"You may draw that many cards. Do this only once each turn." (CR
    603.2h): the offer before it, marked; None when it follows no offer."""
    from .clauses import DO_THIS_ONCE_MARK

    at = next((i for i, effect in enumerate(effects) if effect.text == DO_THIS_ONCE_MARK), None)
    if at is None:
        said = any(node.text == DO_THIS_ONCE_MARK for effect in effects for node in effect.walk())
        return None if said else effects
    offers = [i for i in range(at) if effects[i].kind in _OFFERS]
    if not offers:
        return None
    first = offers[0]
    marked = _dc_replace(effects[first], keywords=(*effects[first].keywords, DO_THIS_ONCE_MARK))
    return tuple(marked if i == first else effect for i, effect in enumerate(effects) if i != at)


#: Instructions that are a "you may": taking them up is taking the action.
_OFFERS = frozenset({EffectKind.OPTIONAL, EffectKind.CAST_WITHOUT_PAYING})


def _has_once_each_turn(effects) -> bool:
    from .clauses import ONCE_EACH_TURN_MARK

    return any(
        node.text == ONCE_EACH_TURN_MARK
        for effect in effects
        for node in effect.walk()
    )


def _is_cda(effects) -> bool:
    """Whether the grammar marked this ability characteristic-defining.

    CDA-ness belongs to the ability (CR 604.3) but is discovered while reading
    an effect, so the clause leaves a marker on the effect's text and this is
    the one place that reads it back.
    """
    from .clauses import CDA_MARK

    return any(
        node.text.startswith(CDA_MARK)
        for effect in effects
        for node in effect.walk()
    )


def parse_inner_ability(text: str) -> Ability | None:
    """One ability written inside another card's text.

    Magic nests abilities constantly - "gains 'flying'" is the easy case, but
    "creates a 1/1 Soldier with 'Whenever this creature attacks, draw a card'",
    "gains '{T}: Add {G}'" and "you get an emblem with '...'" all embed a
    complete ability inside an effect. The grammar had no way down: it could
    read a *keyword* being granted and nothing else, which is why the single
    most common place for a parse to give up was the word "Whenever" - in the
    middle of a sentence, inside a quotation.

    Returns ``None`` rather than an unreadable ability, so the caller fails its
    own ability instead of granting something that does nothing. A creature
    that gains an ability the engine cannot run is worse than one that never
    gained it: the text says it happened.
    """
    text = text.strip()
    if text.count('"') % 2 or text[:1] == '"':
        # Its own quotation marks, not those of an ability quoted in it.
        text = text.strip('"').strip()
    text = as_outer_quotes(text)
    # "Enchanted planeswalker has "[-8]: ..."": a loyalty cost as printed in a quotation (CR 606.1).
    text = re.sub(r"^\[ ?([+−-]?) ?(\d+|X) ?\] ?:", r"\1\2:", text)
    if not text:
        return None

    scratch = ParsedFace()
    lines = split_abilities(text, is_permanent=True)
    if len(lines) != 1:
        # Two abilities behind one pair of quotes. Legal on real cards, but
        # the caller has one slot; better to fail than to grant half.
        return None

    from .clauses import an_ability_of_its_own

    with an_ability_of_its_own():
        abilities = _parse_line(lines[0], scratch, is_permanent=True)
    if len(abilities) == 1 and (abilities[0].unparsed or has_unread_placeholder(abilities[0])):
        # As ``parse_face`` does, of a kind that's built: "Spells your opponents
        # cast that target this creature cost {2} more to cast" (Jubilant Skybonder).
        named = _dummy(_dc_replace(lines[0], text=re.sub(r" (?=[.,:;])", "", lines[0].text)), is_permanent=True)
        if named is not None and working(named):
            del scratch.failures[:]
            abilities = [named]
    if scratch.failures or len(abilities) != 1:
        return None
    ability = abilities[0]
    # ``understood`` rather than a walk for UNPARSED nodes: a quoted "Ward -
    # Pay 2 life" builds a trigger whose *condition* is unread, which the walk
    # never looked at, so the grant counted as read while granting nothing.
    if not understood(ability):
        return None
    return ability


# ---------------------------------------------------------------------------
# The full-consumption gate
# ---------------------------------------------------------------------------


def _finish(
    text: str,
    stream: Stream,
    effects,
    result: ParsedFace,
    *,
    rule: str,
    build,
    approximate: str | None = None,
) -> Ability:
    """The only way an ability leaves this module.

    CR-faithful parsing is not the property being enforced here - the engine
    does that. What is enforced here is that an ability the grammar did not
    *completely* read never becomes a runnable ability. A sentence understood
    up to the word "instead" is not 90% right; it is a different card.
    """
    if effects is None or not stream.done:
        result.failures.append(
            ParseFailure(
                text,
                "not fully consumed",
                consumed=stream.blocked,
                remaining=stream.unreached(),
                rule=rule,
            )
        )
        return _outline(text, stream, rule, build, approximate=approximate)
    if _end_of_combat_names_nothing(effects):
        # "Whenever this attacks, remove a +1/+1 counter from it at end of
        # combat" (Clockwork Dragon): the delayed trigger is the first thing
        # done, so "it" has nothing remembered to carry, and the counter would
        # never come off.
        result.failures.append(ParseFailure(text, "'it' at end of combat names nothing", rule=rule))
        return _outline(text, stream, rule, build, approximate=approximate or f"unread-{rule or 'ability'}-end-of-combat-it")
    if not pile_references_ok(effects):
        # "The rest" with nothing looked at, or on only one branch of an "if
        # you don't": every word was read, and the sentences do not fit
        # together into something the engine would do as printed.
        result.failures.append(
            ParseFailure(text, "pile reference without a pile", rule=rule)
        )
        # The outline is kept as for an unread body (Chandra, Dressed to
        # Kill lost its outline once its emblem sentence read and only this
        # check failed): one placeholder for the whole body.
        return _outline(
            text, stream, rule, build,
            approximate=approximate or f"unread-{rule or 'ability'}-pile-reference",
        )
    return _bound(text, build(effects), result, rule=rule)


#: Words that name something other than what "it" could be: with one of them
#: in the text, nothing here says which of the two a pronoun is.
_NAMES_ANOTHER = re.compile(r"\b(?:that (?!would\b)|those|the copy|the (?:exiled|chosen|revealed|discarded|sacrificed|returned|milled) )", re.IGNORECASE)
#: A cost that uses some other object ("Sacrifice a creature: ...").
_USES_ANOTHER = re.compile(r"\b(?:sacrifice|exile|discard|return|reveal|tap an?|another)\b", re.IGNORECASE)


def _it_is_this(effects, body: str, cost: str | None = None):
    """"This creature gains indestructible until end of turn. Tap it." and
    "Remove two +1/+1 counters from this creature: Regenerate it.": "it" is
    the permanent the sentence or the cost before was about (CR 608.2c). The
    resolution remembers what was acted on, and an instruction that only
    describes the source leaves that alone, so the pronoun is settled here.
    Only a bare "it", with no other object named that it could be."""
    from dataclasses import replace as _replace

    if effects is None or not re.search(r"\bits?\b", body, re.IGNORECASE) or _NAMES_ANOTHER.search(body):
        return effects
    plain, this = ObjectFilter(remembered=True), ObjectFilter(source_only=True)

    def rebind(effect):
        return _replace(
            effect,
            targets=this if effect.targets == plain else effect.targets,
            children=tuple(rebind(c) for c in effect.children),
            otherwise=tuple(rebind(c) for c in effect.otherwise),
        )

    def settle(sequence, about_this: bool):
        out = []
        for effect in sequence:
            if effect.kind is EffectKind.SEQUENCE and effect.condition.is_always:
                children, about_this = settle(effect.children, about_this)
                out.append(_replace(effect, children=tuple(children)))
                continue
            if about_this:
                effect = rebind(effect)
            out.append(effect)
            about_this = effect.targets is not None and effect.targets.source_only
        return out, about_this

    return settle(effects, cost is not None and not _USES_ANOTHER.search(cost))[0]


def _that_card_was_milled(effects, body: str):
    """"Mill a card. You may play *that card* this turn.": the card milled,
    which "it" doesn't name (``ObjectFilter.this_way``). "You mill three
    cards, then this creature deals damage equal to the total mana value of
    *those cards*" (Combustible Gearhulk): likewise, in a value."""
    from dataclasses import replace as _replace

    one = re.search(r"\bmills? an? .*\bthat card\b", body, re.IGNORECASE | re.DOTALL)
    if effects is None or not (one or re.search(r"\bmills? .*\bof those cards\b", body, re.IGNORECASE | re.DOTALL)):
        return effects

    def of_the_milled(value):
        if value is None:
            return None
        spec = value.filter
        if spec is not None and spec.remembered and not spec.this_way:
            spec = _replace(spec, this_way="milled")
        return _replace(value, filter=spec, operands=tuple(of_the_milled(v) for v in value.operands))

    def milled(effect):
        spec = effect.targets
        if one and spec is not None and spec.remembered and not spec.this_way:
            spec = _replace(spec, this_way="milled")
        return _replace(
            effect, targets=spec, amount=of_the_milled(effect.amount),
            children=tuple(milled(c) for c in effect.children), otherwise=tuple(milled(c) for c in effect.otherwise),
        )

    def settle(sequence):
        out, after = [], False
        for effect in sequence:
            if after:
                effect = milled(effect)
            elif effect.children:
                effect = _replace(effect, children=tuple(settle(effect.children)))
            after = after or effect.kind is EffectKind.MILL
            out.append(effect)
        return out

    return settle(effects)


def _end_of_combat_it_is_source(effects):
    """"When this creature attacks or blocks, sacrifice it at end of combat"
    (Runaway Carriage), "remove a +1/+1 counter from it at end of combat"
    (Clockwork Dragon): when the delayed trigger is the first thing done
    and the trigger is about the source itself, "it" can only be the
    source. The delayed trigger's source is the creature that made it
    (CR 603.7e), so "it" becomes the source; otherwise
    ``_end_of_combat_names_nothing`` refuses it. Only a bare "it" (a plain
    remembered filter) is rebound."""
    from dataclasses import replace as _replace

    from ..rules.kernel.query import ObjectFilter

    first = effects[0] if effects else None
    if (
        first is None
        or first.kind is not EffectKind.DELAYED_TRIGGER
        or first.trigger is None
        or first.trigger.text != "at end of combat"
    ):
        return effects
    plain = ObjectFilter(remembered=True)

    def rebind(effect):
        targets = effect.targets
        if targets is not None and targets.remembered:
            if targets != plain:
                return None
            targets = ObjectFilter(source_only=True)
        children = tuple(rebind(c) for c in effect.children)
        otherwise = tuple(rebind(c) for c in effect.otherwise)
        if any(c is None for c in children + otherwise):
            return None
        return _replace(effect, targets=targets, children=children, otherwise=otherwise)

    bound = rebind(first)
    if bound is None:
        return effects
    return [bound, *effects[1:]]


def _end_of_combat_names_nothing(effects) -> bool:
    first = effects[0] if effects else None
    if first is None or first.kind is not EffectKind.DELAYED_TRIGGER or first.trigger is None:
        return False
    if first.trigger.text != "at end of combat":
        return False
    return any(n.targets is not None and n.targets.remembered for c in first.children for n in c.walk())


def _outline(text: str, stream: Stream, rule: str, build, *, approximate: str | None = None) -> Ability:
    """An ability whose kind, trigger and cost read but whose body didn't
    (ROADMAP "Parsed vs working"): the outline is kept, with a placeholder
    body - a DUMMY named ``unread-<rule>-<first words unread>`` (the census
    cluster), the unread words as its text and its flags as keywords. The
    failure stays recorded, so the ability is still not read (``understood``
    is False), only parsed; the engine never runs it while the placeholder
    is unbuilt. Unreadable if the outline itself can't be built."""
    from .dummies import UNREAD_PREFIX, placeholder_flags

    remaining = list(stream.unreached())
    words = [w.lower() for w in remaining if re.fullmatch(r"[A-Za-z][A-Za-z']*", w)][:3]
    key = UNREAD_PREFIX + "-".join([rule or "ability", *[w.replace("'", "") for w in words]])
    if approximate:
        # ROADMAP safeguard 4: a part read only partly (the trigger
        # condition) is a placeholder kind of its own, whatever the body.
        key = approximate
    unread = " ".join(remaining) or text
    placeholder = Effect(EffectKind.DUMMY, rule=key, text=unread, keywords=placeholder_flags(text))
    try:
        ability = build((placeholder,))
    except Exception:  # noqa: BLE001 - an outline that can't be built is unread
        return Ability.unreadable(text)
    if ability is None or ability.unparsed:
        return Ability.unreadable(text)
    return ability


def _inert_to_placeholders(ability: Ability) -> Ability:
    """An UNPARSED node inside an ability that otherwise read (an inert
    keyword expansion, a clause wrapped as unread) becomes an ``unread-inert-*``
    placeholder in its place: the ability keeps its outline and the rest of
    its body, and stays inactive until the placeholder is built. An
    unreadable ability as a whole is left as it is."""
    from dataclasses import replace

    from .dummies import UNREAD_PREFIX, body_flags, placeholder_flags, whole

    if ability.unparsed or not any(n.kind is EffectKind.UNPARSED for e in ability.effects for n in e.walk()):
        return ability

    def swap(effect: Effect) -> Effect:
        if effect.kind is EffectKind.UNPARSED:
            words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z']*", effect.text or "")][:3]
            key = UNREAD_PREFIX + "-".join(["inert", *[w.replace("'", "") for w in words]])
            return Effect(EffectKind.DUMMY, rule=key, text=effect.text, keywords=placeholder_flags(effect.text or ability.text))
        if not effect.children and not effect.otherwise:
            return effect
        return replace(
            effect,
            children=tuple(swap(c) for c in effect.children),
            otherwise=tuple(swap(c) for c in effect.otherwise),
        )

    swapped = tuple(swap(e) for e in ability.effects)
    whole_unread = ability.kind is AbilityKind.STATIC and swapped[0].kind is EffectKind.DUMMY and swapped[0].rule.startswith(UNREAD_PREFIX)
    if (ability.keyword or whole_unread) and len(swapped) == 1 and (named := whole(ability.text)) is not None:
        # "Ward - Collect evidence 4": the keyword reads, its cost is a named kind.
        # "If you would lose the game, instead ...": the outline alone says less.
        flags = body_flags(named.name, ability.text)
        swapped = (Effect(EffectKind.DUMMY, rule=named.name, text=ability.text, keywords=flags),)
    return replace(ability, effects=swapped)


#: What a static ability may hold: the kinds the engine reads off a permanent
#: or a card while the ability is there, never carried out as an instruction.
_KINDS_A_STATIC_HOLDS = frozenset(
    {
        EffectKind.SEQUENCE,
        EffectKind.CONDITIONAL,
        EffectKind.OPTIONAL,
        EffectKind.DUMMY,
        EffectKind.NOTHING,
        EffectKind.GRANT_ABILITY,
        EffectKind.REMOVE_ABILITIES,
        EffectKind.MODIFY_PT,
        EffectKind.SET_PT,
        EffectKind.SWITCH_PT,
        EffectKind.ADD_TYPE,
        EffectKind.REMOVE_TYPE,
        EffectKind.SET_COLOR,
        EffectKind.TEXT_CHANGE,
        EffectKind.GAIN_CONTROL,
        EffectKind.RESTRICTION,
        EffectKind.PERMISSION,
        EffectKind.MODIFY_COST,
        EffectKind.UNLESS_PAYS,
        EffectKind.REPLACEMENT,
        EffectKind.PREVENT_DAMAGE,
        EffectKind.EXTRA_TRIGGER,
        EffectKind.EXTRA_VOTE,
        EffectKind.EXTRA_LAND_DROP,
        EffectKind.SKIP_STEP,
        EffectKind.PLAY_FROM_ZONE,
        EffectKind.CAST_WITHOUT_PAYING,
        # "Enters tapped", "enters with counters", "enters as a copy".
        EffectKind.TAP,
        EffectKind.ADD_COUNTERS,
        EffectKind.COPY_PERMANENT,
        # "Creatures ... are goaded" (CR 701.15b): a designation they have
        # while the ability is there (engine goad.ts).
        EffectKind.GOAD,
    }
)

_AS_IT_ENTERS = re.compile(r"\bas (?:this|it|he|she|they)\b[^.,]*\benters?\b", re.IGNORECASE)


def _standing_nodes(effect: Effect):
    """``effect.walk()`` without what a prevention effect does besides, which
    happens with the damage it prevents (CR 615.5)."""
    yield effect
    if effect.kind is not EffectKind.PREVENT_DAMAGE:
        for child in (*effect.children, *effect.otherwise):
            yield from _standing_nodes(child)


def _static_that_acts(ability: Ability) -> Ability:
    """"Destroy target token" read as a static ability of its own: a bullet
    of "When this enters, choose any number ..." whose heading didn't read
    (The Ruinous Wrecking Crew). A static ability has no targets (CR 115.1)
    and carries nothing out (CR 113.3d, 604.1), except as its permanent
    enters (CR 614.1c), so nothing in the engine would ever do it. It
    becomes an ``unread-static-action`` placeholder: named, and not working.
    """
    from dataclasses import replace

    from ..rules.kernel.query import ConditionKind
    from .dummies import UNREAD_PREFIX, placeholder_flags

    if ability.kind is not AbilityKind.STATIC or ability.unparsed or ability.keyword or ability.additional_cost is not None:
        return ability
    nodes = [node for effect in ability.effects for node in effect.walk()]
    if any(node.kind is EffectKind.DUMMY for node in nodes) or _AS_IT_ENTERS.search(ability.text):
        return ability
    nodes = [node for effect in ability.effects for node in _standing_nodes(effect)]
    if ability.static_condition is not None and ability.static_condition.kind is ConditionKind.WORD_WAS_CHOSEN:
        return ability  # "\u2022 Khans - ...": an ability it has (``_anchored_line``)
    if not ability.text.startswith("•") and not any(
        node.is_targeted or node.kind not in _KINDS_A_STATIC_HOLDS for node in nodes
    ):
        return ability
    placeholder = Effect(
        EffectKind.DUMMY, rule=UNREAD_PREFIX + "static-action", text=ability.text, keywords=placeholder_flags(ability.text)
    )
    return replace(ability, effects=(placeholder,))


def _unread_cost(ability: Ability) -> bool:
    from ..rules.cr100_game_concepts.cr118_costs import CostKind

    cost = getattr(ability, "cost", None)
    return cost is not None and any(c.kind is CostKind.UNPARSED for c in cost.components)


def has_unread_placeholder(ability: Ability) -> bool:
    """Whether an ability is an outline kept around an unread body."""
    from .dummies import is_unread_placeholder

    for effect in ability.effects:
        for node in effect.walk():
            if node.kind is EffectKind.DUMMY and is_unread_placeholder(node.rule):
                return True
            if any(has_unread_placeholder(granted) for granted in node.granted_abilities
                   if isinstance(granted, Ability)):
                return True
    return False


def parsed(ability: Ability) -> bool:
    """Every part understood, placeholders included (ROADMAP: "parsed")."""
    return understood(ability, placeholders=True)


def working(ability: Ability) -> bool:
    """Parsed, and every placeholder in it built by the engine or a bonus
    (ROADMAP: "working")."""
    from .dummies import is_working

    if _unread_cost(ability) or (ability.activation_condition is not None and ability.activation_condition.is_unparsed):
        return False
    return parsed(ability) and all(
        is_working(node.rule, node.keywords, node.text)
        for effect in ability.effects
        for node in effect.walk()
        if node.kind is EffectKind.DUMMY
    )


def _it_in_a_static(effects):
    """"Enchanted creature gets +1/+1 ... *It's* a Dragon" (Draconic Destiny),
    "Enchanted creature can't attack. *It* loses all abilities" (Heliod's
    Punishment): a static ability resolves nothing, so nothing is remembered;
    "it" is what the sentence before was about."""
    from dataclasses import replace

    it = ObjectFilter(remembered=True)
    about = None

    def visit(effect: Effect) -> Effect:
        nonlocal about
        if effect.targets == it and about is not None:
            effect = replace(effect, targets=about)
        elif effect.targets is not None and not effect.targets.remembered:
            about = effect.targets
        if effect.kind is EffectKind.CONDITIONAL and about is None and effect.condition is not None:
            # "As long as this creature has an ice counter on it, prevent all combat damage *it* would deal"
            asked = effect.condition.filter
            about = asked if asked is not None and asked.source_only else None
        if effect.kind is EffectKind.PREVENT_DAMAGE:
            if effect.damage_source == it and about is not None:
                effect = replace(effect, damage_source=about)
            return effect  # "on that creature": the one that would be dealt it (CR 615.5)
        kids = tuple(visit(child) for child in effect.children)
        return replace(effect, children=kids) if any(a is not b for a, b in zip(kids, effect.children)) else effect

    return tuple(visit(effect) for effect in effects)


def _share_targets(effects):
    """Mark the verbs that share one word "target" (CR 115.3, 601.2c).

    "Target creature gets +2/+0 and gains first strike" is read as two
    instructions, and the clause readers build both around the *same*
    filter object - one noun phrase, read once. Each targeted instruction
    held a target of its own, so the spell asked for two choices and could
    pump one creature and give first strike to another. The second of such
    a pair is marked ``same_target``: it holds no target and acts on the
    one chosen for the first.

    Only the targeted instruction just before counts, in the order the
    targets are chosen (``targeted_nodes``), because that is the choice the
    resolver has just handed out. A filter shared with an earlier target
    across a different one is not something the engine can line up, and
    ``None`` refuses the ability.
    """
    from dataclasses import replace

    slots: list = []  # the filter of every target slot so far, in order
    refused = False

    def visit(node):
        nonlocal refused
        if node.kind is EffectKind.CHOOSE_MODE and node.children:
            # Each mode's targets follow those before the modal instruction
            # (CR 700.2c); no mode's verbs share another mode's target.
            before = list(slots)
            modes = []
            for mode in node.children:
                slots[:] = before
                modes.append(visit(mode))
            slots[:] = before + [object()]
            return replace(node, children=tuple(modes))
        if node.is_targeted and not node.same_target:
            spec = node.targets
            if spec is not None and slots and slots[-1] is spec:
                node = replace(node, same_target=True)
            else:
                if spec is not None and any(earlier is spec for earlier in slots):
                    refused = True
                slots.append(spec if spec is not None else object())
        children = tuple(visit(child) for child in node.children)
        otherwise = tuple(visit(child) for child in node.otherwise)
        if any(a is not b for a, b in zip(children + otherwise, node.children + node.otherwise)):
            node = replace(node, children=children, otherwise=otherwise)
        return node

    shared = tuple(visit(effect) for effect in effects)
    return None if refused else shared


def _refers_back(node) -> bool:
    """Whether an instruction names an object by what the resolution
    remembers: "it", "those creatures", "that creature's power"."""

    def value_refers(value) -> bool:
        if value is None:
            return False
        spec = getattr(value, "filter", None)
        if spec is not None and spec.remembered:
            return True
        return any(value_refers(op) for op in getattr(value, "operands", ()))

    return bool(
        (node.targets is not None and node.targets.remembered)
        or (node.damage_source is not None and node.damage_source.remembered)
        or value_refers(node.amount)
        or value_refers(node.amount2)
    )


def _other_than_earlier_targets(effects):
    """"Target creature gets +2/+2. Another target creature gets -2/-2":
    after a target, "other" means other than *that target* (CR 115.3 lets
    one object be chosen for each instance of the word "target" unless the
    card says otherwise). The parser's filter says "other than this
    object's source", which on a spell excludes nothing - the same creature
    could be chosen twice - and on a permanent's ability excludes the wrong
    object. Such a target is rewritten to one that must differ from every
    earlier target of the ability (``Effect.distinct_from_earlier_targets``,
    enforced as targets are chosen, CR 601.2c) and no longer excludes the
    source. With no earlier target ("exile up to one other target
    creature") the word means the source and is left alone.

    Returns the rewritten effects, the effects unchanged, or ``None`` to
    refuse. Refused, as before, where the engine cannot say which earlier
    targets are meant:

    * inside a modal ability - which earlier targets exist depends on the
      modes chosen ("choose one" leaves only the mode's own);
    * under a condition - "if this spell was kicked, ... another target
      creature" is a target only a kicked spell has (CR 601.2c), and the
      engine asks for every target whether or not the condition holds.

    A verb sharing the target of the one before it (``same_target``) is not
    a new target; it is rewritten along with the one whose choice it shares.
    A player chosen as the target is not an object "other" could be
    distinct from.
    """
    from dataclasses import replace

    if not any(
        node.kind is EffectKind.CHOOSE_MODE and "as it resolves" not in node.keywords
        or node.kind is EffectKind.CONDITIONAL
        # "This ability costs {2} less to activate if it targets ...": nothing is chosen there.
        and any(child.rule != "activation-cost-change" for child in node.children)
        for effect in effects
        for node in effect.walk()
    ):
        guarded = False
    else:
        guarded = True

    seen = 0
    rewritten: dict[int, object] = {}
    refused = False
    distinct_so_far = False

    def visit(node):
        nonlocal seen, refused, distinct_so_far
        if distinct_so_far and _refers_back(node) and node.text != TAP_OR_UNTAP_IT:
            # "... up to one other target creature gets +1/+1. Those
            # creatures gain vigilance": the resolution remembers only what
            # the last instruction acted on, and "those creatures" means
            # every target. A singular "it" and a plural "those" read the
            # same here, so neither is read.
            refused = True
        if node.is_targeted and node.targets is not None and not node.targets_a_player:
            spec = node.targets
            if node.same_target:
                if id(spec) in rewritten:
                    node = replace(node, targets=rewritten[id(spec)])
            else:
                if spec.other_than_source and seen:
                    if guarded:
                        refused = True
                    else:
                        new = replace(spec, other_than_source=False)
                        rewritten[id(spec)] = new
                        node = replace(
                            node, targets=new, distinct_from_earlier_targets=True
                        )
                        distinct_so_far = True
                seen += 1
        if node.kind is EffectKind.CHOOSE_MODE and _chooses_one(node):
            # Only one of them happens, so no other one's target is earlier.
            earlier, children = seen, []
            for child in node.children:
                seen = earlier
                children.append(visit(child))
            children, seen = tuple(children), earlier + 1
        else:
            children = tuple(visit(child) for child in node.children)
        otherwise = tuple(visit(child) for child in node.otherwise)
        if any(a is not b for a, b in zip(children + otherwise, node.children + node.otherwise)):
            node = replace(node, children=children, otherwise=otherwise)
        return node

    out = tuple(visit(effect) for effect in effects)
    return None if refused else out


def _chooses_one(node) -> bool:
    """"Choose one -": exactly one of the modes."""
    return node.amount.is_constant and node.amount.constant in (0, 1) and not node.modes_may_repeat and not node.modes_instead


def _actor_behind_a_condition(effects) -> bool:
    """"Put a +1/+1 counter on target creature you control if it's
    legendary. Then it fights target creature an opponent controls": the
    fighter (or dealer) is what the resolution remembers, and the only
    instruction that would have it remembered sits under a condition. When
    the condition fails nothing is remembered, and the fight the card
    promises regardless would not happen. Refused rather than read so.
    """

    def visit(siblings) -> bool:
        gated = False
        for node in siblings:
            dealer = node.damage_source
            if (
                gated
                and node.kind in (EffectKind.FIGHT, EffectKind.DAMAGE)
                and dealer is not None
                and dealer.remembered
            ):
                return True
            if visit(node.children) or visit(node.otherwise):
                return True
            if node.kind is EffectKind.CONDITIONAL and not node.condition.is_always:
                gated = True
            elif node.is_targeted and node.kind is not EffectKind.SEQUENCE:
                # A target of its own, acted on whatever the condition did,
                # is what the next "it" names.
                gated = False
        return False

    return visit(effects)


def _about_linked_cards(condition: Condition | None) -> bool:
    return condition is not None and (
        (condition.filter is not None and condition.filter.linked_to_source)
        or any(_about_linked_cards(operand) for operand in condition.operands)
    )


def _the_cards_exiled_with_this(ability: Ability) -> Ability:
    """After "if there are cards exiled with this enchantment", "them" and
    "those cards" are those cards (Valakut Exploration, Colfenor's Urn); the
    "it" that is sacrificed or transformed is the permanent they are exiled
    with (Profane Procession), whatever was exiled just before."""
    from dataclasses import replace

    def said(effect: Effect) -> Effect:
        targets = effect.targets
        if targets is not None and targets.remembered and not targets.this_way:
            if effect.kind in (EffectKind.SACRIFICE, EffectKind.TRANSFORM):
                effect = replace(effect, targets=ObjectFilter(source_only=True))
            elif effect.kind in (
                EffectKind.MOVE_ZONE, EffectKind.PUT_ONTO_BATTLEFIELD, EffectKind.RETURN_TO_HAND,
                EffectKind.CAST_WITHOUT_PAYING,
            ):
                effect = replace(
                    effect, targets=ObjectFilter(linked_to_source=True, zones=frozenset({Zone.EXILE}))
                )
        if effect.children or effect.otherwise:
            effect = replace(
                effect,
                children=tuple(said(child) for child in effect.children),
                otherwise=tuple(said(child) for child in effect.otherwise),
            )
        return effect

    def visit(effect: Effect) -> Effect:
        if effect.kind is EffectKind.CONDITIONAL and _about_linked_cards(effect.condition):
            return replace(effect, children=tuple(said(child) for child in effect.children))
        if effect.children:
            return replace(effect, children=tuple(visit(child) for child in effect.children))
        return effect

    whole = ability.trigger is not None and _about_linked_cards(ability.trigger.intervening_if)
    effects = tuple((said if whole else visit)(effect) for effect in ability.effects)
    return ability if effects == ability.effects else replace(ability, effects=effects)


def _bound(text: str, ability: Ability, result: ParsedFace, *, rule: str) -> Ability:
    """The ability with its references settled: "its power" and "that
    card's mana value" to the object they mean (``object_referents``), "that
    player" and "its controller" to the player (``referents``) - or
    unreadable if the text does not say."""
    from .object_referents import settle_referents
    from .referents import Unbound, bind_ability

    shared = _share_targets(ability.effects)
    if shared is None:
        result.failures.append(
            ParseFailure(text, "one target shared across another", rule=rule)
        )
        return Ability.unreadable(text)
    from dataclasses import replace

    if ability.kind is AbilityKind.STATIC:
        shared = _it_in_a_static(shared)
    if any(a is not b for a, b in zip(shared, ability.effects)):
        ability = replace(ability, effects=shared)
    distinct = _other_than_earlier_targets(ability.effects)
    if distinct is not None and any(a is not b for a, b in zip(distinct, ability.effects)):
        ability = replace(ability, effects=distinct)
    if distinct is None:
        result.failures.append(
            ParseFailure(text, "'other target' after another target", rule=rule)
        )
        return Ability.unreadable(text)
    ability = _the_cards_exiled_with_this(ability)
    settled = settle_referents(ability, spell_paid=result.pays_with_objects)
    if settled is None:
        # "Its power" with no object the engine can read it off - the target
        # of the very instruction being carried out, or an object a delayed
        # ability no longer remembers. Answered off the source instead, it
        # would be a different card.
        result.failures.append(
            ParseFailure(text, "characteristic of an object it cannot name", rule=rule)
        )
        return Ability.unreadable(text)
    if not _coins_are_flipped_first(settled.effects):
        result.failures.append(ParseFailure(text, "a coin flip's result with no flip before it", rule=rule))
        return Ability.unreadable(text)
    if _YOU_WIN.search(text) and "clash" not in text.lower():
        result.failures.append(ParseFailure(text, "a clash's result with no clash", rule=rule))
        return Ability.unreadable(text)
    if not _dice_are_rolled_first(settled.effects, text):
        result.failures.append(ParseFailure(text, "a die roll's result with no one roll before it", rule=rule))
        return Ability.unreadable(text)
    if ability.kind is not AbilityKind.SPELL and _hits_all_but_its_dealer(settled.effects):
        result.failures.append(ParseFailure(text, "'each other' than the creature dealing the damage", rule=rule))
        return Ability.unreadable(text)
    if _actor_behind_a_condition(settled.effects):
        result.failures.append(
            ParseFailure(text, "the one who acts was named under a condition", rule=rule)
        )
        return Ability.unreadable(text)
    try:
        bound = bind_ability(settled)
    except Unbound as reason:
        result.failures.append(ParseFailure(text, str(reason), rule=rule))
        return Ability.unreadable(text)
    from .clauses import _targets_nothing, targets_said
    from .tokens import Stream

    if _targets_nothing(bound.effects) and targets_said(Stream.of(text).tokens):
        # Read with nothing chosen, it would apply to all or to the wrong ones (F206).
        result.failures.append(ParseFailure(text, "a target the reading lost", rule=rule))
        return Ability.unreadable(text)
    # "Can't attack you unless their controller pays {2}" is charged as
    # attackers are declared (CR 508.1h), and only in the shapes the combat
    # step can charge. Any other is refused, not read and never charged.
    from ..rules.cr500_turn_structure.combat_costs import tax_refusal

    refusal = tax_refusal(bound)
    if refusal is not None:
        result.failures.append(ParseFailure(text, refusal, rule=rule))
        return Ability.unreadable(text)
    from ..rules.kernel.events import EventKind

    from .entering_with import not_folded

    if any(node.kind is EffectKind.ADD_COUNTERS and AS_IT_ENTERS in node.keywords for e in bound.effects for node in not_folded(e)) and not (
        bound.trigger is not None and bound.trigger.event_kinds == {EventKind.CAST_SPELL} and not bound.trigger.alternatives
    ):
        result.failures.append(ParseFailure(text, "what enters with counters is no spell just cast", rule=rule))
        return Ability.unreadable(text)
    if any(
        node.kind is EffectKind.PLAY_FROM_ZONE and node.duration  # lasting, not one moment
        for effect in bound.effects for node in effect.walk()
    ):
        # "Until end of turn, you may play ..." is a permission for a time, not
        # something played as this resolves (Xanathar, Guild Kingpin).
        result.failures.append(ParseFailure(text, "a permission for a time read as playing it now", rule=rule))
        return Ability.unreadable(text)
    if _copy_retarget_not_carried(bound):
        result.failures.append(
            ParseFailure(text, "a copy's 'choose new targets' is not carried onto the copy", rule=rule)
        )
        return Ability.unreadable(text)
    return bound


def _hits_all_but_its_dealer(effects) -> bool:
    """"Target creature deals damage ... to each *other* creature": other than
    that creature, which only a spell's "other" says (``withOthers`` in the engine)."""
    return any(
        node.kind is EffectKind.SEQUENCE and node.children and node.children[0].kind is EffectKind.DESIGNATE
        and any(
            n.kind is EffectKind.DAMAGE and not n.is_targeted and n.damage_source is not None and n.damage_source.remembered
            and n.targets is not None and n.targets.other_than_source
            for child in node.children[1:] for n in child.walk()
        )
        for effect in effects for node in effect.walk()
    )


_COIN_VALUES = frozenset(
    {ValueKind.COIN_FLIPS_WON, ValueKind.COIN_FLIPS_LOST, ValueKind.COINS_HEADS, ValueKind.COINS_TAILS}
)
#: What is done later, or once for each of several things: a flip made there
#: isn't "the flip" the next instruction asks about.
_OWN_FLIPS = frozenset({EffectKind.REPEAT, EffectKind.DELAYED_TRIGGER, EffectKind.REFLEXIVE_TRIGGER})


#: "If you win, ..." - a clash (CR 701.30d): "you win the flip" names its flip.
_YOU_WIN = re.compile(r"\bif you w[io]n,", re.I)


def _coins_are_flipped_first(effects) -> bool:
    """Whether every "if you win the flip" and "for each flip you win" comes
    after the flip it asks about, in the same resolution (CR 608.2c, 705.2).
    "Flip a coin at end of combat. If you lose the flip, ..." flips it in
    another ability, and "for each blocking creature, flip a coin. If you win
    the flip, ..." has no one flip to ask about."""
    from .clauses import ONE_FLIP

    def of_one(questions, flip) -> bool:
        return ONE_FLIP not in questions or (not flip.until_loss and flip.amount == Value.of(1))

    return _asked_after(effects, _COIN_VALUES, EffectKind.FLIP_COIN, of_one)


def _dice_are_rolled_first(effects, text: str) -> bool:
    """The same for "the result" of a die roll (CR 706.4), which is one
    number: of several dice only "the total of those results" is. A "when you
    do" keeps it (CR 603.12)."""

    def one_number(_questions, roll) -> bool:
        kept = roll.amount.constant - roll.dice_ignore_lowest if roll.amount.is_constant else 2
        return kept == 1 or "total of those results" in text

    return _asked_after(
        effects, frozenset({ValueKind.DIE_ROLL_RESULT}), EffectKind.ROLL_DICE, one_number, keeps=EffectKind.REFLEXIVE_TRIGGER
    )


def _asked_after(effects, values: frozenset, made_by: EffectKind, fits, *, keeps: EffectKind | None = None) -> bool:
    """Whether every question about ``values`` in the instructions has a
    ``made_by`` before it, in the same resolution, that ``fits`` it."""
    from dataclasses import fields, is_dataclass

    def asked(node) -> set[str]:
        """The questions in an effect's own fields: their texts."""
        if isinstance(node, (tuple, list, frozenset)):
            return set().union(*(asked(n) for n in node)) if node else set()
        if isinstance(node, (Effect, Ability)) or not is_dataclass(node):
            return set()
        if getattr(node, "kind", None) in values and isinstance(node, Value):
            return {""}
        found = set().union(*(asked(getattr(node, f.name)) for f in fields(node)))
        return {getattr(node, "text", "")} if found and hasattr(node, "constraint") and hasattr(node, "operands") else found

    ok = True

    def follow(run, made):
        nonlocal ok
        for effect in run:
            questions = set().union(*(asked(getattr(effect, f.name)) for f in fields(effect)))
            if questions and (made is None or not fits(questions, made)):
                ok = False
            if effect.kind is made_by:
                made = effect
            later = effect.kind in _OWN_FLIPS and effect.kind not in (EffectKind.REPEAT, keeps)
            inside = follow(effect.otherwise, follow(effect.children, None if later else made))
            if effect.kind not in _OWN_FLIPS:
                made = inside
        return made

    follow(effects, None)
    return ok


def _copy_retarget_not_carried(ability: Ability) -> bool:
    """Whether a spell is copied and its "you may choose new targets for the
    copy" was read as a later, separate change of targets.

    CR 707.10c: the new targets are chosen as the copy is created, and the
    engine's copy keeps the original's targets unless the COPY_SPELL carries
    MAY_CHOOSE_NEW_TARGETS. The copy clause carries the rider when it follows
    the copy directly; when another instruction sits between ("Copy target
    spell, then return it to its owner's hand. You may choose new targets for
    the copy."), the rider became a CHANGE_TARGETS on the remembered copy,
    which the engine no longer honours - the copy would keep its targets.
    """
    copies = changes = False
    for effect in ability.effects:
        for node in effect.walk():
            if node.kind is EffectKind.CHANGE_TARGETS and node.text == _THE_COPIES:
                return True  # the copies it is about weren't found
            if node.kind is EffectKind.COPY_SPELL and "may choose new targets" not in node.keywords:
                copies = True
            if node.kind is EffectKind.CHANGE_TARGETS and node.targets is not None and (
                node.targets.remembered
            ):
                changes = True
    return copies and changes




# ---------------------------------------------------------------------------
# The engine's AbilityProvider
# ---------------------------------------------------------------------------


class OracleAbilities:
    """Supplies abilities to the engine by parsing oracle text.

    Cached by ``(oracle_id, face_index)`` because the engine asks for the same
    card's abilities constantly - once per layer recomputation per object - and
    parsing is far too slow to do on that path.

    ``verdicts`` lets a person overrule the parser. A card someone has marked
    inert is served as unreadable, exactly as if the grammar had failed on it.
    That is the whole value of the review workflow: without this, marking a
    card wrong would change what the UI displays and nothing about what the
    simulation actually does.
    """

    def __init__(self, verdicts=None, store=None) -> None:
        self._cache: dict[tuple[str, int], tuple[Ability, ...]] = {}
        self.failures: list[ParseFailure] = []
        self.verdicts = verdicts
        #: Cards served inert because a person said so, for the run report.
        self.suppressed: set[str] = set()
        #: The parse computed ahead of time (``parser.store``), opened on first
        #: use. A stale store answers nothing and every card is parsed live.
        self._store = store
        self._store_opened = store is not None
        #: Faces served from the store and parsed live, for the curious.
        self.served_from_store = 0
        self.parsed_live = 0

    def abilities_for(self, card, face_index: int) -> tuple[Ability, ...]:
        key = (getattr(card, "oracle_id", "") or getattr(card, "name", ""), face_index)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        name = getattr(card, "name", "")
        if self.verdicts is not None and self.verdicts.is_suppressed(name):
            self.suppressed.add(name)
            self._cache[key] = ()
            return ()

        stored = self._stored(card, face_index)
        if stored is not None:
            abilities, failures = stored
            self.served_from_store += 1
            self.failures.extend(failures)
            self._cache[key] = abilities
            return abilities

        parsed = parse_face(card, face_index)
        self.parsed_live += 1
        self.failures.extend(parsed.failures)
        self._cache[key] = parsed.abilities
        return parsed.abilities

    def _stored(self, card, face_index: int):
        from . import store as parse_store

        if not self._store_opened:
            self._store_opened = True
            if parse_store.enabled():
                try:
                    from ..data.db import CardDatabase

                    self._store = parse_store.ParseStore.open(CardDatabase())
                except Exception:  # noqa: BLE001 - no store is the old behaviour
                    self._store = None
        if self._store is None:
            return None
        try:
            return self._store.get(card, face_index)
        except Exception:  # noqa: BLE001 - a damaged entry is parsed live
            return None

    def clear(self) -> None:
        self._cache.clear()
        self.failures.clear()
        self.suppressed.clear()


#: Zones a static ability functions in by default (CR 604.3).
DEFAULT_STATIC_ZONES = frozenset({Zone.BATTLEFIELD})
