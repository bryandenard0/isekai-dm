"""Ready-made level-1 characters, a stand-in for the reincarnation scene (Plan 7). Each takes a Gift from the server's
pool: three offers rolled, the highest rank kept, the other two returned."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.bot import BotError
from isekai_dm.gifts.model import Gift
from isekai_dm.gifts.parts import RANKS
from isekai_dm.rules.character import Character, build_character
from isekai_dm.rules.dice import Rng
from isekai_dm.rules.features import choose_class_options
from isekai_dm.rules.spellcasting import choose_spells
from isekai_dm.srd import Srd

PREGENS: dict[str, dict] = {
    "kaito": {"class_name": "Rogue", "species_name": "Human", "background_name": "Criminal",
                  "scores": {"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8},
                  "background_increase": {"dex": 1, "con": 1, "int": 1},
                  "class_skills": ["Acrobatics", "Deception", "Insight", "Perception"],
                  "armor": "leather-armor", "weapons": ("Katana", "Kunai")},
    "mira": {"class_name": "Fighter", "species_name": "Dwarf", "background_name": "Soldier",
                 "scores": {"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
                 "background_increase": {"str": 2, "con": 1}, "class_skills": ["Perception", "Survival"],
                 "armor": "chain-mail", "shield": True, "weapons": ("Katana",)},
    "rin": {"class_name": "Wizard", "species_name": "Elf", "background_name": "Sage",
                "scores": {"str": 8, "dex": 14, "con": 13, "int": 15, "wis": 12, "cha": 10},
                "background_increase": {"int": 2, "con": 1}, "class_skills": ["Investigation", "Medicine"]},
    "sora": {"class_name": "Cleric", "species_name": "Human", "background_name": "Acolyte",
                 "scores": {"str": 13, "dex": 10, "con": 14, "int": 8, "wis": 15, "cha": 12},
                 "background_increase": {"wis": 2, "cha": 1}, "class_skills": ["Medicine", "Persuasion"],
                 "armor": "chain-shirt", "shield": True},
    "mei": {"class_name": "Bard", "species_name": "Human", "background_name": "Acolyte",
                "scores": {"str": 8, "dex": 14, "con": 13, "int": 10, "wis": 12, "cha": 15},
                "background_increase": {"cha": 2, "wis": 1}, "class_skills": ["Performance", "Persuasion", "Deception"],
                "armor": "leather-armor", "weapons": ("Kunai",)},
    "goro": {"class_name": "Barbarian", "species_name": "Orc", "background_name": "Soldier",
                 "scores": {"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
                 "background_increase": {"str": 2, "con": 1}, "class_skills": ["Perception", "Survival"],
                 "weapons": ("Nodachi", "Handaxe")},
}


def build_pregen(srd: Srd, key: str) -> Character:
    key = key.strip().lower()
    if key not in PREGENS:
        raise BotError(f"There's no ready-made character called '{key}'. "
                       f"Choose one of: {', '.join(k.title() for k in sorted(PREGENS))}.")
    ch = build_character(srd, name=key.title(), **PREGENS[key])
    if key == "rin":
        ch = choose_spells(srd, ch, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                           prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep"],
                           spellbook=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Detect Magic",
                                      "Mage Armor"])
    elif key == "sora":
        ch = choose_spells(srd, choose_class_options(srd, ch, order="Protector"),
                           cantrips=["Sacred Flame", "Guidance", "Spare the Dying"],
                           prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])
    elif key == "mei":
        ch = choose_spells(srd, ch, cantrips=["Vicious Mockery", "Light"],
                           prepared=["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray"])
    return ch


def take_pregen(srd: Srd, store, server: str, player: str, name: str, rng: Rng) -> tuple[Character, tuple[Gift, ...]]:
    """Give the player a ready-made character with a Gift from the server's pool, and save both."""
    current = store.character_of(server, player)
    if current is not None:
        raise BotError(f"You already play {current.name}. One character per player per server.")
    ch = build_pregen(srd, name)
    if store.character_named(server, ch.name) is not None:
        raise BotError(f"{ch.name} is already played by someone on this server. Choose another.")
    if store.name_taken(server, ch.name):
        raise BotError(f"{ch.name} has left the story on this server. Choose another.")
    pool = store.load_pool(server)
    offers = pool.roll_offers(player, rng)
    best = max(offers, key=lambda g: RANKS.index(g.rank))
    pool.pick(player, ch.name, best.id)
    ch = replace(ch, gift_id=best.id)
    from isekai_dm.bot.death import lost_a_graduate
    from isekai_dm.bot.profiles import set_tips
    veteran = lost_a_graduate(store, server, player)
    store.save_character(server, player, ch)
    store.save_pool(server, pool)
    if veteran:
        set_tips(store, server, ch.name, False)
    return ch, offers
