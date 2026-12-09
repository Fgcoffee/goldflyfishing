# Combined bricks: prototype

This tries reading card text as **bricks** joined by a few attachment rules, instead of whole-sentence patterns. It is standalone: nothing in `mtgfish/` imports it, and it changes no reading.

Each brick has a role. The roles are:

- who (the actor);
- may (optional, with who chooses);
- action ("draw" and "draws" are one brick; who does it is a slot);
- object;
- condition;
- duration;
- exception;
- amount;
- unless;
- for-each;
- sequence.

Words no brick matches are kept and marked unread. A reading never hides a gap.

```
python prototypes/bricks/run.py                                # a varied sample of cards
python prototypes/bricks/run.py --cards "Rhystic Study" ...    # chosen cards
python prototypes/bricks/run.py --census FILE                  # every card in a census, against the current parser
```

`--census` takes a census file written by `python -m mtgfish.tools.census --out FILE`.

## Results on 9 Dec 2026

The prototype has about 45 action and modifier bricks, plus the who and object grammar: about 400 lines.

- **The sample:** 41 of the 43 abilities on 34 varied cards are read. Anointed Procession's replacement and Sylvan Library are not.
- **Every card:** the prototype alone reads 26,182 of 63,627 abilities (41%).
- **Against the current parser:**
  - of the abilities the current parser can't read, the prototype reads 540 and has a placeholder for 73;
  - a random sample of 15 of those 540 were all right by eye.

## The analysis behind it

The scripts in `analysis/` take a census file:

- `phrases.py`: the 28,136 repeated phrase patterns.
- `phrases_projection.py`: how many cards a combined-bricks parser could fully read.
- `blocks.py`:
  - bricks found automatically by where the next word becomes unpredictable;
  - the blocks of bricks that sit together;
  - brick categories, grouped by the bricks around them.
