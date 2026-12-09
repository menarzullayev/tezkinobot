"""aiogram File Manager Router — personal media library over Telegram.

Commands: /myfiles /folders /newfolder /file /deletefolder. Plus a file-upload handler and the folder/file
management callback UI (rename / move / delete / share).

Hybrid split (docs/superpowers/specs/2026-07-18-aiogram-hybrid-bot-design.md): aiogram receives the update; the
2GB-capable MTProto operations (copy the uploaded file into the storage channel, delete it) are delegated to
the pyrotgfork client — aiogram's Bot API caps at 20MB. Interactive prompts (rename, create-folder) use aiogram
FSM instead of pyrogram's ``wait_for_message``.
"""

import logging
import secrets
from typing import Any

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Audio, CallbackQuery, Document, InlineKeyboardButton, Message, Video
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select, update

from app.bot_common import format_duration, format_size, get_or_create_user, sanitize_filename
from app.config import get_settings
from app.infrastructure.database import async_session
from app.infrastructure.models import File, Folder, User
from app.infrastructure.telegram import delete_from_storage_channel, forward_to_storage_channel
from .i18n import t
from .keyboards import web_entry_button
from .markup import md_escape

settings = get_settings()
logger = logging.getLogger("tezkino.tgbot.filemanager")

router = Router(name="filemanager")

# Private-chat only (parity with the former pyrogram ``filters.private``) — file uploads / management never fire
# in groups, and every routed update is guaranteed a ``from_user``.
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

_TYPE_EMOJI = {"video": "🎬", "audio": "🎵", "document": "📄", "image": "🖼"}
_TYPE_LABEL = {"video": "Video", "audio": "Audio", "document": "Hujjat", "image": "Rasm"}


def _type_label(file_type: str) -> str:
    """Uzbek display label for a file's technical type (the DB ``file_type`` value is left untouched)."""
    return _TYPE_LABEL.get(file_type, file_type)


def _cb_int(data: str | None, index: int = 1) -> int | None:
    """Parse the integer id at ``index`` of a colon-delimited ``callback_data``; None if malformed/stale.

    A cached inline keyboard from an older build can deliver ``callback_data`` whose id segment is missing or
    non-numeric (e.g. ``folder:abc``). Such a callback still matches the ``folder:`` prefix handler, so each
    handler validates its id here rather than letting ``int(...)`` raise. Mirrors the ``/file`` arg guard.
    """
    if data is None:
        return None
    parts = data.split(":")
    # .isdecimal() (not .isdigit()) — .isdigit() admits unicode digits like "²" that int() then rejects,
    # which would re-raise the very ValueError this guard exists to prevent.
    if len(parts) <= index or not parts[index].isdecimal():
        return None
    return int(parts[index])


# ─────────────────────────────── FSM states (interactive prompts) ───────────────────────────────


class FileManagerStates(StatesGroup):
    waiting_new_folder_name = State()
    waiting_rename_file = State()
    waiting_rename_folder = State()


# ``_web_button`` delegates to the shared HTTPS-safe helper (Mini-App button in prod, plain URL button in
# dev) so the HTTPS fallback lives in exactly one place. See ``keyboards.web_entry_button``.
_web_button = web_entry_button


# ─────────────────────────────── /myfiles ───────────────────────────────


@router.message(Command("myfiles"))
async def myfiles_command(message: Message) -> None:
    sender = message.from_user
    if sender is None:
        return
    async with async_session() as db:
        result = await db.execute(
            select(File)
            .where(File.user_id == select(User.id).where(User.telegram_id == sender.id).scalar_subquery())
            .order_by(File.created_at.desc())
            .limit(10)
        )
        files = result.scalars().all()

    if not files:
        await message.answer(t("files.empty"))
        return

    text = t("files.header")
    for f in files:
        emoji = _TYPE_EMOJI.get(f.file_type, "📎")
        text += f"{emoji} `{f.id}` | {md_escape(f.file_name)}\n   └ {format_size(f.file_size)}"
        if f.duration:
            text += f" • {format_duration(f.duration)}"
        text += "\n\n"
    text += t("files.manage_hint")

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=t("btn.my_folders"), callback_data="back_folders"))
    kb.row(await _web_button(sender.id, t("btn.open_web")))
    await message.answer(text, reply_markup=kb.as_markup())


# ─────────────────────────────── /folders ───────────────────────────────


@router.message(Command("folders"))
async def folders_command(message: Message) -> None:
    sender = message.from_user
    if sender is None:
        return
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == sender.id))).scalar_one_or_none()
        if not user:
            await message.answer(t("common.start_first"))
            return
        folders = (
            (
                await db.execute(
                    select(Folder).where(Folder.user_id == user.id, Folder.parent_id.is_(None)).order_by(Folder.name)
                )
            )
            .scalars()
            .all()
        )

    kb = InlineKeyboardBuilder()
    if not folders:
        kb.row(InlineKeyboardButton(text=t("btn.create_folder"), callback_data="create_folder"))
        await message.answer(t("folders.empty"), reply_markup=kb.as_markup())
        return

    for f in folders:
        kb.row(InlineKeyboardButton(text=f"📂 {f.name}", callback_data=f"folder:{f.id}"))
    kb.row(InlineKeyboardButton(text=t("btn.create_folder"), callback_data="create_folder"))
    await message.answer(t("folders.header"), reply_markup=kb.as_markup())


# ─────────────────────────────── /newfolder ───────────────────────────────


@router.message(Command("newfolder"))
async def newfolder_command(message: Message, command: CommandObject) -> None:
    sender = message.from_user
    if sender is None:
        return
    folder_name = (command.args or "").strip()
    if not folder_name:
        await message.answer(t("newfolder.usage"))
        return

    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == sender.id))).scalar_one_or_none()
        if not user:
            await message.answer(t("common.start_first"))
            return
        exists = (
            await db.execute(
                select(Folder).where(Folder.user_id == user.id, Folder.name == folder_name, Folder.parent_id.is_(None))
            )
        ).scalar_one_or_none()
        if exists:
            await message.answer(t("folder.exists", name=md_escape(folder_name)))
            return
        db.add(Folder(user_id=user.id, name=folder_name))
        await db.commit()
    await message.answer(t("folder.created", name=md_escape(folder_name)))


# ─────────────────────────────── file upload → pyrotgfork forward ───────────────────────────────


@router.message(F.photo)
async def reject_photo(message: Message) -> None:
    await message.answer(t("upload.photo_unsupported"))


@router.message(F.video | F.audio | F.document)
async def handle_file(message: Message) -> None:
    """Save an uploaded file: copy it to the storage channel (pyrotgfork MTProto, 2GB) + record metadata."""
    sender = message.from_user
    if sender is None:
        return
    user = await get_or_create_user(
        sender.id,
        sender.username,
        sender.first_name,
        sender.last_name,
    )

    media: Video | Audio | Document
    if message.video:
        media, file_type = message.video, "video"
    elif message.audio:
        media, file_type = message.audio, "audio"
    elif message.document:
        media, file_type = message.document, "document"
    else:
        return

    status_msg = await message.answer(t("upload.processing"))
    try:
        # MTProto copy into the storage channel (by chat_id + message_id — no pyrogram Message needed).
        forwarded = await forward_to_storage_channel(message.chat.id, message.message_id)

        raw_filename = getattr(media, "file_name", None) or f"{file_type}_{message.message_id}"
        thumb = getattr(media, "thumbnail", None)  # aiogram: single PhotoSize (largest)
        file_info: dict[str, Any] = {
            "file_id": media.file_id,
            "file_unique_id": media.file_unique_id,
            "file_name": sanitize_filename(raw_filename),
            "file_size": media.file_size,
            "mime_type": getattr(media, "mime_type", None),
            "duration": getattr(media, "duration", None),
            "width": getattr(media, "width", None),
            "height": getattr(media, "height", None),
            "thumbnail_file_id": thumb.file_id if thumb else None,
        }

        async with async_session() as db:
            file = File(
                user_id=user.id,
                channel_message_id=forwarded.id,
                file_type=file_type,
                **file_info,
            )
            db.add(file)
            await db.commit()
            await db.refresh(file)

        emoji = _TYPE_EMOJI.get(file_type, "📎")
        response = t(
            "upload.saved",
            emoji=emoji,
            name=md_escape(file_info["file_name"]),
            id=file.id,
            size=format_size(file_info["file_size"]),
            type=_type_label(file_type),
        )
        if file_info["duration"]:
            response += t("common.duration_line", duration=format_duration(file_info["duration"]))
        response += t("upload.folder_root")
        response += t("upload.manage_hint", id=file.id)

        kb = InlineKeyboardBuilder()
        kb.row(
            InlineKeyboardButton(text=t("btn.rename"), callback_data=f"renamefile:{file.id}"),
            InlineKeyboardButton(text=t("btn.move"), callback_data=f"move:{file.id}"),
        )
        kb.row(
            InlineKeyboardButton(text=t("btn.delete"), callback_data=f"delfile:{file.id}"),
            InlineKeyboardButton(text=t("btn.share"), callback_data=f"sharefile:{file.id}"),
        )
        await status_msg.edit_text(response, reply_markup=kb.as_markup())
    except Exception as e:
        logger.warning("file upload failed for %s: %s", sender.id, e)
        await status_msg.edit_text(t("upload.failed", error=md_escape(str(e))))


# ─────────────────────────────── /file ───────────────────────────────


@router.message(Command("file"))
async def file_command(message: Message, command: CommandObject) -> None:
    sender = message.from_user
    if sender is None:
        return
    arg = (command.args or "").strip()
    if not arg:
        await message.answer(t("file.usage"))
        return
    try:
        file_id = int(arg)
    except ValueError:
        await message.answer(t("file.invalid_id"))
        return

    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == sender.id))).scalar_one_or_none()
        if not user:
            await message.answer(t("common.start_first"))
            return
        file = (await db.execute(select(File).where(File.id == file_id, File.user_id == user.id))).scalar_one_or_none()

    if not file:
        await message.answer(t("file.not_found_access"))
        return

    emoji = _TYPE_EMOJI.get(file.file_type, "📎")
    text = t(
        "file.detail",
        emoji=emoji,
        name=md_escape(file.file_name),
        size=format_size(file.file_size),
        type=_type_label(file.file_type),
    )
    if file.duration:
        text += t("common.duration_line", duration=format_duration(file.duration))

    if file.public_hash:
        public_url = f"{settings.web_base_url}/api/stream/s/{file.public_hash}"
        text += t("file.public_link", url=public_url)
        share_btn = InlineKeyboardButton(text=t("btn.unshare"), callback_data=f"unsharefile:{file.id}")
    else:
        share_btn = InlineKeyboardButton(text=t("btn.share"), callback_data=f"sharefile:{file.id}")

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=t("btn.rename"), callback_data=f"renamefile:{file.id}"),
        InlineKeyboardButton(text=t("btn.move"), callback_data=f"move:{file.id}"),
    )
    kb.row(InlineKeyboardButton(text=t("btn.delete"), callback_data=f"delfile:{file.id}"), share_btn)
    await message.answer(text, reply_markup=kb.as_markup())


# ─────────────────────────────── /deletefolder ───────────────────────────────


@router.message(Command("deletefolder"))
async def deletefolder_command(message: Message, command: CommandObject) -> None:
    sender = message.from_user
    if sender is None:
        return
    folder_name = (command.args or "").strip()
    if not folder_name:
        await message.answer(t("deletefolder.usage"))
        return

    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == sender.id))).scalar_one_or_none()
        if not user:
            await message.answer(t("common.start_first"))
            return
        folder = (
            await db.execute(select(Folder).where(Folder.user_id == user.id, Folder.name == folder_name))
        ).scalar_one_or_none()

    if not folder:
        await message.answer(t("folder.not_found_named", name=md_escape(folder_name)))
        return

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=t("btn.yes_delete"), callback_data=f"confirmdelfolder:{folder.id}"),
        InlineKeyboardButton(text=t("btn.cancel"), callback_data="canceldel"),
    )
    await message.answer(t("folder.delete_confirm", name=md_escape(folder_name)), reply_markup=kb.as_markup())


# ─────────────────────────────── FSM: create-folder / rename prompts ───────────────────────────────


@router.message(StateFilter(FileManagerStates.waiting_new_folder_name))
async def receive_new_folder_name(message: Message, state: FSMContext) -> None:
    sender = message.from_user
    if sender is None:
        return
    if message.text and message.text.startswith("/cancel"):
        await state.clear()
        await message.answer(t("folder.create_cancelled"))
        return
    folder_name = (message.text or "").strip()
    await state.clear()
    if not folder_name:
        await message.answer(t("folder.invalid_name"))
        return

    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == sender.id))).scalar_one_or_none()
        if not user:
            await message.answer(t("common.start_first"))
            return
        exists = (
            await db.execute(
                select(Folder).where(Folder.user_id == user.id, Folder.name == folder_name, Folder.parent_id.is_(None))
            )
        ).scalar_one_or_none()
        if exists:
            await message.answer(t("folder.exists", name=md_escape(folder_name)))
            return
        db.add(Folder(user_id=user.id, name=folder_name))
        await db.commit()
    await message.answer(t("folder.created", name=md_escape(folder_name)))


@router.message(StateFilter(FileManagerStates.waiting_rename_file))
async def receive_rename_file(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    file_id = data.get("file_id")
    if message.text and message.text.startswith("/cancel"):
        await state.clear()
        await message.answer(t("rename.cancelled"))
        return
    new_name = (message.text or "").strip()
    await state.clear()
    if not new_name:
        await message.answer(t("rename.invalid_name"))
        return
    async with async_session() as db:
        file = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        if file:
            file.file_name = new_name
            await db.commit()
            await message.answer(t("file.renamed", name=md_escape(new_name)))
        else:
            await message.answer(t("file.not_found"))


@router.message(StateFilter(FileManagerStates.waiting_rename_folder))
async def receive_rename_folder(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    folder_id = data.get("folder_id")
    if message.text and message.text.startswith("/cancel"):
        await state.clear()
        await message.answer(t("rename.cancelled"))
        return
    new_name = (message.text or "").strip()
    await state.clear()
    if not new_name:
        await message.answer(t("rename.invalid_name"))
        return
    async with async_session() as db:
        folder = (await db.execute(select(Folder).where(Folder.id == folder_id))).scalar_one_or_none()
        if folder:
            folder.name = new_name
            await db.commit()
            await message.answer(t("folder.renamed", name=md_escape(new_name)))
        else:
            await message.answer(t("folder.not_found"))


# ─────────────────────────────── callbacks ───────────────────────────────


@router.callback_query(F.data == "show_files")
async def cb_show_files(callback: CallbackQuery) -> None:
    sender = callback.from_user
    if sender is None:
        return
    async with async_session() as db:
        files = (
            (
                await db.execute(
                    select(File)
                    .where(File.user_id == select(User.id).where(User.telegram_id == sender.id).scalar_subquery())
                    .order_by(File.created_at.desc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )

    if not files:
        if callback.message is not None:
            await callback.message.answer(t("files.empty"))
        await callback.answer()
        return

    text = t("files.header")
    for f in files:
        emoji = _TYPE_EMOJI.get(f.file_type, "📎")
        text += f"{emoji} `{f.id}` | {md_escape(f.file_name)}\n   └ {format_size(f.file_size)}\n\n"
    text += t("files.manage_hint")

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=t("btn.my_folders"), callback_data="back_folders"))
    kb.row(await _web_button(sender.id, t("btn.open_web")))
    if callback.message is not None:
        await callback.message.answer(text, reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data == "create_folder")
async def cb_create_folder(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(FileManagerStates.waiting_new_folder_name)
    if callback.message is not None:
        await callback.message.answer(t("folder.create_prompt"))
    await callback.answer()


@router.callback_query(F.data.startswith("folder:"))
async def cb_open_folder(callback: CallbackQuery) -> None:
    folder_id = _cb_int(callback.data)
    if folder_id is None:
        await callback.answer()
        return
    async with async_session() as db:
        folder = (await db.execute(select(Folder).where(Folder.id == folder_id))).scalar_one_or_none()
        if not folder:
            await callback.answer(t("toast.folder_not_found"), show_alert=True)
            return
        files = (await db.execute(select(File).where(File.folder_id == folder_id).limit(10))).scalars().all()

    text = t("folder.open_header", name=md_escape(folder.name))
    if not files:
        text += t("folder.open_empty")
    else:
        for f in files:
            emoji = _TYPE_EMOJI.get(f.file_type, "📎")
            text += f"{emoji} `{f.id}` | {md_escape(f.file_name)}\n   └ {format_size(f.file_size)}\n\n"
        text += t("files.manage_hint")

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=t("btn.rename"), callback_data=f"renamefolder:{folder_id}"),
        InlineKeyboardButton(text=t("btn.delete"), callback_data=f"delfolder:{folder_id}"),
    )
    kb.row(InlineKeyboardButton(text=t("btn.back_folders"), callback_data="back_folders"))
    if isinstance(callback.message, Message):
        await callback.message.edit_text(text, reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data == "back_folders")
async def cb_back_folders(callback: CallbackQuery) -> None:
    sender = callback.from_user
    if sender is None:
        return
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == sender.id))).scalar_one_or_none()
        if not user:
            await callback.answer(t("toast.start_first"), show_alert=True)
            return
        folders = (
            (
                await db.execute(
                    select(Folder).where(Folder.user_id == user.id, Folder.parent_id.is_(None)).order_by(Folder.name)
                )
            )
            .scalars()
            .all()
        )

    kb = InlineKeyboardBuilder()
    if not folders:
        kb.row(InlineKeyboardButton(text=t("btn.create_folder"), callback_data="create_folder"))
        if isinstance(callback.message, Message):
            await callback.message.edit_text(t("folders.empty"), reply_markup=kb.as_markup())
    else:
        for f in folders:
            kb.row(InlineKeyboardButton(text=f"📂 {f.name}", callback_data=f"folder:{f.id}"))
        kb.row(InlineKeyboardButton(text=t("btn.create_folder"), callback_data="create_folder"))
        if isinstance(callback.message, Message):
            await callback.message.edit_text(t("folders.header"), reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("move:"))
async def cb_move(callback: CallbackQuery) -> None:
    sender = callback.from_user
    if sender is None:
        return
    file_id = _cb_int(callback.data)
    if file_id is None:
        await callback.answer()
        return
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == sender.id))).scalar_one_or_none()
        if not user:
            await callback.answer(t("toast.start_first"), show_alert=True)
            return
        folders = (
            (await db.execute(select(Folder).where(Folder.user_id == user.id).order_by(Folder.name))).scalars().all()
        )

    if not folders:
        await callback.answer(t("move.no_folders"), show_alert=True)
        return
    kb = InlineKeyboardBuilder()
    for f in folders:
        kb.row(InlineKeyboardButton(text=f"📂 {f.name}", callback_data=f"moveto:{file_id}:{f.id}"))
    kb.row(InlineKeyboardButton(text=t("btn.root"), callback_data=f"moveto:{file_id}:0"))
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("moveto:"))
async def cb_moveto(callback: CallbackQuery) -> None:
    # moveto:<file_id>:<folder_id> — a stale/malformed payload (wrong arity or non-numeric) is dismissed.
    parts = (callback.data or "").split(":")
    if len(parts) != 3 or not parts[1].isdecimal() or not parts[2].isdecimal():
        await callback.answer()
        return
    file_id = int(parts[1])
    folder_id = int(parts[2]) if parts[2] != "0" else None
    async with async_session() as db:
        file = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        if file:
            file.folder_id = folder_id
            await db.commit()
            await callback.answer(t("toast.file_moved"), show_alert=True)
        else:
            await callback.answer(t("toast.file_not_found"), show_alert=True)


@router.callback_query(F.data.startswith("renamefile:"))
async def cb_rename_file(callback: CallbackQuery, state: FSMContext) -> None:
    file_id = _cb_int(callback.data)
    if file_id is None:
        await callback.answer()
        return
    async with async_session() as db:
        file = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        if not file:
            await callback.answer(t("toast.file_not_found"), show_alert=True)
            return
        current_name = file.file_name
    await state.set_state(FileManagerStates.waiting_rename_file)
    await state.update_data(file_id=file_id)
    if callback.message is not None:
        await callback.message.answer(t("file.rename_prompt", name=md_escape(current_name)))
    await callback.answer()


@router.callback_query(F.data.startswith("delfile:"))
async def cb_del_file(callback: CallbackQuery) -> None:
    file_id = _cb_int(callback.data)
    if file_id is None:
        await callback.answer()
        return
    async with async_session() as db:
        file = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        if not file:
            await callback.answer(t("toast.file_not_found"), show_alert=True)
            return
        file_name = file.file_name
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=t("btn.yes_delete"), callback_data=f"confirmdelfile:{file_id}"),
        InlineKeyboardButton(text=t("btn.cancel"), callback_data="canceldel"),
    )
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            t("file.delete_confirm", name=md_escape(file_name)),
            reply_markup=kb.as_markup(),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("confirmdelfile:"))
async def cb_confirm_del_file(callback: CallbackQuery) -> None:
    file_id = _cb_int(callback.data)
    if file_id is None:
        await callback.answer()
        return
    async with async_session() as db:
        file = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        if not file:
            await callback.answer(t("toast.file_not_found"), show_alert=True)
            return
        file_name = file.file_name
        channel_msg_id = file.channel_message_id
        await db.delete(file)
        await db.commit()
    await delete_from_storage_channel(channel_msg_id)  # pyrotgfork MTProto
    if isinstance(callback.message, Message):
        await callback.message.edit_text(t("file.deleted", name=md_escape(file_name)))
    await callback.answer(t("toast.file_deleted"), show_alert=True)


@router.callback_query(F.data.startswith("renamefolder:"))
async def cb_rename_folder(callback: CallbackQuery, state: FSMContext) -> None:
    folder_id = _cb_int(callback.data)
    if folder_id is None:
        await callback.answer()
        return
    async with async_session() as db:
        folder = (await db.execute(select(Folder).where(Folder.id == folder_id))).scalar_one_or_none()
        if not folder:
            await callback.answer(t("toast.folder_not_found"), show_alert=True)
            return
        current_name = folder.name
    await state.set_state(FileManagerStates.waiting_rename_folder)
    await state.update_data(folder_id=folder_id)
    if callback.message is not None:
        await callback.message.answer(t("folder.rename_prompt", name=md_escape(current_name)))
    await callback.answer()


@router.callback_query(F.data.startswith("delfolder:"))
async def cb_del_folder(callback: CallbackQuery) -> None:
    folder_id = _cb_int(callback.data)
    if folder_id is None:
        await callback.answer()
        return
    async with async_session() as db:
        folder = (await db.execute(select(Folder).where(Folder.id == folder_id))).scalar_one_or_none()
        if not folder:
            await callback.answer(t("toast.folder_not_found"), show_alert=True)
            return
        folder_name = folder.name
        count = (await db.execute(select(func.count()).where(File.folder_id == folder_id))).scalar() or 0

    text = t("folder.delete_confirm_base", name=md_escape(folder_name))
    if count > 0:
        text += t("folder.delete_confirm_count", count=count)
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=t("btn.yes_delete"), callback_data=f"confirmdelfolder:{folder_id}"),
        InlineKeyboardButton(text=t("btn.cancel"), callback_data="back_folders"),
    )
    if isinstance(callback.message, Message):
        await callback.message.edit_text(text, reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("confirmdelfolder:"))
async def cb_confirm_del_folder(callback: CallbackQuery) -> None:
    folder_id = _cb_int(callback.data)
    if folder_id is None:
        await callback.answer()
        return
    async with async_session() as db:
        folder = (await db.execute(select(Folder).where(Folder.id == folder_id))).scalar_one_or_none()
        if not folder:
            await callback.answer(t("toast.folder_not_found"), show_alert=True)
            return
        folder_name = folder.name
        await db.execute(update(File).where(File.folder_id == folder_id).values(folder_id=None))
        await db.delete(folder)
        await db.commit()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(t("folder.deleted", name=md_escape(folder_name)))
    await callback.answer(t("toast.folder_deleted"), show_alert=True)


@router.callback_query(F.data.startswith("sharefile:"))
async def cb_share_file(callback: CallbackQuery) -> None:
    sender = callback.from_user
    if sender is None:
        return
    file_id = _cb_int(callback.data)
    if file_id is None:
        await callback.answer()
        return
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == sender.id))).scalar_one_or_none()
        if not user:
            await callback.answer(t("toast.start_first"), show_alert=True)
            return
        file = (await db.execute(select(File).where(File.id == file_id, File.user_id == user.id))).scalar_one_or_none()
        if not file:
            await callback.answer(t("toast.file_not_found"), show_alert=True)
            return
        file.public_hash = secrets.token_hex(16)
        await db.commit()
        await db.refresh(file)
        public_url = f"{settings.web_base_url}/api/stream/s/{file.public_hash}"

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=t("btn.unshare"), callback_data=f"unsharefile:{file_id}"))
    if callback.message is not None:
        await callback.message.answer(t("share.generated", url=public_url), reply_markup=kb.as_markup())
    await callback.answer(t("toast.share_created"), show_alert=True)


@router.callback_query(F.data.startswith("unsharefile:"))
async def cb_unshare_file(callback: CallbackQuery) -> None:
    sender = callback.from_user
    if sender is None:
        return
    file_id = _cb_int(callback.data)
    if file_id is None:
        await callback.answer()
        return
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == sender.id))).scalar_one_or_none()
        if not user:
            await callback.answer(t("toast.start_first"), show_alert=True)
            return
        file = (await db.execute(select(File).where(File.id == file_id, File.user_id == user.id))).scalar_one_or_none()
        if not file:
            await callback.answer(t("toast.file_not_found"), show_alert=True)
            return
        file.public_hash = None
        await db.commit()

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=t("btn.share"), callback_data=f"sharefile:{file_id}"))
    if callback.message is not None:
        await callback.message.answer(t("share.revoked"), reply_markup=kb.as_markup())
    await callback.answer(t("toast.share_revoked"), show_alert=True)


@router.callback_query(F.data == "canceldel")
async def cb_cancel_del(callback: CallbackQuery) -> None:
    if isinstance(callback.message, Message):
        await callback.message.edit_text(t("cancel.deletion"))
    await callback.answer()
