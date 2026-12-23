"""Small helpers for sentences built from rules data."""


def a_or_an(name: str) -> str:
    """The name with its article: a Monk, an Iaijutsu Practitioner."""
    return f"{'an' if name[:1].lower() in 'aeiou' else 'a'} {name}"


def counted(name: str, n: int = 1) -> str:
    """An item in a sentence: "a Longsword", "Boots of Elvenkind", "2 × Torch"."""
    if n != 1:
        return f"{n} × {name}"
    thing = name.split(",")[0].split(" of ")[0].split(" +")[0]
    return name if thing.endswith(("s", "Armor", "Mail")) else a_or_an(name)
