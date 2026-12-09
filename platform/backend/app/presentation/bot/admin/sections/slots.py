"""Gate slot inventory — sell, price, measure (ADR-023 #5/#10).

The gate is revenue inventory: partners buy a place in front of every viewer who wants to watch. Everything
that makes that work shipped in `app.gate_slots` — rotation, the three-slot exposure cap, per-viewer CPA
accounting. What was missing was the surface to actually SELL it: adding a slot meant a manual DB insert, so
the feature existed and the business could not use it.

This section is that surface. Three decisions shape it.

**Adding a slot VALIDATES the precondition.** A slot only works if the bot is an administrator of the channel:
Telegram sends `chat_member` only for chats we administer, and without those updates the slot is never
credited and the viewer's film is never resumed. Nothing would error — the partner would simply be invoiced
zero forever. So the add flow resolves the chat, checks our own membership, and REFUSES rather than creating a
slot that silently earns nothing.

**The invite link is minted here, not pasted.** A partner-supplied `t.me/+…` can be revoked, expire, or have a
join limit, and the first anyone would know is a gate nobody can pass. `create_chat_invite_link` gives us one
we control.

**Deactivate, don't delete.** `joins_count` and the `gate_slot_joins` rows are the invoice. A finished campaign
leaves rotation; its billing history stays auditable. Deletion is offered only for a slot that never billed.
"""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import delete, func, select, update

from app.modules.access_entitlement.infrastructure import gate_slots
from app.infrastructure.database import async_session
from app.infrastructure.models import GateSlot, GateSlotJoin
from app.time_utils import utcnow
from app.presentation.bot.i18n import t
from app.presentation.bot.markup import md_escape
from .base import SECTION_ROUTERS, PanelContext, Section, register

logger = logging.getLogger("tezkino.tgbot.admin.slots")

_CB = "getme:sec:slots:"
_CB_ADD = f"{_CB}add"
_CB_CANCEL = f"{_CB}cancel"
_CB_TOGGLE = f"{_CB}toggle:"  # + slot id
_CB_DROP = f"{_CB}drop:"  # + slot id
_CB_DROP_OK = f"{_CB}dropok:"  # + slot id

# Enough to see the whole inventory at a glance without the message hitting Telegram's length limit.
_MAX_LISTED = 12


class SlotStates(StatesGroup):
    waiting_channel = State()


# ─────────────────────────────── queries ───────────────────────────────


async def _inventory() -> list[tuple[GateSlot, int]]:
    """Every slot with its UNIQUE-joiner count, newest campaigns last.

    `joins_count` on the row is the running counter; the count over `gate_slot_joins` is the same figure
    recomputed from the line items. Reading the line items is what makes this an invoice rather than a
    statistic — if the two ever disagreed, the rows are the truth.
    """
    async with async_session() as db:
        rows = (await db.execute(select(GateSlot).order_by(GateSlot.priority.desc(), GateSlot.id))).scalars().all()
        counts = dict(
            (
                await db.execute(
                    select(GateSlotJoin.chat_id, func.count(GateSlotJoin.id)).group_by(GateSlotJoin.chat_id)
                )
            ).all()
        )
    return [(s, int(counts.get(s.chat_id, 0))) for s in rows]


def _status(slot: GateSlot) -> str:
    if not slot.is_active:
        return t("getme.slots.status.off")
    if slot.expires_at is not None and slot.expires_at <= utcnow():
        return t("getme.slots.status.expired")
    return t("getme.slots.status.live")


# ─────────────────────────────── render ───────────────────────────────


async def render(ctx: PanelContext) -> str:
    inventory = await _inventory()
    if not inventory:
        return t("getme.slots.empty")

    live = [s for s, _ in inventory if s.is_active and (s.expires_at is None or s.expires_at > utcnow())]
    total_joins = sum(n for _, n in inventory)

    lines = [
        t(
            "getme.slots.summary",
            live=len(live),
            total=len(inventory),
            shown=min(len(live), gate_slots.MAX_VISIBLE),
            joins=total_joins,
        ),
        "",
    ]
    for slot, joins in inventory[:_MAX_LISTED]:
        lines.append(f"{_status(slot)} **{md_escape(slot.title)}** — 👥 {joins}")
        lines.append(f">>> `{slot.chat_id}` · {md_escape(slot.invite_url)}")
    if len(inventory) > _MAX_LISTED:
        lines.append(t("getme.slots.truncated", hidden=len(inventory) - _MAX_LISTED))

    # The cap is the thing an operator will be tempted to raise when a partner asks for more visibility, so
    # the panel states it as a rule rather than leaving it to be discovered in code.
    lines.append("")
    lines.append(t("getme.slots.cap_note", cap=gate_slots.MAX_VISIBLE))
    return "\n".join(lines)


async def keyboard(ctx: PanelContext) -> InlineKeyboardMarkup | None:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=t("getme.btn.slot_add"), callback_data=_CB_ADD))
    for slot, joins in (await _inventory())[:_MAX_LISTED]:
        label = slot.title if len(slot.title) <= 18 else slot.title[:17] + "…"
        toggle = t("getme.btn.slot_off") if slot.is_active else t("getme.btn.slot_on")
        row = [InlineKeyboardButton(text=f"{toggle} {label}", callback_data=f"{_CB_TOGGLE}{slot.id}")]
        # Deleting a slot that has billed would destroy the invoice, so that button only exists while the
        # campaign has earned nothing.
        if joins == 0:
            row.append(InlineKeyboardButton(text=t("getme.btn.slot_drop"), callback_data=f"{_CB_DROP}{slot.id}"))
        kb.row(*row)
    return kb.as_markup()


SECTION = register(
    Section(id="slots", icon="🎟", title_key="getme.sec.slots.title", order=45, render=render, keyboard=keyboard)
)

router = Router(name="admin.section.slots")
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
router.message.filter(F.chat.type == ChatType.PRIVATE)
SECTION_ROUTERS.append(router)


# ─────────────────────────────── add flow ───────────────────────────────


@router.callback_query(F.data == _CB_ADD)
async def add_start(callback: CallbackQuery, state: FSMContext) -> None:
    from app.presentation.bot.admin.panel import is_bot_admin

    if callback.from_user is None or not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    await state.set_state(SlotStates.waiting_channel)
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=t("getme.btn.cancel"), callback_data=_CB_CANCEL))
    if callback.message is not None:
        await callback.message.answer(t("getme.slots.add_prompt"), reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data == _CB_CANCEL)
async def add_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer(t("getme.toast.cancelled"))


@router.message(SlotStates.waiting_channel)
async def add_receive(message: Message, state: FSMContext) -> None:
    """Resolve the channel, verify WE administer it, mint an invite, create the slot."""
    from app.presentation.bot.admin.panel import audit, is_bot_admin

    user = message.from_user
    if user is None or not is_bot_admin(user.id):
        await state.clear()
        return

    bot = message.bot
    if bot is None:
        return
    ref = _chat_reference(message)
    if ref is None:
        await message.answer(t("getme.slots.add_unreadable"))
        return

    try:
        chat = await bot.get_chat(ref)
    except Exception:
        logger.info("slot add: could not resolve %r", ref, exc_info=True)
        await message.answer(t("getme.slots.add_not_found"))
        return

    # THE precondition. Without bot admin rights Telegram sends no `chat_member` for this chat, so the slot
    # would never be credited and no viewer's film would ever resume — a partner invoiced zero, forever, with
    # nothing anywhere reporting a fault. Refusing here is the whole reason this flow exists.
    try:
        me = await bot.get_me()
        member = await bot.get_chat_member(chat.id, me.id)
        if member.status not in ("administrator", "creator"):
            await message.answer(t("getme.slots.add_not_admin", title=md_escape(chat.title or str(chat.id))))
            return
    except Exception:
        logger.info("slot add: admin check failed for %s", chat.id, exc_info=True)
        await message.answer(t("getme.slots.add_not_admin", title=md_escape(chat.title or str(chat.id))))
        return

    # Mint our own link rather than trusting a pasted one: a partner-supplied invite can be revoked, expire or
    # carry a member limit, and the first symptom would be a gate nobody can pass.
    invite_url = getattr(chat, "invite_link", None)
    try:
        created = await bot.create_chat_invite_link(chat.id, name="Tezkino gate")
        invite_url = created.invite_link or invite_url
    except Exception:
        logger.info("slot add: could not mint an invite for %s", chat.id, exc_info=True)
    if not invite_url:
        await message.answer(t("getme.slots.add_no_invite"))
        return

    title = chat.title or chat.full_name or str(chat.id)
    async with async_session() as db:
        existing = (await db.execute(select(GateSlot).where(GateSlot.chat_id == chat.id))).scalar_one_or_none()
        if existing is not None:
            existing.title, existing.invite_url, existing.is_active = title, invite_url, True
            await db.commit()
            outcome = "reactivated"
        else:
            db.add(GateSlot(chat_id=chat.id, title=title, invite_url=invite_url))
            await db.commit()
            outcome = "created"

    await state.clear()
    audit(user.id, "slot_add", chat_id=chat.id, result=outcome)
    await message.answer(t("getme.slots.add_ok", title=md_escape(title)))


def _chat_reference(message: Message) -> str | int | None:
    """A chat handle from whatever the admin sent: a forward, an @username, or a t.me link."""
    origin_chat = getattr(getattr(message, "forward_origin", None), "chat", None)
    if origin_chat is not None:
        return int(origin_chat.id)
    if message.forward_from_chat is not None:
        return message.forward_from_chat.id

    text = (message.text or "").strip()
    if not text:
        return None
    if text.startswith("@"):
        return text
    if "t.me/" in text:
        tail = text.rsplit("t.me/", 1)[-1].strip("/")
        # A private `t.me/+hash` invite cannot be resolved by the Bot API — the admin must forward a post or
        # use the public @username instead, which the copy asks for.
        return None if tail.startswith("+") else f"@{tail}"
    if text.lstrip("-").isdigit():
        return int(text)
    return None


# ─────────────────────────────── toggle / delete ───────────────────────────────


@router.callback_query(F.data.startswith(_CB_TOGGLE))
async def toggle(callback: CallbackQuery) -> None:
    from app.presentation.bot.admin.panel import audit, is_bot_admin, render_section_edit
    from app.presentation.bot.admin.sections import SECTIONS

    if callback.from_user is None or not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    slot_id = int((callback.data or "").removeprefix(_CB_TOGGLE))
    async with async_session() as db:
        slot = (await db.execute(select(GateSlot).where(GateSlot.id == slot_id))).scalar_one_or_none()
        if slot is None:
            await callback.answer(t("getme.slots.gone"), show_alert=True)
            return
        new_state = not slot.is_active
        await db.execute(update(GateSlot).where(GateSlot.id == slot_id).values(is_active=new_state))
        await db.commit()

    audit(callback.from_user.id, "slot_toggle", slot=slot_id, active=new_state)
    if await render_section_edit(callback, SECTIONS["slots"]):
        await callback.answer(t("getme.toast.slot_on") if new_state else t("getme.toast.slot_off"))


@router.callback_query(F.data.startswith(_CB_DROP_OK))
async def drop_confirmed(callback: CallbackQuery) -> None:
    from app.presentation.bot.admin.panel import audit, is_bot_admin, render_section_edit
    from app.presentation.bot.admin.sections import SECTIONS

    if callback.from_user is None or not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    slot_id = int((callback.data or "").removeprefix(_CB_DROP_OK))
    async with async_session() as db:
        slot = (await db.execute(select(GateSlot).where(GateSlot.id == slot_id))).scalar_one_or_none()
        if slot is None:
            await callback.answer(t("getme.slots.gone"), show_alert=True)
            return
        # Re-check at press time: a slot that started billing between rendering and pressing must not be
        # deleted — those rows are somebody's invoice.
        billed = await db.scalar(select(func.count(GateSlotJoin.id)).where(GateSlotJoin.chat_id == slot.chat_id))
        if billed:
            await callback.answer(t("getme.slots.drop_billed"), show_alert=True)
            return
        await db.execute(delete(GateSlot).where(GateSlot.id == slot_id))
        await db.commit()

    audit(callback.from_user.id, "slot_drop", slot=slot_id, result="deleted")
    if await render_section_edit(callback, SECTIONS["slots"]):
        await callback.answer(t("getme.toast.slot_dropped"))


@router.callback_query(F.data.startswith(_CB_DROP))
async def drop_ask(callback: CallbackQuery) -> None:
    """Two-step confirm — deletion is the one irreversible action here."""
    from app.presentation.bot.admin.panel import is_bot_admin

    if callback.from_user is None or not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    slot_id = (callback.data or "").removeprefix(_CB_DROP)
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=t("getme.btn.slot_drop_yes"), callback_data=f"{_CB_DROP_OK}{slot_id}"),
        InlineKeyboardButton(text=t("getme.btn.cancel"), callback_data=_CB_CANCEL),
    )
    if callback.message is not None:
        await callback.message.answer(t("getme.slots.drop_confirm"), reply_markup=kb.as_markup())
    await callback.answer()
