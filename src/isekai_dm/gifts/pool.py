"""The server-wide Gift pool: one holder per Gift, three offers per new character, Gifts returned on death.

This is engine state only: Discord buttons (Plan 5b) and Postgres (Plan 5) sit on top. It round-trips through JSON."""
from __future__ import annotations

from isekai_dm.gifts import GiftError
from isekai_dm.gifts.library import by_rank, gift
from isekai_dm.gifts.model import Gift
from isekai_dm.gifts.parts import RANK_ODDS, RANKS
from isekai_dm.rules.dice import Rng

OFFER_COUNT = 3


def roll_rank(rng: Rng) -> str:
    """One offer's rank: C 50%, B 30%, A 15%, S 5%."""
    n, top = rng.randint(1, 100), 0
    for rank in RANKS:
        top += RANK_ODDS[rank]
        if n <= top:
            return rank
    return RANKS[-1]


def _fallbacks(rank: str) -> list[str]:
    """The rank, then lower ranks, then higher ones."""
    i = RANKS.index(rank)
    return [rank, *reversed(RANKS[:i]), *RANKS[i + 1:]]


class GiftPool:
    """`holders`: Gift id -> its living holders (one, or a bloodline of siblings). `offers`: player -> the Gift ids
    reserved for them. `disabled`: Gifts the admin switched off."""

    def __init__(self) -> None:
        self.holders: dict[str, list[str]] = {}
        self.offers: dict[str, tuple[str, ...]] = {}
        self.disabled: set[str] = set()

    # --- queries ---------------------------------------------------------
    def _reserved(self) -> set[str]:
        return {gid for ids in self.offers.values() for gid in ids}

    def is_free(self, gift_id: str) -> bool:
        return gift_id not in self.holders and gift_id not in self.disabled and gift_id not in self._reserved()

    def gift_of(self, character: str) -> str | None:
        for gid, members in self.holders.items():
            if character in members:
                return gid
        return None

    def holders_of(self, gift_id: str) -> tuple[str, ...]:
        return tuple(self.holders.get(gift_id, ()))

    # --- offers and picks ---------------------------------------------------
    def _check_free_player(self, player: str) -> None:
        if player in self.offers:
            raise GiftError("This player already has three offers open: pick one or release them first.")

    def roll_offers(self, player: str, rng: Rng) -> tuple[Gift, ...]:
        """Three different free Gifts, each rank rolled separately; reserved for this player until they pick."""
        self._check_free_player(player)
        reserved = self._reserved()
        chosen: list[Gift] = []
        for _ in range(OFFER_COUNT):
            for rank in _fallbacks(roll_rank(rng)):
                free = [g for g in by_rank(rank) if g.id not in self.holders and g.id not in self.disabled
                        and g.id not in reserved and g not in chosen]
                if free:
                    chosen.append(rng.choice(free))
                    break
            else:
                raise GiftError("Every Gift in the library is taken.")
        self.offers[player] = tuple(g.id for g in chosen)
        return tuple(chosen)

    def release(self, player: str) -> None:
        """The player turns all three down (or leaves): they go back to the pool."""
        self.offers.pop(player, None)

    def pick(self, player: str, character: str, gift_id: str) -> Gift:
        """The character takes the Gift for the whole server; the other two return to the pool."""
        offered = self.offers.get(player, ())
        if gift_id not in offered:
            raise GiftError(f"{gift(gift_id).name} wasn't offered to this player.")
        if self.gift_of(character) is not None:
            raise GiftError(f"{character} already holds a Gift.")
        del self.offers[player]
        self.holders[gift_id] = [character]
        return gift(gift_id)

    def died(self, character: str) -> str | None:
        """A holder died for good: they leave the bloodline; with no living member left the Gift returns to the
        pool (the id is returned), and in the story the bloodline looks for a new host."""
        gid = self.gift_of(character)
        if gid is None:
            return None
        self.holders[gid].remove(character)
        if self.holders[gid]:
            return None
        del self.holders[gid]
        return gid

    # --- the admin's switch ------------------------------------------------
    def disable(self, gift_id: str) -> None:
        gift(gift_id)
        self.disabled.add(gift_id)

    def enable(self, gift_id: str) -> None:
        self.disabled.discard(gift_id)

    # --- persistence -------------------------------------------------------
    def to_dict(self) -> dict:
        return {"holders": {k: list(v) for k, v in sorted(self.holders.items())},
                "offers": {k: list(v) for k, v in sorted(self.offers.items())},
                "disabled": sorted(self.disabled)}

    @classmethod
    def from_dict(cls, d: dict) -> GiftPool:
        pool = cls()
        pool.holders = {k: list(v) for k, v in d.get("holders", {}).items()}
        pool.offers = {k: tuple(v) for k, v in d.get("offers", {}).items()}
        pool.disabled = set(d.get("disabled", ()))
        return pool
