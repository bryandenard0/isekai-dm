"""Small helpers for sentences built from rules data."""


def a_or_an(name: str) -> str:
    """The name with its article: a Monk, an Iaijutsu Practitioner."""
    return f"{'an' if name[:1].lower() in 'aeiou' else 'a'} {name}"
