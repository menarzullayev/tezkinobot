"""Access wiring: the default gate map, the shared entitlement service and the channel list for a viewer.

Presentation imports these; the access layers do not know which adapters are used.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.access_entitlement.application.entitlement import (
    ChannelMembershipGate,
    EntitlementService,
    FreePublicGate,
    Gate,
    PayPerFilmGate,
    PremiumGate,
    membership_rate_limiter,
)
from app.modules.access_entitlement.application.gate_channels import required_gate_channels
from app.modules.access_entitlement.domain.entitlement import AccessPolicy
from app.modules.access_entitlement.domain.gate_slots import GateChannel
from app.modules.access_entitlement.infrastructure.gate_slots import DbSlotSource
from app.modules.access_entitlement.infrastructure.grant_reader import _default_grant_reader
from app.modules.access_entitlement.infrastructure.telegram_membership import default_membership_check


def default_gates() -> dict[AccessPolicy, Gate]:
    """Standard policy → gate map. A new policy is one entry here."""
    return {
        AccessPolicy.FREE_PUBLIC: FreePublicGate(),
        # Shared limiter (ADR-016): one spammer cannot open the shared membership breaker.
        AccessPolicy.CHANNEL_GATED: ChannelMembershipGate(
            is_member=default_membership_check, rate_limiter=membership_rate_limiter
        ),
        # ADR-018 step 3: paid gates read the live grant ledger.
        AccessPolicy.PREMIUM: PremiumGate(grant_reader=_default_grant_reader),
        AccessPolicy.PAY_PER_FILM: PayPerFilmGate(grant_reader=_default_grant_reader),
    }


entitlement_service = EntitlementService(gates=default_gates())


async def gate_channels_for(db: AsyncSession, telegram_id: int | None) -> list[GateChannel]:
    """The chats this viewer must join, read through the database slot adapter."""
    return await required_gate_channels(DbSlotSource(db), telegram_id)
