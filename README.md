# Isekai DM

A Discord bot that acts as an AI Dungeon Master and teaches new players D&D 5e (2024 rules) by playing it with them, in an anime isekai world the whole server shares. This repository starts with the rules core: every die roll, modifier and saving throw is computed by code, and the AI only tells the story.

## Run the rules demo

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
.venv/bin/isekai-dm demo
```

## Attribution

This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Rules data in machine-readable form comes from [5e-bits/5e-database](https://github.com/5e-bits/5e-database) (MIT License). See `src/isekai_dm/srd/data/SOURCE.md`.
