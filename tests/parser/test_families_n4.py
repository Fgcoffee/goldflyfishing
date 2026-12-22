"""Family N4 placeholder kinds: choices, tokens, counters, keyword variants and
standing rules (mtgfish/parser/families/n4_choices.py). Phrases are from the
reading-gap pack of 22 Dec, as the mesh hands them over, with the card's name
already "this"."""

from __future__ import annotations

import pytest

from mtgfish.parser import dummies
from mtgfish.parser.families import n4_choices

MATCHES = [
    (
        "create-named-legendary-token",
        'Create Smaug, a legendary 6/6 red Dragon creature token with flying, haste, and "When Smaug dies, create fourteen Treasure tokens."',
    ),
    (
        "create-named-legendary-token",
        "create Scion of the deep, a legendary 8/8 blue Octopus creature token",
    ),
    ("create-token-of-named-card", "create a tapped Mutavault token."),
    ("create-token-of-named-card", "create a Tarmogoyf token."),
    (
        "create-several-different-tokens",
        "create a 3/3 colorless Golem artifact creature token with flying, a 3/3 colorless Golem artifact creature token with vigilance, and a 3/3 colorless Golem artifact creature token with trample",
    ),
    (
        "create-several-different-tokens",
        "Create a 2/1 white and black Inkling creature token with flying, a 3/2 red and white Spirit creature token, and a 4/4 blue and red Elemental creature token.",
    ),
    (
        "create-token-of-your-choice",
        "Create your choice of a Blood token, a Clue token, or a Food token.",
    ),
    (
        "create-token-of-your-choice",
        "create your choice of a Clue token, a Food token, or a Treasure token.",
    ),
    (
        "player-creates-tokens",
        "its owner creates a tapped 1/1 white Soldier creature token for each quest counter on it.",
    ),
    (
        "player-creates-tokens",
        "enchanted opponent creates a Clue token, a Food token, and a Junk token.",
    ),
    (
        "create-multicolored-tokens",
        "create two 1/1 red, green, and white Sand Warrior creature tokens.",
    ),
    (
        "create-multicolored-tokens",
        "create an 8/8 Beast creature token that's red, green, and white",
    ),
    ("equip-quality", "Equip Shaman, Warlock, or Wizard {1}"),
    (
        "equip-with-cost-reduction",
        "Equip {4}. This ability costs {1} less to activate for each color of the creature it targets.",
    ),
    (
        "equip-with-cost-reduction",
        "Equip {10}. This ability costs {X} less to activate, where X is the power of the creature it targets.",
    ),
    ("typecycling-other-type", "Halflingcycling {4}"),
    ("typecycling-other-type", "Artifact landcycling {2}"),
    ("offering", "Artifact offering"),
    ("offering", "Moonfolk offering"),
    ("snow-landwalk", "Snow landwalk"),
    ("snow-landwalk", "Snow swampwalk"),
    ("ward-action-cost", "Ward—Blight 2."),
    ("ward-action-cost", "Ward—Collect evidence 4."),
    ("keyword-with-counted-x", "Firebending X, where X is this creature's power."),
    (
        "keyword-with-counted-x",
        "Mobilize X, where X is the number of creature cards in your graveyard.",
    ),
    (
        "keyword-action-with-counted-x",
        "Target creature you control connives X, where X is the number of creatures that died this turn.",
    ),
    ("keyword-action-with-counted-x", "incubate 3 X times"),
    ("investigate-several-times", "investigate an additional time"),
    ("investigate-several-times", "Investigate three times."),
    ("other-player-does-keyword-action", "you recruit."),
    ("other-player-does-keyword-action", "each opponent blights 1."),
    ("goad-described", "goad up to X target creatures your opponents control"),
    ("goad-described", "goad all creatures with a name chosen for this"),
    ("is-goaded-for-duration", "Enchanted creature is goaded."),
    (
        "is-goaded-for-duration",
        "the tokens are goaded for as long as this saga remains on the battlefield",
    ),
    ("no-longer-suspected-or-goaded", "this is no longer suspected"),
    ("no-longer-suspected-or-goaded", "each creature you control is no longer goaded"),
    (
        "activated-abilities-cant-be-activated",
        "Activated abilities of creatures your opponents control can't be activated.",
    ),
    (
        "activated-abilities-cant-be-activated",
        "Enchanted creature's activated abilities can't be activated.",
    ),
    (
        "activated-abilities-cant-be-activated",
        "Enchanted player can't activate abilities that aren't mana abilities or loyalty abilities.",
    ),
    ("several-extra-turns", "Take two extra turns after this one."),
    (
        "several-extra-turns",
        "for each five counters removed this way, take an extra turn after this one",
    ),
    ("skips-steps-or-turns", "Players skip their untap steps."),
    ("skips-steps-or-turns", "you skip your next two turns."),
    (
        "untap-described-during-others-untap-step",
        "Untap each creature you control during each other player's untap step.",
    ),
    (
        "untap-described-during-others-untap-step",
        "Untap all green and/or blue creatures you control during each other player's untap step.",
    ),
    ("described-permanents-phase-out", "Up to X target creatures phase out."),
    (
        "described-permanents-phase-out",
        "all permanents other than this that weren't chosen this way phase out",
    ),
    ("cant-phase-in-or-out", "Permanents can't phase in."),
    ("cant-phase-in-or-out", "Until your next upkeep, target permanent can't phase out."),
    (
        "permanent-cant-be-acted-on",
        "Stun counters can't be removed from permanents your opponents control.",
    ),
    (
        "permanent-cant-be-acted-on",
        "As long as enchanted creature is face down, it can't be turned face up.",
    ),
    (
        "player-cant-do-action",
        "Each opponent can't venture into the dungeon more than once each turn.",
    ),
    ("player-cant-do-action", "You can't untap more than one land during your untap step."),
    ("lands-become-land-type", "This land is the chosen type."),
    (
        "lands-become-land-type",
        "that land is an Island for as long as it has a flood counter on it",
    ),
    ("group-has-types-in-addition", "are Oozes in addition to their other types"),
    (
        "group-has-types-in-addition",
        "Creatures you control but don't own are Mercenaries in addition to their other types.",
    ),
    ("group-has-types-in-addition", "This land is every nonbasic land type."),
    ("group-are-creatures", "All lands are 2/2 creatures that are still lands."),
    (
        "group-are-creatures",
        "All Forests and all Saprolings are 1/1 green Saproling creatures and Forest lands in addition to their other types.",
    ),
    (
        "group-are-creatures",
        'During your turn, each non-Equipment artifact and non-Aura enchantment you control with mana value 4 or greater is a 4/4 Elemental creature in addition to its other types and has indestructible, haste, and "Whenever this creature deals combat damage to a player, draw a card."',
    ),
    (
        "group-are-creatures",
        "Each planeswalker with one or more loyalty counters on it loses all abilities and is a creature with power and toughness each equal to the number of loyalty counters on it.",
    ),
    (
        "this-is-creature-while",
        "During your turn, this is a 4/4 Human Soldier creature with indestructible that's still a planeswalker.",
    ),
    (
        "this-is-creature-while",
        "This artifact is a 5/5 Golem artifact creature as long as you control three or more artifacts.",
    ),
    ("supertype-gained-or-lost", "Enchanted land is snow."),
    ("supertype-gained-or-lost", "this isn't legendary if it's a token."),
    ("supertype-gained-or-lost", "the copy isn't legendary and has starting loyalty X"),
    ("group-set-to-colour", "All creatures are black."),
    ("group-set-to-colour", "All nonland permanents are the chosen color."),
    ("creature-types-replaced", "choose a creature type other than Wall"),
    ("creature-types-replaced", "target creature becomes that type until end of turn"),
    ("creature-types-replaced", "Target creature loses all creature types until end of turn."),
    (
        "target-loses-named-ability",
        "Target creature loses first strike or swampwalk until end of turn.",
    ),
    (
        "target-loses-named-ability",
        "Target creature loses all landwalk abilities until end of turn.",
    ),
    (
        "group-loses-abilities-and-base-pt",
        "Non-Horror creatures with slime counters on them lose all abilities and have base power and toughness 2/2.",
    ),
    (
        "group-loses-abilities-and-base-pt",
        "Creatures enchanted player controls lose all abilities and have base power and toughness 1/1.",
    ),
    (
        "group-are-equipment",
        'Treasures you control are Equipment in addition to their other types and have "Equipped creature gets +2/+0," equip Pirate {1}, and equip {3}.',
    ),
    (
        "group-are-equipment",
        'Blood tokens you control are Equipment in addition to their other types and have "Equipped creature gets +2/+0" and equip {2}.',
    ),
    (
        "described-group-gets-or-has",
        "Creatures that share a color with equipped creature get +1/+1.",
    ),
    (
        "described-group-gets-or-has",
        "Each creature you control of the chosen type other than this Vehicle gets +1/+1.",
    ),
    ("described-group-gets-or-has", "Other Rabbits, Bats, Birds, and Mice you control get +1/+1."),
    ("described-group-gets-or-has", "Creatures controlled by players who chose war get +3/+0."),
    ("described-group-gets-or-has", "Creatures attacking your opponents have double strike."),
    (
        "described-group-gets-or-has",
        "Equipment named Sword of Kaldra, this, and Helm of Kaldra have indestructible.",
    ),
    ("described-group-gets-or-has", 'Lands with the chosen name have "{T}: Add {C}."'),
    (
        "creature-and-others-get",
        "Target creature and all other creatures with the same name as that creature get +2/+2 until end of turn.",
    ),
    (
        "creature-and-others-get",
        "Target creature and all other creatures with the same name as that creature get -3/-3 until end of turn.",
    ),
    (
        "group-enters-with-counters",
        "Colorless creatures you control enter with two additional +1/+1 counters on them.",
    ),
    (
        "group-enters-with-counters",
        "For each kind of counter on this, each other Dinosaur you control enters with a counter of that kind on it.",
    ),
    (
        "cast-creature-enters-with-counters",
        "that creature enters with X additional +1/+1 counters on it, where X is the number of ingredient counters on this enchantment.",
    ),
    (
        "cast-creature-enters-with-counters",
        "that creature enters with an additional +1/+1 counter on it",
    ),
    ("counters-as-turned-face-up", "as this is turned face up, put five +1/+1 counters on it"),
    ("counters-as-turned-face-up", "as this is turned face up, put four +1/+1 counters on it"),
    (
        "enters-with-several-kinds-of-counters",
        "this enters with a +1/+1 counter, a flying counter, a deathtouch counter, and a shield counter on it",
    ),
    (
        "enters-with-several-kinds-of-counters",
        "this enters with your choice of two different counters on it from among menace, deathtouch, and lifelink",
    ),
    (
        "enters-with-several-kinds-of-counters",
        "this enters with flying and with X +1/+1 counters on it, where X is the discarded card's mana value",
    ),
    (
        "put-counter-of-your-choice",
        "put your choice of a +1/+1 counter or two charge counters on up to one other target artifact.",
    ),
    (
        "put-counter-of-your-choice",
        "put your choice of a counter from among first strike, vigilance, deathtouch, and lifelink on this",
    ),
    (
        "another-counter-of-chosen-kind",
        "choose a counter on target permanent. Put an additional counter of that kind on that permanent.",
    ),
    (
        "another-counter-of-chosen-kind",
        "you may put an additional counter of that kind on that permanent",
    ),
    (
        "another-counter-of-chosen-kind",
        "put one of each of those kinds of counters on up to one other target creature",
    ),
    (
        "put-or-remove-counter",
        "put a lore counter on target saga you control or remove one from it",
    ),
    (
        "put-or-remove-counter",
        "remove that counter from that permanent or card or put another of those counters on it",
    ),
    ("remove-counters-from-described", "remove all of them"),
    ("remove-counters-from-described", "remove all counters from up to one target permanent."),
    (
        "move-counters-to-another",
        "Move any number of +1/+1 counters from target creature onto another target creature with the same controller.",
    ),
    ("move-counters-to-another", "put its +1/+1 counters on target creature you control."),
    ("put-named-counters-on-described", "put an intel counter on each of them"),
    (
        "put-named-counters-on-described",
        "choose four nonenchantment permanents you don't control and put an aim counter on each of them.",
    ),
    (
        "player-puts-counters",
        "that player puts a flood counter on target non- Island land they control of their choice",
    ),
    ("player-puts-counters", "each friend puts a +1/+1 counter on each creature they control"),
    (
        "ability-while-counter-remains",
        'for as long as that land has a blaze counter on it, it has "At the beginning of your upkeep, this land deals 1 damage to you."',
    ),
    (
        "ability-while-counter-remains",
        'each of those creatures has "At the beginning of your upkeep, you lose 2 life" for as long as it has an odor counter on it',
    ),
    (
        "exile-with-named-counters",
        "exile the top card of each player's library with a collection counter on it",
    ),
    ("exile-with-named-counters", "Exile this with two scream counters on it."),
    ("choose-targets-for-later", "choose target opponent"),
    (
        "choose-targets-for-later",
        "choose target artifact a player controls and target artifact card in that player's graveyard",
    ),
    ("choose-direction", "choose left or right"),
    (
        "choose-direction",
        "each player gains control of all nonland permanents other than this controlled by the next player in the chosen direction",
    ),
    (
        "choose-direction",
        "starting with you and proceeding in the chosen direction, each player chooses a creature controlled by the next player in that direction",
    ),
    (
        "attack-only-in-chosen-direction",
        "until your next turn, each player may attack only the nearest opponent in the last chosen direction and planeswalkers controlled by that opponent",
    ),
    (
        "attack-only-in-chosen-direction",
        "Each player may attack only the nearest opponent in the last chosen direction and planeswalkers controlled by that opponent.",
    ),
    ("choose-odd-or-even", "choose odd or even"),
    ("choose-odd-or-even", "creatures with mana value of that quality can't block this turn"),
    ("choose-number", "choose a number between 0 and 10"),
    (
        "choose-number",
        "each player secretly chooses a number 0 or greater, then all players reveal those numbers simultaneously and determine the highest and lowest numbers revealed this way",
    ),
    ("friend-or-foe", "for each player, choose friend or foe"),
    ("friend-or-foe", "each foe sacrifices an artifact or enchantment of their choice"),
    (
        "players-choose-in-turn-order",
        "starting with the next opponent in turn order, each player chooses a creature you don't control",
    ),
    ("players-choose-in-turn-order", "destroy the chosen creatures"),
    ("each-player-pays-any-amount", "starting with you, each player may pay any amount of mana"),
    ("each-player-pays-any-amount", "repeat this process until no one pays life"),
    ("players-choose-words", "each opponent chooses money, friends, or secrets"),
    (
        "players-choose-words",
        "for each player who chose money, you and that player each create a Treasure token",
    ),
    ("other-player-may-act", "any other player may pay that spell's mana cost"),
    (
        "other-player-may-act",
        "that creature's controller may have target creature of their choice get -3/-3 until end of turn.",
    ),
    ("opponent-chooses-mode", "An opponent chooses one -"),
    (
        "opponent-chooses-mode",
        "you put a -1/-1 counter on each creature that player controls and this deals 4 damage to that player",
    ),
    ("as-enters-another-choice", "as this enters, an opponent chooses a creature type"),
    ("as-enters-another-choice", "as this enters, you may choose a nonland permanent"),
    ("as-transforms-choice", "as this transforms into this, choose an opponent"),
    ("as-transforms-choice", "as this transforms into this, attach it to a player"),
    ("choose-card-name", "choose a land card name."),
    ("choose-card-name", "choose a creature card name"),
    ("grant-keyword-of-choice", "choose first strike, vigilance, or lifelink"),
    ("grant-keyword-of-choice", "creatures you control gain that ability until end of turn"),
    (
        "grant-keyword-of-choice",
        "Up to one other target creature you control gains your choice of vigilance, lifelink, or indestructible until end of turn.",
    ),
    (
        "tap-or-untap-described",
        "tap up to X target nonland permanents, where X is the number of cards looked at while scrying this way",
    ),
    (
        "tap-or-untap-described",
        "that player taps an untapped artifact, creature, or land they control for each fade counter on this artifact.",
    ),
    (
        "tap-or-untap-two-targets",
        "You may tap or untap target permanent, then you may tap or untap another target permanent.",
    ),
    (
        "move-attachment",
        "attach any number of target equipment you control to target creature you control",
    ),
    ("move-attachment", "attach all equipment attached to that creature to this"),
    ("unattach-equipment", "unattach enchanted Equipment."),
    ("unattach-equipment", "Unattach all Equipment from target creature."),
    (
        "turn-described-face-down-or-up",
        "turn any number of target tapped nontoken creatures face down",
    ),
    ("turn-described-face-down-or-up", "turn that creature face up or put a +1/+1 counter on it."),
    ("look-at-face-down", "You may look at face-down creatures your opponents control any time."),
    ("look-at-face-down", "Look at target face-down creature."),
    ("described-players-lose-the-game", "each player this attacked this turn loses the game"),
    (
        "described-players-lose-the-game",
        "Each opponent who doesn't control a legendary creature or planeswalker loses the game.",
    ),
    (
        "described-creatures-cant-attack-or-block",
        "only creatures in the chosen piles can block this turn",
    ),
    (
        "described-creatures-cant-attack-or-block",
        "Creatures in each sector can be blocked this turn only by creatures in the same sector.",
    ),
    (
        "described-creatures-cant-attack-or-block",
        "creatures your opponents control with power less than or equal to that number can't block this turn",
    ),
    (
        "separate-creatures-into-piles",
        "for each defending player, separate all creatures that player controls into two piles and that player chooses one",
    ),
    (
        "separate-creatures-into-piles",
        'each defending player divides all creatures without flying they control into a "left" pile and a "right" pile',
    ),
    ("x-value-limited", "X can't be greater than the number of players in the game."),
    ("x-value-limited", "Kicker {X}. X can't be 0."),
    ("add-counted-mana", "add twice that much {G}."),
    ("add-counted-mana", "add {U} for each counter on this"),
    (
        "add-counted-mana",
        "Add X {G} or X {W}, where X is the number of other creatures you control.",
    ),
    ("add-counted-mana", "add an amount of {C} equal to X plus one"),
    (
        "create-tokens-at-next-upkeep",
        "create X 1/1 Sand Warrior creature tokens that are red, green, and white at the beginning of your next upkeep, where X is the number of lands you control at that time",
    ),
    (
        "delayed-trigger-this-turn",
        "whenever a creature you control deals combat damage to that player this turn, create a tapped Treasure token",
    ),
    (
        "delayed-trigger-this-turn",
        "when that creature dies this turn, return it to the battlefield tapped under your control",
    ),
    ("lose-game-at-next-end-step", "At the beginning of your next end step, you lose the game."),
    (
        "action-repeated-instead",
        "If a creature you control would explore, instead it explores, then it explores again.",
    ),
    (
        "action-repeated-instead",
        "If a Rigger you control would assemble a Contraption, it assembles two Contraptions instead.",
    ),
    (
        "action-repeated-instead",
        "If an opponent would face a villainous choice, they face that choice an additional time.",
    ),
    (
        "remove-counters-instead",
        "If a permanent with a wind counter on it would untap during its controller's untap step, remove all wind counters from it instead.",
    ),
    (
        "remove-counters-instead",
        "If another creature you control with a +1/+1 counter on it would be destroyed, instead remove all +1/+1 counters from it and all damage already dealt to it is healed.",
    ),
    (
        "change-target-of-described",
        "Change the target of target activated ability with a single target.",
    ),
    ("change-target-of-described", "change the target to enchanted creature if able"),
    ("change-target-of-described", "reselect its target at random"),
    (
        "counter-ability-from-described-source",
        "Counter target activated or triggered ability from a noncreature source.",
    ),
    (
        "counter-ability-from-described-source",
        "counter target activated ability from an artifact source unless that ability's controller pays {W}",
    ),
    ("regenerate-described", "also regenerate each other creature you control"),
    ("regenerate-described", "regenerate target black or green creature"),
    (
        "exchange-text-boxes",
        "for as long as this remains on the battlefield, exchange the text boxes of those creatures",
    ),
    (
        "exchange-text-boxes",
        "As this enters, you may exchange his text box and another creature's.",
    ),
    ("attraction-visit", "Visit"),
    (
        "attraction-visit",
        "Visit - target creature that hasn't been phased out with this Attraction phases out until you roll a 3 or less while rolling to visit your Attractions",
    ),
    (
        "attraction-visit",
        "Prize - Create two Treasure tokens, then sacrifice this and open an Attraction.",
    ),
    ("deck-building-choice", "As you create your deck, circle two of the colors below."),
    (
        "deck-building-choice",
        "the color identity of instant and sorcery cards in your deck can include one color of your choice not in your commander's color identity, and your deck can have any basic land cards",
    ),
    ("deck-building-choice", "Add one mana of either of the circled colors."),
    (
        "ability-while-attached-or-enchanted",
        'As long as this is attached to a creature, this can\'t be attacked and has "Whenever equipped creature deals combat damage during your turn, put that many loyalty counters on this."',
    ),
    (
        "ability-while-attached-or-enchanted",
        'As long as this is enchanted, equipped, and has a counter on it, this has "Whenever this deals combat damage to an opponent, you draw that many cards and this deals that much damage to each other opponent."',
    ),
    ("player-controls-enchanted", "The monarch controls enchanted creature."),
    ("player-controls-enchanted", "You control enchanted artifact creature."),
    ("group-enters-tapped", "Permanents enter tapped this turn."),
    ("group-enters-tapped", "Creatures played by your opponents enter tapped."),
    (
        "disguise-with-cost-reduction",
        "Disguise {5}{R}. This cost is reduced by {1} for each instant and sorcery card in your graveyard.",
    ),
    ("space-sculptor", "Space sculptor"),
    ("airbend-targets", "airbend any number of other target nonland permanents you control."),
    ("airbend-targets", "airbend up to one other target creature or spell"),
    ("clash-with-named-player", "clash with defending player"),
    (
        "manifest-counted",
        "manifest a number of cards from the top of your library equal to the number of counters on it.",
    ),
    ("unlock-locked-door", "unlock a locked door of up to one target Room you control."),
    (
        "exhaust-again",
        "During your turn, as long as you haven't activated an exhaust ability this turn, you may activate exhaust abilities as though they haven't been activated.",
    ),
    ("reroll-stored-results", "reroll any number of this's stored results"),
    ("surveil-looks-at-more", "You may look at an additional two cards each time you surveil."),
    (
        "devotion-increased",
        "Your devotion to each color and each combination of colors is increased by one.",
    ),
    (
        "triple-power-and-toughness",
        "triple target creature's power and toughness until end of turn",
    ),
    (
        "stations-crews-as-though-multiplied",
        "this stations Spacecraft and crews Vehicles as though his power were tripled.",
    ),
    ("target-that-crewed-this-turn", "target creature that crewed it this turn explores."),
    (
        "described-abilities-trigger-again",
        "Room abilities of dungeons you own trigger an additional time.",
    ),
    (
        "described-abilities-trigger-again",
        "for as long as this remains tapped, if a triggered ability of that creature triggers, that ability triggers an additional time",
    ),
    (
        "coin-flips-come-up-heads",
        "The first time you flip one or more coins each turn, those coins come up heads and you win those flips.",
    ),
    ("has-chosen-cards-abilities", "Choose a creature card exiled with this."),
    (
        "has-chosen-cards-abilities",
        "this has all activated and triggered abilities of the last chosen card.",
    ),
    ("secretly-choose-player", "secretly choose an opponent."),
    (
        "compare-with-chosen-number",
        "destroy all creatures with power greater than or equal to the chosen number",
    ),
    (
        "compare-with-chosen-number",
        "exile each other nonland permanent with mana value less than or equal to the number of counters removed this way",
    ),
    ("can-attach-only-to", "this can be attached only to a legendary creature."),
    (
        "tokens-created-under-your-control-instead",
        "each token that would be created under an opponent's control this turn is created under your control instead.",
    ),
    (
        "modular-puts-one-more",
        "If a modular triggered ability would put one or more +1/+1 counters on a creature you control, that many plus one +1/+1 counters are put on it instead.",
    ),
    (
        "move-exiled-cards-with-counter",
        "Put all exiled cards you own with intel counters on them into your hand.",
    ),
    (
        "move-exiled-cards-with-counter",
        "Return all exiled cards with aegis counters on them to the battlefield under their owners' control.",
    ),
    ("destroy-all-but-chosen", "Choose up to one creature. Destroy the rest."),
    ("destroy-all-but-chosen", "destroy the rest"),
    ("chosen-player-adds-mana", "A player of your choice adds {C}."),
    ("add-noted-mana", "add this's last noted type and amount of mana"),
    ("each-player-plays-from-exile-with-this", "when they do, exile the top card of their library"),
    (
        "alternative-cost-while",
        "As long as you've discarded a card this turn, you may pay {B/R} to cast this spell.",
    ),
    (
        "next-spell-of-chosen-type-free",
        "The next spell you cast this turn of the chosen type can be cast without paying its mana cost.",
    ),
    (
        "untap-only-chosen-kind",
        "as long as this is untapped, each player chooses artifact, creature, or land during their untap step",
    ),
    (
        "untap-only-chosen-kind",
        "that player can untap only permanents of the chosen type this step",
    ),
    ("exchange-control-of-chosen-groups", "choose any number of creatures target player controls"),
    ("exchange-control-of-chosen-groups", "those players exchange control of those creatures"),
    (
        "sacrifice-at-random-and-repeat",
        "target opponent chooses a permanent they control at random and sacrifices it. If a nonland permanent is sacrificed this way, repeat this process.",
    ),
    (
        "each-player-puts-exiled-permanents-out",
        "each player turns face up all cards they own exiled with this, then puts all permanent cards among them onto the battlefield",
    ),
    ("you-and-target-each", "you and another target player each draw a card."),
    (
        "exile-until-for-each-counter",
        "for each isolation counter on it, exile up to one target nonland permanent an opponent controls until this leaves the battlefield",
    ),
    ("choose-up-to-x-modes", "choose up to X -"),
    (
        "other-player-chooses-target",
        "its controller chooses target creature one of their opponents controls",
    ),
    (
        "enchanted-doesnt-untap-while",
        "As long as enchanted creature isn't legendary, it doesn't untap during its controller's untap step.",
    ),
    (
        "chosen-names-cant-be-played",
        "Spells with the chosen names can't be cast and lands with the chosen names can't be played.",
    ),
    (
        "sacrificed-by-original-expansion",
        "Each nontoken permanent with a name originally printed in the Antiquities expansion is sacrificed by its controller.",
    ),
    ("result-row-grants-keyword", "• 2 - menace"),
    ("result-row-grants-keyword", "• 3 - vigilance"),
    ("ring-tempts-if-no-ring-bearer", "if you don't control a ring-bearer, the ring tempts you"),
    ("controls-how-players-vote", "You choose how each player votes this turn."),
    ("create-tokens-equal-to-count", "create that many tapped 2/2 black Zombie creature tokens."),
    (
        "create-tokens-equal-to-count",
        "create a number of 1/1 green Saproling creature tokens equal to the number of counters among creatures target player controls.",
    ),
    ("target-damages-itself", "Target creature deals 6 damage to itself."),
]


@pytest.mark.parametrize(("kind", "words"), MATCHES)
def test_matches(kind, words):
    found = dummies.whole(words)
    assert found is not None and found.name == kind, (words, found and found.name)


#: Plain sentences, and near misses: a second instruction, an "if", "unless" or
#: "instead" that changes what's done, or a wording another kind owns.
NON_MATCHES = [
    "create a 4/4 token",
    "create a Treasure token",
    "create two Food tokens",
    "create a Cursed Role token attached to target creature",
    "create a token that's a copy of target creature",
    "create a 1/1 white Soldier creature token",
    "create Boo, a legendary 1/1 red Hamster creature token with trample, then draw a card",
    "create Voja, a legendary 2/2 green and white Wolf creature token and you gain 2 life",
    "each player creates a Treasure token instead",
    "each opponent creates a 1/1 white Soldier creature token and loses 2 life",
    "create that many tokens that are copies of it",
    "for each opponent, create a 1/1 red Goblin creature token",
    "create a red Goblin token or a Food token",
    "equip {3}",
    "equip - sacrifice a creature",
    "this ability costs {1} less to activate",
    "cycling {2}",
    "cumulative upkeep - pay {1}",
    "suspend 4 - {R}",
    "craft with artifact",
    "ward {2}",
    "protection from red",
    "hexproof from blue",
    "islandwalk",
    "investigate",
    "investigate twice",
    "incubate 3",
    "bolster 2",
    "support 2",
    "goad target creature",
    "goad it, then draw a card",
    "you scry 2, then draw a card",
    "activated abilities of artifacts cost {2} more to activate",
    "activated abilities of creatures can't be activated unless they're mana abilities",
    "creatures you control have flying",
    "creatures you control get +1/+1",
    "target creature gets +1/+1 until end of turn",
    "this and target creature fight each other",
    "all lands become Islands",
    "lands you control have hexproof",
    "each creature you control is a 4/4",
    "this is a creature",
    "this is a 5/5 artifact creature",
    "target creature loses all abilities",
    "target creature loses flying and gains trample until end of turn",
    "choose a creature type",
    "choose target creature, then destroy it",
    "choose a creature",
    "choose target opponent. if you do, draw a card",
    "choose a target at random",
    "put a +1/+1 counter on target creature",
    "put a charge counter on this",
    "put a stun counter on it",
    "remove a counter from target creature",
    "remove all counters from this",
    "tap target creature",
    "untap all creatures you control during each other player's untap step",
    "untap target land",
    "tap each creature you control and untap them",
    "attach this to target creature you control",
    "attach it to target creature",
    "turn this face up",
    "look at the top card of your library",
    "each player loses the game",
    "you lose the game",
    "each opponent loses 1 life",
    "creatures can't block this turn",
    "x can't be cast",
    "add {G}{G}",
    "add X mana of any one color",
    "add {G} for each creature you control, then draw a card",
    "each other player may draw a card if you do",
    "each opponent may discard a card unless they pay 3 life",
    "that player may sacrifice a creature",
    "when that creature dies, draw a card",
    "whenever it attacks this turn, draw a card instead",
    "an opponent chooses one of them",
    "choose one -",
    "choose left",
    "exile target creature with a counter on it",
    "regenerate target creature",
    "counter target activated ability",
    "change the target of target spell with a single target",
    "destroy all creatures",
    "destroy the rest of them",
    "you and target player each draw a card and lose 1 life",
    "All creatures lose all abilities and have base power and toughness 1/1",
    "Creature tokens you control lose all abilities and have base power and toughness 3/3",
    "Remove all counters from all permanents and exile all tokens",
    "Investigate X times",
    "put a loyalty counter on this and repeat this process",
    "put a charge counter on this and note the type and amount of mana spent to pay this activation cost",
    "put a paralyzation counter on each creature blocking or blocked by this and tap those creatures",
    "choose target creature you control and target creature an opponent controls",
    "choose target creature you don't control and tap it",
    "tap all lands target player controls and that player loses all unspent mana",
    "Tap an untapped Merfolk you control: this can attack this turn as though it didn't have defender",
    "Creatures you control have base power and toughness 6/6 and are Oozes in addition to their other types",
    "Creatures you control with +1/+1 counters on them are artifacts in addition to their other types",
    "Create a number of 3/3 green Tyranid Warrior creature tokens with trample equal to the number of opponents you have",
    "this ability costs {1} less to activate for each basic land type among lands you control",
    "add {R} for each creature in your party",
    'target creature loses banding and all "bands with other" abilities until end of turn',
    "target creature gets +1/+1 and gains your choice of deathtouch or lifelink until end of turn",
    "you scry 2",
    "for each hatchling counter on it, create a 1/1 black Insect creature token with flying",
    "create a number of 1/1 white Soldier creature tokens equal to the number of opponents who control more creatures than you",
    "add an amount of {G} equal to the number of counters on her",
]


@pytest.mark.parametrize("words", NON_MATCHES)
def test_leaves_alone(words):
    found = dummies.whole(words)
    assert found is None or found.name not in {d.name for d in n4_choices.DUMMIES}, (
        words,
        found and found.name,
    )


def test_each_kind_cites_a_rule():
    for d in n4_choices.DUMMIES:
        assert d.rule and d.needs and d.whole, d.name
