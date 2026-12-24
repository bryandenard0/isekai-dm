"""Gather a burst of party chat into one reply: a thread's batch is due after `quiet` seconds with no new message,
or `longest` seconds after its first message, whichever comes first. Pure: the caller passes the time."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Message:
    author: str
    text: str
    at: float
    player: str = ""         # who wrote it: a fight that began since takes it as their move


@dataclass
class Batch:
    thread: str
    messages: list[Message] = field(default_factory=list)

    @property
    def authors(self) -> list[str]:
        return list(dict.fromkeys(m.author for m in self.messages))

    def due_at(self, quiet: float, longest: float) -> float:
        return min(self.messages[-1].at + quiet, self.messages[0].at + longest)


class Batcher:
    def __init__(self, quiet: float = 4, longest: float = 12) -> None:
        self.quiet, self.longest = quiet, longest
        self._open: dict[str, Batch] = {}

    def add(self, thread: str, author: str, text: str, now: float, player: str = "") -> None:
        self._open.setdefault(thread, Batch(thread)).messages.append(Message(author, text, now, player))

    def due(self, now: float) -> list[Batch]:
        """Take every batch whose time has come, oldest first."""
        ready = [b for b in self._open.values() if b.due_at(self.quiet, self.longest) <= now]
        for b in ready:
            del self._open[b.thread]
        return sorted(ready, key=lambda b: b.messages[0].at)

    def next_due(self) -> float | None:
        times = [b.due_at(self.quiet, self.longest) for b in self._open.values()]
        return min(times) if times else None

    def drop(self, thread: str) -> None:
        """Forget a thread's open batch (its session ended)."""
        self._open.pop(thread, None)


def batch_lines(batch: Batch) -> list[str]:
    """The batch as the DM reads it: one `Name: text` line per message."""
    return [f"{m.author}: {m.text}" for m in batch.messages]
