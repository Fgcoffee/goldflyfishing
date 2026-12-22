"""Family N1 placeholder kinds: zone moves the grammar can't read
(mtgfish/parser/families/n1_zones.py). Phrases are from reading-gap pack 1,
with the card's name already "this"."""

from __future__ import annotations

import pytest

from mtgfish.parser import dummies
from mtgfish.parser.families import n1_zones

MATCHES = [
    (
        "put-into-library-nth-from-top",
        "for each opponent, put up to one target nonland permanent that player controls into its owner's library third from the top",
    ),
    (
        "put-into-library-nth-from-top",
        "put target nonland permanent into its owner's library just beneath the top x cards of that library",
    ),
    (
        "put-into-library-nth-from-top",
        "that player puts that card into their library third from the top",
    ),
    ("put-into-library-nth-from-top", "put that card third from the top"),
    (
        "owner-puts-second-from-top-or-bottom",
        "the owner of target nonland permanent puts it into their library second from the top or on the bottom",
    ),
    (
        "owner-puts-second-from-top-or-bottom",
        "target nonland permanent's owner puts it into their library second from the top or on the bottom",
    ),
    (
        "owner-puts-second-from-top-or-bottom",
        "the owner of target creature or enchantment puts it into their library second from the top or on the bottom",
    ),
    (
        "put-on-top-or-bottom-by-choice",
        "the owner of up to one other target nonland permanent puts it on their choice of the top or bottom of their library",
    ),
    (
        "put-on-top-or-bottom-by-choice",
        "target creature or spacecraft's owner puts it on their choice of the top or bottom of their library",
    ),
    (
        "put-on-top-or-bottom-by-choice",
        "put it on your choice of the top or bottom of its owner's library",
    ),
    ("mill-half-library", "target opponent mills half their library, rounded down"),
    ("mill-half-library", "target player mills half their library, rounded down"),
    ("mill-half-library", "defending player mills half their library, rounded up"),
    (
        "move-cards-put-there-this-turn",
        "return to your hand all cards in your graveyard that you cycled or discarded this turn",
    ),
    (
        "move-cards-put-there-this-turn",
        "return to your hand all creature cards that were put into your graveyard from the battlefield this turn",
    ),
    (
        "move-cards-put-there-this-turn",
        "return to the battlefield all permanent cards in your graveyard that were put there from the battlefield this turn",
    ),
    (
        "move-cards-put-there-this-turn",
        "put onto the battlefield under your control all creature cards in all graveyards that were put there from the battlefield this turn",
    ),
    (
        "move-cards-put-there-this-turn",
        "put target land card in a graveyard that was milled this turn onto the battlefield tapped under your control",
    ),
    (
        "return-exiled-with-this-to-battlefield",
        "put a creature card exiled with this vehicle onto the battlefield under your control",
    ),
    (
        "return-exiled-with-this-to-battlefield",
        "return two cards exiled with this saga to the battlefield under their owners' control and put the rest on the bottom of their owners' libraries",
    ),
    (
        "return-exiled-with-this-to-battlefield",
        "return the exiled card to the battlefield under its owner's control",
    ),
    ("return-exiled-with-this-to-hand", "return all cards exiled with this to their owner's hand"),
    (
        "return-exiled-with-this-to-hand",
        "return this saga and the exiled card to their owner's hand",
    ),
    ("return-exiled-with-this-to-hand", "return the exiled cards to their owners' hands"),
    (
        "put-exiled-with-this-into-graveyard",
        "put all cards exiled with this into their owner's graveyard",
    ),
    (
        "put-exiled-with-this-into-graveyard",
        "put all cards exiled with it into their owner's graveyard",
    ),
    (
        "put-exiled-with-this-into-graveyard",
        "put a card exiled with this into its owner's graveyard",
    ),
    (
        "put-graveyard-card-under-your-control",
        "for each opponent, you may put up to one target creature card from that player's graveyard onto the battlefield under your control",
    ),
    (
        "put-graveyard-card-under-your-control",
        "put target artifact or creature card with mana value x from an opponent's graveyard onto the battlefield tapped under your control",
    ),
    (
        "put-graveyard-card-under-your-control",
        "target opponent puts a creature card of their choice from their graveyard onto the battlefield under your control",
    ),
    (
        "put-card-from-hand-or-graveyard-onto-battlefield",
        "put a land card from your hand or graveyard onto the battlefield tapped",
    ),
    (
        "put-card-from-hand-or-graveyard-onto-battlefield",
        "put a creature card from your hand that shares a creature type with each creature tapped this way onto the battlefield",
    ),
    (
        "put-card-from-hand-or-graveyard-onto-battlefield",
        "put a creature card and/or a land card from your hand onto the battlefield",
    ),
    (
        "put-card-from-hand-or-graveyard-onto-battlefield",
        "put up to x land cards from your hand and/or graveyard onto the battlefield tapped",
    ),
    (
        "put-aura-or-equipment-onto-battlefield-attached",
        "put an aura or equipment card from your hand or graveyard onto the battlefield attached to this",
    ),
    (
        "put-aura-or-equipment-onto-battlefield-attached",
        "put target aura card from a graveyard onto the battlefield under your control attached to a creature you control",
    ),
    (
        "put-aura-or-equipment-onto-battlefield-attached",
        "return any number of target aura and/or equipment cards from your graveyard to the battlefield attached to enchanted creature",
    ),
    (
        "put-aura-or-equipment-onto-battlefield-attached",
        "put onto the battlefield attached to it any number of aura cards that could enchant it from your graveyard and/or hand",
    ),
    ("put-aura-or-equipment-onto-battlefield-attached", "only creatures can be enchanted this way"),
    (
        "shuffle-target-graveyard-cards-into-library",
        "target player shuffles any number of target cards from their graveyard into their library",
    ),
    (
        "shuffle-target-graveyard-cards-into-library",
        "shuffle any number of target cards from your graveyard into your library",
    ),
    (
        "shuffle-target-graveyard-cards-into-library",
        "shuffle all creature cards from target player's graveyard into that player's library",
    ),
    (
        "shuffle-target-graveyard-cards-into-library",
        "choose three cards in each graveyard. their owners shuffle those cards into their libraries",
    ),
    (
        "shuffle-permanent-into-owners-library",
        "shuffle target nontoken permanent you control into its owner's library",
    ),
    (
        "shuffle-permanent-into-owners-library",
        "its owner shuffles him into their library and draws three cards",
    ),
    (
        "shuffle-permanent-into-owners-library",
        "the owner of up to one target creature draws two cards, then shuffles that creature into their library",
    ),
    (
        "return-permanent-you-control-of-stated-kind",
        "return a green or white creature you control to its owner's hand",
    ),
    (
        "return-permanent-you-control-of-stated-kind",
        "return another permanent you control that shares a permanent type with it to its owner's hand",
    ),
    (
        "return-permanent-you-control-of-stated-kind",
        "they return a land they control to its owner's hand",
    ),
    (
        "return-all-described-to-hands",
        "return all creatures to their owners' hands except for krakens, leviathans, octopuses, and serpents",
    ),
    (
        "return-all-described-to-hands",
        "return each nonland permanent that's not historic to its owner's hand",
    ),
    ("return-all-described-to-hands", "return all artifacts target player owns to their hand"),
    ("destroy-all-described", "destroy all non- dinosaur creatures"),
    ("destroy-all-described", "destroy all other permanents except for lands and tokens"),
    ("destroy-all-described", "destroy all creatures and planeswalkers except for commanders"),
    ("exile-all-described", "exile all nonland permanents that aren't legendary"),
    ("exile-all-described", "exile this and each artifact and creature your opponents control"),
    (
        "exile-all-described",
        "exile all creatures except those that share a creature type with a creature that convoked this spell, all artifacts, and all enchantments",
    ),
    (
        "exile-all-described",
        "exile all artifacts, creatures, and lands from the battlefield, all cards from all graveyards, and all cards from all hands",
    ),
    ("exile-whole-zone", "exile all cards from target player's library"),
    ("exile-whole-zone", "exile all opponents' graveyards"),
    ("exile-whole-zone", "exile any number of target players' graveyards"),
    ("exile-whole-zone", "exile all but the bottom card of target player's library"),
    ("remove-objects-made-with-this", "exile all tokens created with it"),
    ("remove-objects-made-with-this", "exile the token"),
    ("remove-objects-made-with-this", "exile the creature put onto the battlefield with this"),
    (
        "exile-targets-on-battlefield-or-in-graveyards",
        "exile up to three other target creatures from the battlefield and/or creature cards from graveyards",
    ),
    (
        "exile-targets-on-battlefield-or-in-graveyards",
        "exile up to one target nonland permanent and up to one target nonland permanent card from a graveyard",
    ),
    (
        "exile-targets-on-battlefield-or-in-graveyards",
        "exile up to x other target creatures from the battlefield and/or creature cards from graveyards",
    ),
    (
        "targets-controlled-by-different-players",
        "exile any number of target creatures controlled by different players",
    ),
    (
        "targets-controlled-by-different-players",
        "exile up to two target artifacts and/or enchantments controlled by different players",
    ),
    (
        "targets-controlled-by-different-players",
        "exile any number of other target creatures controlled by different players until this leaves the battlefield",
    ),
    (
        "one-target-for-each-player",
        "for any number of opponents, destroy target nonland permanent that player controls",
    ),
    (
        "one-target-for-each-player",
        "for each player, choose up to one target creature card in that player's graveyard",
    ),
    (
        "one-target-for-each-player",
        "for each player, exile up to one target non-saga, nonland permanent that player controls until this saga leaves the battlefield",
    ),
    ("several-target-players-each", "two target players each draw a card"),
    ("several-target-players-each", "any number of target opponents each discard a card"),
    (
        "several-target-players-each",
        "any number of target players other than that player each draw cards equal to the number of curses attached to that player",
    ),
    ("maximum-hand-size-set", "your maximum hand size is twenty"),
    ("maximum-hand-size-set", "the chosen player's maximum hand size is four"),
    (
        "maximum-hand-size-set",
        "your maximum hand size is equal to the number of hour counters on this enchantment",
    ),
    (
        "maximum-hand-size-set",
        "as long as there are four or more card types among cards in your graveyard, each opponent's maximum hand size is equal to seven minus the number of those card types",
    ),
    (
        "search-players-library-and-exile",
        "{2}, {t}, sacrifice this artifact: search target player's library for three cards and exile them. then that player shuffles",
    ),
    (
        "search-players-library-and-exile",
        "search target player's library for three cards and exile them",
    ),
    (
        "search-players-library-and-exile",
        "search target player's library for a card and exile it. then that player shuffles",
    ),
    (
        "search-opponents-library-onto-battlefield",
        "search target opponent's library for a creature card and put that card onto the battlefield under your control. then that player shuffles",
    ),
    (
        "search-opponents-library-onto-battlefield",
        "for each tapped nonland permanent target opponent controls, search that player's library for a card with the same name as that permanent. put those cards onto the battlefield under your control, then that player shuffles",
    ),
    (
        "search-opponents-library-onto-battlefield",
        "search target opponent's library for a creature card and put that card onto the battlefield under your control",
    ),
    (
        "exile-same-name-from-graveyard-hand-and-library",
        "choose target card in a graveyard other than a basic land card. search its owner's graveyard, hand, and library for any number of cards with the same name as that card and exile them. then that player shuffles",
    ),
    (
        "exile-same-name-from-graveyard-hand-and-library",
        "exile all cards from target player's graveyard other than basic land cards. for each card exiled this way, search that player's library for all cards with the same name as that card and exile them. then that player shuffles",
    ),
    (
        "exile-same-name-from-graveyard-hand-and-library",
        "search its owner's graveyard, hand, and library for any number of cards with the same name as that card and exile them",
    ),
    (
        "exile-same-name-from-graveyard-hand-and-library",
        "for each card exiled this way, search that player's library for all cards with the same name as that card and exile them",
    ),
    (
        "replace-hand-by-search",
        "target opponent puts the cards from their hand on top of their library. search that player's library for that many cards. the player puts those cards into their hand, then shuffles",
    ),
    ("replace-hand-by-search", "search that player's library for that many cards"),
    ("replace-hand-by-search", "the player puts those cards into their hand, then shuffles"),
    (
        "search-library-into-graveyard",
        "search target player's library for up to three cards with flashback and put them into that player's graveyard. then the player shuffles",
    ),
    (
        "search-library-into-graveyard",
        "search target player's library for up to three cards with flashback and put them into that player's graveyard",
    ),
    ("split-found-cards", "put one into your hand and the other into your graveyard"),
    ("split-found-cards", "put the chosen cards into your graveyard and the rest into your hand"),
    (
        "split-found-cards",
        "shuffle the chosen cards into your library and put the rest into your hand",
    ),
    (
        "look-and-separate-into-piles",
        "they look at the top four cards of your library and separate them into a face-down pile and a face-up pile",
    ),
    (
        "look-and-separate-into-piles",
        "exile up to five target permanent cards from your graveyard and separate them into two piles",
    ),
    ("look-and-separate-into-piles", "an opponent separates those cards into two piles"),
    (
        "look-and-separate-into-piles",
        "separate all creature cards in your graveyard into two piles",
    ),
    (
        "look-and-separate-into-piles",
        "exile the top three cards of your library in a face-down pile, then exile the top three cards of your library in another face-down pile",
    ),
    ("choose-between-piles", "put that pile into your hand and the other into your graveyard"),
    ("choose-between-piles", "an opponent chooses one of those piles"),
    (
        "choose-between-piles",
        "look at the cards in each pile, then turn a pile of your choice face up",
    ),
    (
        "choose-between-piles",
        "exile the pile of an opponent's choice and return the other to the battlefield",
    ),
    ("choose-between-piles", "exile one of those piles"),
    (
        "choose-between-piles",
        "search the other pile for a card, put it into your hand, then shuffle the rest of that pile into your library",
    ),
    (
        "choose-between-piles",
        "put all cards from the pile of your choice onto the battlefield under your control and the rest into their owners' graveyards",
    ),
    (
        "return-any-number-described",
        "return any number of permanent cards with different names from your graveyard to the battlefield",
    ),
    (
        "return-any-number-described",
        "return x target creatures of the creature type of your choice to their owner's hand",
    ),
    (
        "return-any-number-described",
        "for each color, return up to one target creature card of that color from your graveyard to your hand",
    ),
    ("exile-targets-from-one-graveyard", "exile two target sorcery cards from a single graveyard"),
    ("exile-targets-from-one-graveyard", "exile x target cards from a single graveyard"),
    ("exile-targets-from-one-graveyard", "exile four target cards from a single graveyard"),
    (
        "exile-until-event",
        "exile target creature or enchantment you don't control until target enchantment you control leaves the battlefield",
    ),
    (
        "exile-until-event",
        "exile any number of other nontoken creatures you control until it leaves the battlefield",
    ),
    (
        "exile-until-event",
        "exile target creature an opponent controls until an opponent becomes the monarch",
    ),
    ("exile-up-to-described", "exile up to one target permanent that's one or more colors"),
    ("exile-up-to-described", "exile up to two target cards from that player's graveyard"),
    ("exile-up-to-described", "exile up to x target creatures"),
    ("exile-chosen-graveyard-cards", "exile an instant or sorcery card from each graveyard"),
    ("exile-chosen-graveyard-cards", "exile the bottom card of target player's graveyard"),
    ("exile-chosen-graveyard-cards", "exile a creature or planeswalker card from each graveyard"),
    (
        "this-and-another-move-together",
        "return this and target land card from your graveyard to the battlefield tapped",
    ),
    (
        "this-and-another-move-together",
        "return enchanted creature and all auras attached to that creature to their owners' hands",
    ),
    (
        "this-and-another-move-together",
        "return another target permanent you control and all auras you control attached to it to their owner's hand",
    ),
    (
        "return-in-stated-form",
        "return this from your graveyard to the battlefield face up or face down",
    ),
    (
        "return-in-stated-form",
        "return this to the battlefield transformed under your control attached to target opponent",
    ),
    ("return-in-stated-form", "return it to the battlefield flipped"),
    (
        "return-in-stated-form",
        "return it to the battlefield transformed under your control attached to target creature or planeswalker an opponent controls",
    ),
    (
        "return-at-players-next-step",
        "return it to the battlefield tapped under its owner's control at the beginning of their next upkeep",
    ),
    (
        "return-at-players-next-step",
        "return the first card to the battlefield under its owner's control at the beginning of the next end step",
    ),
    (
        "return-at-players-next-step",
        "return that card to the battlefield under its owner's control at the beginning of that player's next end step",
    ),
    ("move-this-from-stated-zone", "put this onto the battlefield from the command zone"),
    (
        "move-this-from-stated-zone",
        "return this from your graveyard or from exile to the battlefield tapped",
    ),
    ("move-this-from-stated-zone", "put this from your graveyard on top of your library"),
    (
        "return-target-when-it-dies-this-turn",
        "sacrifice this: when target creature is put into your graveyard this turn, return that card to the battlefield",
    ),
    (
        "return-target-when-it-dies-this-turn",
        "when target creature is put into your graveyard this turn, return that card to the battlefield",
    ),
    (
        "return-target-when-it-dies-this-turn",
        "{t}: when target creature other than this creature dies this turn, return that card to the battlefield under your control",
    ),
    ("put-described-on-library", "put all creatures on the bottom of their owners' libraries"),
    ("put-described-on-library", "put that card on the bottom of that player's library"),
    (
        "put-described-on-library",
        "put the top card of your graveyard on the bottom of your library",
    ),
    (
        "put-this-and-others-on-library-then-shuffle",
        "put this and each creature it's blocking on top of their owners' libraries, then those players shuffle",
    ),
    (
        "put-this-and-others-on-library-then-shuffle",
        "put this and each creature blocking or blocked by it on top of their owners' libraries, then those players shuffle",
    ),
    (
        "put-this-and-others-on-library-then-shuffle",
        "put this and target creature on top of their owners' libraries, then those players shuffle their libraries",
    ),
    (
        "player-puts-hand-cards-on-library",
        "target opponent puts the cards from their hand on top of their library",
    ),
    (
        "player-puts-hand-cards-on-library",
        "target player chooses three cards from their hand and puts them on top of their library in any order",
    ),
    (
        "player-puts-hand-cards-on-library",
        "target opponent puts a card from their hand on top of their library",
    ),
    (
        "bring-card-from-outside-the-game",
        "put a card you own from outside the game on top of your library",
    ),
    (
        "bring-card-from-outside-the-game",
        "shuffle up to four cards you own from outside the game into your library",
    ),
    ("bring-card-from-outside-the-game", "put a card you own from outside the game into your hand"),
    (
        "exile-until",
        "exile cards from the top of your library until you exile a nonland permanent card",
    ),
    ("exile-until", "exile cards from the top of your library until you exile a land card"),
    (
        "exile-until",
        "exiles cards from the top of their library until they exile a nonland card with a different name than that spell",
    ),
    (
        "reveal-until-into-graveyard",
        "each opponent reveals cards from the top of their library until they reveal x land cards, then puts all cards revealed this way into their graveyard",
    ),
    ("reveal-until-into-graveyard", "that player puts the revealed cards into their graveyard"),
    (
        "reveal-until-into-graveyard",
        "each opponent reveals cards from the top of their library until they reveal x land cards",
    ),
    (
        "reveal-until-into-graveyard",
        "that player puts all cards revealed this way into their graveyard",
    ),
    ("exile-from-library-described", "exile the top card of each opponent's library face down"),
    ("exile-from-library-described", "exile that many cards from the bottom of your library"),
    (
        "exile-from-library-described",
        "exile a card from the top of your library face down for each opponent you have",
    ),
    (
        "play-exiled-cards-for-duration",
        "for each of those cards, its owner may play it for as long as it remains exiled",
    ),
    (
        "play-exiled-cards-for-duration",
        "they may play those cards until the end of their next turn",
    ),
    (
        "play-exiled-cards-for-duration",
        "you may play those cards for as long as they remain exiled, and you may spend mana as though it were mana of any color to cast them",
    ),
    (
        "exile-instead-of-graveyard-as-it-resolves",
        "exile it instead of putting it into a graveyard as it resolves",
    ),
    (
        "exile-instead-of-graveyard-as-it-resolves",
        "exile that card with a dream counter on it instead of putting it into your graveyard as it resolves",
    ),
    (
        "exile-instead-of-graveyard-as-it-resolves",
        "exile that spell instead of putting it into its owner's graveyard as it resolves",
    ),
    (
        "cards-cant-enter-the-battlefield",
        "permanent cards in graveyards can't enter the battlefield",
    ),
    (
        "cards-cant-enter-the-battlefield",
        "creature cards in graveyards can't enter the battlefield",
    ),
    ("cards-cant-enter-the-battlefield", "lands can't enter the battlefield"),
    ("library-searches-limited", "your opponents can't search libraries"),
    (
        "library-searches-limited",
        "if an opponent would search a library, that player searches the top four cards of that library instead",
    ),
    ("reveal-drawn-card", "reveal the first card you draw on each of your turns"),
    ("reveal-drawn-card", "the chosen player reveals each card they draw"),
    ("reveal-drawn-card", "reveal the first card you draw each turn"),
    ("cycled-spell-trigger", "when you cycle this card, each opponent mills four cards"),
    ("cycled-spell-trigger", "when you cycle this card, destroy all artifacts and enchantments"),
    ("cycled-spell-trigger", "when you cycle this card, destroy all lands"),
    (
        "haunted-creature-dies-trigger",
        "when the creature this card haunts dies, target player discards a card",
    ),
    (
        "haunted-creature-dies-trigger",
        "when the creature this card haunts dies, destroy target nonwhite, nonblack creature. create a 1/1 white spirit creature token with flying",
    ),
    (
        "haunted-creature-dies-trigger",
        "when the creature this card haunts dies, you gain 1 life for each player",
    ),
    (
        "controller-sacrifices-named-permanent",
        "when this aura leaves the battlefield, enchanted permanent's controller sacrifices it",
    ),
    (
        "controller-sacrifices-named-permanent",
        "at the beginning of your upkeep, enchanted permanent's controller sacrifices a nonland permanent of their choice, then that player loses 1 life",
    ),
    (
        "controller-sacrifices-named-permanent",
        "-2: target creature's controller sacrifices it, then that player creates a 5/5 red dragon creature token with flying",
    ),
    (
        "instruction-unless-player-acts",
        "when this class enters, each opponent discards two cards unless they discard a nonland card",
    ),
    (
        "instruction-unless-player-acts",
        "for each creature, its controller sacrifices a permanent of their choice unless they pay {1}",
    ),
    (
        "instruction-unless-player-acts",
        "return two target creature cards from your graveyard to your hand unless any player pays {x}",
    ),
    (
        "instruction-unless-player-acts",
        "unless you pay {b}{b}{b}, tap this and sacrifice a land of an opponent's choice",
    ),
    (
        "instruction-unless-player-acts",
        "draw a card unless target opponent sacrifices a creature of their choice or pays 3 life",
    ),
    (
        "instruction-unless-player-acts",
        "return that card to your hand unless target opponent has this deal 3 damage to them",
    ),
    (
        "instruction-unless-player-acts",
        "that player returns a permanent they control to its owner's hand unless they pay 2 life",
    ),
    ("sacrifice-described", "sacrifice any number of artifacts, enchantments, and/or tokens"),
    ("sacrifice-described", "sacrifice a permanent that's one or more colors"),
    (
        "sacrifice-described",
        "that source's controller sacrifices that many permanents of their choice",
    ),
    (
        "sacrifice-described",
        "each player who controls the most lands sacrifices two lands of their choice",
    ),
    ("sacrifice-described", "their controllers sacrifice them"),
    (
        "defending-player-moves-own-permanents",
        "defending player exiles two permanents they control",
    ),
    (
        "defending-player-moves-own-permanents",
        "defending player sacrifices a creature with the least power among creatures they control",
    ),
    (
        "defending-player-moves-own-permanents",
        "defending player sacrifices a creature of their choice that's blocking it",
    ),
    ("discard-described", "discard one or more land cards"),
    ("discard-described", "target opponent discards half the cards in their hand, rounded down"),
    ("discard-described", "target player chooses a card in their hand and discards the rest"),
    (
        "discard-described",
        "at the beginning of enchanted player's end step, that player discards their hand",
    ),
    ("discard-described", "that opponent discards a card"),
    (
        "discard-chosen-from-shown-cards",
        "target player reveals two cards at random from their hand, then discards each nonland card revealed this way",
    ),
    (
        "discard-chosen-from-shown-cards",
        "target player reveals a number of cards from their hand equal to the number of allies you control",
    ),
    ("discard-chosen-from-shown-cards", "you choose two of them"),
    ("discard-chosen-from-shown-cards", "that player discards those cards"),
    (
        "discard-chosen-from-shown-cards",
        "whenever this creature deals combat damage to a player, look at that player's hand and choose a card from it. the player discards that card",
    ),
    ("assimilate", "assimilate target creature card from a graveyard"),
    (
        "assimilate",
        "for each opponent, assimilate up to one target creature card from that player's graveyard that was put there from the battlefield this turn",
    ),
    ("assimilate", "assimilate target creature card from an opponent's graveyard"),
    ("meld-pair", "meld them into brisela, voice of nightmares"),
    (
        "meld-pair",
        "at the beginning of your end step, if you both own and control this and a creature named bruna, the fading light, exile them, then meld them into brisela, voice of nightmares",
    ),
    ("meld-pair", "meld them into titania, gaea incarnate"),
    (
        "meld-pair",
        "at the beginning of your upkeep, if there are four or more land cards in your graveyard and you both own and control this and a land named argoth, sanctum of nature, exile them, then meld them into titania, gaea incarnate",
    ),
    ("morph-reveal-cost", "morph - reveal a black card in your hand"),
    ("morph-reveal-cost", "morph - reveal a blue card in your hand"),
    ("morph-reveal-cost", "morph - reveal a green card in your hand"),
    ("cumulative-upkeep-action", "cumulative upkeep - draw a card"),
    (
        "cumulative-upkeep-action",
        "cumulative upkeep - put two cards from a single graveyard on the bottom of their owner's library",
    ),
    ("cumulative-upkeep-action", "cumulative upkeep - add {r}"),
    ("equip-other-cost", "equip - pay {3} or discard a card"),
    ("equip-other-cost", "equip - pay {3} or remove a counter from this equipment"),
    ("equip-other-cost", "equip - pay 1 life for each card in your hand"),
    (
        "forecast-ability",
        "forecast - tap two untapped white and/or blue creatures you control, reveal this card from your hand: draw a card",
    ),
    (
        "forecast-ability",
        "forecast - {1}{u}, reveal this card from your hand: target creature becomes the color or colors of your choice until end of turn",
    ),
    (
        "forecast-ability",
        "forecast - {1}{w}, reveal this card from your hand: whenever target creature deals damage this turn, you gain that much life",
    ),
    (
        "case-solve-condition",
        "to solve - three or more creature cards were put into graveyards from anywhere this turn",
    ),
    (
        "case-solve-condition",
        "to solve - you've cast four or more instant and sorcery spells this turn",
    ),
    ("case-solve-condition", "to solve - you control no suspected skeletons"),
    (
        "graveyard-trigger-on-spell-card",
        "when you roll a natural 20, return this card from your graveyard to your hand",
    ),
    (
        "graveyard-trigger-on-spell-card",
        "whenever you put an art sticker on a creature, you may return this card from your graveyard to your hand",
    ),
    (
        "graveyard-trigger-on-spell-card",
        "whenever you scry, if you control an island, you may exile this card from your graveyard. if you do, draw a card",
    ),
    ("mill-described-amount", "each opponent mills fourteen cards"),
    ("mill-described-amount", "up to one target player mills cards equal to this's power"),
    (
        "mill-described-amount",
        "as this creature enters, mill three cards for each time it was kicked",
    ),
    ("draw-up-to", "each player may draw up to two cards"),
    ("draw-up-to", "for each card less than two a player draws this way, that player gains 2 life"),
    ("draw-up-to", "draw up to two cards"),
    ("investigate-counted-times", "investigate that many times"),
    (
        "investigate-counted-times",
        "you investigate x times, where x is one plus the number of opponents who investigated this way",
    ),
    (
        "catch-up-with-the-leader",
        "each player with fewer cards in hand than the player with the most cards in hand draws cards equal to the difference",
    ),
    (
        "catch-up-with-the-leader",
        "each player who controls fewer lands than the player who controls the most lands searches their library for a number of basic land cards less than or equal to the difference, puts those cards onto the battlefield tapped, then shuffles",
    ),
    ("look-at-players-hidden-cards", "you may look at defending player's hand"),
    ("look-at-players-hidden-cards", "look at a card at random in target player's hand"),
    (
        "look-at-players-hidden-cards",
        "look at target player's hand, the top card of that player's library, and any face-down creatures they control",
    ),
    ("player-reveals-top-card", "defending player reveals the top card of their library"),
    ("player-reveals-top-card", "that player puts it into their hand"),
    ("player-reveals-top-card", "each player reveals the top card of their library"),
    (
        "each-player-reveals-and-deploys",
        "each player reveals a number of cards from the top of their library equal to the number of nonland permanents they control, puts all permanent cards they revealed this way onto the battlefield, and puts the rest into their graveyard",
    ),
    (
        "each-player-reveals-and-deploys",
        "each player shuffles all permanents they own into their library, then reveals that many cards from the top of their library. each player puts all artifact, creature, and land cards revealed this way onto the battlefield, then does the same for enchantment cards, then puts all cards revealed this way that weren't put onto the battlefield on the bottom of their library",
    ),
    (
        "each-player-reveals-and-deploys",
        "each player reveals the top five cards of their library, puts all land cards revealed this way onto the battlefield tapped, and exiles the rest",
    ),
    (
        "cards-to-library-instead-of-graveyard",
        "if an effect causes you to discard a card, discard it, but you may put it on top of your library instead of into your graveyard",
    ),
    (
        "cards-to-library-instead-of-graveyard",
        "if a card would be put into enchanted player's graveyard from anywhere, instead that card is revealed and put on the bottom of that player's library",
    ),
    ("exchange-hand-with-zone", "exchange your hand and graveyard"),
    ("exchange-hand-with-zone", "exchange your hand and library, then shuffle"),
    ("put-same-counters", "they put the same number and kind of counters on this"),
    ("put-same-counters", "put the same number of each kind of counter on that creature"),
    ("put-same-counters", "put the same number and kind of counters on this"),
    ("put-two-kinds-of-counters", "put a +1/+1 counter and a double strike counter on this"),
    ("put-two-kinds-of-counters", "put two +1/+1 counters and a flying counter on target creature"),
    ("put-two-kinds-of-counters", "put a +1/+1 counter and a lifelink counter on target creature"),
    (
        "sacrificed-target-replaced-from-library",
        "{t}: target artifact creature's controller sacrifices it. that player may search their library for a noncreature artifact card, put it onto the battlefield, then shuffle",
    ),
    (
        "sacrificed-target-replaced-from-library",
        "the controller of target artifact sacrifices it, then reveals cards from the top of their library until they reveal an artifact card. that player puts that card onto the battlefield, then shuffles all other cards revealed this way into their library",
    ),
    (
        "sacrificed-target-replaced-from-library",
        "target permanent's controller sacrifices it. if the player does, they reveal cards from the top of their library until they reveal a permanent card that shares a card type with the sacrificed permanent, put that card onto the battlefield, then shuffle",
    ),
    ("cant-be-sacrificed", "you can't sacrifice treasure tokens"),
    ("cant-be-sacrificed", "this artifact can't be sacrificed"),
    (
        "cant-be-sacrificed",
        "triggered abilities you control can't cause you to sacrifice or exile creature tokens you control",
    ),
    ("others-enter-tapped", "creatures enchanted player controls enter tapped"),
    ("others-enter-tapped", "lands you control enter tapped this turn"),
    (
        "described-entering-doesnt-trigger",
        "artifacts and creatures entering the battlefield don't cause abilities to trigger",
    ),
    (
        "described-entering-doesnt-trigger",
        "creatures entering or dying don't cause abilities to trigger",
    ),
    (
        "described-entering-doesnt-trigger",
        "permanents entering don't cause abilities of permanents your opponents control to trigger",
    ),
    (
        "type-change-beyond-the-battlefield",
        "lands you control and land cards you own that aren't on the battlefield are deserts in addition to their other types",
    ),
    (
        "type-change-beyond-the-battlefield",
        "each creature card in your graveyard has the chosen creature type in addition to its other types",
    ),
    (
        "type-change-beyond-the-battlefield",
        "lands you control and land cards in your library are basic",
    ),
    (
        "other-players-play-exiled-cards",
        "during each player's turn, that player may cast a spell from among the cards they don't own exiled with this, and mana of any type can be spent to cast it",
    ),
    (
        "other-players-play-exiled-cards",
        "until your next end step each player may play the card they exiled this way",
    ),
    (
        "other-players-play-exiled-cards",
        "each player may play lands and cast spells from among cards they exiled with this this turn",
    ),
    ("move-one-of-those-cards", "put one of them onto the battlefield"),
    ("move-one-of-those-cards", "put a card you put into your graveyard this way into your hand"),
    ("move-one-of-those-cards", "exile one of them from your graveyard"),
    (
        "return-attached-to-stated",
        "return it to the battlefield attached to you at the beginning of the next end step",
    ),
    (
        "return-attached-to-stated",
        "return this from your graveyard to the battlefield attached to target creature",
    ),
    (
        "return-attached-to-stated",
        "return this from its owner's graveyard to the battlefield attached to that creature",
    ),
    (
        "return-attached-to-stated",
        "when enchanted creature leaves the battlefield, that creature's controller returns this aura from its owner's graveyard to the battlefield",
    ),
    ("manifest-another-players-card", "you manifest the top card of that player's library"),
    ("manifest-another-players-card", "its controller manifests the top card of their library"),
    (
        "each-creature-deals-its-power",
        "each dragon creature you control deals damage equal to its power to target player or planeswalker",
    ),
    (
        "each-creature-deals-its-power",
        "each wolf tapped this way deals damage equal to its power to target creature",
    ),
    (
        "each-creature-deals-its-power",
        "each other bird you control deals damage equal to its power to target creature an opponent controls",
    ),
    (
        "pump-for-each-until-end-of-turn",
        "the creature gets +1/+0 until end of turn for each card revealed this way",
    ),
    (
        "pump-for-each-until-end-of-turn",
        "it gets +1/+0 until end of turn for each other attacking creature that shares a creature type with it",
    ),
    (
        "pump-for-each-until-end-of-turn",
        "then each creature your opponents control gets -1/-1 until end of turn for each poison counter its controller has",
    ),
    (
        "opponents-of-stated-player-draw",
        "each of its controller's opponents draws a card and gains 2 life",
    ),
    ("opponents-of-stated-player-draw", "each of its controller's opponents draws a card"),
    ("opponents-of-stated-player-draw", "each of that player's opponents draws three cards"),
    (
        "draw-at-next-turns-upkeep",
        "that player draws a card at the beginning of the next turn's upkeep",
    ),
    (
        "draw-at-next-turns-upkeep",
        "its controller may draw up to two cards at the beginning of the next turn's upkeep",
    ),
    (
        "draw-at-next-turns-upkeep",
        "draw up to two cards at the beginning of the next turn's upkeep",
    ),
    ("rest-back-into-that-library", "then put the rest on top of that library in any order"),
    ("rest-back-into-that-library", "put the rest on top of that library in any order"),
    ("rest-back-into-that-library", "put the rest on the bottom of that library in a random order"),
]

NON_MATCHES = [
    "put target creature on top of its owner's library",
    "put target creature into its owner's library third from the top, then draw a card",
    "put it into its owner's library third from the top instead",
    "put the rest on the bottom of your library in a random order",
    "target player mills three cards",
    "target player mills half their library, rounded down, and you draw a card",
    "return target creature card from your graveyard to the battlefield",
    "return to your hand all creature cards in your graveyard",
    "return each card exiled with this to the battlefield under its owner's control instead",
    "exile all cards exiled with this",
    "put a +1/+1 counter on target creature",
    "put a land card from your hand onto the battlefield",
    "put target creature card from a graveyard onto the battlefield under your control and it gains haste",
    "put target creature card from a graveyard onto the battlefield under your control if it was a zombie",
    "return this from your graveyard to the battlefield attached to that creature",
    "shuffle your graveyard into your library",
    "shuffle your library",
    "its owner shuffles it into their library, then reveals the top card",
    "return target creature you control to its owner's hand",
    "return a green or white creature you control to its owner's hand unless you pay {2}",
    "return all creatures to their owners' hands, then draw a card",
    "return a creature you control to its owner's hand and draw a card",
    "target player shuffles their graveyard into their library",
    "draw a card",
    "each player draws a card",
    "destroy all creatures, then draw a card",
    "destroy all creatures and you gain 3 life",
    "destroy all creatures except those you control if you control an island",
    "destroy target creature",
    "exile all cards from target player's graveyard, then draw a card",
    "exile all creature cards from target player's graveyard",
    "exile the top card of your library",
    "exile up to one target creature",
    "exile target creature until this leaves the battlefield",
    "two target creatures each get +1/+1 until end of turn",
    "target player draws a card",
    "you have no maximum hand size",
    "your maximum hand size is reduced by three",
    "this deals 5 damage instead if you control a mountain",
    "if you control a mountain, draw two cards instead",
    "search your library for a card, put it into your hand, then shuffle",
    "search target opponent's library for a card",
    "search target opponent's library for a creature card, exile it, and draw a card",
    "put the rest into your graveyard",
    "put one of them into your hand",
    "reveal the top five cards of your library",
    "look at the top four cards of your library",
    "return target creature card from your graveyard to the battlefield",
    "return up to two target creature cards from your graveyard to your hand",
    "return target creature to its owner's hand",
    "exile target creature",
    "exile target nonland permanent an opponent controls until this leaves the battlefield, then you gain 2 life",
    "exile up to two target cards from a single graveyard",
    "exile up to one target creature, then return it to the battlefield under its owner's control",
    "exile a creature card from your graveyard",
    "return this from your graveyard to your hand",
    "return it to the battlefield under your control",
    "return it to the battlefield under its owner's control at the beginning of combat",
    "when target creature dies this turn, draw a card",
    "put target creature on top of its owner's library, then its controller loses 2 life",
    "put two cards from your hand on top of your library",
    "target opponent puts a card from their hand on top of their library unless they pay {1}",
    "you may cast a spell you own from outside the game",
    "exile the top card of your library",
    "exile cards from the top of your library until you exile a nonland card, then put that card into your hand",
    "target player reveals their hand",
    "you may play that card this turn",
    "exile it instead of putting it into your graveyard",
    "creatures your opponents control can't enter tapped",
    "players can't search libraries",
    "search your library for a basic land card",
    "reveal the top card of your library",
    "when you cycle this card, you may draw a card",
    "when you cycle a card, this creature gets +1/+1 until end of turn",
    "when this creature dies, target player discards a card",
    "target creature's controller loses 2 life",
    "target player sacrifices a creature of their choice",
    "sacrifice a creature",
    "sacrifice this unless you pay {2}",
    "counter target spell unless its controller pays {3}",
    "each opponent loses 3 life unless they discard a card",
    "defending player sacrifices a creature",
    "defending player loses 2 life",
    "discard a card",
    "target player discards two cards",
    "discard any number of cards, then draw that many cards",
    "you choose a nonland card from it",
    "you choose two of those cards",
    "morph {2}{b}",
    "cumulative upkeep {1}",
    "cumulative upkeep - pay {b}",
    "equip {3}",
    "forecast - {1}{w}, reveal this card from your hand: destroy target creature",
    "whenever you put an art sticker on a creature, draw a card",
    "target player mills four cards",
    "draw two cards",
    "investigate twice",
    "look at target player's hand",
    "reveal the top card of your library and put that card into your hand",
    "exchange life totals with target opponent",
    "put a +1/+1 counter on target creature",
    "put a +1/+1 counter on target creature and a charge counter on this",
    "creatures you control can't attack",
    "creatures your opponents control enter tapped",
    "creatures entering don't cause abilities to trigger",
    "lands you control are forests in addition to their other types",
    "you may play cards exiled with this",
    "put one of them into your hand and the rest on the bottom of your library",
    "return this from your graveyard to the battlefield attached to that creature",
    "manifest the top card of your library",
    "target creature you control deals damage equal to its power to target creature you don't control",
    "target creature gets +2/+2 until end of turn",
    "creatures you control get +1/+1 for each artifact you control",
    "each opponent draws a card",
    "draw a card at the beginning of your next upkeep",
    "put the rest on the bottom of your library in a random order",
    "investigate x times",
]


@pytest.mark.parametrize(("kind", "words"), MATCHES)
def test_named(kind, words):
    found = dummies.whole(words)
    assert found is not None and found.name == kind, (words, found and found.name)


@pytest.mark.parametrize("words", NON_MATCHES)
def test_leaves_alone(words):
    found = dummies.whole(words)
    assert found is None or found.name not in {d.name for d in n1_zones.DUMMIES}, (
        words,
        found and found.name,
    )


def test_each_kind_cites_a_rule():
    for d in n1_zones.DUMMIES:
        assert d.rule and d.needs and d.whole, d.name


def test_each_kind_has_two_phrases():
    counts = {d.name: 0 for d in n1_zones.DUMMIES}
    for kind, _ in MATCHES:
        counts[kind] += 1
    assert min(counts.values()) >= 2, counts
