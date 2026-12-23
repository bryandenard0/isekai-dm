from pathlib import Path

import pytest

from isekai_dm.ai.primer import MAX_PRIMER_CHARS, PrimerError, dm_rules, load_primer

ROOT = Path(__file__).resolve().parents[1]


def test_the_repo_primer_loads_without_the_to_do_list():
    text = load_primer(ROOT / "lore" / "aetheris.md")
    assert "Aetheris is a world reborn" in text
    assert "Still to write" not in text and "The eleven regions: name" not in text


def test_primer_strips_only_the_to_do_section(tmp_path):
    p = tmp_path / "w.md"
    p.write_text("# W\n\nCanon.\n\n## Still to write\n\n- later\n", encoding="utf-8")
    assert load_primer(p) == "# W\n\nCanon."
    p.write_text("# W\n\nCanon only.\n", encoding="utf-8")
    assert load_primer(p) == "# W\n\nCanon only."


def test_missing_primer(tmp_path):
    with pytest.raises(PrimerError, match=r"The world primer .*nope\.md is missing\. Set WORLD_PRIMER"):
        load_primer(tmp_path / "nope.md")


def test_oversize_primer(tmp_path):
    p = tmp_path / "big.md"
    p.write_text("x" * (MAX_PRIMER_CHARS + 1), encoding="utf-8")
    with pytest.raises(PrimerError, match=r"The world primer is 20,001 characters; keep it under 20,000"):
        load_primer(p)


def test_empty_primer(tmp_path):
    p = tmp_path / "empty.md"
    p.write_text("## Still to write\n- all of it\n", encoding="utf-8")
    with pytest.raises(PrimerError, match="is empty"):
        load_primer(p)


def test_dm_rules_say_rules_are_code():
    rules = dm_rules()
    assert "request_check" in rules
    assert "Never state the result of a roll" in rules
    assert "romance can be implied, never explicit" in rules.lower()
    assert "under 180 words" in rules
    assert len(rules.split()) < 1200         # raised for places (Plan 16b), death (Plan 10), rests (11), story Gifts (11d), shops (13), friends (14), Senpai (15)
