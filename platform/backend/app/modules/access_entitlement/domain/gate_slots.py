"""Pure slot rules: the exposure cap and the per-viewer assignment. No I/O."""

from __future__ import annotations
from collections.abc import Sequence
from dataclasses import dataclass


# Hard ceiling on what one viewer is asked to join from the sold inventory (ADR-023 #10). The configured
# channel is not part of the inventory and is added on top of it.
MAX_VISIBLE = 3


@dataclass(frozen=True)
class GateChannel:
    """One chat a viewer must be a member of before the film is released (bot and site use the same list)."""

    chat_id: int
    title: str
    url: str
    is_slot: bool = False


def assign[Slot](slots: Sequence[Slot], telegram_id: int, limit: int = MAX_VISIBLE) -> list[Slot]:
    """The slots THIS viewer is asked to join — deterministic, so the check can reproduce it.

    Pure function on purpose: the gate renders the list and the membership check re-derives it, and those two
    run in different requests. Anything stored between them could disagree; arithmetic cannot.
    """
    if not slots:
        return []
    if len(slots) <= limit:
        return list(slots)
    offset = telegram_id % len(slots)
    return [slots[(offset + i) % len(slots)] for i in range(limit)]
