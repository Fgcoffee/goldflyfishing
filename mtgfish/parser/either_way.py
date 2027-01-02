""""A. If <condition>, instead B. D.": one of two whole sentences, and what follows either.

"Search your library for a basic land card. If evidence was collected, instead
search your library for a creature or land card. Reveal that card, put it into
your hand, then shuffle." (Analyze the Pollen.) ``clauses._fold_instead`` and
``instead_of`` put B in place of A where that can be seen from the two
instructions alone; here what follows belongs with them ("that card"), so the
ability is read twice, once with A and once with B, and the condition chooses
between the readings (CR 608.2c, 614.1a). Tried only where the ordinary reading
fails.

What B says of A's words is put back into words first: "create X of those
tokens", "it deals 3 damage to that permanent". A target is chosen as the spell
is cast, so where either has one the condition has to be about how it was cast,
which is settled before (CR 601.2b-c).
"""
from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.query import ObjectFilter, PlayerScope
from .tokens import Stream

_THAT_ONE = ("that permanent card", "that creature card", "that card", "copies of it", "copy of it", "that permanent", "that creature", "that spell", "that player", "that token", "that opponent", "that land", "that artifact", "the creature", "it")


def _sentences(tokens) -> list[tuple[int, int]]:
    """Where each sentence starts, and its full stop, quotes aside."""
    out, start, quoted = [], 0, False
    for i, token in enumerate(tokens):
        quoted ^= token.text == '"'
        if token.text == "." and not quoted:
            out.append((start, i))
            start = i + 1
    return out


def _words(tokens) -> list[str]:
    return [t.lower for t in tokens]


def _tokens_described(said: list) -> tuple[list, int] | None:
    """"create two tapped 2/2 black Horror creature tokens with menace and ...":
    the words after the number, and where "create" stands."""
    words = _words(said)
    if "create" not in words and "creates" not in words:
        return None
    at = next(i for i, w in enumerate(words) if w in ("create", "creates"))
    end = next((i for i in range(at + 2, len(words)) if words[i] in ("token", "tokens")), None)
    if end is None:
        return None
    last = end + 1
    if last < len(words) and words[last] == "with":
        last = next((i for i in range(last, len(words)) if words[i] == "and" and words[i + 1 : i + 2] == ["you"] or words[i] in (",", "for", "where")), len(words))
    return said[at + 2 : last], at + 1


def _in_words(body: list, before: list) -> list | None:
    """B, with what it says of A's tokens or target said in A's words."""
    words = _words(body)
    text = " ".join(words)
    if words[:1] == ["only"]:
        body, words = body[1:], words[1:]  # "instead only creatures your opponents control get -2/-2"
    if " of those tokens" in text or " that token" in text:
        described = _tokens_described(before)
        if described is None:
            return None
        made, number = described
        for i in range(len(words)):
            if words[i : i + 3] == ["of", "those", "tokens"]:
                plural = [replace(t, text="tokens") if t.lower == "token" else t for t in made]
                return [*body[:i], *plural, *body[i + 3 :]]
            if words[i : i + 2] == ["that", "token"] and i and words[i - 1] == "create":
                return [*body[:i], before[number], *made, *body[i + 2 :]]
        return None
    was = _words(before)
    if "for each" in text or "each creature" in text and "that creature" in text:
        # "instead for each creature target opponent controls, create a token
        # that's a copy of that creature": its own, one after another.
        return None if " those " in f" {text} " else body
    if "those creatures" in text:
        # "Creatures target player controls get -1/-1 ... those creatures get
        # -2/-2 until end of turn instead" (Marsh Casualties)
        ends = next((i for i, w in enumerate(was) if w in ("get", "gain", "have")), 0)
        at = next(i for i in range(len(words)) if words[i : i + 2] == ["those", "creatures"])
        if was[:1] != ["creatures"] or not ends:
            return None
        return [*body[:at], *before[:ends], *body[at + 2 :]]
    if "it" in words[1:] and words[:2] != ["it", "deals"] and not {"copies", "copy"} & set(words) and was[:1] == ["this"]:
        return body  # "This creature gets +1/+1 ... put a counter on it"
    if words[:2] == ["it", "deals"] and was[:2] == ["this", "deals"]:
        body = [before[0], *body[1:]]
    for said in _THAT_ONE:
        named = said.split()
        for i in range(len(words)):
            if words[i : i + len(named)] != named and not (said == "that player" and words[i : i + 2] == ["that", "player's"]):
                continue
            target = _target_said(before)
            if target is None:
                if named == ["it"]:
                    return body
                return None
            after = i + len(named)
            if named == ["the", "creature"] and words[after : after + 1] and words[after] not in ("and", "instead"):
                continue
            if named[-1] == "it":
                return [*body[: after - 1], *target, *body[after:]]
            if words[after : after + 2] == ["or", "player"]:
                after += 2  # "to that permanent or player": any target
            if words[i + 1].endswith("'s") and not target[-1].text.endswith("'s"):
                return None
            return [*body[:i], *target, *body[after:]]
    return body


_NUMBER = ("damage", "card", "cards", "life", "counters")


def _another_amount(body: list, before: list) -> list | None:
    """"... deals twice that much damage instead", "that player mills twice that
    many cards instead", "this creature deals 2 damage instead": A again, with
    the amount said. None where B is more than that."""
    words, was = _words(body), _words(before)
    size = ["base", "power", "and", "toughness"]
    if words[:6] == ["it", "has", *size] and words[7:] in ([], ["until", "end", "of", "turn"]):
        # "... becomes an artifact creature with base power and toughness 4/3.
        # If ..., it has base power and toughness 1/1 until end of turn
        # instead" (Behind the Mask): still an artifact creature.
        at = next((i for i in range(len(was)) if was[i : i + 5] == ["with", *size]), None)
        if at is None:
            return None
        return [*before[: at + 5], body[6], *before[at + 6 :]]
    verb = next((w for w in ("deals", "mills", "loses", "gains") if words.count(w) == 1 and was.count(w) == 1), None)
    if verb is None:
        return None
    at, then = words.index(verb) + 1, was.index(verb) + 1
    twice = next((n for n, said in ((3, ["twice", "that", "much"]), (3, ["twice", "that", "many"]), (2, ["double", "that"])) if words[at : at + n] == said), 0)
    after = at + (twice or 1)
    if words[after : after + 1] and words[after] not in _NUMBER or after >= len(words):
        return None
    rest = words[after + 1 :]
    if rest and not (rest == ["to", "itself"] and rest == was[-2:] or rest == ["to", "itself"] and "itself" in was):
        return None
    if was[then : then + 3] == ["damage", "equal", "to"] or "itself" in was and "equal" in was:
        if not twice:
            return None
        to = was.index("equal") + 2
        return [*before[:to], replace(before[to], text="twice"), *before[to:]]
    if was[then + 1 : then + 2] != [words[after]] and was[then + 1 : then + 2] not in (["card"], ["cards"]):
        return None
    if twice:
        return [*before[:then], replace(before[then], text="twice"), *before[then:]]
    return [*before[:then], body[at], *before[then + 1 :]]


def _target_said(before: list) -> list | None:
    """The one target A names, as it names it."""
    from .nouns import parse_object_filter

    words = _words(before)
    if words.count("target") + words.count("targets") != 1:
        return None
    at = words.index("target") if "target" in words else None
    if at is None:
        return None
    if at and words[at - 1] == "any":
        return before[at - 1 : at + 1]
    if words[at + 1 : at + 2] and words[at + 1].removesuffix("'s") in ("player", "opponent"):
        return before[at : at + 2]
    look = Stream.of(" ".join(t.text for t in before[at + 1 :]))
    if parse_object_filter(look) is None:
        return None
    return before[at : at + 1 + look.pos]


def _has_targets(effects) -> bool:
    return any(node.is_targeted for e in effects for node in e.walk())


def _readable(effects) -> bool:
    return bool(effects) and not any(node.kind is EffectKind.UNPARSED for e in effects for node in e.walk())


def either_way(stream: Stream, start: int) -> list[Effect] | None:
    """The whole of ``stream`` from ``start``, or None."""
    from .clauses import _SETTLED_AS_CAST, _condition, parse_effects

    tokens = list(stream.tokens[start:])
    said = _sentences(tokens)
    for n in range(1, len(said)):
        first, stop = said[n]
        words = _words(tokens[first:stop])
        if words[:1] != ["if"] or "instead" not in words:
            continue
        asked = replace(stream, tokens=[*tokens[first + 1 : stop + 1]], pos=0)
        condition = _condition(asked)
        if condition is None or not asked.accept(","):
            return None
        body = list(asked.tokens[asked.pos : -1])
        told = _words(body)
        at = 0 if told[:1] == ["instead"] else 2 if told[:3] == ["you", "may", "instead"] else len(told) - 1
        if told[at] != "instead":
            return None
        del body[at]
        settled = condition.kind in _SETTLED_AS_CAST
        began = said[n - 1][0]
        if n > 1 and " ".join(_words(tokens[began : said[n - 1][1]])) in ("they can't be regenerated", "it can't be regenerated"):
            began = said[n - 2][0]  # "Destroy all creatures. They can't be regenerated." (Kirtar's Wrath): one instruction
        earlier = tokens[began : said[n - 1][1]]
        body = _another_amount(body, earlier) or _in_words(body, earlier)
        if not body:
            return None
        readings = []
        for sentence in (body, tokens[began : said[n - 1][1]]):
            whole = replace(stream, tokens=[*tokens[:began], *sentence, *tokens[stop:]], pos=0)
            effects = parse_effects(whole)
            if effects is None or not whole.done or not _readable(effects):
                return None
            readings.append(effects)
        then, otherwise = readings
        after: list[Effect] = []
        if _words(body)[:2] == ["you", "may"]:
            # "You may instead reveal two ...": if you don't, A is still there to do (CR 608.2c).
            while then and otherwise and then[-1] == otherwise[-1]:
                after.insert(0, then.pop())
                otherwise.pop()
        same = 0
        while same < min(len(then), len(otherwise)) and then[same] == otherwise[same]:
            same += 1
        if same and then[same - 1].kind is EffectKind.DESTROY:
            same -= 1  # with what each says after it about the ones destroyed
        kept, then, otherwise = then[:same], then[same:], otherwise[same:]
        if not then or not otherwise:
            return None
        if _words(body)[:2] == ["you", "may"]:
            if len(then) != 1 or then[0].kind is not EffectKind.OPTIONAL or settled and _has_targets([*then, *otherwise]):
                return None
        whether = Effect(EffectKind.CONDITIONAL, condition=condition, children=tuple(then), otherwise=tuple(otherwise), text="if ... instead")
        if not settled and _has_targets([*then, *otherwise]):
            about = _on_the_same_target(whether, tokens[first:stop])
            if about is None:
                return None
            kept += about
        else:
            kept.append(whether)
        if _words(body)[:2] == ["you", "may"]:
            last = kept[-1]
            kept[-1] = replace(last, children=(*last.children, Effect(EffectKind.IF_YOU_DONT, children=last.otherwise, text="if you don't")))
        stream.reset(len(stream.tokens))
        return [*kept, *after]
    return None


def _on_the_same_target(whether: Effect, said: list) -> list[Effect] | None:
    """What either branch does to the one target both name, chosen once, as
    the ability goes on the stack (CR 601.2c)."""
    from .instead_of import _asked_about, _can_be, _looks_back, _of_the_event

    condition = whether.condition
    aims = []
    for branch in (whether.children, whether.otherwise):
        nodes = [n for e in branch for n in e.walk() if n.is_targeted]
        if len(nodes) != 1 or nodes[0].same_target or nodes[0].distinct_from_earlier_targets or nodes[0].divided:
            return None
        aims.append(nodes[0])
    if (aims[0].targets, aims[0].players) != (aims[1].targets, aims[1].players):
        return None
    aim = aims[0]
    if _looks_back(condition):
        how, noun = _asked_about(said)
        if how == "that" and (aim.targets is None or not _can_be(aim.targets, noun)):
            condition = _of_the_event(condition)
            if condition is None:
                return None
    if aim.players is None and aim.targets is not None and aim.targets.includes_players:
        if any(n.targets is not None and n.targets.remembered for e in (*whether.children, *whether.otherwise) for n in e.walk()):
            return None
        branches = [tuple(_aimed_already(e, aims[i]) for e in branch) for i, branch in enumerate((whether.children, whether.otherwise))]
        return [replace(whether, condition=condition, targets=aim.targets, is_targeted=True, children=branches[0], otherwise=branches[1], text="target, then if ... instead")]
    one, other = _named_once(whether.children, aims[0]), _named_once(whether.otherwise, aims[1])
    if one is None or other is None or one[0] != other[0]:
        return None
    return [one[0], replace(whether, condition=condition, children=tuple(one[1]), otherwise=tuple(other[1]))]


def _named_once(branch: tuple[Effect, ...], node: Effect) -> tuple[Effect, list[Effect]] | None:
    """The target by itself, and the branch done to it as "it" or "that player"."""
    from .instead_of import _the_one_target

    whose = node.players
    if node.targets is None or whose is not None and whose.scope is not PlayerScope.YOU:
        return _the_one_target(list(branch))
    named = Effect(EffectKind.NOTHING, targets=node.targets, is_targeted=True, text="the target")
    it = ObjectFilter(remembered=True)
    token = replace(node.token, copy_of=it) if node.token is not None and node.token.copy_of == node.targets else node.token
    acting = replace(node, targets=it, is_targeted=False, token=token)

    def swapped(effect: Effect) -> Effect:
        if effect is node:
            return acting
        return replace(effect, children=tuple(map(swapped, effect.children))) if effect.children else effect

    return named, [swapped(effect) for effect in branch]


def _aimed_already(effect: Effect, node: Effect) -> Effect:
    if effect is node:
        return replace(effect, same_target=True)
    return replace(effect, children=tuple(_aimed_already(c, node) for c in effect.children)) if effect.children else effect


def without_also(stream: Stream, start: int) -> list[Effect] | None:
    """"It *also* deals 2 damage to that creature's controller" (Repulsor
    Blast), "*Also* put a +1/+1 counter on that creature": "also" only says
    that this is done too, which each instruction is anyway. "It also deals",
    after what this spell deals, is this spell."""
    from .clauses import parse_effects

    tokens = list(stream.tokens[start:])
    words = _words(tokens)
    dealt = [i for i in range(len(words) - 1) if words[i : i + 2] == ["this", "deals"]]
    out, quoted = [], False
    for i, token in enumerate(tokens):
        quoted ^= token.text == '"'
        if quoted or words[i] != "also":
            out.append(token)
            continue
        if words[i + 1 : i + 2] == ["deals"] and i and words[i - 1] == "it":
            if not dealt or dealt[0] > i:
                return None
            out[-1] = tokens[dealt[0]]
    plain = replace(stream, tokens=out, pos=0)
    effects = parse_effects(plain)
    if effects is None or not plain.done or not _readable(effects):
        return None
    stream.reset(len(stream.tokens))
    return effects
