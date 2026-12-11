import pytest

from isekai_dm.rules.reskins import RESKINS, resolve_weapon
from isekai_dm.srd import SrdLookupError


@pytest.mark.parametrize("name,index,display", [
    ("Katana", "longsword", "Katana (Longsword rules)"),
    ("KATANA ", "longsword", "Katana (Longsword rules)"),
    ("kunai", "dagger", "Kunai (Dagger rules)"),
    ("Yumi", "longbow", "Yumi (Longbow rules)"),
    ("Longsword", "longsword", "Longsword"),
])
def test_resolve(srd, name, index, display):
    ref = resolve_weapon(srd, name)
    assert (ref.rules_index, ref.display_name) == (index, display)


def test_all_six_reskins(srd):
    assert RESKINS == {"katana": "longsword", "wakizashi": "shortsword", "nodachi": "greatsword",
                       "naginata": "glaive", "kunai": "dagger", "yumi": "longbow"}
    for name in RESKINS:
        resolve_weapon(srd, name)


def test_unknown_weapon(srd):
    with pytest.raises(SrdLookupError):
        resolve_weapon(srd, "Lightsaber")


def test_armor_is_not_a_weapon(srd):
    with pytest.raises(SrdLookupError):
        resolve_weapon(srd, "Leather Armor")
