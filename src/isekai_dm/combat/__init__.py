"""Fights: combatants, damage, conditions, attacks, initiative and turns."""


class ActionError(ValueError):
    """A creature tried to do something the rules don't allow right now. The message is for the player."""
