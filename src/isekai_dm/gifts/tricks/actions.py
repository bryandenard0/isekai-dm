"""Gifts a player uses on their own turn: with a Bonus Action, or for free. Each function checks, then returns what
happens (see gifts/tricks/__init__.py)."""
from __future__ import annotations

from isekai_dm.combat import ActionError
from isekai_dm.combat.areas import DIRECTION_WORDS, DIRECTIONS, area_squares
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.board import cover
from isekai_dm.combat.conditions import effective_speed, remove_condition
from isekai_dm.combat.sight import CANDLE
from isekai_dm.gifts.tricks import Trick
from isekai_dm.gifts.tricks.common import (
    NO_BOARD,
    blast,
    block,
    dice,
    free_squares,
    movable,
    near,
    put,
    saves,
    spot,
    square,
    who,
    willing,
)

DAMAGE_TYPES = ("acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic", "piercing", "poison", "psychic",
                "radiant", "slashing", "thunder")
MINUTE = 10                 # rounds


def _need_board(enc, g) -> None:
    if enc.board is None:
        raise ActionError(NO_BOARD.format(g.name))


# --- C -------------------------------------------------------------------------------------------------------------
def pocket_gale(enc, srd, me, g, s):
    t = who(enc, me, g, s, "any", 5)

    def go():
        saved, how = saves(enc, me, t, "str")
        if saved:
            return [f"{how}. {t.name} stands firm."]
        if enc.board is None:
            return [f"{how}. {t.name} is pushed 10 feet away."]
        return [f"{how}. {enc.push(t.id, me.id, 10)}"]
    return go


def loose_stones(enc, srd, me, g, s):
    from isekai_dm.gifts.tricks.hooks import STONES
    at = square(enc, me, g, s.get("option"), 30)

    def go():
        enc._drop_zone(STONES, me.id)
        enc._lay_zone("stones", STONES, block(enc, at, 10), me.id, g.name)
        enc._last("loose-stones", me.id, "start", zone=STONES)
        return [f"loose stones make the 10-ft square at {at} Difficult Terrain until {me.name}'s next turn."]
    return go


def loud_heart(enc, srd, me, g, s):
    t = who(enc, me, g, s, "ally", 30)
    if "frightened" not in t.conditions:
        raise ActionError(f"{t.name} isn't Frightened.")

    def go():
        remove_condition(t, "frightened")
        for conc in enc.concentration.values():
            conc.effects[:] = [x for x in conc.effects if x != (t.id, "frightened")]
        return [f"{t.name} hears {me.name}'s heart, and shakes off the fear."]
    return go


def low_sun(enc, srd, me, g, s):
    t = who(enc, me, g, s, "foe", 15)

    def go():
        t.effects.add("addled")
        return [f"dazzled, {t.name} can't make Opportunity Attacks until its next turn."]
    return go


def changing_places(enc, srd, me, g, s):
    _need_board(enc, g)
    t = who(enc, me, g, s, "ally", 5)
    willing(enc, t)
    movable(enc, t)
    movable(enc, me)
    if not effective_speed(me, me.speed):
        raise ActionError(f"{me.name} can't move right now (speed 0).")

    def go():
        at = enc.board.positions
        mine, theirs = at[me.id], at[t.id]
        at[me.id], at[t.id] = theirs, mine
        after = put(enc, me, theirs)
        secret = me.id in enc.hide_totals or t.id in enc.hide_totals
        return [f"{me.name} and {t.name} swap places" + ("." if secret else f" ({theirs} and {mine})."), *after]
    return go


def handy_shadow(enc, srd, me, g, s):
    """It fetches a light lying within reach, sets one the holder carries down on a named square, or does something
    small that the DM describes."""
    lights = [x for x in enc.lights if x.kind != CANDLE and not x.magical]
    if not s.get("option") or enc.board is None:
        lying = [x for x in lights if x.square is not None and enc.board is not None
                 and enc.board.distance(enc.board.positions[me.id], x.square) <= 15]
        if not lying:
            return lambda: [f"{me.name}'s shadow reaches out up to 15 ft and fetches or drops one small thing."]
        found = lying[0]
        where = found.square
    else:
        where = square(enc, me, g, s["option"], 15)
        found = next((x for x in lights if x.square == where), None)
        mine = next((x for x in lights if x.carrier == me.id), None)
        if found is None and mine is not None:
            def drop():
                mine.carrier, mine.square = None, where
                return [f"{me.name}'s shadow sets the {mine.kind} down at {where}."]
            return drop
        if found is None:
            return lambda: [f"{me.name}'s shadow reaches {where} and fetches or drops one small thing."]

    def fetch():
        found.carrier, found.square = me.id, None
        return [f"{me.name}'s shadow fetches the {found.kind} from {where}."]
    return fetch


# --- B -------------------------------------------------------------------------------------------------------------
def borrowed_second(enc, srd, me, g, s):
    t = who(enc, me, g, s, "ally", awake=True)
    if t.owner is not None:
        raise ActionError(f"{t.name} has no turn of its own to trade.")
    willing(enc, t)

    def go():
        enc.trades.append((me.id, t.id))
        return [f"from the next round on, {me.name} and {t.name} trade places in the turn order."]
    return go


def paper_double(enc, srd, me, g, s):
    def go():
        enc._last("paper-double", me.id, "start")
        return [f"the next attack on {me.name} before their next turn hits a paper copy instead."]
    return go


def red_string(enc, srd, me, g, s):
    _need_board(enc, g)
    t = who(enc, me, g, s, "ally", 60)
    willing(enc, t)
    movable(enc, t)
    here, there = enc.board.positions[me.id], enc.board.positions[t.id]
    if enc.board.distance(here, there) <= 5:
        raise ActionError(f"{t.name} is already beside {me.name}.")
    room = free_squares(enc, here, 5)
    if not room:
        raise ActionError(f"There's no free square beside {me.name}.")
    to = min(room, key=lambda sq: enc.board.distance(sq, there))
    def go():
        after = put(enc, t, to)
        secret = t.id in enc.hide_totals or me.id in enc.hide_totals
        return [f"{t.name} is pulled safely " + ("" if secret else f"to {to}, ") + f"beside {me.name}.", *after]
    return go


def heavy_shadow(enc, srd, me, g, s):
    from isekai_dm.gifts.tricks.hooks import ROOTED
    t = who(enc, me, g, s, "foe", 30)

    def go():
        saved, how = saves(enc, me, t, "str")
        if saved:
            return [f"{how}. {t.name} tears its shadow loose."]
        t.effects.add(ROOTED)
        enc._last("heavy-shadow", me.id, "end", t.id, enc._next_end(t.id), undo=[("effect", t.id, ROOTED)])
        return [f"{how}. {t.name} can't move until the end of its next turn."]
    return go


def nail_rain(enc, srd, me, g, s):
    at = square(enc, me, g, s.get("option"), 60)

    def go():
        amount = dice(enc, f"{g.number(me.character.level)}d6")
        return [f"nails rain on the 10-ft square at {at}: {amount} piercing damage.",
                *blast(enc, me, g, block(enc, at, 10), amount, "piercing")]
    return go


def kindled_blade(enc, srd, me, g, s):
    t = who(enc, me, g, s, "ally", awake=True)

    def go():
        text = f"{g.number(me.character.level)}d6"
        enc._last("kindled-blade", me.id, "fight", ally=t.id, hits=2, dice=text)
        return [f"{t.name}'s next two hits deal {text} more fire damage."]
    return go


def frost_print(enc, srd, me, g, s):
    from isekai_dm.gifts.tricks.hooks import ICE
    _need_board(enc, g)
    if not effective_speed(me, me.speed):
        raise ActionError(f"{me.name} can't move right now (speed 0).")

    def go():
        enc._lay_zone("ice", ICE, (), me.id, g.name)
        enc._last("frost-print", me.id, "start", zone=ICE, turn=enc.round)
        return [f"the squares {me.name} leaves this turn turn to ice until their next turn."]
    return go


def long_arm(enc, srd, me, g, s):
    def go():
        enc._last("long-arm", me.id, "end")
        return [f"{me.name}'s melee attacks reach 5 ft farther this turn."]
    return go


def bramble_pelt(enc, srd, me, g, s):
    def go():
        text = f"{g.number(me.character.level)}d6"
        enc._last("bramble-pelt", me.id, "start", left=3, dice=text)
        return [f"for 3 rounds, a foe that ends its turn beside {me.name} takes {text} piercing damage."]
    return go


def wall_walker(enc, srd, me, g, s):
    _need_board(enc, g)

    def go():
        enc._last("wall-walker", me.id, "end")
        enc.turns[me.id].disengaged = True
        return [f"this turn {me.name} walks over walls and through foes, and provokes nothing."]
    return go


def statue_breath(enc, srd, me, g, s):
    from isekai_dm.gifts.tricks.hooks import STATUE
    turn = enc.turns[me.id]
    if turn.moved or turn.attacks_made or not turn.action or not turn.bonus_action:
        raise ActionError(f"{g.name} comes before anything else on your turn.")

    def go():
        me.effects.add(STATUE)
        turn.movement = turn.free_move = 0
        enc._last("statue-breath", me.id, "start", undo=[("effect", me.id, STATUE)])
        return [f"until their next turn {me.name} takes half damage, but can't move or attack."]
    return go


# --- A -------------------------------------------------------------------------------------------------------------
def stillwater_hush(enc, srd, me, g, s):
    def go():
        enc._last("stillwater-hush", me.id, "start", left=MINUTE)
        return [f"for a minute, no one within 15 ft of {me.name} can take Reactions, friend or foe."]
    return go


def spare_moment(enc, srd, me, g, s):
    turn = enc.turns[me.id]
    if turn.bonus_action:
        raise ActionError(f"{me.name} still has a Bonus Action: use {g.name} after it.")

    def go():
        turn.bonus_action = True
        return [f"{me.name} has one more Bonus Action this turn."]
    return go


def answering_steel(enc, srd, me, g, s):
    def go():
        enc._last("answering-steel", me.id, "start", done=[])
        return [f"until {me.name}'s next turn, each foe that misses them in melee takes their weapon's damage, once."]
    return go


def blade_orchard(enc, srd, me, g, s):
    def go():
        text = f"{g.number(me.character.level)}d4"
        enc._last("blade-orchard", me.id, "start", left=3, dice=text)
        return [(f"for 3 rounds, a floating blade strikes a foe within 30 ft at the end of each of {me.name}'s turns "
                f"({text} force damage).")]
    return go


def gate_step(enc, srd, me, g, s):
    to = square(enc, me, g, s.get("option"), 60)
    movable(enc, me)
    ally = None
    if s.get("target"):
        ally = who(enc, me, g, s, "ally", 5)
        willing(enc, ally)
        movable(enc, ally)
    if enc.board.occupant(to) not in (None, ally.id if ally else None, me.id):
        raise ActionError(f"{to} is taken by {enc.combatants[enc.board.occupant(to)].name}.")
    beside = None
    if ally is not None:
        room = [sq for sq in free_squares(enc, to, 5)]
        if enc.board.distance(enc.board.positions[me.id], to) <= 5 and enc.board.positions[me.id] != to:
            room.append(enc.board.positions[me.id])
        if not room:
            raise ActionError(f"There's no room beside {to} for {ally.name}.")
        beside = room[0]

    def go():
        if ally is None:
            after = put(enc, me, to)
            return [f"{me.name} appears {spot(enc, me)}.", *after]
        enc.board.positions[ally.id] = beside
        after = put(enc, me, to)
        return [f"{me.name} appears {spot(enc, me)}, and {ally.name} {spot(enc, ally)}.", *after]
    return go


def storms_ledger(enc, srd, me, g, s):
    _need_board(enc, g)
    held = enc.charges.get(me.id, 0)
    if not held:
        raise ActionError(f"{g.name} holds no charges yet: each hit on {me.name} stores one.")
    here = enc.board.positions[me.id]

    def line(aim: str):
        return frozenset(sq for sq in area_squares(enc.board, "line", 30, origin=here, aim=aim)
                         if enc.board.terrain_at(sq) != "wall" and cover(enc.board, here, sq).level != "total")
    aim = s.get("option")
    if aim is None:
        t = who(enc, me, g, s, "foe", 30)
        aim = next((a for a in DIRECTIONS if enc.board.positions[t.id] in line(a)), None)
        if aim is None:
            raise ActionError(f"No straight line from {me.name} reaches {t.name}. Name a direction: "
                              f"{', '.join(DIRECTIONS)}.")

    def go():
        enc.charges[me.id] = 0
        amount = dice(enc, f"{held}d8")
        return [f"{held} stored charge{'s' if held > 1 else ''} leap {DIRECTION_WORDS[aim]}: {amount} lightning damage.",
                *blast(enc, me, g, line(aim), amount, "lightning", spare=me.id)]
    return go


def giants_minute(enc, srd, me, g, s):
    def go():
        text = f"{g.number(me.character.level)}d4"
        enc._last("giants-minute", me.id, "start", left=MINUTE, dice=text)
        return [f"for a minute {me.name} is Large, and their weapon hits deal {text} more damage."]
    return go


def pyre_oath(enc, srd, me, g, s):
    t = who(enc, me, g, s, "foe")

    def go():
        text = f"{g.number(me.character.level)}d8"
        enc._last("pyre-oath", me.id, "fight", foe=t.id, dice=text)
        return [f"until {t.name} falls, {me.name}'s hits on it deal {text} more fire damage. Hits on others deal half."]
    return go


def rewound_step(enc, srd, me, g, s):
    if enc._lasting("rewound-step", me.id):
        raise ActionError(f"{g.name} is already set for the end of this turn.")

    def go():
        enc._last("rewound-step", me.id, "end")
        return [f"at the end of this turn, {me.name} will be back where it began."]
    return go


def captains_breath(enc, srd, me, g, s):
    t = who(enc, me, g, s, "ally", awake=True)
    willing(enc, t)
    if "deafened" in t.conditions:
        raise ActionError(f"{t.name} can't hear {me.name}.")
    require_can_act(t)
    enc._no_blows(t)
    if not enc.may_react(t.id):
        raise ActionError(f"{t.name} has no Reaction left this round.")
    found = enc._reachable_foe(t)
    if found is None:
        raise ActionError(f"{t.name} has no foe in reach.")

    def go():
        foe, weapon, kw = found
        enc.use("reaction", t.id)
        r = enc._resolve_attack(srd, t, foe, weapon, attack_action=False, **kw)
        what = f"hits for {r.damage.taken} damage" if r.hit and r.damage else "misses"
        return [f"at {me.name}'s word, {t.name} attacks {foe.name} with the {weapon} and {what}.", *r.notes]
    return go


def living_wall(enc, srd, me, g, s):
    def go():
        enc._last("living-wall", me.id, "start", left=MINUTE)
        return [f"for a minute {me.name} can't be moved, and allies beside them have Half Cover."]
    return go


def black_tide(enc, srd, me, g, s):
    from isekai_dm.gifts.tricks.hooks import TIDE
    _need_board(enc, g)
    at = square(enc, me, g, s.get("option") or str(enc.board.positions[me.id]), 60)

    def go():
        enc._lay_zone("magical-darkness", TIDE, area_squares(enc.board, "sphere", 15, origin=at), me.id, g.name)
        enc._last("black-tide", me.id, "start", left=MINUTE, zone=TIDE)
        return [f"for a minute, Darkness fills 15 ft around {at}, and {me.name} can see through it."]
    return go


# --- S -------------------------------------------------------------------------------------------------------------
def hearts_exchange(enc, srd, me, g, s):
    from isekai_dm.combat.hp import heal
    t = who(enc, me, g, s, "ally", 5)
    missing, spare = t.max_hp - t.hp, me.hp - 1
    if missing < 1:
        raise ActionError(f"{t.name} isn't hurt.")
    if spare < 1:
        raise ActionError(f"{me.name} has no HP to give.")
    amount = min(s.get("amount") or max(1, me.hp // 2), missing, spare)

    def go():
        me.hp -= amount
        return [f"{me.name} gives {t.name} {heal(t, amount)} HP (HP {me.hp} left)."]
    return go


def green_hour(enc, srd, me, g, s):
    def go():
        text = f"{g.number(me.character.level)}d6"
        enc._last("green-hour", me.id, "start", left=3, dice=text)
        return [f"for 3 rounds, a Bloodied ally who starts a turn within 10 ft of {me.name} regains {text} HP."]
    return go


def stopped_clock(enc, srd, me, g, s):
    from isekai_dm.gifts.tricks.hooks import FROZEN
    if FROZEN in me.effects or enc.again == me.id:
        raise ActionError("The clock is already stopped.")

    def go():
        enc.again = me.id
        return [f"{me.name} takes another turn right after this one, but can't attack or deal damage in it."]
    return go


def falling_star(enc, srd, me, g, s):
    at = square(enc, me, g, s.get("option"), 60)

    def go():
        text = f"{g.number(me.character.level)}d6"
        enc._last("falling-star", me.id, "start", squares=sorted(block(enc, at, 20)), dice=text)
        return [(f"a star will fall on the 20-ft square at {at} as {me.name}'s next turn starts ({text} radiant damage). "
                "It spares no one.")]
    return go


def rising_shadow(enc, srd, me, g, s):
    def go():
        enc._last("rising-shadow", me.id, "start", left=3)
        return [f"for 3 rounds {me.name}'s shadow fights beside them, copying one weapon attack each turn for half damage."]
    return go


def struck_from_the_book(enc, srd, me, g, s):
    kind = s["option"]

    def go():
        enc._last("struck-from-the-book", me.id, "start", kind=kind)
        return [f"until {me.name}'s next turn, {kind} damage harms no one."]
    return go


def all_eyes(enc, srd, me, g, s):
    foes = [c for c in enc.combatants.values() if c.side != me.side and c.conscious and near(enc, me, c, 60)]
    if not foes:
        raise ActionError(f"There's no foe within 60 ft of {me.name}.")

    def go():
        lines, caught = [f"every eye turns to {me.name}, who takes half damage until their next turn."], []
        for c in foes:
            saved, how = saves(enc, me, c, "wis")
            if not saved:
                caught.append(c.id)
            lines.append(f"{how}. {c.name} {'looks away' if saved else f'can attack only {me.name}'}.")
        enc._last("all-eyes", me.id, "start", foes=caught)
        return lines
    return go


TRICKS = (
    Trick("pocket-gale", "bonus", pocket_gale, target="any"),
    Trick("loose-stones", "bonus", loose_stones, square="needed"),
    Trick("loud-heart", "bonus", loud_heart, target="ally"),
    Trick("low-sun", "bonus", low_sun, target="foe"),
    Trick("changing-places", "free", changing_places, target="ally"),
    Trick("handy-shadow", "free", handy_shadow, square="optional"),
    Trick("borrowed-second", "bonus", borrowed_second, target="ally"),
    Trick("paper-double", "bonus", paper_double),
    Trick("red-string", "bonus", red_string, target="ally"),
    Trick("heavy-shadow", "bonus", heavy_shadow, target="foe"),
    Trick("nail-rain", "bonus", nail_rain, square="needed"),
    Trick("kindled-blade", "bonus", kindled_blade, target="ally"),
    Trick("frost-print", "bonus", frost_print),
    Trick("long-arm", "bonus", long_arm),
    Trick("bramble-pelt", "bonus", bramble_pelt),
    Trick("wall-walker", "bonus", wall_walker),
    Trick("statue-breath", "bonus", statue_breath),
    Trick("stillwater-hush", "bonus", stillwater_hush),
    Trick("spare-moment", "free", spare_moment),
    Trick("answering-steel", "bonus", answering_steel),
    Trick("blade-orchard", "bonus", blade_orchard),
    Trick("gate-step", "bonus", gate_step, square="needed"),
    Trick("storms-ledger", "bonus", storms_ledger, options=tuple(DIRECTIONS)),
    Trick("giants-minute", "bonus", giants_minute),
    Trick("pyre-oath", "bonus", pyre_oath, target="foe"),
    Trick("rewound-step", "free", rewound_step, late_price=True),
    Trick("captains-breath", "bonus", captains_breath, target="ally"),
    Trick("living-wall", "bonus", living_wall),
    Trick("black-tide", "bonus", black_tide, square="optional"),
    Trick("hearts-exchange", "bonus", hearts_exchange, target="ally", amount=True),
    Trick("green-hour", "bonus", green_hour),
    Trick("stopped-clock", "free", stopped_clock),
    Trick("falling-star", "bonus", falling_star, square="needed"),
    Trick("rising-shadow", "bonus", rising_shadow),
    Trick("struck-from-the-book", "bonus", struck_from_the_book, options=DAMAGE_TYPES, option_needed=True),
    Trick("all-eyes", "bonus", all_eyes),
)


class ActionTricks:
    """What those Gifts do later on."""

    def _star_lands(self, x: dict) -> list[str]:
        me = self.combatants[x["by"]]
        from isekai_dm.gifts.use import holder_gift
        amount = dice(self, x["dice"])
        return [f"🌀 Falling Star: the star lands. {amount} radiant damage.",
                *blast(self, me, holder_gift(me), set(x["squares"]), amount, "radiant")]

    def _rewind(self, x: dict) -> list[str]:
        """Rewound Step: back to where the turn began, without the conditions gained since."""
        c = self.combatants[x["by"]]
        from isekai_dm.gifts.use import holder_gift
        price = self._gift_drawback(c, holder_gift(c))
        if not c.conscious:
            return price
        at, before = self.turn_began[c.id]
        lines = []
        for cond in sorted(set(c.direct_conditions) - before - {"exhaustion"} - self._price_of(c)):
            remove_condition(c, cond)
            lines.append(f"🌀 {c.name} is no longer {cond.title()}.")
        if at is None or self.board.positions[c.id] == at:
            return [f"🌀 Rewound Step: {c.name}'s turn folds back on itself.", *lines, *price]
        if self.board.occupant(at) is not None or self._lasting("living-wall", c.id):
            return [f"🌀 Rewound Step: {c.name} can't get back to where the turn began.", *lines, *price]
        after = put(self, c, at)
        where = "" if c.id in self.hide_totals else f" at {at},"
        return [f"🌀 Rewound Step: {c.name} is back{where} where the turn began.", *after, *lines, *price]

    def _price_of(self, c) -> set[str]:
        return {t["undo"][1] for t in self.gift_timers if t["holder"] == c.id and t["undo"][0] == "condition"}


