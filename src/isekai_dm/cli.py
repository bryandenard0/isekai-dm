"""Command-line demo of the rules core: `isekai-dm demo`."""
from __future__ import annotations

import argparse
import random

from isekai_dm.present.explain import explain_attack, explain_save
from isekai_dm.present.status import render_status
from isekai_dm.rules.character import build_character
from isekai_dm.rules.resolve import saving_throw, weapon_attack
from isekai_dm.srd import load_srd


def _demo(seed: int) -> None:
    srd = load_srd()
    rng = random.Random(seed)
    kaito = build_character(
        srd, name="Kaito", class_name="Rogue", species_name="Human", background_name="Criminal",
        scores={"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8},
        background_increase={"dex": 1, "con": 1, "int": 1},
        class_skills=["Acrobatics", "Deception", "Insight", "Perception"],
        armor="leather-armor", weapons=("Katana", "Kunai"),
    )
    print(render_status(srd, kaito))
    print()
    print("🎲 The floor gives way beneath you! Make a Dexterity saving throw (DC 12).")
    print(explain_save(kaito, saving_throw(kaito, "dex", dc=12, rng=rng), "Rogue"))
    print()
    print("⚔️ A goblin (AC 13) lunges at you. You strike back with your kunai.")
    print(explain_attack(weapon_attack(srd, kaito, "Kunai", target_ac=13, rng=rng)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="isekai-dm", description="Isekai DM rules core.")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="Build Kaito, show the Status screen, roll a save and an attack.")
    demo.add_argument("--seed", type=int, default=7, help="Random seed, for a repeatable demo.")
    args = parser.parse_args(argv)
    if args.command == "demo":
        _demo(args.seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
