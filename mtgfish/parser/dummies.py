"""Dummy abilities: shapes the parser recognises but the engine can't do yet.

An ability the grammar can't read is unread, and the coverage numbers say
so. Some of those are not grammar gaps at all: the words are plain, and what
is missing is the engine's ability to do what they say ("untap during each
other player's untap step", "begin the game with it on the battlefield").
For those the parser emits a ``DUMMY`` effect naming the shape, so the card
reports "recognised, not implemented yet" instead of "unread", and the shape
goes on the rules session's backlog with how much play it would unlock
(``python -m mtgfish.tools.dummy_report``).

A dummy is a label, not a behaviour: the ability does nothing in a game,
exactly as an unread one does. Two forms:

- **whole**: the entire ability is the shape. It becomes a static ability
  whose only effect is the dummy (an activated or triggered one loses its
  cost and trigger too - it couldn't do anything anyway).
- **rider**: the shape is the ability's last sentence(s), after a part the
  grammar reads ("{T}: Add one mana ... When that mana is spent to cast ...,
  scry 1"). The readable part is kept and the dummy is appended to it, so
  Path of Ancestry still taps for mana.

Each pattern is matched against the whole (normalised) ability text or its
final sentences, case-insensitively, and only for abilities the grammar did
not read, so no reading that works today can change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Dummy:
    name: str
    #: What the engine would have to do; the rules session's backlog line.
    needs: str
    #: Comprehensive Rules section, where one applies.
    rule: str
    whole: tuple[str, ...] = ()
    rider: tuple[str, ...] = ()
    #: Emitted by a grammar rule rather than matched by a pattern (the words
    #: are read, with their amounts, and only the engine side is missing).
    grammar: bool = False
    #: Names a class of effect the rules define (a restriction, a replacement
    #: effect) rather than one instruction. A reader that can say more about the
    #: words goes first; ``whole(..., broad=False)`` leaves these out.
    broad: bool = False


#: Costs before a colon, so an activated ability's effect can be matched.
_COST = r"(?:[^.:\"]+: )?"

DUMMIES: tuple[Dummy, ...] = (
    Dummy(
        "activation-cost-change",
        "an ability that costs less (or more) to activate, per something counted (the channel lands)",
        "601.2f",
        grammar=True,
    ),
    Dummy(
        "untap-during-others-untap-step",
        "untap permanents during each other player's untap step (Seedborn Muse)",
        "502.3",
        whole=(
            _COST + r"untap (?:all|each) (?:[a-z ]+ )?(?:permanents|artifacts|creatures|lands) you control"
            r" during each other player's untap step\.",
            r"untap this (?:artifact|creature|permanent) during each other player's untap step\.",
        ),
    ),
    Dummy(
        "prepared",
        "the prepared designation: \"this enters prepared\" / \"this becomes prepared\" marks the"
        " permanent so its prepared ability (the card's other face) can be used",
        "",
        whole=(
            r"this (?:creature )?enters prepared\.",
            r"this (?:creature )?becomes prepared\.",
        ),
    ),
    Dummy(
        "can-be-your-commander",
        "deck construction only: this card may be chosen as a commander (nothing to do during play)",
        "903.3",
        whole=(r"this (?:card )?can be your commander\.",),
    ),
    Dummy(
        "attack-only-if-defender-controls",
        "this can't attack unless the defending player controls a permanent of the named kind"
        " (an attack restriction with a condition on the defending player)",
        "508.1",
        whole=(
            r"this (?:creature )?can't attack unless defending player controls an? [a-z]+\.",
        ),
    ),
    Dummy(
        "self-exile-instead-of-graveyard",
        "if this would be put into a graveyard from anywhere, exile it instead (a replacement on the"
        " card itself)",
        "614.1a",
        whole=(r"if this (?:card |creature |permanent |aura |artifact |enchantment )?would be put into a graveyard from anywhere,"
               r" exile it instead\.",),
    ),
    Dummy(
        "max-one-blocker",
        "this can't be blocked by more than one creature (a limit on the number of blockers)",
        "509.1b",
        whole=(r"this (?:creature )?can't be blocked by more than one creature\.",),
    ),
    Dummy(
        "must-be-blocked-if-able",
        "this must be blocked if able (a blocking requirement: at least one creature blocks it)",
        "509.1c",
        whole=(r"this (?:creature )?must be blocked if able\.",),
    ),
    Dummy(
        "cast-only-during-declare-attackers",
        "a timing restriction: this spell can be cast only during the declare attackers step",
        "307.5",
        whole=(r"cast this (?:spell )?only during the declare attackers step\.",),
    ),
    # -- Families from prototypes/bricks/reports/families.txt (11 Dec) --------
    Dummy(
        "becomes-creature-until-end-of-turn",
        "animation (Mutavault, Celestial Colonnade, Raging Ravine): until end of turn this becomes a"
        " creature with the stated power/toughness, colours, creature types and keywords, and keeps"
        " its other types (\"it's still a land\")",
        "613.1d",
        whole=(
            _COST + r"until end of turn, this(?: land| artifact| enchantment| vehicle| permanent)?"
            r" becomes an? (?![^.]*\bcopy\b)[^.]*creature[^.]*\.(?: it's still an? [a-z]+\.)?",
            _COST + r"this(?: land| artifact| enchantment| vehicle| permanent)?"
            r" becomes an? (?![^.]*\bcopy\b)[^.]*creature[^.]* until end of turn\.(?: it's still an? [a-z]+\.)?",
        ),
    ),
    Dummy(
        "cast-only-restriction",
        "a restriction on when or how this spell may be cast (\"cast this only during combat on your"
        " turn\", \"... only if ...\", \"... only before blockers are declared\"): the cast is legal only"
        " then",
        "601.3",
        whole=(r"cast this(?: spell)? only (?!during the declare attackers step\.)[^.]+\.",),
    ),
    Dummy(
        "deck-construction-only",
        "a deck-construction or draft rule (\"a deck can have any number of cards named this\", draft"
        " instructions): nothing to do during play",
        "100.2a",
        whole=(
            r"a deck can have any number of cards named [^.]+\.",
            r"a deck can have up to [a-z]+ cards named [^.]+\.",
            # Rulebreaker (CR 903.5): a Commander deck-construction rule
            r"a deck with this commander (?:can have|has) [^.]+\.",
            r"(?:draft|reveal) this(?: card)? (?:face up|as you draft)[^.]*\.",
            r"as you draft [^.]+\.",
            r"remove this(?: card)? from your deck before playing if you're not playing for ante\.",
        ),
    ),
    Dummy(
        "anchor-word-ability",
        "an ability preceded by an anchor word (\"• Khans - ...\" after \"As this enters, choose"
        " Khans or Dragons\"): the permanent has the rest of the line as an ability only if that word"
        " was chosen as it entered; the as-enters-choose choice has to be kept on the permanent for"
        " this to ask",
        "607.2m",
        grammar=True,
    ),
    Dummy(
        "as-enters-choose",
        "as this enters, its controller makes the stated choice (a colour, a creature type, a card"
        " name, an opponent, a number, a basic land type...) and the permanent remembers it for its"
        " other abilities",
        "614.12",
        whole=(r"as this(?: [a-z]+)? enters(?: the battlefield)?, choose [^.]+\.",),
    ),
    Dummy(
        "choose-discard-from-hand",
        "after a player's hand is revealed, the ability's controller chooses a card from it matching"
        " the filter (targets) and that player discards it (Duress, Thoughtseize); DISCARD has no"
        " chooser or filter today",
        "701.9b",
        grammar=True,
    ),
    Dummy(
        "exchange-control",
        "exchange control of the two named permanents (both must be legal, or nothing happens)",
        "701.12",
        whole=(
            _COST + r"exchange control of [^.]+\.",
            r"those players exchange control of [^.\"]+\.",
        ),
    ),
    Dummy(
        "next-time-this-turn",
        "a one-shot replacement or prevention for the next matching event this turn (\"the next time"
        " a source of your choice would deal damage to you this turn, prevent that damage\")",
        "615.7",
        whole=(_COST + r"the next time [^.]+ this turn, [^.]+\.(?: [^.]+\.)?",),
    ),
    Dummy(
        "lure",
        "a blocking requirement: every creature able to block the named creature does so",
        "509.1c",
        whole=(
            r"all creatures able to block (?:this(?: creature)?|it|enchanted creature|equipped creature)"
            r"(?: this turn)? do so\.",
        ),
    ),
    Dummy(
        "vote",
        "a vote: starting with the controller and going in turn order, each player votes for one of"
        " the named options; the outcome follows the votes as the card says",
        "701.38",
        whole=(r"(?:will of the council|council's dilemma) — starting with you, each player votes for [^.]+\.(?: [^.]+\.)*",
               r"starting with you, each player votes for [^.]+\.(?: [^.]+\.)*"),
    ),
    Dummy(
        "empower",
        "Alchemy: empower the named planeswalker N (put N loyalty-boosting perpetual counters on it"
        " wherever it is)",
        "",
        whole=(_COST + r"empower [a-z]+ (?:\d+|x)\.",),
    ),
    Dummy(
        "doesnt-untap-next-untap-step",
        "the targets (targets) don't untap during their controller's next untap step only: a"
        " one-turn freeze ending after that player's next untap step",
        "502.3",
        grammar=True,
    ),
    Dummy(
        "may-choose-not-to-untap",
        "its controller may choose not to untap this during their untap step (the untap step asks"
        " instead of untapping it; the card's \"for as long as this remains tapped\" abilities rely"
        " on it)",
        "502.3",
        whole=(
            r"you may choose not to untap (?:this|it)(?: [a-z]+)? during your untap step\.",
        ),
    ),
    Dummy(
        "begin-game-on-battlefield",
        "a card in the opening hand may start the game on the battlefield (the Leylines)",
        "103.6",
        whole=(
            r"if this card is in your opening hand, you may begin the game with it on the battlefield\.",
            r"if this card is in your opening hand and you're not the starting player, you may begin the"
            r" game with (?:it|this) on the battlefield with a luck counter on it\. if you do, exile a card"
            r" from your hand\.",
        ),
    ),
    Dummy(
        "next-spell-rider",
        "a rider on the next spell cast this turn (can't be countered, gains a keyword)",
        "",
        whole=(
            _COST + r"the next (?:[a-z ]+ )?spell you cast this turn (?:can't be countered|has [a-z]+)\.",
        ),
    ),
    Dummy(
        "mana-spent-trigger",
        "a trigger or rider on spending the mana an ability made (Path of Ancestry)",
        "106.12",
        rider=(
            r"when that mana is spent to cast [^.]+\.",
            r"if that mana is spent on [^.]+\.",
        ),
    ),
    Dummy(
        "mana-spent-rider",
        "what the mana just added does when spent on such a spell, carried as a whole ability (Opal Palace, Scaled Nurturer)",
        "106.6",
        grammar=True,
    ),
    Dummy(
        "attacks-this-turn-if-able",
        "the targets objects attack this turn if able: a requirement settled on them as this resolves",
        "508.1d",
        grammar=True,
    ),
    Dummy(
        "mana-colour-limit",
        "limit the colours a mana ability makes (it makes any colour until then, an overstatement):"
        " keywords[0] says how - could-produce (colours the targets permanents could produce),"
        " could-produce-type (the same, colorless included), colours-among (colours among the targets"
        " permanents), exiled-card (the colours of the card exiled with this), one-of-each-colour-among"
        " (one mana of each colour among the targets permanents)",
        "106.7",
        grammar=True,
    ),
    Dummy(
        "protection-chosen-colour",
        "the targets (or the objects targets names, if not targeted) gain protection from a colour"
        " chosen as it resolves, for the effect's duration (Mother of Runes)",
        "702.16",
        grammar=True,
    ),
    Dummy(
        "mana-not-lost",
        "mana that isn't lost as steps and phases end (Birgi)",
        "500.4",
        rider=(r"until end of turn, you don't lose this mana as steps and phases end\.",),
    ),
)


def _keyword_dummies() -> tuple[Dummy, ...]:
    """One dummy per keyword the keyword builders read but the engine can't do
    yet (``cr702_keyword_impl.KEYWORD_DUMMIES``, parser-2's registry): the
    keyword's amount, cost and quality ride on the effect."""
    from ..rules.cr700_additional_rules.cr702_keyword_impl import KEYWORD_DUMMIES, keyword_dummy_rule

    return tuple(
        Dummy(keyword_dummy_rule(key), "keyword: " + needs, rule, grammar=True)
        for key, (needs, rule) in KEYWORD_DUMMIES.items()
    )


DUMMIES = DUMMIES + _keyword_dummies() + (
    Dummy("approximate-trigger", "the trigger condition was read only partly (the reader stopped before its"
          " comma; the rest is in the placeholder's text): read it whole, then the body", "603", grammar=True),
    Dummy("approximate-target", "a target filter read only partly", "115", grammar=True),
    Dummy("create-emblem", "create an emblem in its controller's command zone with the abilities in"
          " granted_abilities, read in full (doCreateEmblem in resolve.ts already does it; it needs an"
          " effect kind or this rule wired to it)", "114.1", grammar=True),
    # Kinds used only by authored readings (mtgfish/ir/authored/), from the
    # auditor's drafts of 28 Nov (audit/authored_drafts/).
    Dummy("delayed-mana-equal-to-countered-spell-mana-value", "Mana Drain: at the beginning of your next"
          " main phase, add {C} equal to the countered spell's mana value", "603.7", grammar=True),
    Dummy("activate-only-if-you-created-a-token-this-turn", "Idol of Oblivion: {T}: draw a card, only if"
          " you created a token this turn (a TOKEN_CREATED this-turn condition)", "602.5b", grammar=True),
    Dummy("sylvan-library-draw-and-return", "Sylvan Library: may draw two more; then for each of two cards"
          " drawn this turn, pay 4 life or put it on top of your library", "603", grammar=True),
    Dummy("return-enchanted-graveyard-card-and-attach-this-aura", "Animate Dead: return the enchanted"
          " creature card to the battlefield under your control and attach this Aura to it", "303.4", grammar=True),
    Dummy("animate-dead-swap-enchant-quality", "Animate Dead: loses \"enchant creature card in a graveyard\","
          " gains \"enchant creature put onto the battlefield with this Aura\"", "303.4", grammar=True),
    Dummy("aura-leaves-that-creatures-controller-sacrifices-it", "Animate Dead: when this Aura leaves the"
          " battlefield, that creature's controller sacrifices it", "603.6c", grammar=True),
)


def _norm(text: str) -> str:
    text = text.strip().lower().replace("’", "'")
    text = re.sub(r"\s+", " ", text)
    return text if text.endswith(".") else text + "."


#: The cost prefix of an activated ability, for family modules' patterns.
COST = _COST
#: The flag names (defined again with their meaning below), available to the
#: family modules imported next.
DRAWBACK, BONUS, REPLACEMENT = "drawback", "bonus", "replacement"

from .families import family_declarations as _family_declarations  # noqa: E402  (needs Dummy and COST)
from .families import merged as _merged  # noqa: E402

_DECLARED = DUMMIES + _family_declarations()
DUMMIES = _merged(_DECLARED)
_KIND = {d.name: d for d in DUMMIES}

#: Tried in the order declared, so a later family's general pattern for a kind
#: doesn't come before an earlier family's exact one for another.
_WHOLE = [(_KIND[d.name], re.compile(p)) for d in _DECLARED for p in d.whole]
_RIDER = [(_KIND[d.name], re.compile(p)) for d in _DECLARED for p in d.rider]


#: Dummy shapes the browser engine now carries out (engine/src/rules/
#: dummies.ts ``IMPLEMENTED_DUMMIES``; a test keeps the two equal). The IR
#: is unchanged - the engine reads the dummy by its ``rule`` - but the site
#: no longer calls them "not implemented yet".
ENGINE_IMPLEMENTED: frozenset[str] = frozenset(
    {"untap-during-others-untap-step", "may-choose-not-to-untap", "activation-cost-change", "begin-game-on-battlefield", "next-spell-rider", "mana-not-lost", "mana-spent-trigger", "mana-spent-rider", "mana-colour-limit", "protection-chosen-colour", "keyword-storm", "keyword-hideaway", "keyword-evolve", "keyword-fabricate", "keyword-annihilator", "keyword-aftermath", "keyword-eternalize", "keyword-embalm", "keyword-living-weapon", "keyword-dethrone", "keyword-harmonize", "keyword-splice", "keyword-encore", "keyword-myriad", "keyword-plot", "keyword-impending", "keyword-champion", "keyword-compleated", "create-emblem", "keyword-miracle", "keyword-devour", "keyword-backup", "keyword-sunburst", "keyword-training", "keyword-for-mirrodin", "keyword-graft", "keyword-partner-with", "keyword-recover", "max-one-blocker", "self-exile-instead-of-graveyard", "cast-only-during-declare-attackers", "can-be-your-commander", "attack-only-if-defender-controls", "must-be-blocked-if-able", "prepared", "keyword-gravestorm", "doesnt-untap-next-untap-step", "keyword-soulbond", "choose-discard-from-hand", "lure", "deck-construction-only", "becomes-creature-until-end-of-turn", "cast-only-restriction", "next-time-this-turn", "keyword-ripple", "extra-tokens-instead", "enters-with-counters", "others-enter-with-additional-counters", "spell-cost-increase", "self-shuffle-instead-of-graveyard", "legend-rule-off", "entering-doesnt-trigger", "chosen-name-cant-be-cast", "chosen-name-cant-be-activated", "nonbasic-lands-are-type", "level-band", "level-band-pt", "players-cant-search-libraries", "delayed-trigger-for-duration", "activate-as-though-haste", "draw-count-limit", "triggers-additional-time", "counter-placement-replacement", "graveyard-replacement", "would-die-instead", "spell-count-limit", "damage-cant-be-prevented", "mana-production-multiplied", "lace-colour", "prevent-all-damage", "damage-to-described-recipients", "copy-spell", "create-token-copy", "blocker-filter-restriction", "min-blockers", "block-additional-creatures", "max-attackers-blockers", "maximum-hand-size-change", "additional-land-plays", "mana-doesnt-empty", "prevent-damage-if-would-be-dealt", "gain-control", "becomes-creature-with-quoted-ability", "damage-redirect", "attack-as-though-no-defender", "pt-defined-by-count", "divided-damage", "escapes-with-counters", "attack-block-alone-restriction", "damage-to-each-of-n-targets", "attached-object-static", "coin-flip-replacement", "coin-flips-come-up-heads", "draw-more-instead", "draw-replacement", "discards-counted-cards", "action-amount-replacement", "attacks-this-turn-if-able", "stated-replacement-effect"}
)


#: Implemented dummies the correctness agent has checked on real cards
#: (engine/status/dummy_backlog.md shows them as "verified"). The web
#: session adds a name here when it signs one off.
VERIFIED: frozenset[str] = frozenset()


def whole(text: str, *, broad: bool = True) -> Dummy | None:
    """The dummy the whole ability is, if it is one."""
    norm = _norm(text)
    for dummy, pattern in _WHOLE:
        if (broad or not dummy.broad) and pattern.fullmatch(norm):
            return dummy
    return None


def rider(text: str) -> tuple[Dummy, str, str] | None:
    """(dummy, the readable part, the rider) when the ability's last
    sentence(s) are a rider and something comes before them. The parts keep
    the card's own words."""
    parts = re.split(r"(?<=\.)\s+(?=[A-Z{])", text.strip())
    for k in range(1, len(parts)):
        tail = " ".join(parts[k:])
        norm = _norm(tail)
        for dummy, pattern in _RIDER:
            if pattern.fullmatch(norm):
                return dummy, " ".join(parts[:k]), tail
    return None


def by_name(name: str) -> Dummy | None:
    return next((d for d in DUMMIES if d.name == name), None)


# ---------------------------------------------------------------------------
# Placeholders: parsed vs working (ROADMAP "Parsed vs working", from 30 Nov)
# ---------------------------------------------------------------------------

#: An ability whose kind, trigger and cost read but whose body didn't keeps
#: its outline with a placeholder body: a DUMMY whose ``rule`` starts with
#: this, followed by the failing rule and the first words where the grammar
#: stopped (the census cluster), e.g. ``unread-plain-as-long-as``. The
#: unread words are its ``text``; its ``keywords`` are its flags.
UNREAD_PREFIX = "unread-"

#: Flags (ROADMAP safeguards 1 and 3):
#: - ``drawback``: switching it off makes the card stronger than printed
#:   (enters tapped, doesn't untap, can't attack or block, sacrifice it,
#:   upkeep costs, echo, cumulative upkeep, life loss to you, "opponents
#:   may"); the site lists such a card as "plays stronger than printed".
#: - ``bonus``: a pure benefit, whose absence only makes the card weaker
#:   (Path of Ancestry's scry); an ability whose only unbuilt placeholders
#:   are bonuses still runs, without them. Conservative: when unsure, not.
#: - ``replacement``: a replacement or prevention ("if ... would ...,
#:   instead", "prevent") that must never be applied while it's a
#:   placeholder (inactive anyway; the flag says why it matters).
DRAWBACK, BONUS, REPLACEMENT = "drawback", "bonus", "replacement"

#: ROADMAP safeguard 4: a trigger condition or target filter read only partly
#: is a placeholder kind of its own; the ability stays inactive whatever its
#: body. Like ``unread-*`` ones, these mean "not read" (only parsed).
APPROXIMATE = frozenset({"approximate-trigger", "approximate-target"})


def is_unread_placeholder(rule: str) -> bool:
    """An outline's placeholder: an unread body or a partly read part."""
    return rule.startswith(UNREAD_PREFIX) or rule in APPROXIMATE

#: Registered kinds' fixed flags. Rules session: mirror these for the gate.
FLAGS: dict[str, frozenset[str]] = {
    "mana-spent-trigger": frozenset({BONUS}),
    "mana-colour-limit": frozenset({DRAWBACK}),
    # Champion: without it, the creature stays with nothing exiled or
    # sacrificed (CR 702.72a); compleated: full loyalty however paid (CR
    # 702.150a); spree: the modes would be chosen without their costs.
    "keyword-champion": frozenset({DRAWBACK}),
    "keyword-compleated": frozenset({DRAWBACK}),
    "keyword-spree": frozenset({DRAWBACK}),
    # Mana Drain's mana is a pure benefit; Idol of Oblivion's is a
    # restriction on a draw (the draw without it is more than the card).
    "delayed-mana-equal-to-countered-spell-mana-value": frozenset({BONUS}),
    "activate-only-if-you-created-a-token-this-turn": frozenset({DRAWBACK}),
    # (doesnt-untap-next-untap-step has no flag: on an opponent's creatures
    # it is a bonus, on your own lands - Rhonas's Last Stand - a drawback.)
}

from .families import family_flags as _family_flags  # noqa: E402

FLAGS.update(_family_flags())

_DRAWBACK_WORDS = re.compile(
    r"enters? (?:the battlefield )?tapped|doesn't untap|don't untap|can't attack|can't block"
    r"|can't be blocked except|sacrifice (?:it|this|that|him|her)\b|sacrifice [a-z]+ (?:creature|permanent|land)s? (?:you control|of your choice)"
    r"|at the beginning of your upkeep, [^.]*\b(?:pay|sacrifice|lose)|\becho\b|cumulative upkeep"
    r"|you lose \w+ life|you lose life|deals? \w+ damage to you\b|damage to you and|opponents? may|each opponent may"
    r"|skip your|discard (?:a|your|two|three) |exile (?:it|this) at|return (?:it|this) to (?:its|your) owner's hand at"
    r"|loses? all abilities|you can't|your opponents? (?:draw|gain|create)|target opponent (?:draws|gains|creates)"
    r"|an opponent (?:draws|gains|creates|gains control)|gains? control of (?:it|this)",
    re.IGNORECASE,
)
_REPLACEMENT_WORDS = re.compile(r"\bwould\b[^.]*\binstead\b|\bprevent\b|\bif [^.]* would\b", re.IGNORECASE)


def placeholder_flags(text: str) -> tuple[str, ...]:
    """The flags of an ``unread-*`` placeholder, from its words (never
    ``bonus``: nothing unread is known to be a pure benefit)."""
    out = []
    if _DRAWBACK_WORDS.search(text or ""):
        out.append(DRAWBACK)
    if _REPLACEMENT_WORDS.search(text or ""):
        out.append(REPLACEMENT)
    return tuple(out)


def flags_of(rule: str, keywords: tuple[str, ...] = ()) -> frozenset[str]:
    """A placeholder's flags: the registry's for a named kind, its own
    (``keywords``) for an ``unread-*`` one."""
    if is_unread_placeholder(rule):
        return frozenset(k for k in keywords if k in (DRAWBACK, BONUS, REPLACEMENT))
    return FLAGS.get(rule, frozenset())


def _partial_kinds() -> dict[str, frozenset[str]]:
    """F95: the kinds the engine builds for some wordings only, with the
    wordings it reads (engine/status/partial_kinds.json, written by
    ``python -m mtgfish.tools.partial_kinds --write``; partial_kinds.test.ts
    keeps it in step with the engine's UNDERSTOOD table)."""
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "engine" / "status" / "partial_kinds.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {kind: frozenset(entry["accepted"]) for kind, entry in data.items()}


PARTIAL_KINDS: dict[str, frozenset[str]] = _partial_kinds()

#: On a named placeholder in the body of a trigger, a cost or a chapter ("When
#: this enters, it deals 3 damage divided as you choose ..."): the kind is one
#: the engine builds (or skips as a bonus), but nobody has checked it in such a
#: body. The words are read and named; the ability stays off (dummies.ts
#: ``unbuiltPlaceholders``) until its builder signs the context off.
UNCHECKED = "unchecked-context"


def _body_kinds() -> dict[str, frozenset[str] | None]:
    """engine/status/body_kinds.json: per kind, the wordings its builder has
    checked in a trigger's, cost's or chapter's body, or ``"*"`` (None here)
    when every wording it reads works there."""
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "engine" / "status" / "body_kinds.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {kind: None if texts == "*" else frozenset(texts) for kind, texts in data.items()}


BODY_KINDS: dict[str, frozenset[str] | None] = _body_kinds()


def body_flags(rule: str, text: str) -> tuple[str, ...]:
    """The ``keywords`` of a named placeholder put in a body: ``UNCHECKED``
    where the engine would run it (or skip it) unchecked, else none."""
    if rule not in ENGINE_IMPLEMENTED and BONUS not in flags_of(rule):
        return ()  # unbuilt: off either way
    checked = BODY_KINDS.get(rule, frozenset())
    return () if checked is None or text in checked else (UNCHECKED,)


def is_working(rule: str, keywords: tuple[str, ...] = (), text: str | None = None) -> bool:
    """Whether a placeholder lets its ability play: built by the engine, or
    a bonus (skipped while the rest runs). A partly built kind works only
    for the wordings the engine reads (F95); with no text, it doesn't."""
    if UNCHECKED in keywords:
        return False
    if BONUS in flags_of(rule, keywords):
        return True
    if rule in PARTIAL_KINDS:
        return text is not None and text in PARTIAL_KINDS[rule]
    return rule in ENGINE_IMPLEMENTED
