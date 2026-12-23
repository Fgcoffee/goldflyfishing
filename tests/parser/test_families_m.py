"""Family M placeholder kinds: the mesh's unread tail
(mtgfish/parser/families/m_tail.py). Phrases are from the unread queue
(prototypes/bricks/reports/whole_body.tsv), with the card's name already
"this"."""

from __future__ import annotations

import pytest

from mtgfish.parser import dummies
from mtgfish.parser.families import m_tail

MATCHES = [
    ("becomes-stated-colour-or-type", "this becomes a Dragon until end of turn"),
    (
        "becomes-stated-colour-or-type",
        "target creature becomes a blue and red Dragon with base power and toughness 4/4 until end of turn",
    ),
    (
        "becomes-stated-colour-or-type",
        "those creatures become blue Illusions in addition to their other colors and types until end of turn",
    ),
    ("becomes-stated-colour-or-type", "target artifact creature becomes blue until end of turn"),
    ("keyword-cost-in-words", "Madness - Pay six {C}"),
    ("keyword-cost-in-words", "Reconfigure - Pay {2} or {E}{E}{E}"),
    (
        "creatures-deal-damage-by-own-stat",
        "Each creature you control deals damage equal to its power to each opponent",
    ),
    (
        "creatures-deal-damage-by-own-stat",
        "Each creature deals damage to itself equal to its power.",
    ),
    (
        "creatures-deal-damage-by-own-stat",
        "you may have it deal damage equal to its power to you and any target",
    ),
    (
        "base-pt-becomes-equal-to",
        "you may have this creature's base power become equal to that creature's power until end of turn",
    ),
    (
        "base-pt-becomes-equal-to",
        "Creatures you control have base power and toughness each equal to the number of creatures you control.",
    ),
    (
        "others-enter-with-counters-scaled",
        "Nontoken creatures you control enter with an additional +1/+1 counter on them for each creature that died under your control this turn.",
    ),
    (
        "others-enter-with-counters-scaled",
        "that creature enters with an additional +1/+1 counter on it for each Dog and/or Wolf you control",
    ),
    (
        "attack-or-block-cost-for-each",
        "Nonblack creatures can't attack you unless their controller pays {2} for each creature they control that's attacking you.",
    ),
    (
        "attack-or-block-cost-for-each",
        "Nonblue creatures can't block creatures you control unless their controller pays 1 life for each blocking creature they control.",
    ),
    (
        "reselect-attacked-player-or-permanent",
        "For each of them, you may reselect which player or permanent that creature is attacking.",
    ),
    (
        "reselect-attacked-player-or-permanent",
        "for each attacking creature, you may reselect which player or permanent that creature is attacking",
    ),
    ("equip-described", "Equip planeswalker {1}"),
    ("equip-described", "Equip worthy {1}"),
    ("protection-from-described", "protection from mana value 3 or greater"),
    ("protection-from-described", "Protection from snow"),
    ("hexproof-from-described", "hexproof from activated and triggered abilities"),
    ("affinity-for-described", "Affinity for outlaws"),
    ("suspend-x", "Suspend X - {X}{3}{U}. X can't be 0"),
    ("craft-with-described", "Craft with two that share a card type {6}"),
    ("craft-with-described", "Craft with four or more nonlands with activated abilities {8}{U}"),
    ("emerge-from-quality", "Emerge from artifact {5}{B}{B}"),
    ("trample-over-planeswalkers", "Trample over planeswalkers"),
    ("bloodthirst-x", "Bloodthirst X"),
    ("modular-sunburst", "Modular - Sunburst"),
    ("attack-cost-other-than-mana", "This creature can't attack unless you sacrifice two Islands."),
    (
        "attack-cost-other-than-mana",
        "This creature can't attack unless you return an enchantment you control to its owner's hand.",
    ),
    (
        "spend-mana-as-any-type",
        "you may spend mana as though it were mana of any color to activate those abilities",
    ),
    ("spend-mana-as-any-type", "you may spend mana as though it were mana of any color"),
    ("spend-mana-as-any-type", "you may spend white mana as though it were mana of any color"),
    ("spend-mana-as-any-type", "you may spend other mana only as though it were colorless mana"),
    (
        "spend-mana-as-any-type",
        "you may spend mana from snow sources as though it were mana of any color to cast those spells",
    ),
    ("spend-mana-as-any-type", "you can spend mana of any type to cast creature spells"),
    ("mana-doesnt-empty", "you don't lose unspent red mana as steps"),
    ("mana-doesnt-empty", "until end of turn, you don't lose this mana as steps and phases end"),
    (
        "mana-doesnt-empty",
        "until end of turn, you don't lose unspent red mana as steps and phases end",
    ),
    ("spell-count-limit", "each player can't cast more than one spell each turn"),
    ("spell-count-limit", "each player can't cast more than one noncreature spell each turn"),
    ("spell-count-limit", "you can't cast more than one spell each turn"),
    ("spell-count-limit", "you can cast no more than two spells each turn"),
    (
        "spell-count-limit",
        "each player who has cast a nonartifact spell this turn can't cast additional nonartifact spells",
    ),
    (
        "cast-timing-only-as-sorcery",
        "each opponent can cast spells only any time they could cast a sorcery",
    ),
    ("cast-timing-only-as-sorcery", "you can cast spells only during your turn"),
    (
        "cast-timing-only-as-sorcery",
        "each opponent can't cast instant or sorcery spells during that player's next turn",
    ),
    (
        "cast-from-graveyard-permission",
        "you may cast this from your graveyard using its blitz ability",
    ),
    ("cast-from-graveyard-permission", "you may cast this from your graveyard or from exile"),
    ("cast-from-graveyard-permission", "you may cast this from your graveyard by paying 3 life"),
    (
        "cast-from-graveyard-permission",
        "you may cast this from your graveyard, but not from anywhere else",
    ),
    (
        "cast-from-graveyard-permission",
        "you may cast creature spells with power or toughness 1 or less from your graveyard",
    ),
    (
        "cast-from-graveyard-permission",
        "you may cast instant and sorcery spells from your graveyard by paying 1 life in addition to their other costs",
    ),
    (
        "cast-from-graveyard-permission",
        "you may cast it from your graveyard as an adventure until the end of your next turn",
    ),
    ("play-from-exile-with-this", "you may play cards exiled with this"),
    ("play-from-exile-with-this", "you may cast spells from among cards exiled with this"),
    ("play-from-exile-with-this", "you may play lands from among cards exiled with this"),
    (
        "play-from-exile-with-this",
        "you may cast Dinosaur creature spells from among cards you own exiled with this",
    ),
    ("play-from-exile-with-this", "you may look at cards exiled with this"),
    (
        "play-from-exile-with-this",
        "until end of turn, you may cast spells from among those exiled cards, and you may spend mana as though it were mana of any color to cast those spells",
    ),
    (
        "play-from-exile-with-this",
        "until end of turn, you may cast spells from among cards exiled with this saga, and you may spend mana as though it were mana of any color to cast them",
    ),
    ("play-from-exile-with-this", "until end of turn, you may play a card exiled with this"),
    ("play-from-exile-with-this", "until end of turn, you may play cards you own exiled with this"),
    (
        "activate-as-though-haste",
        "you may activate abilities of creatures you control as though those creatures had haste",
    ),
    (
        "loyalty-ability-timing",
        "you may activate loyalty abilities of this on any player's turn any time you could cast an instant",
    ),
    (
        "loyalty-ability-timing",
        "you may activate the loyalty abilities of planeswalkers you control twice each turn rather than only once",
    ),
    (
        "loyalty-ability-timing",
        "you may activate her loyalty abilities any time you could cast an instant",
    ),
    (
        "loyalty-ability-timing",
        "you may activate equip abilities any time you could cast an instant",
    ),
    ("additional-land-plays", "each player may play an additional land on each of their turns"),
    ("additional-land-plays", "you may play up to three additional lands this turn"),
    ("cant-lose-or-win", "you can't lose the game"),
    ("cant-lose-or-win", "you can't win the game"),
    ("cant-lose-or-win", "you can't lose life this turn, you can't lose the game this turn"),
    ("cant-lose-or-win", "you can't get poison counters"),
    ("draw-count-limit", "each opponent can't draw more than one card each turn"),
    ("maximum-hand-size-change", "each opponent's maximum hand size is reduced by seven"),
    ("control-player-turn", "you control target player during that player's next turn"),
    ("control-player-turn", "you gain control of target opponent during that player's next turn"),
    ("control-player-turn", "you control target opponent during their next combat phase"),
    (
        "emblem-with-ability",
        'you get an emblem with "Untap all permanents you control during each opponent\'s untap step" and "You draw a card during each opponent\'s draw step."',
    ),
    ("emblem-with-ability", 'you get an emblem with "Creatures you control get +1/+1."'),
    (
        "blocked-by-at-most-one",
        "each creature you control can't be blocked by more than one creature",
    ),
    (
        "blocked-by-at-most-one",
        "each creature you control with power 4 or greater can't be blocked by more than one creature",
    ),
    ("sets-own-color", "this is all colors"),
    ("sets-own-color", "this becomes colorless"),
    ("sets-own-color", "this is the chosen color"),
    ("sets-own-color", "each nonland permanent you control is all colors"),
    ("has-extra-creature-types", "this is also a Cleric, Rogue, Warrior, and Wizard"),
    ("has-extra-creature-types", "this is every creature type"),
    (
        "has-abilities-of-others",
        "this has all activated abilities of all creature cards exiled with it",
    ),
    (
        "has-abilities-of-others",
        "this has all loyalty abilities of all other planeswalkers on the battlefield",
    ),
    (
        "has-abilities-of-others",
        "this has all activated abilities of lands your opponents control except mana abilities",
    ),
    ("has-abilities-of-others", "this gains all activated abilities of target creature"),
    ("gains-keyword-of-choice", "this gains your choice of flying, deathtouch, or lifelink"),
    ("gains-keyword-of-choice", "this gains your choice of flying or lifelink"),
    ("gains-keyword-of-choice", "this gains your choice of first strike, vigilance, or trample"),
    ("pt-swap-choice", "this gets +1/-1 or -1/+1"),
    ("pt-swap-choice", "this gets +2/-2 or -2/+2"),
    (
        "cant-be-targeted-by-quality",
        "this can't be the target of white spells or abilities from white sources",
    ),
    ("cant-be-targeted-by-quality", "this can't be the target of aura spells"),
    ("protection-keeps-attached", "this effect doesn't remove this aura"),
    (
        "protection-keeps-attached",
        "this effect doesn't remove auras already attached to those artifacts",
    ),
    ("damage-amount-instead-if", "this deals 5 damage instead if a creature died this turn"),
    ("damage-amount-instead-if", "this deals X plus 2 damage instead"),
    (
        "damage-unless-punisher",
        "this deals 3 damage to that player unless they put a -1/-1 counter on a creature they control",
    ),
    (
        "damage-unless-punisher",
        "this deals 2 damage to that player unless they sacrifice a creature of their choice",
    ),
    (
        "damage-unless-punisher",
        "each opponent loses 3 life unless that player sacrifices a nonland permanent of their choice or discards a card",
    ),
    ("damage-to-each-of-n-targets", "this deals X damage to each of up to three targets"),
    ("damage-to-each-of-n-targets", "this deals 6 damage to each of up to six targets"),
    ("damage-to-each-of-n-targets", "this deals 2 damage to each of two targets"),
    ("damage-to-each-of-n-targets", "this deals five times X damage to each of up to X targets"),
    (
        "has-abilities-of-others",
        "as long as this is on the battlefield, it has all activated abilities of all creature cards in all graveyards",
    ),
    (
        "has-abilities-of-others",
        "as long as the top card of your library is a Goblin card, this has all activated abilities of that card",
    ),
    ("protection-from-chosen-or-each", "this has protection from the chosen player"),
    (
        "protection-from-chosen-or-each",
        "this has protection from each color among permanents you control",
    ),
    ("protection-from-chosen-or-each", "you have protection from each of your opponents"),
    (
        "protection-from-chosen-or-each",
        "you and creatures you control have protection from the chosen card type",
    ),
    (
        "delayed-trigger-for-duration",
        "until end of turn, whenever a creature you control deals combat damage to a player, investigate",
    ),
    (
        "delayed-trigger-for-duration",
        "until your next turn, whenever a creature attacks you or a planeswalker you control, it gets -1/-0",
    ),
    (
        "delayed-trigger-for-duration",
        "until end of turn, whenever a player taps an Island for mana, that player adds an additional {U}",
    ),
    (
        "mana-production-replacement",
        "if a land is tapped for mana, it produces {B} instead of any other type",
    ),
    (
        "mana-production-replacement",
        "if a land is tapped for two or more mana, it produces {C} instead of any other type",
    ),
    (
        "mana-production-replacement",
        "until end of turn, if you tap a land you control for mana, it produces {U} instead of any other type",
    ),
    (
        "mana-production-replacement",
        "if tapped for mana, Plains produce {R}, Swamps produce {G}, Mountains produce {W}, and Forests produce {B} instead of any other type",
    ),
    (
        "mana-production-replacement",
        "until end of turn, lands tapped for mana produce mana of the chosen color instead of any other color",
    ),
    ("draw-replacement", "if a player would draw a card, that player skips that draw instead"),
    (
        "draw-replacement",
        "if you would draw a card while your library has no cards in it, you win the game instead",
    ),
    (
        "draw-replacement",
        "until end of turn, if target player would draw a card, instead that player skips that draw and you draw a card",
    ),
    (
        "damage-event-replacement",
        "if a source would deal 4 or more damage to a permanent or player, that source deals 3 damage to that permanent or player instead",
    ),
    (
        "damage-event-replacement",
        "if damage would be dealt to this, put that many +1/+1 counters on it instead",
    ),
    (
        "damage-event-replacement",
        "if a source you control would deal noncombat damage to a creature an opponent controls, put that many -1/-1 counters on that creature instead",
    ),
    ("life-gain-replacement", "if you would gain life, draw that many cards instead"),
    ("life-gain-replacement", "if a player would gain life, that player gains no life instead"),
    (
        "enters-replacement",
        "if a nontoken creature would enter and it wasn't cast, exile it instead",
    ),
    (
        "enters-replacement",
        "until end of turn, if a creature would enter and it wasn't cast, exile it instead",
    ),
    ("action-amount-replacement", "if you would proliferate, proliferate twice instead"),
    (
        "action-amount-replacement",
        "if you would create a Clue, Food, or Treasure token, instead create one of each",
    ),
    (
        "action-amount-replacement",
        "if you would scry a number of cards, draw that many cards instead",
    ),
    (
        "discarded-to-battlefield",
        "if a spell or ability an opponent controls causes you to discard this, put it onto the battlefield instead of putting it into your graveyard",
    ),
    ("regenerate-replacement", "if this would be destroyed, regenerate it"),
    (
        "self-shuffle-instead-of-graveyard",
        "if this would be put into a graveyard from anywhere, reveal this and shuffle it into its owner's library instead",
    ),
    (
        "alternative-effect-if",
        "if there are seven or more cards in your graveyard, instead destroy all enchantments",
    ),
    (
        "alternative-effect-if",
        "if you control a creature with power 4 or greater, counter that spell instead",
    ),
    (
        "alternative-effect-if",
        "if you had a land enter the battlefield under your control this turn, draw three cards instead",
    ),
    (
        "alternative-effect-if",
        "if at least three red mana was spent to cast this, it deals 4 damage instead",
    ),
    ("spell-count-limit", "each player can't cast more than one non- Phyrexian spell each turn"),
    ("draw-count-limit", "each player can't draw more than one card each turn"),
    ("additional-land-plays", "each player may play an additional land during each of their turns"),
    (
        "grants-keyword-to-cards",
        "each non-lesson instant and sorcery card in your graveyard has flashback",
    ),
    (
        "grants-keyword-to-cards",
        "each creature card in your graveyard that's a Cleric, Rogue, Warrior, and/or Wizard has unearth {1}{B}",
    ),
    (
        "grants-keyword-to-cards",
        "each Vampire creature card you own that isn't on the battlefield has madness",
    ),
    (
        "grants-keyword-to-cards",
        "each spell you cast that's exactly three colors has replicate {3}",
    ),
    ("grants-keyword-to-cards", "each saga spell you cast has replicate"),
    ("separate-into-piles", "each opponent separates the creatures they control into two piles"),
    ("separate-into-piles", "each player separates all nontoken lands they control into two piles"),
    ("skip-step", "each opponent skips their next untap step"),
    ("skip-step", "each player skips their untap step"),
    (
        "becomes-choice-of-characteristics",
        "as this enters, it becomes your choice of a 3/3 creature, a 2/2 creature with flying, or a 1/6 creature with defender",
    ),
    (
        "conditional-becomes-creature",
        "as long as you control five or more enchantments, each other non-aura enchantment you control is a creature in addition to its other types",
    ),
    (
        "conditional-becomes-creature",
        "as long as this has one or more loyalty counters on him, he's a 3/4 Ninja creature",
    ),
    (
        "conditional-becomes-creature",
        "as long as enchanted permanent is a vehicle, it's a creature in addition to its other types",
    ),
    (
        "conditional-becomes-creature",
        "as long as you control eight or more permanents named this, this vehicle is an artifact creature",
    ),
    ("pay-life-as-enters", "as this enters, pay any amount of life"),
    ("secretly-choose-opponent", "as this enters, secretly choose an opponent"),
    (
        "enters-under-opponents-control",
        "this enters under the control of an opponent of your choice",
    ),
    ("spell-cant-be-copied", "this can't be copied"),
    ("attack-each-player-once", "this can't attack a player it has already attacked this turn"),
    ("each-player-chooses-objects", "each player chooses three permanents they control"),
    (
        "each-player-chooses-objects",
        "each player chooses from among the permanents they control an artifact, a creature, an enchantment",
    ),
    (
        "each-player-chooses-objects",
        "each opponent chooses a permanent they control of each permanent type",
    ),
    ("each-player-chooses-objects", "each player chooses a color"),
    ("level-band-pt", "4/4"),
    ("level-band-pt", "0/1"),
    ("flip-permanent", "flip it"),
    ("flip-permanent", "you may flip it"),
    ("flip-permanent", "flip this creature"),
    ("becomes-prepared", "it becomes prepared"),
    ("chosen-name-cant-be-cast", "spells with the chosen name can't be cast"),
    ("chosen-name-cant-be-cast", "your opponents can't cast spells with the chosen name"),
    (
        "chosen-name-cant-be-activated",
        "activated abilities of sources with the chosen name can't be activated unless they're mana abilities",
    ),
    ("entering-doesnt-trigger", "creatures entering don't cause abilities to trigger"),
    ("target-damaged-this-turn", "destroy target creature that was dealt damage this turn"),
    (
        "target-damaged-this-turn",
        "this deals 3 damage to target creature that was dealt damage this turn",
    ),
    ("target-damaged-this-turn", "destroy target creature that dealt damage to you this turn"),
    ("targets-from-single-graveyard", "exile up to two target cards from a single graveyard"),
    (
        "graveyard-cards-untargetable",
        "cards in graveyards can't be the targets of spells or abilities",
    ),
    ("play-with-revealed", "players play with their hands revealed"),
    ("play-with-revealed", "players play with the top card of their libraries revealed"),
    ("end-the-turn", "end the turn"),
    ("enchanted-land-is-basic-type", "enchanted land is an Island"),
    (
        "cast-not-in-first-turns",
        "you can't cast this during your first, second, or third turns of the game",
    ),
    ("becomes-prepared", "target creature becomes prepared"),
    (
        "owner-puts-top-or-bottom",
        "target creature's owner puts it on their choice of the top or bottom of their library",
    ),
    ("counter-activated-ability", "counter target activated ability"),
    ("shuffle-graveyard-into-library", "target player shuffles their graveyard into their library"),
    ("mana-of-different-colours", "{t}: add two mana of different colors"),
    ("mana-in-any-combination", "add x mana in any combination of {r} and/or {g}"),
    (
        "text-change-word",
        "change the text of target spell or permanent by replacing all instances of one color word with another",
    ),
    ("reveal-from-opening-hand", "you may reveal this card from your opening hand"),
    (
        "create-mite-token",
        'create a 1/1 colorless phyrexian mite artifact creature token with toxic 1 and "this token can\'t block."',
    ),
    ("enchanted-creatures-you-control-get", "creatures you control that are enchanted get +1/+1"),
    ("target-must-be-blocked", "target creature must be blocked this turn if able"),
    ("maximum-hand-size-change", "your maximum hand size is two"),
    (
        "owner-puts-top-or-bottom",
        "the owner of target nonland permanent puts it on their choice of the top or bottom of their library",
    ),
    ("legend-rule-off", 'the "legend rule" doesn\'t apply to permanents you control'),
    ("legend-rule-off", 'the "legend rule" doesn\'t apply'),
    ("nonbasic-lands-are-type", "nonbasic lands are mountains"),
    ("players-cant-search-libraries", "players can't search libraries"),
    ("additional-beginning-phase", "there is an additional beginning phase after this phase"),
    ("cant-cast-during-combat", "your opponents can't cast spells during combat"),
    (
        "effect-instead-if",
        "add {B}{B}{B}{B}{B} instead if there are seven or more cards in your graveyard",
    ),
    ("effect-instead-if", "destroy those creatures instead if you have no cards in hand"),
    (
        "effect-instead-if",
        "this deals 3 damage to each of those permanents and/or players instead if there are seven or more cards in your graveyard",
    ),
    (
        "effect-instead-if",
        "each player sacrifices all lands they control instead if there are seven or more cards in your graveyard",
    ),
    (
        "effect-instead-if",
        "put that card onto the battlefield instead of putting it into your hand if a creature died this turn",
    ),
    ("more-modes-if", "if this spell was cast using teamwork, choose both instead"),
    ("more-modes-if", "if you have exactly 13 life, you may choose both instead"),
    (
        "upkeep-pay-or-lose",
        "at the beginning of your next upkeep, pay {3}{U}{U}. if you don't, you lose the game",
    ),
    (
        "upkeep-pay-or-lose",
        "at the beginning of your next upkeep, pay {2}{G}{G}. if you don't, you lose the game",
    ),
    (
        "mana-at-next-main-phase",
        "at the beginning of your next main phase, add an amount of {C} equal to that spell's mana value",
    ),
    ("mana-at-next-main-phase", "add {R} at the beginning of your next main phase this turn"),
    ("enchant-described-object", "enchant creature, land, or planeswalker"),
    ("enchant-described-object", "enchant red or green creature"),
    ("enchant-described-object", "enchant creature with another aura attached to it"),
    (
        "return-with-lesser-mana-value",
        "return to your hand target artifact card in your graveyard with lesser mana value",
    ),
    (
        "return-with-lesser-mana-value",
        "return another target creature card with lesser mana value from your graveyard to the battlefield",
    ),
    (
        "unless-pays-described-amount",
        "draw a card unless that player pays {X}, where X is this creature's power",
    ),
    (
        "unless-pays-described-amount",
        "counter target spell unless its controller pays {X}, where X is your devotion to blue",
    ),
    (
        "unless-name-is-shared",
        "if it doesn't have the same name as another creature you control or a creature card in your graveyard, draw a card",
    ),
    (
        "copy-then-return-spell",
        "copy target instant or sorcery spell, then return it to its owner's hand. you may choose new targets for the copy",
    ),
    (
        "return-distinct-mana-values",
        "return from your graveyard to the battlefield any number of target creature cards that each have a different mana value X or less",
    ),
    (
        "keep-some-sacrifice-rest",
        "each player puts a vow counter on a creature they control and sacrifices the rest",
    ),
    (
        "keep-some-sacrifice-rest",
        "that player chooses up to two creatures they control, then sacrifices the rest",
    ),
    (
        "restriction-while-counter-remains",
        "each of those creatures can't attack you or planeswalkers you control for as long as it has a vow counter on it",
    ),
    ("reveal-until", "Reveal cards from the top of your library until you reveal a creature card."),
    (
        "reveal-until",
        "Its controller reveals cards from the top of their library until they reveal a creature card.",
    ),
    ("reveal-until", "Reveal cards from the top of your library until you reveal two land cards."),
    (
        "reveal-until",
        "Reveal cards from the top of your library until you reveal a card of the chosen kind.",
    ),
    ("any-number-of-target-players", "Any number of target players each discard a card."),
    (
        "return-self-attached",
        "Return this card from your graveyard to the battlefield attached to that creature.",
    ),
    (
        "exiled-name-cant-be-cast",
        "Your opponents can't cast spells with the same name as the exiled card.",
    ),
    ("counter-spell-that-targets", "Counter target spell that targets a permanent you control."),
    ("lace-colour", "Target spell or permanent becomes red."),
    ("change-target-of-spell", "Change the target of target spell that targets only this."),
    (
        "commander-creatures-have",
        'Commander creatures you own have "Whenever this creature attacks, draw a card."',
    ),
    (
        "planeswalkers-have-loyalty-ability",
        'Planeswalkers you control have "[-4]: Create a 4/4 green Beast creature token with trample."',
    ),
    (
        "same-is-true-off-battlefield",
        "The same is true for creature spells you control and creature cards you own that aren't on the battlefield.",
    ),
    ("pay-any-number-of-times", "You may pay {1}{G} any number of times."),
    ("pay-any-number-of-times", "pay {G} up to three times"),
    (
        "target-becomes-creature",
        "Until end of turn, target artifact token you control becomes a 3/1 Construct artifact creature with flying.",
    ),
    (
        "target-becomes-creature",
        "target land you control becomes a 3/3 Elemental creature with haste that's still a land",
    ),
    (
        "target-becomes-creature",
        "each noncreature artifact you control becomes a 4/4 artifact creature",
    ),
    (
        "becomes-creature-with-quoted-ability",
        'Until end of turn, this land becomes a 3/3 red and green Elemental creature with "Whenever this creature attacks, put a +1/+1 counter on it." It\'s still a land.',
    ),
    (
        "becomes-creature-with-quoted-ability",
        '{1}{B}{R}: Until end of turn, this land becomes a 2/2 black and red Elemental creature with "{X}: This creature gets +X/+0 until end of turn." It\'s still a land.',
    ),
    (
        "becomes-creature-with-quoted-ability",
        'until end of turn, enchanted Plains becomes a 2/5 white Spirit creature with "Whenever this creature deals damage, its controller gains that much life." it\'s still a land',
    ),
    (
        "becomes-creature-with-quoted-ability",
        "target land you control becomes a creature with haste and \"This creature's power and toughness are each equal to the number of lands you control.\" it's still a land",
    ),
    (
        "damage-to-described-recipients",
        "this deals 2 damage to target creature and each other creature that shares a color with it",
    ),
    (
        "damage-to-described-recipients",
        "it deals 3 damage to the player or planeswalker it's attacking",
    ),
    (
        "damage-to-described-recipients",
        "this deals X damage to that player, where X is 4 minus the number of cards in their hand",
    ),
    (
        "counters-on-described-recipients",
        "put a +1/+1 counter on each of up to X target creatures you control",
    ),
    (
        "counters-on-described-recipients",
        "put a +1/+1 counter on each creature that attacked this turn",
    ),
    (
        "counters-on-described-recipients",
        "put a +0/+1 counter or a +1/+0 counter on target creature",
    ),
    (
        "create-described-tokens",
        "create a 2/2 green Wolf creature token, a 3/3 green Beast creature token",
    ),
    ("create-described-tokens", "create a 2/2 Elemental creature token that's all colors"),
    (
        "create-described-tokens",
        'create a 2/2 white Human Knight creature token with "This token gets +2/+2 as long as an artifact entered the battlefield under your control this turn."',
    ),
    (
        "return-up-to-described",
        "return up to three target creature cards with total mana value 3 or less from your graveyard to the battlefield",
    ),
    ("return-up-to-described", "return up to X target cards from your graveyard to your hand"),
    (
        "attached-object-static",
        "equipped creature gets +1/+1, is a Ninja in addition to its other types",
    ),
    ("attached-object-static", "enchanted permanent is a colorless Forest land"),
    ("attached-object-static", "equipped creatures you control have flying and haste"),
    (
        "attached-object-static",
        'equipped creature has "{T}, Unattach CARDNAME: Tap target creature."',
    ),
    (
        "attached-object-static",
        "Enchanted creature gets +2/+2 as long as it's a Vampire. Otherwise, it gets -2/-2.",
    ),
    (
        "attached-object-static",
        "Enchanted creature gets +1/+2 as long as it's white. Otherwise, it gets -2/-1.",
    ),
    (
        "attached-object-static",
        "Enchanted creature gets +2/+2 as long as it's an enchantment. Otherwise, it gets -2/-2.",
    ),
    (
        "attached-object-static",
        "Enchanted creature gets +2/+2 as long as it's a Human. Otherwise, it can't attack or block.",
    ),
    (
        "attached-object-static",
        "Enchanted creature gets +2/+2 as long as it's a Detective you control. Otherwise, it has base power and"
        " toughness 1/1 and can't block Detectives.",
    ),
    ("destroy-up-to-described", "destroy up to one target artifact, up to one target creature"),
    ("destroy-up-to-described", "destroy up to X target artifacts and/or enchantments"),
    ("move-described-target", "exile target black or red permanent"),
    (
        "move-described-target",
        "exile target creature and all other creatures with the same name as that creature",
    ),
    (
        "move-described-target",
        "return target white or black creature you control to its owner's hand",
    ),
    ("player-moves-own-objects", "target opponent exiles a card from their hand"),
    (
        "player-moves-own-objects",
        "each player returns two land cards from their graveyard to the battlefield",
    ),
    (
        "player-moves-own-objects",
        "target player sacrifices half the permanents they control of their choice, rounded down",
    ),
    (
        "damage-to-described-recipients",
        "Target creature you control deals damage equal to its power to each other creature and each opponent.",
    ),
    (
        "enters-tapped-unless-early-turn",
        "This land enters tapped unless it's your first, second, or third turn of the game.",
    ),
    (
        "control-searching-opponents",
        "You control your opponents while they're searching their libraries.",
    ),
    (
        "boast-twice",
        "Creatures you control can boast twice during each of your turns rather than once.",
    ),
    ("it-becomes-creature", "it becomes a 3/5 Spider creature with reach"),
    (
        "it-becomes-creature",
        "it becomes a 3/3 Spirit creature with flying in addition to its other types",
    ),
    (
        "villainous-choice",
        "each opponent faces a villainous choice - that opponent discards all the cards in their hand, or this deals damage to that player equal to the number of cards in their hand",
    ),
    (
        "shuffle-hand-into-library",
        "each player shuffles the cards from their hand into their library",
    ),
    ("draw-that-many", "draws that many cards"),
    ("draw-that-many", "draw that many cards plus one"),
    (
        "saddles-crews-as-though-greater",
        "This creature saddles Mounts and crews Vehicles as though its power were 2 greater.",
    ),
    ("assigns-no-combat-damage", "this assigns no combat damage this turn"),
]


@pytest.mark.parametrize(("kind", "words"), MATCHES)
def test_matches(kind, words):
    found = dummies.whole(words)
    assert found is not None and found.name == kind, (words, found and found.name)


NON_MATCHES = [
    "until end of turn, target creature becomes a Dragon with base power and toughness 4/4, loses all abilities, and gains flying",
    "this becomes a copy of target creature until end of turn",
    "target Mount you control becomes saddled until end of turn",
    "this creature enters with a +1/+1 counter on it",
    "creatures can't attack you unless their controller pays {2} for each",
    "this deals 2 damage to each creature",
    "equip {2}",
    "suspend 4 - {U}",
    "bloodthirst 2",
    "modular 3",
    "this creature can't attack unless you control another creature",
    "enchant creature",
    "enchant player",
    "counter target spell unless its controller pays {X}",
    "each player sacrifices a creature of their choice",
    "if a creature died this turn, draw a card",
    "add {R}",
    "choose both",
    "enchanted land is tapped",
    "reveal cards from the top of your library until you reveal a creature card, then put that card into your hand",
    "end the turn after this one",
    "create a 4/4 token",
    "flip a coin",
    "this creature becomes prepared",
    "you may spend mana",
    "this deals 3 damage to any target",
    "this has flying",
    "this is a creature",
    "each player draws a card",
    "if you do, draw a card",
    "if a creature died this turn, draw a card",
    "until end of turn, target creature gets +1/+1",
    'until end of turn, this becomes a copy of target creature with "{T}: Add {G}."',
    'until end of turn, target creature gains "{T}: Add {G}."',
    "it deals that much damage to each other opponent",
    'create a 1/1 red Satyr creature token with "This token can\'t block." if the creature had power 4 or greater, create two of those tokens instead',
    "put a +1/+1 counter on target creature",
    "enchanted creature gets +2/+2",
    "equipped creature has flying",
    "destroy target creature",
    "exile target creature an opponent controls until this leaves the battlefield",
    "each opponent sacrifices a creature of their choice",
    "target creature becomes a copy of another target creature",
    "it becomes a 4/4 creature until end of turn",
    "target creature becomes the target of an ability",
    # The opposite-halves wording the engine doesn't build (a condition that isn't a quality of the creature).
    "Enchanted creature gets +3/+0 as long as it's attacking. Otherwise, it gets -2/-1.",
    "Enchanted creature has double strike as long as it's an enchantment. Otherwise, prevent all damage that would be dealt by enchanted creature.",
]


@pytest.mark.parametrize("words", NON_MATCHES)
def test_leaves_alone(words):
    found = dummies.whole(words)
    assert found is None or found.name not in {d.name for d in m_tail.DUMMIES}, (
        words,
        found and found.name,
    )


RIDERS = [
    (
        "chain-copy-offer",
        "Return target nonland permanent to its owner's hand. Then that permanent's controller may sacrifice a land of their"
        " choice. If the player does, they may copy this spell and may choose a new target for that copy.",
    ),
    (
        "chain-copy-offer",
        "This deals 3 damage to any target. Then that player or that permanent's controller may pay {R}{R}. If the player"
        " does, they may copy this spell and may choose a new target for that copy.",
    ),
    (
        "for-each-moved-this-way",
        "Exile X target creatures. For each creature exiled this way, its controller creates a 2/2 green Boar creature token.",
    ),
    (
        "for-each-moved-this-way",
        "Destroy all creatures. For each creature destroyed this way, its controller creates a 2/2 black Phyrexian creature token.",
    ),
    (
        "mana-at-next-main-phase",
        "Counter target spell. At the beginning of your next main phase, add an amount of {C} equal to that spell's mana value.",
    ),
]


@pytest.mark.parametrize(("kind", "words"), RIDERS)
def test_riders(kind, words):
    found = dummies.rider(words)
    assert found is not None and found[0].name == kind, (words, found and found[0].name)


def test_each_kind_cites_a_rule():
    for d in m_tail.DUMMIES:
        assert d.rule and d.needs and (d.whole or d.rider), d.name


def test_no_kind_is_registered_twice():
    names = [d.name for d in dummies.DUMMIES]
    assert sorted(n for n in set(names) if names.count(n) > 1) == []
