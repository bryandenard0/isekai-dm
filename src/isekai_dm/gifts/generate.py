"""The build-time generator: assemble 1,000 Gifts from vetted parts and write them as fixed data.

Run `python -m isekai_dm.gifts.generate` (or `isekai-dm gifts build`) to rewrite gifts/data/gifts.json."""
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

from isekai_dm.gifts.model import Gift
from isekai_dm.gifts.naming import flavor_for, name_for, quest_for
from isekai_dm.gifts.parts import BUDGETS, DRAWBACKS, EFFECTS, QUOTAS, RANKS, SAMPLES, THEMES, TRIGGERS, power

GIFT_SEED = 4
DATA_PATH = Path(__file__).parent / "data" / "gifts.json"
MAX_DRAWS = 1_000_000
REASONS = ("over_budget", "under_budget", "too_close")


@dataclass(frozen=True)
class Library:
    gifts: tuple[Gift, ...]
    summary: dict


def _gift(rank, effect, magnitude, trigger, theme, drawback, name, flavor=None) -> Gift:
    quest = quest_for(theme, name) if rank in ("A", "S") else None
    return Gift("", name, rank, effect, magnitude, trigger, theme, drawback, power(effect, magnitude, trigger, theme),
                flavor or flavor_for(effect, theme, name), quest)


def generate_library(seed: int = GIFT_SEED) -> Library:
    """Draw random compatible parts per rank (S first), rejecting any over or under the rank's budget, or too close
    to a kept Gift (same effect, magnitude, trigger and theme, or no unused name left), until every quota is met."""
    rng = random.Random(seed)
    kept: dict[str, list[Gift]] = {r: [] for r in RANKS}
    seen: set[tuple] = set()
    names: set[str] = set()
    summary: dict = {"seed": seed, "kept": {}, **{reason: {r: 0 for r in RANKS} for reason in REASONS}}
    for s in SAMPLES:
        kept[s.rank].append(_gift(s.rank, s.effect, s.magnitude, s.trigger, s.theme, s.drawback, s.name, s.flavor))
        seen.add((s.effect, s.magnitude, s.trigger, s.theme))
        names.add(s.name)
    pairs = [(e, t) for e in EFFECTS for t in TRIGGERS if TRIGGERS[t].when in EFFECTS[e].when]
    themes = sorted(THEMES)
    for rank in ("S", "A", "B", "C"):
        lo, hi = BUDGETS[rank]
        drawbacks = sorted(k for k, d in DRAWBACKS.items() if d.rank == rank)
        draws = 0
        while len(kept[rank]) < QUOTAS[rank]:
            draws += 1
            if draws > MAX_DRAWS:
                raise RuntimeError(f"Couldn't fill rank {rank}: only {len(kept[rank])} distinct Gifts fit.")
            effect, trigger = rng.choice(pairs)
            magnitude = rng.randint(1, len(EFFECTS[effect].magnitudes))
            theme, drawback = rng.choice(themes), rng.choice(drawbacks)
            p = power(effect, magnitude, trigger, theme)
            if p > hi:
                summary["over_budget"][rank] += 1
                continue
            if p < lo:
                summary["under_budget"][rank] += 1
                continue
            key = (effect, magnitude, trigger, theme)
            name = name_for(effect, theme, names)
            if key in seen or name is None:
                summary["too_close"][rank] += 1
                continue
            seen.add(key)
            names.add(name)
            kept[rank].append(_gift(rank, effect, magnitude, trigger, theme, drawback, name))
    gifts = []
    for rank in RANKS:
        for g in kept[rank]:
            gifts.append(Gift(**{**g.to_dict(), "id": f"gift-{len(gifts) + 1:04d}"}))
    summary["kept"] = {r: len(kept[r]) for r in RANKS}
    return Library(tuple(gifts), summary)


def library_json(lib: Library) -> str:
    """One Gift per line, so a regenerated file diffs cleanly."""
    body = ",\n".join(json.dumps(g.to_dict(), ensure_ascii=False) for g in lib.gifts)
    return f'{{"summary": {json.dumps(lib.summary)},\n"gifts": [\n{body}\n]}}\n'


def write_library(path: Path = DATA_PATH, seed: int = GIFT_SEED) -> Library:
    lib = generate_library(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(library_json(lib), encoding="utf-8", newline="\n")
    return lib


def summary_lines(summary: dict) -> list[str]:
    def row(counts: dict) -> str:
        return " · ".join(f"{r} {counts[r]:,}" for r in RANKS) + f"  (total {sum(counts.values()):,})"

    kept = summary["kept"]
    return [
        f"🌀 Gift library: {sum(kept.values()):,} Gifts assembled from vetted parts (seed {summary['seed']})",
        "Kept: " + " · ".join(f"{r} {kept[r]}" for r in RANKS),
        "Rejected as over budget: " + row(summary["over_budget"]),
        "Rejected as under budget: " + row(summary["under_budget"]),
        "Rejected as too close to another Gift: " + row(summary["too_close"]),
    ]


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(summary_lines(write_library().summary)))
