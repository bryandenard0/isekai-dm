# Source of the homebrew classes

These two classes aren't in the SRD. Every record here carries `"source": "homebrew"`, and `srd/loader.py` adds them to
the SRD tables. `srd/data/` stays a clean copy of its own source.

All descriptions in this folder were written for this project. The source documents aren't in the repository.

## The Pugilist

- **From:** The Pugilist Class (2024), Sterling Vermin Adventuring Co.
- **Licence:** Open Game License version 1.0a, in [OGL-1.0a.txt](OGL-1.0a.txt).
- **Open Game Content here:** the game mechanics of the Pugilist and its subclasses, that is, the numbers and rules in
  the `pugilist` records, those of its six subclasses (`sweet-science`, `squared-circle`, `street-saint`,
  `piss-and-vinegar`, `hand-of-dread` and `dog-and-hound`) and `companions.json`, and the code that plays them
  (`combat/pugilist.py`, `combat/dread.py`, `combat/hound.py`, `rules/hound.py`).
- **Not used:** the publisher's Product Identity, such as its story, characters, art and trade dress.
- **Included so far:** levels 1 to 5, and all six subclasses.

## The Iaijutsu Practitioner

- **From:** the Iaijutsu Practitioner by StevTheRenegade, itself inspired by the "Iaijutsu Swordsman" by D&D Wiki user
  Quel. Thank you both.
- **Licence:** the document states none. This is our own version of its ideas, in our own words, with changes: see the
  decisions in `docs/superpowers/plans/2027-01-03-new-classes.md`.
- **Included so far:** levels 1 to 5, and all four schools. Weapon Refinement waits for magic items.
