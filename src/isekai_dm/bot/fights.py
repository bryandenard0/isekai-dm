"""Fights in a party's thread: setup from the DM's layout, storage, plans, rounds and the end. Pure over the store:
no Discord and no AI. The whole `Encounter` is pickled into the party's fight document after every change, so a
fight survives a restart."""
from __future__ import annotations

import base64
import pickle
import random
import re
from dataclasses import dataclass, field, replace

from isekai_dm.bot import BotError
from isekai_dm.combat import ActionError
from isekai_dm.combat.board import BoardError, board_from_layout, shortest_path
from isekai_dm.combat.combatant import Combatant, from_character, from_monster, sync_to_character
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.tactics import attack_text, auto_opportunities, enemy_turn
from isekai_dm.present.board_text import render_board_text
from isekai_dm.present.combat_explain import explain_initiative
from isekai_dm.present.spell_explain import explain_spell
from isekai_dm.srd import Srd
from isekai_dm.srd.loader import SrdLookupError

FORMAT = 1
ROUND_SECONDS = 120.0
EXTEND_SECONDS = 120.0
XP_PER_FIGHTER = {1: 75, 2: 150, 3: 225}     # house rule: the enemies' total XP per fighter, by the top level
LIGHT = {"bright": "bright", "dim": "dim", "dark": "darkness"}
MAX_PER_MONSTER = 8
LOST = "The fight was lost to a change in the world's rules; the story goes on."
FIGHT_WON = "🏁 The fight is over: the party wins."
FIGHT_LOST = "🏁 The fight is over: the party falls."


class FightError(BotError):
    """A layout or action the engine refuses; the text says why."""


@dataclass
class Fight:
    party: str
    thread: str
    enc: Encounter
    fighters: dict[str, str]                 # player -> character name (its combatant id)
    reason: str = ""
    round: int = 1
    announced: bool = False                  # the round's prompt has been posted
    deadline: float = 0.0
    extended: bool = False
    plans: dict[str, list[dict]] = field(default_factory=dict)   # character name -> planned steps this round
    attacked: set[str] = field(default_factory=set)   # fighters who attacked or were attacked
    hurt: set[str] = field(default_factory=set)       # fighters who dealt or took damage
    kind: str = "tutorial"   # tutorial: characters fall and wake, monsters die; tournament: everyone is knocked out

    @property
    def names(self) -> dict[str, str]:
        return {cid: c.name for cid, c in self.enc.combatants.items()}

    def player_of(self, name: str) -> str | None:
        return next((p for p, n in self.fighters.items() if n == name), None)

    def to_doc(self) -> dict:
        blob = base64.b64encode(pickle.dumps(self.enc)).decode("ascii")
        return {"format": FORMAT, "party": self.party, "thread": self.thread, "encounter": blob,
                "fighters": self.fighters, "reason": self.reason, "round": self.round,
                "announced": self.announced, "deadline": self.deadline,
                "extended": self.extended, "plans": self.plans, "attacked": sorted(self.attacked),
                "hurt": sorted(self.hurt), "kind": self.kind}

    @classmethod
    def from_doc(cls, doc: dict) -> Fight:
        if doc.get("format") != FORMAT:
            raise ValueError("Another fight format.")
        enc = pickle.loads(base64.b64decode(doc["encounter"]))
        return cls(doc["party"], doc["thread"], enc, doc["fighters"], doc["reason"], doc["round"], doc["announced"],
                   doc["deadline"], doc["extended"], doc["plans"], set(doc["attacked"]), set(doc["hurt"]),
                   doc.get("kind", "tutorial"))


def save_fight(store, server: str, fight: Fight) -> None:
    store.save_fight(server, fight.party, fight.to_doc())


def load_fight(store, server: str, party: str, now: float = 0.0) -> Fight | None:
    """The party's fight, or None. A fight that can't be loaded (the code changed under it) ends with a note."""
    doc = store.load_fight(server, party)
    if doc is None:
        return None
    try:
        return Fight.from_doc(doc)
    except Exception:  # noqa: BLE001 - any unpickling problem means the same thing: the fight is gone
        store.delete_fight(server, party)
        store.append_log(server, party, now, "note", "bot", LOST)
        return None


def _cr(value) -> float:
    return float(value)


def cr_cap(level: int) -> float:
    return max(0.25, level / 4)


def _present_fighters(store, server: str, party: dict, now: float, players=None) -> dict[str, str]:
    from isekai_dm.bot.sessions import HERE_WINDOW
    marks = party.get("here", {})
    out = {}
    for p in party["members"]:
        ch = store.character_of(server, p)
        here = p in players if players is not None else p in marks and now - marks[p] <= HERE_WINDOW
        if ch is not None and not ch.dead and here:
            out[p] = ch.name
    return out


def _terrain(spec_terrain) -> dict[str, list[str]]:
    """The tool sends [{"kind", "squares"}]; a dict of kind -> squares is taken too."""
    if isinstance(spec_terrain, dict):
        return spec_terrain
    out: dict[str, list[str]] = {}
    for t in spec_terrain or []:
        out.setdefault(str(t.get("kind")), []).extend(t.get("squares") or [])
    return out


def start_fight(srd: Srd, store, server: str, party_name: str, spec: dict, rng: random.Random,
                now: float, players=None, kind: str = "tutorial") -> Fight:
    """Check the DM's layout against the rules and the budget, then roll initiative. Fighters are `players` (the
    session's) or, without it, the members marked here. Raises FightError."""
    if store.load_fight(server, party_name) is not None:
        raise FightError("A fight is already on.")
    party = store.load_party(server, party_name)
    if party is None:
        raise FightError(f"There's no party called {party_name}.")
    fighters = _present_fighters(store, server, party, now, players)
    if not fighters:
        raise FightError("No one in the party is here to fight.")
    characters = {p: store.character_of(server, p) for p in fighters}
    level = min(3, max(ch.level for ch in characters.values()))
    from isekai_dm.bot.profiles import load_profile
    graduated = {p: bool(load_profile(store, server, characters[p].name).get("graduated")) for p in fighters}
    if kind == "tutorial" and any(graduated.values()):
        kind = "adventure"

    enemies, positions, xp = [], {}, 0
    for group in spec.get("enemies") or []:
        try:
            m = srd.monster(str(group.get("monster", "")))
        except SrdLookupError as e:
            raise FightError(str(e)) from e
        count, squares = group.get("count"), list(group.get("squares") or [])
        if not isinstance(count, int) or not 1 <= count <= MAX_PER_MONSTER:
            raise FightError(f"Between 1 and {MAX_PER_MONSTER} of each monster, not {count}.")
        if len(squares) != count:
            raise FightError(f"{count} {m['name']} need {count} squares; the layout gives {len(squares)}.")
        if kind in ("tutorial", "adventure") and _cr(m["challenge_rating"]) > cr_cap(level):   # code builds tournament matches
            raise FightError(f"A {m['name']} (CR {m['challenge_rating']}) is too strong for level {level}; "
                             f"the most is CR {cr_cap(level):g}.")
        taken = sum(1 for c in enemies if c.monster_index == m["index"])
        for i, sq in enumerate(squares, taken + 1):
            c = from_monster(srd, m["name"], combatant_id=f"{m['index']}-{i}")
            enemies.append(replace(c, name=f"{m['name']} {i}"))
            positions[c.id] = sq
        xp += m["xp"] * count
    if not enemies:
        raise FightError("A fight needs at least one enemy.")
    budget = XP_PER_FIGHTER[level] * len(fighters)
    if xp > budget:
        raise FightError(f"Those enemies are worth {xp} XP; {len(fighters)} level-{level} fighter(s) can face "
                         f"{budget} at most.")
    light = LIGHT.get(spec.get("light", "bright"))
    if light is None:
        raise FightError(f"Light is bright, dim or dark, not {spec.get('light')}.")
    # Protection belongs to the character: only graduates can be dying, or die (Plan 10)
    party_side = [from_character(srd, characters[p], protected=kind == "tournament" or not graduated[p]) for p in fighters]
    combatants = [*party_side, *enemies]
    layout = {"size": spec.get("size"), "terrain": _terrain(spec.get("terrain")), "positions": positions,
              "party_start": list(spec.get("party_start") or [])}
    try:
        board = board_from_layout(layout, combatants, ambient=light)
    except BoardError as e:
        raise FightError(str(e)) from e
    surprise = spec.get("surprise", "none")
    surprised = ({c.id for c in party_side} if surprise == "party"
                 else {c.id for c in enemies} if surprise == "enemies" else set())
    # Tutorial fights: the characters are protected (they fall, stable, and wake after the fight); monsters die.
    # Adventure fights (any graduate): graduates are dying at 0 HP; newcomers stay protected. Tournament matches
    # knock everyone out.
    enc = Encounter(combatants, random.Random(rng.getrandbits(32)), surprised=frozenset(surprised), board=board,
                    nonlethal=kind == "tournament")
    fight = Fight(party_name, party.get("thread") or "", enc, fighters, str(spec.get("reason", "")),
                  deadline=now + ROUND_SECONDS, kind=kind)
    save_fight(store, server, fight)
    return fight


# --- what the thread sees --------------------------------------------------------------------------
def board_text(fight: Fight, viewer: str | None = None) -> str:
    return "```\n" + render_board_text(fight.enc, fight.names, viewer) + "\n```"


def waiting(fight: Fight) -> list[str]:
    """Conscious fighters without a plan this round: they glow on the board."""
    return [n for n in conscious_fighters(fight) if n not in fight.plans]


def board_image(fight: Fight, viewer: str | None = None, *, glow: bool = True, overlay=None) -> bytes | None:
    """The board as a PNG, or None when Pillow isn't installed (the posts then use the text board)."""
    try:
        from isekai_dm.present.board_image import render_board_image
    except ImportError:
        return None
    return render_board_image(fight.enc, fight.names, viewer=viewer, waiting=waiting(fight) if glow else (),
                              overlay=overlay)


def opening_text(fight: Fight) -> str:
    """The fight's first post: the board comes with the round's prompt."""
    return f"⚔️ A fight! {fight.reason}\nInitiative:\n{explain_initiative(fight.enc, fight.names)}"


def round_prompt(fight: Fight) -> str:
    return (f"Round {fight.round}. Post what you do, in any order: move, attack, cast, hide… (A message starting with "
            f"( is table talk.) The round plays out when everyone has posted, or <t:{int(fight.deadline)}:R>.")


def end_fight(store, server: str, fight: Fight) -> list[str]:
    """Write each fighter's HP and resources back to their character; knocked-out fighters wake at 1 HP. Returns
    the names of those who were knocked out."""
    knocked = []
    for player, name in fight.fighters.items():
        c = fight.enc.combatants[name]
        ch = sync_to_character(c)
        if c.dead:
            store.save_character(server, player, ch)      # the core then records the death (bot/death.py)
            continue
        if c.hp <= 0 or c.knocked_out or "unconscious" in c.conditions:
            knocked.append(name)
            ch = replace(ch, current_hp=max(1, ch.current_hp))
        store.save_character(server, player, ch)
    store.delete_fight(server, fight.party)
    return knocked


# --- plans -------------------------------------------------------------------------------------------
TABLE_TALK = "("
UNREADABLE = "I couldn't turn that into an action. Try again, or use /move and /attack."
OFFLINE = "The DM can't read plans right now. Use /move, /attack, /cast and /do."


def fighter_of(fight: Fight, player: str) -> Combatant:
    name = fight.fighters.get(player)
    if name is None:
        raise FightError("You're not in this fight.")
    c = fight.enc.combatants[name]
    if not c.conscious:
        raise FightError(f"{c.name} is out of the fight for now.")
    return c


def _target(fight: Fight, text: str | None, *, side: str | None = None) -> str:
    if not text:
        raise FightError("That needs a target.")
    want = text.strip().lower()
    for cid, c in fight.enc.combatants.items():
        if want in (cid.lower(), c.name.lower()) and c.id in fight.enc.board.positions:
            if side is not None and c.side != side:
                break
            return cid
    raise FightError(f"There's no {text} on the board.")


def _square(fight: Fight, text: str | None) -> str:
    try:
        return str(fight.enc.board.square(str(text or "")))
    except BoardError as e:
        raise FightError(str(e)) from e


def check_steps(fight: Fight, player: str, raw: list[dict]) -> list[dict]:
    """The steps as the engine will take them (targets as ids, squares checked). Raises FightError."""
    from isekai_dm.ai.fight_ai import MAX_STEPS, STEP_KINDS
    me = fighter_of(fight, player)
    ch = me.character
    if not raw:
        raise FightError(UNREADABLE)
    if len(raw) > MAX_STEPS:
        raise FightError(f"At most {MAX_STEPS} steps a turn.")
    out = []
    for step in raw:
        kind = step.get("kind")
        if kind not in STEP_KINDS:
            raise FightError(UNREADABLE)
        s = {"kind": kind}
        if kind == "move":
            s["square"] = _square(fight, step.get("square"))
        elif kind == "attack":
            s["target"] = _target(fight, step.get("target"))
            if step.get("square"):
                s["square"] = _square(fight, step.get("square"))     # a guess at a hidden target
            weapon = step.get("weapon") or ch.weapons[0]
            found = next((w for w in ch.weapons if w.lower() == weapon.lower()), None)
            if found is None:
                raise FightError(f"{me.name} has no {weapon}. Weapons: {', '.join(ch.weapons)}.")
            s["weapon"] = found
        elif kind == "cast":
            spells = [*ch.cantrips, *ch.prepared_spells]
            spell = next((x for x in spells if x.lower() == str(step.get("spell") or "").lower()), None)
            if spell is None:
                raise FightError(f"{me.name} can't cast {step.get('spell')}."
                                 + (f" Spells: {', '.join(spells)}." if spells else ""))
            s["spell"] = spell
            if step.get("target"):
                s["target"] = _target(fight, step.get("target"))
            if step.get("square"):
                s["square"] = _square(fight, step.get("square"))
            if step.get("aim"):
                s["aim"] = str(step["aim"])
        elif kind in ("search", "help"):
            s["target"] = _target(fight, step.get("target"))
        out.append(s)
    return out


def plan_text(fight: Fight, steps: list[dict]) -> str:
    names = fight.names
    parts = []
    for s in steps:
        k = s["kind"]
        if k == "move":
            parts.append(f"move to {s['square']}")
        elif k == "attack":
            parts.append(f"attack {names[s['target']]} with the {s['weapon']}")
        elif k == "cast":
            at = names.get(s.get("target", ""), s.get("square") or s.get("aim") or "")
            parts.append(f"cast {s['spell']}" + (f" at {at}" if at else ""))
        elif k in ("search", "help"):
            parts.append(f"{k} {names[s['target']]}")
        else:
            parts.append(k)
    return ", then ".join(parts)


def warning(fight: Fight, srd: Srd, player: str, steps: list[dict]) -> str:
    """The opportunity-attack warning for the plan's first move, as the board stands now."""
    enc = fight.enc
    me = fighter_of(fight, player)
    kinds = [s["kind"] for s in steps]
    move = next((i for i, k in enumerate(kinds) if k == "move"), None)
    if move is None or "disengage" in kinds[:move]:
        return ""
    board = enc.board
    found = shortest_path(board, board.positions[me.id], board.square(steps[move]["square"]),
                          blocked=enc._enemy_squares(me))
    if found is None:
        return ""
    saved = enc.turns[me.id].disengaged
    enc.turns[me.id].disengaged = False
    provoked = enc._provocations(srd, me, board.positions[me.id], found[1])
    enc.turns[me.id].disengaged = saved
    if not provoked:
        return ""
    names = " and ".join(f"{enc.combatants[cid].name}'s" for _, cid in provoked)
    return (f"⚠️ Moving out of {names} reach provokes an opportunity attack. Add disengage to your plan to avoid "
            "it.")


def set_plan(store, server: str, fight: Fight, player: str, steps: list[dict]) -> None:
    """A newer plan replaces the older one until the round plays out."""
    fight.plans[fight.fighters[player]] = steps
    save_fight(store, server, fight)


def add_step(store, server: str, fight: Fight, player: str, step: dict) -> list[dict]:
    """A slash command adds one step to the player's plan this round."""
    name = fight.fighters[player]
    steps = check_steps(fight, player, [*fight.plans.get(name, []), step])
    set_plan(store, server, fight, player, steps)
    return steps


def plan_digest(steps: list[dict]) -> str:
    """A short fingerprint of a plan, so a button pressed after the plan changed can tell."""
    import hashlib
    import json
    return hashlib.sha1(json.dumps(steps, sort_keys=True).encode()).hexdigest()[:6]


def disengage_first(steps: list[dict]) -> list[dict]:
    """The plan with a Disengage before its first move."""
    move = next(i for i, s in enumerate(steps) if s["kind"] == "move")
    return [*steps[:move], {"kind": "disengage"}, *steps[move:]]


def echo(fight: Fight, srd: Srd, player: str, steps: list[dict]) -> str:
    name = fight.fighters[player]
    text = f"📝 {name}: {plan_text(fight, steps)}."
    warn = warning(fight, srd, player, steps)
    return f"{text}\n{warn}" if warn else text


# --- the round timer ---------------------------------------------------------------------------------
ALREADY_EXTENDED = "Someone already asked for more time this round."


def conscious_fighters(fight: Fight) -> list[str]:
    return [n for n in fight.fighters.values() if fight.enc.combatants[n].conscious]


def round_due(fight: Fight, now: float) -> bool:
    """Once the prompt is up: every conscious fighter has a plan, or the deadline has passed."""
    if not fight.announced:
        return False
    return now >= fight.deadline or all(n in fight.plans for n in conscious_fighters(fight))


def extend(store, server: str, fight: Fight, player: str) -> str:
    """Need more time: once per round, by any fighter; 2 more minutes."""
    if player not in fight.fighters:
        raise FightError("Only the fighters can ask for more time.")
    if fight.extended:
        raise FightError(ALREADY_EXTENDED)
    fight.extended = True
    fight.deadline += EXTEND_SECONDS
    save_fight(store, server, fight)
    return f"⏳ {fight.fighters[player]} asked for more time: the round now ends <t:{int(fight.deadline)}:R>."


def fill_timeouts(fight: Fight) -> list[str]:
    """A fighter with no plan when the round plays out hesitates and Dodges."""
    lines = []
    for name in conscious_fighters(fight):
        if name not in fight.plans:
            fight.plans[name] = [{"kind": "dodge"}]
            lines.append(f"⌛ {name} hesitates and takes the Dodge action.")
    return lines


# --- playing out a round -----------------------------------------------------------------------------
@dataclass
class RoundResult:
    lines: list[str]
    private: dict[str, str]          # player -> their fighter, still hidden: they get their own board
    over: str | None                 # "party" | "enemy" when a side has won
    dying: list[str] = field(default_factory=list)   # graduates at 0 HP and rolling death saves


def _step(fight: Fight, srd: Srd, me: Combatant, s: dict) -> list[str]:
    """One step through the engine. ActionError propagates with the engine's reason."""
    enc, names = fight.enc, fight.names
    k = s["kind"]
    if k == "move":
        r = enc.move(srd, s["square"], confirm=True)
        lines = list(r.notes)
        if me.id in enc.hide_totals:          # still hidden after the move: the thread doesn't learn where
            lines = [f"🏃 {me.name} moves, unseen." if line.startswith("🏃") else line for line in lines]
        for a in r.attacks:
            lines += attack_text(enc, a)
            fight.attacked.add(me.id)
            if a.damage and a.damage.taken:
                fight.hurt.add(me.id)
        return lines
    if k == "attack":
        a = enc.attack(srd, s["target"], s["weapon"], at=s.get("square"))
        fight.attacked.add(me.id)
        if a.damage and a.damage.taken:
            fight.hurt.add(me.id)
        return attack_text(enc, a)
    if k == "cast":
        r = enc.cast(srd, s["spell"], targets=[s["target"]] if s.get("target") else None, at=s.get("square"),
                     aim=s.get("aim"))
        if any(o.damage and o.damage.taken for o in r.outcomes):
            fight.hurt.add(me.id)
        if any(o.hit is not None for o in r.outcomes):
            fight.attacked.add(me.id)
        return [f"✨ {me.name} casts {s['spell']}.", explain_spell(r, names)]
    if k == "dash":
        enc.dash()
        return [f"💨 {me.name} dashes."]
    if k == "disengage":
        enc.disengage()
        return [f"🦶 {me.name} disengages."]
    if k == "dodge":
        enc.dodge()
        return [f"🛡️ {me.name} takes the Dodge action."]
    if k == "hide":
        r = enc.hide(srd)
        verdict = (f"🫥 {me.name} hides (Stealth {r.total})." if r.success
                   else f"{me.name} tries to hide (Stealth {r.total}) but makes too much noise.")
        return [*r.notes, verdict]
    if k == "search":
        r = enc.search(srd, s["target"])
        found = "and finds them" if r.success else "but finds no one"
        return [*r.notes, f"🔎 {me.name} searches for {names[s['target']]} (Perception {r.total}) {found}."]
    if k == "help":
        if enc.combatants[s["target"]].side == me.side:      # a dying ally: the Help action with Medicine
            _result, note = enc.stabilize_ally(s["target"])
            return [f"🩹 {note}"]
        enc.help_attack(s["target"])
        return [f"🤝 {me.name} helps against {names[s['target']]}."]
    raise ActionError(f"{k} isn't an action.")


def _fighter_turn(fight: Fight, srd: Srd, me: Combatant) -> list[str]:
    lines = []
    for s in fight.plans.get(me.id, []):
        if not me.conscious:
            break
        try:
            lines += _step(fight, srd, me, s)
        except (ActionError, BoardError) as e:
            lines.append(f"⛔ {me.name} can't {plan_text(fight, [s])}: {e}")
        lines += auto_opportunities(fight.enc, srd)
    return lines


def resolve_round(fight: Fight, srd: Srd) -> RoundResult:
    """Every turn of the round in initiative order: fighters' plans, then enemies by the engine's tactics."""
    enc = fight.enc
    lines = fill_timeouts(fight)
    hp = {n: enc.combatants[n].hp for n in fight.fighters.values()}
    dead = {n for n in fight.fighters.values() if enc.combatants[n].dead}
    start = enc.round
    while enc.round == start and enc.is_over() is None:
        me = enc.actor
        for n in enc.start_turn():
            if n:
                lines += _death_lines(me, n) if n.startswith(f"{me.name} makes a death saving throw:") else [n]
        dead |= {me.name} if me.dead else set()
        if me.conscious:
            lines += enemy_turn(enc, srd) if me.side == "enemy" else _fighter_turn(fight, srd, me)
        enc.end_turn()
        lines += [n for n in getattr(enc, "end_turn_notes", ()) if n]
        for n in fight.fighters.values():                  # killed outright, or by a hit while dying
            if enc.combatants[n].dead and n not in dead:
                dead.add(n)
                lines.append(f"✝ {n} has died.")
    for name in fight.fighters.values():   # who was swung at (hit or miss) and who took damage this round
        if any(f" attacks {name} with " in line for line in lines):
            fight.attacked.add(name)
        if enc.combatants[name].hp < hp[name] or enc.combatants[name].knocked_out:
            fight.hurt.add(name)
    private = {p: n for p, n in fight.fighters.items() if n in enc.hide_totals}
    dying = [n for n in fight.fighters.values() if enc.dying(enc.combatants[n])]
    if enc.is_over() is not None and dying:
        lines += settle_dying(fight)
    return RoundResult(lines, private, enc.is_over(), dying)


def _tender(fight: Fight) -> Combatant | None:
    """After a win, the standing fighter best at saving the dying: one who knows Spare the Dying, else the best
    Medicine bonus (ties go to the earlier fighter)."""
    from isekai_dm.combat.encounter import knows_spare_the_dying
    from isekai_dm.rules.derived import skill_bonus
    from isekai_dm.srd import load_srd
    standing = [fight.enc.combatants[n] for n in fight.fighters.values() if fight.enc.combatants[n].conscious]
    if not standing:
        return None
    srd = load_srd()
    return max(standing, key=lambda c: (knows_spare_the_dying(c), skill_bonus(srd, c.character, "medicine")))


def settle_dying(fight: Fight) -> list[str]:
    """The fight is over and someone is dying: the engine rolls on until each is stable or dead, with the best
    tender helping when the party won. Nobody is left in limbo."""
    enc = fight.enc
    tender = _tender(fight) if enc.is_over() == "party" else None
    counts = {c.name: [c.death_successes, c.death_failures] for c in enc.combatants.values() if enc.dying(c)}
    notes = enc.finish_dying(tender_id=tender.id if tender else None)
    out: list[str] = []
    for i, note in enumerate(notes):
        name, sep, _ = note.partition(" makes a death saving throw:")
        if sep and name in counts:
            m = re.search(r": (\d+) \((success|failure)\)", note)
            roll, outcome = int(m.group(1)), m.group(2)
            tally = counts[name]
            if outcome == "success":
                tally[0] += 1
            else:
                tally[1] += 2 if roll == 1 else 1
            nxt = notes[i + 1] if i + 1 < len(notes) else ""
            ends = nxt.startswith(name) and nxt.endswith(("is stable.", "has died.", "regains 1 hit point."))
            sc, fl = tally
            tail = "." if ends else (f" ({sc} success{'es' if sc != 1 else ''}, "
                                     f"{fl} failure{'s' if fl != 1 else ''}).")
            out.append(f"💀 {name}'s death saving throw: {roll}, a {outcome}{tail}")
        elif note.endswith(" has died."):
            out.append(f"✝ {note}")
        elif tender is not None and note.startswith(tender.name):
            out.append(f"🩹 {note}")
        else:
            out.append(note)
    return out


def _death_lines(c: Combatant, engine_line: str) -> list[str]:
    """The engine's death save, as the thread sees it: the roll and the running count, then the outcome."""
    m = re.search(r": (\d+) \((success|failure)\)", engine_line)
    roll, outcome = (m.group(1), m.group(2)) if m else ("?", "failure")
    head = f"💀 {c.name}'s death saving throw: {roll}, a {outcome}"
    if c.dead:
        return [head + ".", f"✝ {c.name} has died."]
    if c.hp > 0:
        return [head + f"! {c.name} regains 1 hit point and wakes."]
    if c.stable:
        return [head + f". {c.name} is stable."]
    s, f = c.death_successes, c.death_failures
    return [head + f" ({s} success{'es' if s != 1 else ''}, {f} failure{'s' if f != 1 else ''})."]


def next_round(store, server: str, fight: Fight, now: float) -> None:
    fight.round = fight.enc.round
    fight.plans = {}
    fight.extended = False
    fight.announced = False
    fight.deadline = now + ROUND_SECONDS
    save_fight(store, server, fight)


def hidden(fight: Fight, player: str) -> bool:
    return fight.fighters.get(player) in fight.enc.hide_totals
