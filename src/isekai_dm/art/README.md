# House art

The pictures every game shares: the Senpai, the ready-made characters, items, board tiles and the arena. `isekai-dm art paint` makes them once, with OpenAI's image model, from the descriptions in `present/house_art.py` and `lore/senpai.md`, and saves them here as pixel art. They're original designs. The game plays without them: the board keeps its flat colors and initials. OpenAI's safety check turned down the blowgun and the hand crossbow, so those two are shown in words.

- `isekai-dm art list` shows which are painted.
- `isekai-dm art paint` prints what's missing and the cost. Add `--yes` to paint.
- `isekai-dm art sheet all.png` puts them all in one picture, to look them over.
- `isekai-dm art paint --redo senpai/hayate --yes` paints one again.
