"""One sentence that is several static abilities: "Creatures you control that
are enchanted get +1/+1 *and can't be blocked except by creatures with
defender*", "*You, planeswalkers you control, and other creatures you
control* have hexproof".

What a static ability says is simply true (CR 604.1), so a sentence that says
two things of one subject, or one thing of two subjects, is the two sentences
it stands for. That holds for static abilities only: of an effect that
resolves, the halves happen together and share their targets.

Everything here works on words. ``compile`` reads each sentence on its own
and keeps the split only when every one of them is read and works.
"""

from __future__ import annotations

import re

#: The verbs a second half can open with, said of the same subject.
_VERB = (
    r"(?:gets?|has|have|is|are|can't|can|loses?|gains?|assigns?|doesn't|don't|must|enters?|attacks?|blocks?|costs?|deals?)"
)
#: "As long as enchanted creature is blue, ...", "During your turn, ...": said of both halves.
_LEAD = re.compile(r"((?:As long as|During|If) [^\"]*?, )(?=.)", re.IGNORECASE)
#: "... as long as you control nine or more creatures": likewise.
_TAIL = re.compile(r"( as long as [^\"]+)$", re.IGNORECASE)
_WHERE = re.compile(r", where X is [^\"]+$")
#: The first verb of the sentence itself, not of "that are enchanted" or "but don't own".
_SUBJECT = re.compile(r"(?P<who>[^\"]+?)(?<!\bthat)(?<!\bbut)(?<!\bwho)(?: also)? (?=" + _VERB + r"\b)", re.IGNORECASE)
_NEXT = re.compile(r"(?:, and |, | and )(?:(?P<again>it|they) )?(?=(?:" + _VERB + r")\b|its activated abilities )", re.IGNORECASE)

#: An instruction or a choice, not something that is simply true.
_NOT_STATIC = re.compile(r"(?:when|whenever|at|you may|\u2022|target|if|as this|[^\"]*\btarget\b(?=[^\"]*$))", re.IGNORECASE)

_ONE = re.compile(r"(?:this(?: [a-z]+)?|it|(?:enchanted|equipped|fortified) [a-z]+)", re.IGNORECASE)
#: Subjects whose verbs are singular.
_SINGULAR_SUBJECT = re.compile(r"(?:this|that|it|each|another|enchanted|equipped|fortified|the)\b(?! [a-z]+s\b(?! [a-z]))", re.IGNORECASE)
#: A subject that stands by itself beside others.
_ALONE = re.compile(r"(?:you|this(?: [a-z]+)?|it|[^\",]+ (?:you control|your opponents control|you own|an opponent controls))", re.IGNORECASE)
_PLURAL = {"gets": "get", "has": "have", "is": "are", "loses": "lose", "gains": "gain", "doesn't": "don't", "assigns": "assign"}
_SINGULAR = {many: one for one, many in _PLURAL.items()}


def sentences(text: str) -> list[str] | None:
    """The sentences this one stands for, or None if it is one thing said of
    one subject (or isn't a sentence this reads)."""
    text = text.strip()
    if _NOT_STATIC.match(text):
        return None
    if not text.endswith((".", '."', ".'", '"')):
        return None
    quotes: list[str] = []

    def hide(said: re.Match) -> str:
        quotes.append(said.group(0))
        return f"\u00ab{len(quotes) - 1}\u00bb"

    bare = re.sub(r'"[^"]*"', hide, text)
    bare = bare[:-1] if bare.endswith(".") else bare
    if '"' in bare:
        return None
    if ". " in bare:
        return _one_after_another(text)

    def show(words: str) -> str:
        said = re.sub("\u00ab(\\d+)\u00bb", lambda m: quotes[int(m.group(1))], words)
        said = said[0].upper() + said[1:]
        return said if said.endswith('"') else said + "."

    lead = ""
    opening = _LEAD.match(bare)
    if opening is not None:
        lead, bare = opening.group(1), bare[opening.end() :]
    where = _WHERE.search(bare)
    bare = bare[: where.start()] if where is not None else bare
    tail = ""
    ending = _TAIL.search(bare)
    if ending is not None and not lead:
        tail, bare = ending.group(1), bare[: ending.start()]
    elif ending is not None:
        return None  # two conditions: whose each is isn't said by the order
    subject = _SUBJECT.match(bare)
    if subject is None:
        return None
    said_of = _subjects(subject.group("who"))
    if any("," in who for who in said_of) or re.search(r"\b(?:unless|if)\b", bare[: subject.end()]):
        return None
    claims = _claims(bare[subject.end() :])
    named = _NAMED_IN_LEAD.match(lead)
    spelled_out = said_of == ["it"] and named is not None
    if spelled_out:
        said_of = [named.group(1)]  # "As long as enchanted creature is blue, it gets +1/+1 and can't be blocked"
    sturdy = _STURDY_IN_LEAD.fullmatch(lead)
    if said_of == ["it"] and sturdy is not None:
        said_of, lead, spelled_out = [f"{sturdy.group(1)} with toughness greater than its power"], "", True
    if (len(said_of) * len(claims) < 2 and not spelled_out) or (len(claims) > 1 and re.search(r"\bif\b", claims[-1])):
        return None
    out = []
    for who in said_of:
        for claim in claims:
            x = where.group(0) if where is not None and re.search(r"\bX\b|[+-]X/", claim) else ""
            if claim.startswith("its activated abilities "):
                if not _ONE.fullmatch(who):
                    return None
                claim = claim.removeprefix("its ")
                out.append(show(f"{lead}{who}'s {claim}{tail}"))
                continue
            out.append(show(f"{lead}{who} {_agree(who, claim)}{x}{tail}"))
    return out


#: "As long as *enchanted creature* is blue, it ...".
_NAMED_IN_LEAD = re.compile(r"As long as ((?:this|enchanted|equipped)(?: [a-z]+)?) (?:is|has|isn't)\b", re.IGNORECASE)
#: "As long as *equipped creature*'s toughness is greater than its power, it ..." (Bark of Doran).
_STURDY_IN_LEAD = re.compile(r"As long as ((?:enchanted|equipped) creature)'s toughness is greater than its power, ", re.IGNORECASE)
_OPENS_WITH_ONE = re.compile(r"((?:this|enchanted|equipped) ?(?:[a-z]+(?= (?:is|has|gets|can't|loses|doesn't)))?) ?(?:is|has|gets|can't|loses|doesn't) ", re.IGNORECASE)


def _one_after_another(text: str) -> list[str] | None:
    """"Enchanted creature is a Turtle with base power and toughness 0/1.
    *It* can't attack and loses all abilities": each sentence, the next ones
    about the same permanent."""
    said = re.split(r"(?<=\.) (?=[A-Z])", text)
    first = _OPENS_WITH_ONE.match(said[0])
    if first is None or len(said) < 2:
        return None
    who = first.group(1).strip()
    out = []
    for sentence in said:
        if sentence is not said[0]:
            if sentence.startswith("Its activated abilities "):
                sentence = f"{who}'s {sentence[4:]}"
            elif sentence.startswith("It "):
                sentence = f"{who} {sentence[3:]}"
            else:
                return None
        out += sentences(sentence) or [sentence]
    return out


def _subjects(who: str) -> list[str]:
    """"You, planeswalkers you control, and other creatures you control" as
    three; "Soldiers and Knights you control" stays one, as do "artifacts
    and creatures" (a union the noun reader knows)."""
    parts = [part for part in re.split(r", and |, | and ", who) if part]
    if len(parts) > 1 and all(_ALONE.fullmatch(part) for part in parts):
        return parts
    return [who]


def _claims(words: str) -> list[str]:
    out, start = [], 0
    for joint in _NEXT.finditer(words):
        if words[start:].startswith("can't ") and re.match(r"(?:attack|block)\b", words[joint.end() :]):
            continue  # "can't attack, block, or crew Vehicles", "can't attack or block": one "can't"
        out.append(words[start : joint.start()])
        start = joint.end()
    return [*out, words[start:]]


def _agree(who: str, claim: str) -> str:
    """The claim with its verb as this subject wants it."""
    verb, _, rest = claim.partition(" ")
    one = _SINGULAR_SUBJECT.match(who) is not None
    verb = (_SINGULAR if one else _PLURAL).get(verb.lower(), verb)
    return f"{verb} {rest}" if rest else verb
