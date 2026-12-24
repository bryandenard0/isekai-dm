import pytest

from isekai_dm.rules.character import build_character
from isekai_dm.rules.features import choose_class_options
from isekai_dm.rules.levelup import level_up
from isekai_dm.rules.spellcasting import choose_spells
from isekai_dm.srd import load_srd


@pytest.fixture(autouse=True)
def a_party_of_one(request, monkeypatch):
    """Most tests play with one character, though a real campaign needs two (sessions.FEWEST). The rule itself is tested
    with `@pytest.mark.real_party`, and the dry runs keep to it."""
    if "real_party" not in request.keywords and request.path.name != "test_cli.py":
        from isekai_dm.bot import sessions
        monkeypatch.setattr(sessions, "FEWEST", 1)


@pytest.fixture
def srd():
    return load_srd()


@pytest.fixture
def kaito(srd):
    return build_character(
        srd, name="Kaito", class_name="Rogue", species_name="Human", background_name="Criminal",
        scores={"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8},
        background_increase={"dex": 1, "con": 1, "int": 1},
        class_skills=["Acrobatics", "Deception", "Insight", "Perception"],
        armor="leather-armor", weapons=("Katana", "Kunai"),
    )


@pytest.fixture
def mira(srd):
    return build_character(
        srd, name="Mira", class_name="Fighter", species_name="Dwarf", background_name="Soldier",
        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
        armor="chain-mail", shield=True, weapons=("Katana",),
    )


@pytest.fixture
def rin(srd):
    return build_character(
        srd, name="Rin", class_name="Wizard", species_name="Elf", background_name="Sage",
        scores={"str": 8, "dex": 14, "con": 13, "int": 15, "wis": 12, "cha": 10},
        background_increase={"int": 2, "con": 1}, class_skills=["Investigation", "Medicine"],
    )


@pytest.fixture
def sora(srd):
    return build_character(
        srd, name="Sora", class_name="Cleric", species_name="Human", background_name="Acolyte",
        scores={"str": 13, "dex": 10, "con": 14, "int": 8, "wis": 15, "cha": 12},
        background_increase={"wis": 2, "cha": 1}, class_skills=["Medicine", "Persuasion"],
        armor="chain-shirt", shield=True,
    )


@pytest.fixture
def goro(srd):
    return build_character(
        srd, name="Goro", class_name="Barbarian", species_name="Orc", background_name="Soldier",
        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
        weapons=("Nodachi", "Handaxe"),
    )


@pytest.fixture
def aria(srd):
    return build_character(
        srd, name="Aria", class_name="Paladin", species_name="Human", background_name="Acolyte",
        scores={"str": 15, "dex": 10, "con": 13, "int": 8, "wis": 12, "cha": 14},
        background_increase={"wis": 1, "cha": 2}, class_skills=["Athletics", "Persuasion"],
        armor="chain-mail", shield=True, weapons=("Katana",),
    )


@pytest.fixture
def fen(srd):
    return build_character(
        srd, name="Fen", class_name="Ranger", species_name="Elf", background_name="Sage",
        scores={"str": 12, "dex": 15, "con": 13, "int": 10, "wis": 14, "cha": 8},
        background_increase={"con": 1, "wis": 2}, class_skills=["Perception", "Stealth", "Survival"],
        armor="leather-armor", weapons=("Yumi",),
    )


@pytest.fixture
def lin(srd):
    return build_character(
        srd, name="Lin", class_name="Monk", species_name="Human", background_name="Sage",
        scores={"str": 10, "dex": 15, "con": 13, "int": 8, "wis": 14, "cha": 12},
        background_increase={"con": 1, "wis": 2}, class_skills=["Acrobatics", "Stealth"],
    )


@pytest.fixture
def fighter1(srd, mira):
    return choose_class_options(srd, mira, fighting_style="Defense", weapon_masteries=["Katana", "greatsword", "longbow"])


@pytest.fixture
def rogue1(srd, kaito):
    return choose_class_options(srd, kaito, expertise=["Stealth", "Perception"], weapon_masteries=["Kunai", "shortbow"])


@pytest.fixture
def barbarian1(srd, goro):
    return choose_class_options(srd, goro, weapon_masteries=["Nodachi", "Handaxe"])


@pytest.fixture
def ranger1(srd, fen):
    r = choose_class_options(srd, fen, weapon_masteries=["Yumi", "shortsword"])
    return choose_spells(srd, r, cantrips=[], prepared=["Cure Wounds", "Ensnaring Strike"])


@pytest.fixture
def paladin1(srd, aria):
    p = choose_class_options(srd, aria, weapon_masteries=["Katana", "javelin"])
    return choose_spells(srd, p, cantrips=[], prepared=["Bless", "Cure Wounds"])


@pytest.fixture
def fighter3(srd, fighter1):
    return level_up(srd, level_up(srd, fighter1), subclass="Champion")


@pytest.fixture
def rogue3(srd, rogue1):
    return level_up(srd, level_up(srd, rogue1), subclass="Thief")


@pytest.fixture
def barbarian3(srd, barbarian1):
    return level_up(srd, level_up(srd, barbarian1), subclass="Path of the Berserker", skill="Nature")


@pytest.fixture
def paladin3(srd, paladin1):
    p2 = level_up(srd, paladin1, fighting_style="Defense", prepared=["Bless", "Cure Wounds", "Heroism"])
    return level_up(srd, p2, subclass="Oath of Devotion", prepared=["Bless", "Cure Wounds", "Heroism", "Command"])


@pytest.fixture
def lin3(srd, lin):
    return level_up(srd, level_up(srd, lin), subclass="Warrior of the Open Hand")


@pytest.fixture
def ranger3(srd, ranger1):
    r2 = level_up(srd, ranger1, fighting_style="Archery", expertise=["Stealth"],
                  prepared=["Cure Wounds", "Ensnaring Strike", "Goodberry"])
    return level_up(srd, r2, subclass="Hunter", hunters_prey="colossus-slayer",
                    prepared=["Cure Wounds", "Ensnaring Strike", "Goodberry", "Longstrider"])


@pytest.fixture
def mei(srd):
    return build_character(
        srd, name="Mei", class_name="Bard", species_name="Human", background_name="Acolyte",
        scores={"str": 8, "dex": 14, "con": 13, "int": 10, "wis": 12, "cha": 15},
        background_increase={"cha": 2, "wis": 1}, class_skills=["Performance", "Persuasion", "Deception"],
        armor="leather-armor", weapons=("Kunai",),
    )


@pytest.fixture
def mei1(srd, mei):
    return choose_spells(srd, mei, cantrips=["Vicious Mockery", "Light"],
                         prepared=["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray"])


@pytest.fixture
def cleric1(srd, sora):
    c = choose_class_options(srd, sora, order="Protector")
    return choose_spells(srd, c, cantrips=["Sacred Flame", "Guidance", "Spare the Dying"],
                         prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])


WIZ_BOOK = ["Magic Missile", "Burning Hands", "Shield", "Sleep", "Detect Magic", "Mage Armor"]


@pytest.fixture
def wizard1(srd, rin):
    return choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                         prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep"], spellbook=WIZ_BOOK)


BARD_6 = ["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray", "Thunderwave", "Hold Person"]


@pytest.fixture
def mei3(srd, mei1):
    b2 = level_up(srd, mei1, expertise=["Performance", "Persuasion"],
                  prepared=["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray", "Thunderwave"])
    return level_up(srd, b2, subclass="College of Lore", bonus_skills=["Arcana", "History", "Nature"],
                    prepared=BARD_6)


CLERIC_5 = ["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word", "Shield of Faith"]
CLERIC_6 = ["Cure Wounds", "Guiding Bolt", "Healing Word", "Shield of Faith", "Spiritual Weapon", "Prayer of Healing"]


@pytest.fixture
def cleric3(srd, cleric1):
    c2 = level_up(srd, cleric1, prepared=CLERIC_5)
    return level_up(srd, c2, subclass="Life Domain", prepared=CLERIC_6)


@pytest.fixture
def wizard3(srd, wizard1):
    w2 = level_up(srd, wizard1, expertise=["Investigation"], spellbook_add=["Chromatic Orb", "Thunderwave"],
                  prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Thunderwave"])
    return level_up(srd, w2, subclass="Evoker", spellbook_add=["Misty Step", "Hold Person"],
                    savant=["Scorching Ray", "Shatter"],
                    prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Thunderwave", "Scorching Ray"])


CASTER_SCORES = {"str": 8, "dex": 14, "con": 13, "int": 10, "wis": 12, "cha": 15}


@pytest.fixture
def hana_base(srd):
    return build_character(
        srd, name="Hana", class_name="Druid", species_name="Elf", background_name="Sage",
        scores={**CASTER_SCORES, "wis": 15, "cha": 12}, background_increase={"wis": 2, "con": 1},
        class_skills=["Medicine", "Perception"], armor="leather-armor", shield=True,
    )


@pytest.fixture
def hana(srd, hana_base):
    from helpers import HANA_4
    return choose_spells(srd, choose_class_options(srd, hana_base, order="Magician"),
                         cantrips=["Produce Flame", "Shillelagh", "Guidance"], prepared=HANA_4)


@pytest.fixture
def hana2(srd, hana):
    from helpers import HANA_5, HANA_FORMS
    return level_up(srd, hana, wild_forms=HANA_FORMS, prepared=HANA_5)


@pytest.fixture
def hana3(srd, hana2):
    from helpers import HANA_6
    return level_up(srd, hana2, subclass="Circle of the Land", land="arid", prepared=HANA_6)


@pytest.fixture
def ren(srd):
    from helpers import REN_2
    base = build_character(
        srd, name="Ren", class_name="Sorcerer", species_name="Dragonborn", background_name="Acolyte",
        scores=CASTER_SCORES, background_increase={"cha": 2, "wis": 1}, class_skills=["Arcana", "Persuasion"],
    )
    return choose_spells(srd, base, cantrips=["Fire Bolt", "Sorcerous Burst", "Light", "Mage Hand"], prepared=REN_2)


@pytest.fixture
def ren2(srd, ren):
    from helpers import REN_4
    return level_up(srd, ren, metamagic=["Quickened Spell", "Transmuted Spell"], prepared=REN_4)


@pytest.fixture
def ren3(srd, ren2):
    from helpers import REN_6
    return level_up(srd, ren2, subclass="Draconic Sorcery", prepared=REN_6)


@pytest.fixture
def akira_base(srd):
    base = build_character(
        srd, name="Akira", class_name="Warlock", species_name="Tiefling", background_name="Acolyte",
        scores=CASTER_SCORES, background_increase={"cha": 2, "wis": 1}, class_skills=["Deception", "Intimidation"],
        armor="leather-armor", weapons=("Katana",),
    )
    return base


@pytest.fixture
def akira(srd, akira_base):
    from helpers import AKIRA_2
    return choose_spells(srd, choose_class_options(srd, akira_base, invocations=["Pact of the Blade"],
                                                   pact_weapon="Katana"),
                         cantrips=["Eldritch Blast", "Chill Touch"], prepared=AKIRA_2)


@pytest.fixture
def akira3(srd, akira):
    from helpers import AKIRA_3, AKIRA_4
    two = level_up(srd, akira, invocations=["Agonizing Blast: Eldritch Blast", "Fiendish Vigor"], prepared=AKIRA_3)
    return level_up(srd, two, subclass="Fiend Patron", prepared=AKIRA_4)


@pytest.fixture
def no_feats(monkeypatch):
    """For tests that script every die of some other rule: Soldiers don't roll Savage Attacker's second roll and
    Criminals don't add Alert. The feats have their own tests (test_feats.py)."""
    for module in ("combat.class_features", "rules.derived"):
        monkeypatch.setattr(f"isekai_dm.{module}.has_feat", lambda srd, ch, index: False)


@pytest.fixture
def iris1(srd):
    return build_character(
        srd, name="Iris", class_name="Iaijutsu Practitioner", species_name="Human", background_name="Sage",
        scores={"str": 8, "dex": 15, "con": 13, "int": 10, "wis": 12, "cha": 14},
        background_increase={"con": 1, "wis": 2}, class_skills=["Acrobatics", "Insight", "Persuasion"],
        armor="leather-armor", weapons=("Iai Blade",),
    )


@pytest.fixture
def iris(srd, iris1):
    """Iris at level 3 or higher: iris("School of Patience"), iris("School of Silence", 5)."""
    def at(school="School of Resilience", level=3):
        ch = level_up(srd, level_up(srd, iris1), subclass=school)
        if level >= 4:
            ch = level_up(srd, ch, increase={"cha": 2})
        return level_up(srd, ch) if level >= 5 else ch
    return at


@pytest.fixture
def rocco1(srd):
    return build_character(
        srd, name="Rocco", class_name="Pugilist", species_name="Human", background_name="Sage",
        scores={"str": 15, "dex": 12, "con": 14, "int": 8, "wis": 10, "cha": 13},
        background_increase={"con": 2, "wis": 1}, class_skills=["Athletics", "Perception"],
        weapons=("Club", "Handaxe"),
    )


@pytest.fixture
def rocco(srd, rocco1):
    """Rocco at any level: rocco(2), rocco(3, "Street Saint"), rocco(5)."""
    def at(level, style="Sweet Science"):
        ch = rocco1
        while ch.level < level:
            picks = {3: {"subclass": style} | ({"skill": "Acrobatics"} if style == "Squared Circle" else {}),
                     4: {"increase": {"con": 2}}}.get(ch.level + 1, {})
            ch = level_up(srd, ch, **picks)
        return ch
    return at


@pytest.fixture(autouse=True)
def bare_walls(monkeypatch):
    """No house art, whether or not the owner has painted it: pictures are drawn as they are without it."""
    from isekai_dm.present import house_art
    monkeypatch.setattr(house_art, "FOLDER", house_art.FOLDER / "not painted")
    house_art.house.cache_clear()
    yield
    house_art.house.cache_clear()
