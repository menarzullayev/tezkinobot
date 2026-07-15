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

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select, update

from ..bot_common import (
    format_duration,
    format_size,
    get_or_create_user,
    sanitize_filename,
)
from ..config import get_settings
from ..database import async_session
from ..models import File, Folder, User
from ..telegram import delete_from_storage_channel, forward_to_storage_channel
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
    async with async_session() as db:
        result = await db.execute(
            select(File)
            .where(File.user_id == select(User.id).where(User.telegram_id == message.from_user.id).scalar_subquery())
            .order_by(File.created_at.desc())
            .limit(10)
        )
        files = result.scalars().all()

    if not files:
        await message.answer(
            "📭 You haven't uploaded any files yet.\n\nSend me a video, audio, or document to get started!"
        )
        return

    text = "📁 **Your Recent Files:**\n\n"
    for f in files:
        emoji = _TYPE_EMOJI.get(f.file_type, "📎")
        text += f"{emoji} `{f.id}` | {md_escape(f.file_name)}\n   └ {format_size(f.file_size)}"
        if f.duration:
            text += f" • {format_duration(f.duration)}"
        text += "\n\n"
    text += "💡 Use /file <id> to manage a file"

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="📁 My Folders", callback_data="back_folders"))
    kb.row(await _web_button(message.from_user.id))
    await message.answer(text, reply_markup=kb.as_markup())


# ─────────────────────────────── /folders ───────────────────────────────


@router.message(Command("folders"))
async def folders_command(message: Message) -> None:
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == message.from_user.id))).scalar_one_or_none()
        if not user:
            await message.answer("Please use /start first.")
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
        kb.row(InlineKeyboardButton(text="➕ Create Folder", callback_data="create_folder"))
        await message.answer(
            "📁 You don't have any folders yet.\n\nCreate one with /newfolder <name>",
            reply_markup=kb.as_markup(),
        )
        return

    for f in folders:
        kb.row(InlineKeyboardButton(text=f"📂 {f.name}", callback_data=f"folder:{f.id}"))
    kb.row(InlineKeyboardButton(text="➕ Create Folder", callback_data="create_folder"))
    await message.answer("📁 **Your Folders:**", reply_markup=kb.as_markup())


# ─────────────────────────────── /newfolder ───────────────────────────────


@router.message(Command("newfolder"))
async def newfolder_command(message: Message, command: CommandObject) -> None:
    folder_name = (command.args or "").strip()
    if not folder_name:
        await message.answer("Usage: /newfolder <folder_name>")
        return

    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == message.from_user.id))).scalar_one_or_none()
        if not user:
            await message.answer("Please use /start first.")
            return
        exists = (
            await db.execute(
                select(Folder).where(Folder.user_id == user.id, Folder.name == folder_name, Folder.parent_id.is_(None))
            )
        ).scalar_one_or_none()
        if exists:
            await message.answer(f"❌ Folder **{md_escape(folder_name)}** already exists.")
            return
        db.add(Folder(user_id=user.id, name=folder_name))
        await db.commit()
    await message.answer(f"✅ Folder **{md_escape(folder_name)}** created!")


# ─────────────────────────────── file upload → pyrotgfork forward ───────────────────────────────


@router.message(F.photo)
async def reject_photo(message: Message) -> None:
    await message.answer("❌ Photos are not supported yet.")


@router.message(F.video | F.audio | F.document)
async def handle_file(message: Message) -> None:
    """Save an uploaded file: copy it to the storage channel (pyrotgfork MTProto, 2GB) + record metadata."""
    user = await get_or_create_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        message.from_user.last_name,
    )

    if message.video:
        media, file_type = message.video, "video"
    elif message.audio:
        media, file_type = message.audio, "audio"
    elif message.document:
        media, file_type = message.document, "document"
    else:
        return

    status_msg = await message.answer("📥 Processing file...")
    try:
        # MTProto copy into the storage channel (by chat_id + message_id — no pyrogram Message needed).
        forwarded = await forward_to_storage_channel(message.chat.id, message.message_id)

        raw_filename = getattr(media, "file_name", None) or f"{file_type}_{message.message_id}"
        thumb = getattr(media, "thumbnail", None)  # aiogram: single PhotoSize (largest)
        file_info = {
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
        response = (
            f"✅ **File saved!**\n\n"
            f"{emoji} **{md_escape(file_info['file_name'])}**\n"
            f"🆔 File ID: `{file.id}`\n"
            f"📦 Size: {format_size(file_info['file_size'])}\n"
            f"🎭 Type: {file_type}\n"
        )
        if file_info["duration"]:
            response += f"⏱ Duration: {format_duration(file_info['duration'])}\n"
        response += "\n📁 Folder: / (root)\n\n"
        response += f"💡 Use `/file {file.id}` to manage this file"

        kb = InlineKeyboardBuilder()
        kb.row(
            InlineKeyboardButton(text="✏️ Rename", callback_data=f"renamefile:{file.id}"),
            InlineKeyboardButton(text="📂 Move", callback_data=f"move:{file.id}"),
        )
        kb.row(
            InlineKeyboardButton(text="🗑 Delete", callback_data=f"delfile:{file.id}"),
            InlineKeyboardButton(text="🔗 Share", callback_data=f"sharefile:{file.id}"),
        )
        await status_msg.edit_text(response, reply_markup=kb.as_markup())
    except Exception as e:  # noqa: BLE001
        logger.warning("file upload failed for %s: %s", message.from_user.id, e)
        await status_msg.edit_text(f"❌ Failed to process file: {md_escape(str(e))}")


# ─────────────────────────────── /file ───────────────────────────────


@router.message(Command("file"))
async def file_command(message: Message, command: CommandObject) -> None:
    arg = (command.args or "").strip()
    if not arg:
        await message.answer("Usage: /file <file_id>")
        return
    try:
        file_id = int(arg)
    except ValueError:
        await message.answer("❌ Invalid file ID.")
        return

    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == message.from_user.id))).scalar_one_or_none()
        if not user:
            await message.answer("Please use /start first.")
            return
        file = (await db.execute(select(File).where(File.id == file_id, File.user_id == user.id))).scalar_one_or_none()

    if not file:
        await message.answer("❌ File not found or you don't have access.")
        return

    emoji = _TYPE_EMOJI.get(file.file_type, "📎")
    text = (
        f"{emoji} **{md_escape(file.file_name)}**\n\n"
        f"📦 Size: {format_size(file.file_size)}\n🎭 Type: {file.file_type}\n"
    )
    if file.duration:
        text += f"⏱ Duration: {format_duration(file.duration)}\n"

    if file.public_hash:
        public_url = f"{settings.web_base_url}/api/stream/s/{file.public_hash}"
        text += f"\n🔗 **Public Link:**\n`{public_url}`\n"
        share_btn = InlineKeyboardButton(text="🔗 Unshare", callback_data=f"unsharefile:{file.id}")
    else:
        share_btn = InlineKeyboardButton(text="🔗 Share", callback_data=f"sharefile:{file.id}")

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✏️ Rename", callback_data=f"renamefile:{file.id}"),
        InlineKeyboardButton(text="📂 Move", callback_data=f"move:{file.id}"),
    )
    kb.row(InlineKeyboardButton(text="🗑 Delete", callback_data=f"delfile:{file.id}"), share_btn)
    await message.answer(text, reply_markup=kb.as_markup())


# ─────────────────────────────── /deletefolder ───────────────────────────────


@router.message(Command("deletefolder"))
async def deletefolder_command(message: Message, command: CommandObject) -> None:
    folder_name = (command.args or "").strip()
    if not folder_name:
        await message.answer("Usage: /deletefolder <folder_name>")
        return

    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == message.from_user.id))).scalar_one_or_none()
        if not user:
            await message.answer("Please use /start first.")
            return
        folder = (
            await db.execute(select(Folder).where(Folder.user_id == user.id, Folder.name == folder_name))
        ).scalar_one_or_none()

    if not folder:
        await message.answer(f"❌ Folder **{md_escape(folder_name)}** not found.")
        return

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✅ Yes, Delete", callback_data=f"confirmdelfolder:{folder.id}"),
        InlineKeyboardButton(text="❌ Cancel", callback_data="canceldel"),
    )
    await message.answer(
        f"🗑 **Delete Folder?**\n\nFolder: **{md_escape(folder_name)}**\n\nFiles in this folder will be moved to root.",
        reply_markup=kb.as_markup(),
    )


# ─────────────────────────────── FSM: create-folder / rename prompts ───────────────────────────────


@router.message(StateFilter(FileManagerStates.waiting_new_folder_name))
async def receive_new_folder_name(message: Message, state: FSMContext) -> None:
    if message.text and message.text.startswith("/cancel"):
        await state.clear()
        await message.answer("❌ Folder creation cancelled.")
        return
    folder_name = (message.text or "").strip()
    await state.clear()
    if not folder_name:
        await message.answer("❌ Invalid folder name.")
        return

    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == message.from_user.id))).scalar_one_or_none()
        if not user:
            await message.answer("Please use /start first.")
            return
        exists = (
            await db.execute(
                select(Folder).where(Folder.user_id == user.id, Folder.name == folder_name, Folder.parent_id.is_(None))
            )
        ).scalar_one_or_none()
        if exists:
            await message.answer(f"❌ Folder **{md_escape(folder_name)}** already exists.")
            return
        db.add(Folder(user_id=user.id, name=folder_name))
        await db.commit()
    await message.answer(f"✅ Folder **{md_escape(folder_name)}** created!")


@router.message(StateFilter(FileManagerStates.waiting_rename_file))
async def receive_rename_file(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    file_id = data.get("file_id")
    if message.text and message.text.startswith("/cancel"):
        await state.clear()
        await message.answer("❌ Rename cancelled.")
        return
    new_name = (message.text or "").strip()
    await state.clear()
    if not new_name:
        await message.answer("❌ Invalid name.")
        return
    async with async_session() as db:
        file = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        if file:
            file.file_name = new_name
            await db.commit()
            await message.answer(f"✅ File renamed to **{md_escape(new_name)}**")
        else:
            await message.answer("❌ File not found.")


@router.message(StateFilter(FileManagerStates.waiting_rename_folder))
async def receive_rename_folder(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    folder_id = data.get("folder_id")
    if message.text and message.text.startswith("/cancel"):
        await state.clear()
        await message.answer("❌ Rename cancelled.")
        return
    new_name = (message.text or "").strip()
    await state.clear()
    if not new_name:
        await message.answer("❌ Invalid name.")
        return
    async with async_session() as db:
        folder = (await db.execute(select(Folder).where(Folder.id == folder_id))).scalar_one_or_none()
        if folder:
            folder.name = new_name
            await db.commit()
            await message.answer(f"✅ Folder renamed to **{md_escape(new_name)}**")
        else:
            await message.answer("❌ Folder not found.")


# ─────────────────────────────── callbacks ───────────────────────────────


@router.callback_query(F.data == "show_files")
async def cb_show_files(callback: CallbackQuery) -> None:
    async with async_session() as db:
        files = (
            (
                await db.execute(
                    select(File)
                    .where(
                        File.user_id
                        == select(User.id).where(User.telegram_id == callback.from_user.id).scalar_subquery()
                    )
                    .order_by(File.created_at.desc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )

    if not files:
        await callback.message.answer(
            "📭 You haven't uploaded any files yet.\n\nSend me a video, audio, or document to get started!"
        )
        await callback.answer()
        return

    text = "📁 **Your Recent Files:**\n\n"
    for f in files:
        emoji = _TYPE_EMOJI.get(f.file_type, "📎")
        text += f"{emoji} `{f.id}` | {md_escape(f.file_name)}\n   └ {format_size(f.file_size)}\n\n"
    text += "💡 Use /file <id> to manage a file"

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="📂 My Folders", callback_data="back_folders"))
    kb.row(await _web_button(callback.from_user.id))
    await callback.message.answer(text, reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data == "create_folder")
async def cb_create_folder(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(FileManagerStates.waiting_new_folder_name)
    await callback.message.answer(
        "📁 **Create New Folder**\n\nSend me the folder name:\n__(or send /cancel to abort)__"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("folder:"))
async def cb_open_folder(callback: CallbackQuery) -> None:
    folder_id = int(callback.data.split(":")[1])
    async with async_session() as db:
        folder = (await db.execute(select(Folder).where(Folder.id == folder_id))).scalar_one_or_none()
        if not folder:
            await callback.answer("Folder not found", show_alert=True)
            return
        files = (await db.execute(select(File).where(File.folder_id == folder_id).limit(10))).scalars().all()

    text = f"📂 **{md_escape(folder.name)}**\n\n"
    if not files:
        text += "__No files in this folder__\n"
    else:
        for f in files:
            emoji = _TYPE_EMOJI.get(f.file_type, "📎")
            text += f"{emoji} `{f.id}` | {md_escape(f.file_name)}\n   └ {format_size(f.file_size)}\n\n"
        text += "💡 Use /file <id> to manage a file"

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✏️ Rename", callback_data=f"renamefolder:{folder_id}"),
        InlineKeyboardButton(text="🗑 Delete", callback_data=f"delfolder:{folder_id}"),
    )
    kb.row(InlineKeyboardButton(text="« Back to Folders", callback_data="back_folders"))
    await callback.message.edit_text(text, reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data == "back_folders")
async def cb_back_folders(callback: CallbackQuery) -> None:
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == callback.from_user.id))).scalar_one_or_none()
        if not user:
            await callback.answer("Please use /start first", show_alert=True)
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
        kb.row(InlineKeyboardButton(text="➕ Create Folder", callback_data="create_folder"))
        await callback.message.edit_text(
            "📁 You don't have any folders yet.\n\nCreate one with /newfolder <name>",
            reply_markup=kb.as_markup(),
        )
    else:
        for f in folders:
            kb.row(InlineKeyboardButton(text=f"📂 {f.name}", callback_data=f"folder:{f.id}"))
        kb.row(InlineKeyboardButton(text="➕ Create Folder", callback_data="create_folder"))
        await callback.message.edit_text("📁 **Your Folders:**", reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("move:"))
async def cb_move(callback: CallbackQuery) -> None:
    file_id = int(callback.data.split(":")[1])
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == callback.from_user.id))).scalar_one_or_none()
        if not user:
            await callback.answer("Please use /start first", show_alert=True)
            return
        folders = (
            (await db.execute(select(Folder).where(Folder.user_id == user.id).order_by(Folder.name))).scalars().all()
        )

    if not folders:
        await callback.answer("No folders yet. Create one with /newfolder", show_alert=True)
        return
    kb = InlineKeyboardBuilder()
    for f in folders:
        kb.row(InlineKeyboardButton(text=f"📂 {f.name}", callback_data=f"moveto:{file_id}:{f.id}"))
    kb.row(InlineKeyboardButton(text="📁 Root (no folder)", callback_data=f"moveto:{file_id}:0"))
    await callback.message.edit_reply_markup(reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("moveto:"))
async def cb_moveto(callback: CallbackQuery) -> None:
    _, file_id_s, folder_id_s = callback.data.split(":")
    file_id = int(file_id_s)
    folder_id = int(folder_id_s) if folder_id_s != "0" else None
    async with async_session() as db:
        file = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        if file:
            file.folder_id = folder_id
            await db.commit()
            await callback.answer("✅ File moved!", show_alert=True)
        else:
            await callback.answer("File not found", show_alert=True)


@router.callback_query(F.data.startswith("renamefile:"))
async def cb_rename_file(callback: CallbackQuery, state: FSMContext) -> None:
    file_id = int(callback.data.split(":")[1])
    async with async_session() as db:
        file = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        if not file:
            await callback.answer("File not found", show_alert=True)
            return
        current_name = file.file_name
    await state.set_state(FileManagerStates.waiting_rename_file)
    await state.update_data(file_id=file_id)
    await callback.message.answer(
        f"✏️ **Rename File**\n\nCurrent name: `{md_escape(current_name)}`\n\nSend me the new name:\n__(or send /cancel to abort)__"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("delfile:"))
async def cb_del_file(callback: CallbackQuery) -> None:
    file_id = int(callback.data.split(":")[1])
    async with async_session() as db:
        file = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        if not file:
            await callback.answer("File not found", show_alert=True)
            return
        file_name = file.file_name
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✅ Yes, Delete", callback_data=f"confirmdelfile:{file_id}"),
        InlineKeyboardButton(text="❌ Cancel", callback_data="canceldel"),
    )
    await callback.message.edit_text(
        f"🗑 **Delete File?**\n\nAre you sure you want to delete:\n`{md_escape(file_name)}`\n\n⚠️ This action cannot be undone!",
        reply_markup=kb.as_markup(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("confirmdelfile:"))
async def cb_confirm_del_file(callback: CallbackQuery) -> None:
    file_id = int(callback.data.split(":")[1])
    async with async_session() as db:
        file = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        if not file:
            await callback.answer("File not found", show_alert=True)
            return
        file_name = file.file_name
        channel_msg_id = file.channel_message_id
        await db.delete(file)
        await db.commit()
    await delete_from_storage_channel(channel_msg_id)  # pyrotgfork MTProto
    await callback.message.edit_text(f"✅ File **{md_escape(file_name)}** deleted successfully!")
    await callback.answer("File deleted", show_alert=True)


@router.callback_query(F.data.startswith("renamefolder:"))
async def cb_rename_folder(callback: CallbackQuery, state: FSMContext) -> None:
    folder_id = int(callback.data.split(":")[1])
    async with async_session() as db:
        folder = (await db.execute(select(Folder).where(Folder.id == folder_id))).scalar_one_or_none()
        if not folder:
            await callback.answer("Folder not found", show_alert=True)
            return
        current_name = folder.name
    await state.set_state(FileManagerStates.waiting_rename_folder)
    await state.update_data(folder_id=folder_id)
    await callback.message.answer(
        f"✏️ **Rename Folder**\n\nCurrent name: `{md_escape(current_name)}`\n\nSend me the new name:\n"
        "__(or send /cancel to abort)__"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("delfolder:"))
async def cb_del_folder(callback: CallbackQuery) -> None:
    folder_id = int(callback.data.split(":")[1])
    async with async_session() as db:
        folder = (await db.execute(select(Folder).where(Folder.id == folder_id))).scalar_one_or_none()
        if not folder:
            await callback.answer("Folder not found", show_alert=True)
            return
        folder_name = folder.name
        count = (await db.execute(select(func.count()).where(File.folder_id == folder_id))).scalar() or 0

    text = f"🗑 **Delete Folder?**\n\nFolder: **{md_escape(folder_name)}**\n"
    if count > 0:
        text += f"\n⚠️ This folder contains **{count} file(s)**.\nFiles will be moved to root folder."
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✅ Yes, Delete", callback_data=f"confirmdelfolder:{folder_id}"),
        InlineKeyboardButton(text="❌ Cancel", callback_data="back_folders"),
    )
    await callback.message.edit_text(text, reply_markup=kb.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("confirmdelfolder:"))
async def cb_confirm_del_folder(callback: CallbackQuery) -> None:
    folder_id = int(callback.data.split(":")[1])
    async with async_session() as db:
        folder = (await db.execute(select(Folder).where(Folder.id == folder_id))).scalar_one_or_none()
        if not folder:
            await callback.answer("Folder not found", show_alert=True)
            return
        folder_name = folder.name
        await db.execute(update(File).where(File.folder_id == folder_id).values(folder_id=None))
        await db.delete(folder)
        await db.commit()
    await callback.message.edit_text(f"✅ Folder **{md_escape(folder_name)}** deleted successfully!")
    await callback.answer("Folder deleted", show_alert=True)


@router.callback_query(F.data.startswith("sharefile:"))
async def cb_share_file(callback: CallbackQuery) -> None:
    file_id = int(callback.data.split(":")[1])
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == callback.from_user.id))).scalar_one_or_none()
        if not user:
            await callback.answer("Please use /start first", show_alert=True)
            return
        file = (await db.execute(select(File).where(File.id == file_id, File.user_id == user.id))).scalar_one_or_none()
        if not file:
            await callback.answer("File not found", show_alert=True)
            return
        file.public_hash = secrets.token_hex(16)
        await db.commit()
        await db.refresh(file)
        public_url = f"{settings.web_base_url}/api/stream/s/{file.public_hash}"

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="🔗 Unshare", callback_data=f"unsharefile:{file_id}"))
    await callback.message.answer(
        f"🔗 **Public Link Generated!**\n\nStream URL:\n`{public_url}`\n\n"
        "Anyone with this link can stream the file.\nUse the button below to revoke access.",
        reply_markup=kb.as_markup(),
    )
    await callback.answer("Public link created!", show_alert=True)


@router.callback_query(F.data.startswith("unsharefile:"))
async def cb_unshare_file(callback: CallbackQuery) -> None:
    file_id = int(callback.data.split(":")[1])
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == callback.from_user.id))).scalar_one_or_none()
        if not user:
            await callback.answer("Please use /start first", show_alert=True)
            return
        file = (await db.execute(select(File).where(File.id == file_id, File.user_id == user.id))).scalar_one_or_none()
        if not file:
            await callback.answer("File not found", show_alert=True)
            return
        file.public_hash = None
        await db.commit()

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="🔗 Share", callback_data=f"sharefile:{file_id}"))
    await callback.message.answer(
        "🔗 **Public link revoked!**\n\nThe file is no longer publicly accessible.\n"
        "You can generate a new link anytime.",
        reply_markup=kb.as_markup(),
    )
    await callback.answer("Public link revoked!", show_alert=True)


@router.callback_query(F.data == "canceldel")
async def cb_cancel_del(callback: CallbackQuery) -> None:
    await callback.message.edit_text("❌ Deletion cancelled.")
    await callback.answer()
