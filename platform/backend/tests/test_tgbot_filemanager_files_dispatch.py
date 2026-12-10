"""File manager move, file rename / delete / share and upload flows through a real Dispatcher (0007 storage).

Covers the move picker (move:<id>, moveto:<id>:<folder>), file rename (renamefile prompt and FSM), delete with
confirmation (delfile, confirmdelfile), share and unshare (sharefile, unsharefile), the upload handler (photo
rejection, documents and videos, failure path), the /file command and the private-chat filter.
Expected values are the current behaviour, characterization only.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.formatting import sanitize_filename
from app.infrastructure.models import File
from app.shared.formatting import format_duration, format_size
from app.modules.storage.presentation import filemanager as fm
from app.presentation.bot.markup import md_escape
from app.presentation.bot.i18n import t
from filemanager_dispatch_harness import (
    OTHER_TG,
    OWNER_TG,
    Env,
    base_folders,
    buttons,
    callback,
    make_env,
    make_file,
    media,
    seed,
    text,
)


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[Env]:
    harness = make_env(monkeypatch)
    yield harness
    harness.close()


def _sent(env: Env) -> str:
    return str(env.calls("sendMessage")[-1]["text"])


def _edited(env: Env) -> str:
    return str(env.calls("editMessageText")[-1]["text"])


def _alert(env: Env) -> dict[str, Any]:
    return env.calls("answerCallbackQuery")[-1]


def _file_row(env: Env, fid: int) -> tuple[int | None, str, str | None] | None:
    async def _go(s: AsyncSession) -> tuple[int | None, str, str | None] | None:
        row = await s.get(File, fid)
        return None if row is None else (row.folder_id, row.file_name, row.public_hash)

    return env.db(_go)


def _file_id_by_unique(env: Env, unique_id: str) -> int:
    async def _go(s: AsyncSession) -> int:
        row = (await s.execute(select(File).where(File.file_unique_id == unique_id))).scalar_one()
        return row.id

    return env.db(_go)


# ─────────────────────────────── move ───────────────────────────────


def test_move_lists_folders_and_root_option(env: Env) -> None:
    seed(env, folders=base_folders(), files=[make_file(1)])
    env.send(callback(OWNER_TG, "move:1"))
    assert buttons(env.calls("editMessageReplyMarkup")[-1]) == [
        ("📂 Kino", "moveto:1:1"),
        ("📂 Musiqa", "moveto:1:2"),
        (t("btn.root"), "moveto:1:0"),
    ]


def test_move_without_folders_alerts(env: Env) -> None:
    seed(env, files=[make_file(1)])
    env.send(callback(OWNER_TG, "move:1"))
    assert env.calls("editMessageReplyMarkup") == []
    assert _alert(env)["text"] == t("move.no_folders")
    assert _alert(env)["show_alert"] is True


def test_move_without_user_alerts_start_first(env: Env) -> None:
    env.send(callback(OWNER_TG, "move:1"))
    assert _alert(env)["text"] == t("toast.start_first")


def test_move_malformed_id_is_dismissed(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "move:abc"))
    assert env.calls("editMessageReplyMarkup") == []
    assert _alert(env).get("text") is None


def test_moveto_sets_folder(env: Env) -> None:
    seed(env, folders=base_folders(), files=[make_file(1, folder_id=1)])
    env.send(callback(OWNER_TG, "moveto:1:2"))
    assert _file_row(env, 1) == (2, "film.mp4", None)
    assert _alert(env)["text"] == t("toast.file_moved")
    assert _alert(env)["show_alert"] is True


def test_moveto_zero_moves_to_root(env: Env) -> None:
    seed(env, folders=base_folders(), files=[make_file(1, folder_id=1)])
    env.send(callback(OWNER_TG, "moveto:1:0"))
    assert _file_row(env, 1) == (None, "film.mp4", None)


def test_moveto_unknown_file_alerts(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "moveto:9:1"))
    assert _alert(env)["text"] == t("toast.file_not_found")


@pytest.mark.parametrize("data", ["moveto:1", "moveto:x:1", "moveto:1:2:3"])
def test_moveto_stale_payload_is_dismissed(env: Env, data: str) -> None:
    seed(env, folders=base_folders(), files=[make_file(1, folder_id=1)])
    env.send(callback(OWNER_TG, data))
    assert _alert(env).get("text") is None
    assert _file_row(env, 1) == (1, "film.mp4", None)


# ─────────────────────────────── file rename (prompt + FSM) ───────────────────────────────


def test_renamefile_prompt_then_name_renames(env: Env) -> None:
    seed(env, files=[make_file(1)])
    env.send(callback(OWNER_TG, "renamefile:1"))
    assert _sent(env) == t("file.rename_prompt", name=md_escape("film.mp4"))
    assert env.state(OWNER_TG) == fm.FileManagerStates.waiting_rename_file.state

    env.send(text(OWNER_TG, "Yangi.mkv"))
    assert _sent(env) == t("file.renamed", name=md_escape("Yangi.mkv"))
    assert env.state(OWNER_TG) is None
    assert _file_row(env, 1) == (None, "Yangi.mkv", None)


def test_renamefile_unknown_file_alerts_without_prompt(env: Env) -> None:
    seed(env)
    env.send(callback(OWNER_TG, "renamefile:999"))
    assert env.calls("sendMessage") == []
    assert _alert(env)["text"] == t("toast.file_not_found")
    assert env.state(OWNER_TG) is None


def test_rename_file_cancel_keeps_name(env: Env) -> None:
    seed(env, files=[make_file(1)])
    env.send(callback(OWNER_TG, "renamefile:1"))
    env.send(text(OWNER_TG, "/cancel"))
    assert _sent(env) == t("rename.cancelled")
    assert _file_row(env, 1) == (None, "film.mp4", None)


def test_rename_file_blank_name_is_rejected(env: Env) -> None:
    seed(env, files=[make_file(1)])
    env.send(callback(OWNER_TG, "renamefile:1"))
    env.send(text(OWNER_TG, "  "))
    assert _sent(env) == t("rename.invalid_name")
    assert env.state(OWNER_TG) is None
    assert _file_row(env, 1) == (None, "film.mp4", None)


def test_rename_file_deleted_meanwhile_reports_not_found(env: Env) -> None:
    seed(env, files=[make_file(1)])
    env.send(callback(OWNER_TG, "renamefile:1"))

    async def _drop(s: AsyncSession) -> None:
        await s.delete(await s.get(File, 1))
        await s.commit()

    env.db(_drop)
    env.send(text(OWNER_TG, "Yangi.mkv"))
    assert _sent(env) == t("file.not_found")


# ─────────────────────────────── file delete with confirmation ───────────────────────────────


def test_delfile_asks_confirmation(env: Env) -> None:
    seed(env, files=[make_file(1)])
    env.send(callback(OWNER_TG, "delfile:1"))
    assert _edited(env) == t("file.delete_confirm", name=md_escape("film.mp4"))
    assert buttons(env.calls("editMessageText")[-1]) == [
        (t("btn.yes_delete"), "confirmdelfile:1"),
        (t("btn.cancel"), "canceldel"),
    ]


def test_delfile_unknown_file_alerts(env: Env) -> None:
    seed(env)
    env.send(callback(OWNER_TG, "delfile:999"))
    assert env.calls("editMessageText") == []
    assert _alert(env)["text"] == t("toast.file_not_found")


def test_confirmdelfile_removes_row_and_storage_message(env: Env) -> None:
    seed(env, files=[make_file(1)])
    env.send(callback(OWNER_TG, "confirmdelfile:1"))
    assert _file_row(env, 1) is None
    assert env.deletes == [7001]
    assert _edited(env) == t("file.deleted", name=md_escape("film.mp4"))
    assert _alert(env)["text"] == t("toast.file_deleted")
    assert _alert(env)["show_alert"] is True


def test_confirmdelfile_unknown_file_alerts_and_deletes_nothing(env: Env) -> None:
    seed(env)
    env.send(callback(OWNER_TG, "confirmdelfile:999"))
    assert env.deletes == []
    assert _alert(env)["text"] == t("toast.file_not_found")


# ─────────────────────────────── share and unshare ───────────────────────────────


def test_sharefile_creates_public_link_for_owner(env: Env) -> None:
    seed(env, files=[make_file(1)])
    env.send(callback(OWNER_TG, "sharefile:1"))
    row = _file_row(env, 1)
    assert row is not None and row[2] is not None and len(row[2]) == 32
    url = f"{fm.settings.web_base_url}/api/stream/s/{row[2]}"
    assert _sent(env) == t("share.generated", url=url)
    assert buttons(env.calls("sendMessage")[-1]) == [(t("btn.unshare"), "unsharefile:1")]
    assert _alert(env)["text"] == t("toast.share_created")


def test_sharefile_by_other_user_is_refused(env: Env) -> None:
    seed(env, files=[make_file(1)])
    env.send(callback(OTHER_TG, "sharefile:1"))
    assert _file_row(env, 1) == (None, "film.mp4", None)
    assert _alert(env)["text"] == t("toast.file_not_found")


def test_sharefile_without_user_alerts_start_first(env: Env) -> None:
    env.send(callback(OWNER_TG, "sharefile:1"))
    assert _alert(env)["text"] == t("toast.start_first")


def test_unshare_clears_hash_for_owner(env: Env) -> None:
    seed(env, files=[make_file(1, public_hash="a" * 32)])
    env.send(callback(OWNER_TG, "unsharefile:1"))
    assert _file_row(env, 1) == (None, "film.mp4", None)
    assert _sent(env) == t("share.revoked")
    assert buttons(env.calls("sendMessage")[-1]) == [(t("btn.share"), "sharefile:1")]
    assert _alert(env)["text"] == t("toast.share_revoked")


def test_unshare_by_other_user_is_refused(env: Env) -> None:
    seed(env, files=[make_file(1, public_hash="a" * 32)])
    env.send(callback(OTHER_TG, "unsharefile:1"))
    assert _file_row(env, 1) == (None, "film.mp4", "a" * 32)
    assert _alert(env)["text"] == t("toast.file_not_found")


# ─────────────────────────────── upload (photo rejection, documents, videos) ───────────────────────────────


def test_photo_upload_is_rejected(env: Env) -> None:
    env.send(media(OWNER_TG, "photo", [{"file_id": "p", "file_unique_id": "pu", "width": 1, "height": 1}]))
    assert _sent(env) == t("upload.photo_unsupported")
    assert env.forwards == []


def test_document_upload_stores_file_and_offers_actions(env: Env) -> None:
    payload = {"file_id": "doc-fid", "file_unique_id": "doc-uid", "file_name": "notes.pdf", "file_size": 1500}
    update = media(OWNER_TG, "document", payload)
    env.send(update)
    assert env.forwards == [(OWNER_TG, update["message"]["message_id"])]
    assert _sent(env) == t("upload.processing")

    fid = _file_id_by_unique(env, "doc-uid")
    expected = (
        t(
            "upload.saved",
            emoji="📄",
            name=md_escape("notes.pdf"),
            id=fid,
            size=format_size(1500),
            type=fm._type_label("document"),
        )
        + t("upload.folder_root")
        + t("upload.manage_hint", id=fid)
    )
    assert _edited(env) == expected
    assert buttons(env.calls("editMessageText")[-1]) == [
        (t("btn.rename"), f"renamefile:{fid}"),
        (t("btn.move"), f"move:{fid}"),
        (t("btn.delete"), f"delfile:{fid}"),
        (t("btn.share"), f"sharefile:{fid}"),
    ]
    assert _file_row(env, fid) == (None, "notes.pdf", None)


def test_video_without_name_uses_type_and_message_id_with_duration(env: Env) -> None:
    payload = {
        "file_id": "v-fid",
        "file_unique_id": "v-uid",
        "file_size": 4096,
        "duration": 65,
        "width": 640,
        "height": 360,
    }
    update = media(OWNER_TG, "video", payload)
    env.send(update)
    fid = _file_id_by_unique(env, "v-uid")
    name = sanitize_filename(f"video_{update['message']['message_id']}")
    row = _file_row(env, fid)
    assert row is not None and row[1] == name
    assert "🎬" in _edited(env)
    assert t("common.duration_line", duration=format_duration(65)) in _edited(env)


def test_upload_failure_reports_error_and_stores_nothing(env: Env) -> None:
    env.forward_error = RuntimeError("boom")
    env.send(
        media(OWNER_TG, "document", {"file_id": "x", "file_unique_id": "xu", "file_name": "a.pdf", "file_size": 1})
    )
    assert _edited(env) == t("upload.failed", error=md_escape("boom"))

    async def _count(s: AsyncSession) -> int:
        return len((await s.execute(select(File))).scalars().all())

    assert env.db(_count) == 0


# ─────────────────────────────── /file and the private-chat filter ───────────────────────────────


def test_file_command_usage_and_invalid_id(env: Env) -> None:
    seed(env)
    env.send(text(OWNER_TG, "/file"))
    assert _sent(env) == t("file.usage")
    env.send(text(OWNER_TG, "/file abc"))
    assert _sent(env) == t("file.invalid_id")


def test_file_command_without_user_asks_to_start(env: Env) -> None:
    env.send(text(OWNER_TG, "/file 1"))
    assert _sent(env) == t("common.start_first")


def test_file_command_hides_other_users_files(env: Env) -> None:
    seed(env, files=[make_file(1)])
    env.send(text(OTHER_TG, "/file 1"))
    assert _sent(env) == t("file.not_found_access")


def test_file_command_shows_detail_with_share_button(env: Env) -> None:
    seed(env, folders=base_folders(), files=[make_file(1, folder_id=1)])
    env.send(text(OWNER_TG, "/file 1"))
    expected = t(
        "file.detail",
        emoji="🎬",
        name=md_escape("film.mp4"),
        size=format_size(2048),
        type=fm._type_label("video"),
    )
    assert _sent(env) == expected
    assert buttons(env.calls("sendMessage")[-1]) == [
        (t("btn.rename"), "renamefile:1"),
        (t("btn.move"), "move:1"),
        (t("btn.delete"), "delfile:1"),
        (t("btn.share"), "sharefile:1"),
    ]


def test_file_command_shows_public_link_and_unshare_button(env: Env) -> None:
    seed(env, files=[make_file(1, public_hash="b" * 32)])
    env.send(text(OWNER_TG, "/file 1"))
    url = f"{fm.settings.web_base_url}/api/stream/s/{'b' * 32}"
    assert _sent(env).endswith(t("file.public_link", url=url))
    assert buttons(env.calls("sendMessage")[-1])[3] == (t("btn.unshare"), "unsharefile:1")


def test_group_message_is_not_routed(env: Env) -> None:
    seed(env, folders=base_folders())
    update = text(OWNER_TG, "/folders")
    update["message"]["chat"]["type"] = "group"
    update["message"]["chat"]["title"] = "g"
    env.send(update)
    assert env.session.calls == []
