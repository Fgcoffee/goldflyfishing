# Grammar proposals: counter-and-exile, Pact upkeep

No repository files were changed. Paths are relative to /home/user/goldflyfishing.

## Family 1: "Counter target X spell. If that spell is countered this way, exile it instead of putting it into its owner's graveyard."

### Cards (census `--grep "countered this way, exile it"`)
All of these stop at **`of putting it into its owner's graveyard .`**:
Assert Authority, Defabricate (modal), Deny Existence, Deny the Divine, Dissipate,
Faerie Trickery, **Force of Negation**, Horribly Awry, Liquify, No Escape,
No More Lies (unless pays {3}), Reject (unless pays {3}), Spell Shrivel (unless pays {4}).
With a sentence after it: Devious Cover-Up (+ shuffle 4), Kheru Spellsnatcher (trigger, + "you may cast that card ..."),
Delay ("exile it with three time counters on it ... If it doesn't have suspend, it gains suspend").
(Also check Dissolve/Void Shatter/Lapse of Certainty-style wording with `census --grep "instead of putting it into its owner's graveyard"`;
Lapse/Memory Lapse say "put it on top of its owner's library instead of ...", the same shape with a different zone.)

### What the parser does today
- `clauses.py:1609 _counter_spell` reads "counter <target>" -> `Effect(COUNTER_SPELL, targets, is_targeted)`.
  The "unless its controller pays {3}" tail is already read by the generic unless rider (No More Lies stops at the same place as Dissipate).
- `clauses.py:3971 _if_it_happened` reads "If <subject> <verb> this way, <effects>" as a REFLEXIVE_TRIGGER, but
  `_THIS_WAY_VERBS` has no "countered", and the body "exile it instead of putting it into ..." is not a sentence the
  grammar can finish: `_if_condition`'s `_instead_end` (clauses.py:4892) only accepts a **sentence-final** "instead",
  and here "instead" is followed by "of putting ...". So "exile it instead" is consumed and the parse dies at "of".
- Engine: `resolve.py:2176 _do_counter_spell` always does `game.move_object(obj, Zone.GRAVEYARD, to_player=obj.owner)`.
  `Effect.zone` already exists (used by `_return_to_hand`, `_pile_destination`).

### Proposal
It is not a reflexive trigger. Rules-wise it is a replacement on the counter's own zone move (CR 701.6a / 614.1a),
and the card means "counter it into exile". Read it as a property of the COUNTER_SPELL effect, not as a second effect.

1. **New post-pass in `_counter_spell` (clauses.py:1609)**, after `parse_target` and after any unless-rider is attached
   (or as a sentence-level fold in the same pass that runs `_fold_instead`, clauses.py:328, if the unless-rider is applied
   outside the clause). Add a helper `_countered_this_way_destination(stream) -> Zone | None` matching, after ". ":
   ```
   if (that|the) spell is countered this way ,
       exile it [with N <kind> counters on it]
     | put it on top of its owner's library
     | put it on the bottom of its owner's library
     | put it into its owner's hand         # (Remand-like, rare)
   instead of putting it into its owner's graveyard
   ```
   Return Zone.EXILE (or LIBRARY + top/bottom keyword). Only accept when the very previous effect in the run is a
   COUNTER_SPELL; otherwise reset.
2. **IR**: the same `Effect(EffectKind.COUNTER_SPELL, targets=..., is_targeted=..., zone=Zone.EXILE, text="counter (exile)")`.
   No new EffectKind. For Delay, keep the counter rider `counter_type="time", amount=3` and a DUMMY for "it gains suspend"
   (rule name `counter-into-suspend`, CR 702.62) rather than blocking the whole family on it.
3. **Engine (one line, rules session)**: in `_do_counter_spell` use `effect.zone or Zone.GRAVEYARD` (and the library
   top/bottom keyword) for spells; abilities keep the "cease to exist" branch. Until that lands, emitting
   `zone=Zone.EXILE` is harmless: the executor ignores it and the card plays as a plain counterspell (close enough for
   goldfishing). If the team prefers an explicit "not implemented" marker, emit
   `DUMMY(kind 998)` rider named `counter-to-exile` (CR 701.6a / 614) appended after COUNTER_SPELL instead of the zone field.
4. Follow-on sentences then parse normally: Devious Cover-Up's shuffle is an ordinary next sentence; Kheru's
   "You may cast that card without paying its mana cost for as long as it remains exiled" needs the exiled card as
   a remembered object (play-from-exile permission - likely its own DUMMY if not already readable).

Do **not** add "countered" to `_THIS_WAY_VERBS` as the fix: that reads it as a reflexive trigger, which then needs a
"move it from graveyard to exile" body and a sentence-medial "instead of putting ..." the grammar has nowhere to put.

### Test cards
Force of Negation, Dissipate, Faerie Trickery, Horribly Awry (MV filter), Defabricate (modal), No More Lies / Reject /
Spell Shrivel (unless-pays + exile), Devious Cover-Up (trailing sentence), Kheru Spellsnatcher (triggered), Delay
(counters + suspend -> partial/DUMMY). Negative: Counterspell and Mana Leak must parse unchanged (zone stays None).
Assert: `COUNTER_SPELL.zone is Zone.EXILE` and nothing else in the ability.

## Family 2: Pact upkeep line "At the beginning of your next upkeep, pay {X}. If you don't, you lose the game."

### Cards (census `--grep "If you don't, you lose the game"`)
Pact of Negation, Summoner's Pact, Slaughter Pact, Intervention Pact, Pact of the Titan. All five fail with
`[trigger] <<At the beginning of your next upkeep , pay ...>>`: the parse stops at the **first word**.

### What the parser does today
- The line is its own paragraph, so the splitter marks it `LineKind.TRIGGERED` and `compile.py:789 _triggered` calls
  `parse_trigger`. `triggers.py:195 _step_trigger` deliberately refuses "next" (comment at triggers.py:210-215: "your
  next upkeep ... left for parse_delayed_when"), so the line becomes "unreadable trigger condition" and the effect
  grammar never sees it.
- Every piece is already readable as an *effect*:
  - `clauses.py:8960 _delayed_sentence` (via `triggers.py parse_delayed_when`, which accepts "your next" + "upkeep")
    and `clauses.py:9739 _delayed_trigger` -> `DELAYED_TRIGGER(trigger=UPKEEP, children=...)`.
  - `clauses.py:6690 _pay` -> `PAY_COST(players=YOU, pay_cost=Cost(MANA {3}{U}{U}))`.
  - `clauses.py:4130 _if_you_dont` -> `IF_YOU_DONT(children=...)`.
  - Missing: "you lose the game". `clauses.py:9147 _win_the_game` accepts only "win/wins"; `PLAYER_LOSES` (191) has an
    executor (`resolve.py:4131 _do_player_loses`) and an explain string, but no clause emits it.

### Proposal
1. **Routing (compile.py `_triggered`, ~line 789)**: when `parse_trigger` returns None and the line starts with
   "at the beginning of (your|the) next", retry the whole line as a spell/plain ability with `parse_effects`
   (so `_delayed_sentence` reads it). Cleaner alternative: in the splitter's line classifier, do not classify a line as
   TRIGGERED when it begins "At the beginning of ... next ..." - a "next" step is always a delayed trigger created on
   resolution (CR 603.7), never a printed triggered ability. Either way the line becomes part of the spell's resolution.
2. **Lose the game**: extend `_win_the_game` (rename `_win_or_lose_the_game`) to accept "lose/loses the game" ->
   `Effect(EffectKind.PLAYER_LOSES, players=players, is_targeted=targeted, text="loses the game")`.
   Also catches Lich/Phage/"that player loses the game" cards.
3. **Resulting IR** (no new kinds):
   ```
   DELAYED_TRIGGER(trigger=TriggerCondition({UPKEEP}, players=YOU, "at the next upkeep"),
     children=(
       PAY_COST(players=YOU, cost={3}{U}{U}),
       IF_YOU_DONT(children=(PLAYER_LOSES(players=YOU),)),
     ))
   ```
   Note "pay {X}" here is not "you may pay", but CR 117.3 lets the player choose not to pay, so PAY_COST must be
   treated as declinable (IF_YOU_DONT already keys off whether the preceding action happened). Check that the
   executor of PAY_COST records "declined/unable" when the pool can't pay, so the goldfish loses if it can't pay.
   Make sure `trigger.players=YOU` so it fires on *your* next upkeep only (parse_delayed_when "your next").
4. If the engine's DELAYED_TRIGGER can't fire on "your next upkeep" (as opposed to the next upkeep of any player),
   emit a `DUMMY` (kind 998) rider named `pact-upkeep-payment` (CR 603.7, 117.3) rather than leave the whole card unread.
   For a goldfish simulator the important part is the mana debt on the next turn; the AI's mana planning should see it.

### Test cards
Pact of Negation, Summoner's Pact, Slaughter Pact, Intervention Pact, Pact of the Titan: each ability list should be
[first-line effect] + DELAYED_TRIGGER(UPKEEP, you)[PAY_COST(mana), IF_YOU_DONT[PLAYER_LOSES(you)]].
Regression: Ball Lightning / "at the beginning of the next end step, sacrifice it" (end-step delayed tail), any
"At the beginning of your upkeep" permanent trigger (must stay TRIGGERED), "You win the game" (Laboratory Maniac /
Thassa's Oracle) unchanged.
