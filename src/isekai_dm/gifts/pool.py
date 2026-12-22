"""The server-wide Gift pool: one holder per Gift, three offers per new character, Gifts returned on death.

This is engine state only: Discord buttons (Plan 5b) and Postgres (Plan 5) sit on top. It round-trips through JSON."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from isekai_dm.gifts import GiftError
from isekai_dm.gifts.library import by_rank, gift
from isekai_dm.gifts.model import AnyGift, for_the_story
from isekai_dm.gifts.parts import RANK_ODDS, RANKS
from isekai_dm.rules.dice import Rng

OFFER_COUNT = 3
BLOODLINE_CAP = 3  # living members sharing one Gift
CONSIDERING = "The goddess considers the claim."


@dataclass(frozen=True)
class Claim:
    """A new character's claim to be the sibling of a living holder; the admin approves or denies it."""
    id: str
    player: str
    character: str
    sibling_of: str
    status: str = "pending"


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
    """`holders`: Gift id -> its living holders (one, or a bloodline of siblings, at most 3). `offers`: player -> the
    Gift ids reserved for them. `disabled`: Gifts the admin switched off. `claims`: open sibling claims."""

    def __init__(self) -> None:
        self.holders: dict[str, list[str]] = {}
        self.offers: dict[str, tuple[str, ...]] = {}
        self.disabled: set[str] = set()
        self.claims: dict[str, Claim] = {}  # open sibling claims, by claim id
        self._claim_count = 0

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
        if self._open_claim(player) is not None:
            raise GiftError("This player has a sibling claim waiting: withdraw it first to take three offers.")

    def roll_offers(self, player: str, rng: Rng) -> tuple[AnyGift, ...]:
        """Three different free Gifts, each rank rolled separately; reserved for this player until they pick. Never three
        story Gifts: when the first two are, the third is one for fights (while any is free)."""
        self._check_free_player(player)
        reserved = self._reserved()
        chosen: list[AnyGift] = []
        for n in range(1, OFFER_COUNT + 1):
            ranks = _fallbacks(roll_rank(rng))
            fight = n == OFFER_COUNT and all(for_the_story(g) for g in chosen)
            for rank, only_fight in [*((r, True) for r in ranks if fight), *((r, False) for r in ranks)]:
                free = [g for g in by_rank(rank) if g.id not in self.holders and g.id not in self.disabled
                        and g.id not in reserved and g not in chosen and not (only_fight and for_the_story(g))]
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

    def pick(self, player: str, character: str, gift_id: str) -> AnyGift:
        """The character takes the Gift for the whole server; the other two return to the pool."""
        offered = self.offers.get(player, ())
        if gift_id not in offered:
            raise GiftError(f"{gift(gift_id).name} wasn't offered to this player.")
        if gift_id in self.disabled:
            raise GiftError(f"{gift(gift_id).name} has been switched off by the admin; pick another offer.")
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

    # --- siblings -------------------------------------------------------------
    def _open_claim(self, player: str) -> Claim | None:
        return next((c for c in self.claims.values() if c.player == player), None)

    def _bloodline_gift(self, sibling_of: str) -> str:
        gid = self.gift_of(sibling_of)
        if gid is None:
            raise GiftError(f"{sibling_of} holds no Gift: there's no living holder by that name to claim kinship with.")
        if len(self.holders[gid]) >= BLOODLINE_CAP:
            raise GiftError(f"{sibling_of}'s bloodline already has {BLOODLINE_CAP} living members.")
        if gid in self.disabled:
            raise GiftError(f"{gift(gid).name} is switched off by the admins, so no one can inherit it right now.")
        return gid

    def claim_sibling(self, player: str, character: str, sibling_of: str) -> Claim:
        """Claim to be the sibling of a living holder. Pending until the admin approves or denies it."""
        self._check_free_player(player)
        if self.gift_of(character) is not None:
            raise GiftError(f"{character} already holds a Gift.")
        self._bloodline_gift(sibling_of)
        self._claim_count += 1
        claim = Claim(f"claim-{self._claim_count}", player, character, sibling_of)
        self.claims[claim.id] = claim
        return claim

    def claim_status(self, player: str) -> str | None:
        return CONSIDERING if self._open_claim(player) is not None else None

    def _close(self, claim_id: str) -> Claim:
        if claim_id not in self.claims:
            raise GiftError(f"There's no open claim '{claim_id}'.")
        return self.claims.pop(claim_id)

    def approve(self, claim_id: str) -> AnyGift:
        """The admin approves: the sibling inherits the same Gift and drawback. The cap and the holder are checked
        again, since things may have changed while the goddess considered."""
        claim = self.claims.get(claim_id)
        if claim is None:
            raise GiftError(f"There's no open claim '{claim_id}'.")
        gid = self._bloodline_gift(claim.sibling_of)
        self._close(claim_id)
        self.holders[gid].append(claim.character)
        return gift(gid)

    def deny(self, claim_id: str) -> None:
        self._close(claim_id)

    def withdraw(self, player: str) -> None:
        """The player withdraws their claim and can take three offers instead."""
        claim = self._open_claim(player)
        if claim is not None:
            self._close(claim.id)

    def family_quest(self, gift_id: str) -> tuple[str, ...] | None:
        """An A or S Gift's quest is the whole bloodline's: the living members who share it (None for C and B)."""
        if gift(gift_id).rank not in ("A", "S") or gift_id not in self.holders:
            return None
        return self.holders_of(gift_id)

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
                "disabled": sorted(self.disabled),
                "claims": [asdict(c) for c in self.claims.values()], "claim_count": self._claim_count}

    @classmethod
    def from_dict(cls, d: dict) -> GiftPool:
        pool = cls()
        pool.holders = {k: list(v) for k, v in d.get("holders", {}).items()}
        pool.offers = {k: tuple(v) for k, v in d.get("offers", {}).items()}
        pool.disabled = set(d.get("disabled", ()))
        pool.claims = {c["id"]: Claim(**c) for c in d.get("claims", ())}
        pool._claim_count = d.get("claim_count", len(pool.claims))
        return pool
