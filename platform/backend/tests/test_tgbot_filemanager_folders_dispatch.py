"""File manager folder flows through a real Dispatcher (0007 storage, slice 1 of the filemanager characterization).

Covers folder listing and create (/folders, /newfolder, create_folder prompt and FSM name entry with /cancel),
open (folder:<id>), rename (renamefolder prompt and FSM), and delete with confirmation (/deletefolder, delfolder,
confirmdelfolder, canceldel). Expected values are the current behaviour, characterization only.
"""

from collections.abc import Iterator

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import File, Folder
from app.shared.formatting import format_size
from app.modules.storage.presentation import filemanager as fm
from app.presentation.bot.markup import md_escape
from app.presentation.bot.i18n import t
from filemanager_dispatch_harness import (
    OWNER_TG,
    Env,
    base_folders,
    buttons,
    callback,
    make_env,
    make_file,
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


def _folder_rows(env: Env) -> list[tuple[int, str, int | None]]:
    async def _go(s: AsyncSession) -> list[tuple[int, str, int | None]]:
        rows = (await s.execute(select(Folder).order_by(Folder.id))).scalars().all()
        return [(f.id, f.name, f.parent_id) for f in rows]

    return env.db(_go)


def _file_rows(env: Env) -> list[tuple[int, int | None]]:
    async def _go(s: AsyncSession) -> list[tuple[int, int | None]]:
        rows = (await s.execute(select(File).order_by(File.id))).scalars().all()
        return [(f.id, f.folder_id) for f in rows]

    return env.db(_go)


# ─────────────────────────────── /folders and back_folders ───────────────────────────────


def test_folders_without_user_asks_to_start(env: Env) -> None:
    env.send(text(OWNER_TG, "/folders"))
    assert _sent(env) == t("common.start_first")


def test_folders_lists_root_folders_by_name_with_open_buttons(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(text(OWNER_TG, "/folders"))
    assert _sent(env) == t("folders.header")
    assert buttons(env.calls("sendMessage")[-1]) == [
        ("📂 Kino", "folder:1"),
        ("📂 Musiqa", "folder:2"),
        (t("btn.create_folder"), "create_folder"),
    ]


def test_folders_empty_offers_create_only(env: Env) -> None:
    seed(env)
    env.send(text(OWNER_TG, "/folders"))
    assert _sent(env) == t("folders.empty")
    assert buttons(env.calls("sendMessage")[-1]) == [(t("btn.create_folder"), "create_folder")]


def test_back_folders_callback_edits_into_root_list(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "back_folders"))
    assert _edited(env) == t("folders.header")
    assert buttons(env.calls("editMessageText")[-1])[0] == ("📂 Kino", "folder:1")
    assert env.calls("answerCallbackQuery")[-1].get("text") is None


def test_back_folders_unknown_user_alerts(env: Env) -> None:
    env.send(callback(OWNER_TG, "back_folders"))
    params = env.calls("answerCallbackQuery")[-1]
    assert params["text"] == t("toast.start_first")
    assert params["show_alert"] is True


# ─────────────────────────────── /newfolder and create_folder prompt ───────────────────────────────


def test_newfolder_without_name_shows_usage(env: Env) -> None:
    seed(env)
    env.send(text(OWNER_TG, "/newfolder"))
    assert _sent(env) == t("newfolder.usage")


def test_newfolder_without_user_asks_to_start(env: Env) -> None:
    env.send(text(OWNER_TG, "/newfolder Yangi"))
    assert _sent(env) == t("common.start_first")


def test_newfolder_creates_root_folder(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(text(OWNER_TG, "/newfolder Yangi"))
    assert _sent(env) == t("folder.created", name=md_escape("Yangi"))
    assert _folder_rows(env)[-1] == (3, "Yangi", None)


def test_newfolder_existing_root_name_is_refused(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(text(OWNER_TG, "/newfolder Kino"))
    assert _sent(env) == t("folder.exists", name=md_escape("Kino"))
    assert len(_folder_rows(env)) == 2


def test_create_folder_button_prompts_then_name_creates_folder(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "create_folder"))
    assert _sent(env) == t("folder.create_prompt")
    assert env.state(OWNER_TG) == fm.FileManagerStates.waiting_new_folder_name.state
    assert env.calls("answerCallbackQuery")[-1].get("text") is None

    env.send(text(OWNER_TG, "Arxiv"))
    assert _sent(env) == t("folder.created", name=md_escape("Arxiv"))
    assert env.state(OWNER_TG) is None
    assert _folder_rows(env)[-1] == (3, "Arxiv", None)


def test_create_folder_prompt_cancel_creates_nothing(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "create_folder"))
    env.send(text(OWNER_TG, "/cancel"))
    assert _sent(env) == t("folder.create_cancelled")
    assert env.state(OWNER_TG) is None
    assert len(_folder_rows(env)) == 2


def test_create_folder_blank_name_is_rejected_and_state_cleared(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "create_folder"))
    env.send(text(OWNER_TG, "   "))
    assert _sent(env) == t("folder.invalid_name")
    assert env.state(OWNER_TG) is None
    assert len(_folder_rows(env)) == 2


def test_create_folder_prompt_duplicate_name_is_refused(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "create_folder"))
    env.send(text(OWNER_TG, "Musiqa"))
    assert _sent(env) == t("folder.exists", name=md_escape("Musiqa"))
    assert len(_folder_rows(env)) == 2


# ─────────────────────────────── folder:<id> open ───────────────────────────────


def test_open_folder_lists_files_with_manage_buttons(env: Env) -> None:
    seed(env, folders=base_folders(), files=[make_file(1, folder_id=1)])
    env.send(callback(OWNER_TG, "folder:1"))
    expected = (
        t("folder.open_header", name=md_escape("Kino"))
        + f"🎬 `1` | {md_escape('film.mp4')}\n   └ {format_size(2048)}\n\n"
        + t("files.manage_hint")
    )
    assert _edited(env) == expected
    assert buttons(env.calls("editMessageText")[-1]) == [
        (t("btn.rename"), "renamefolder:1"),
        (t("btn.delete"), "delfolder:1"),
        (t("btn.back_folders"), "back_folders"),
    ]


def test_open_empty_folder_says_so(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "folder:2"))
    assert _edited(env) == t("folder.open_header", name=md_escape("Musiqa")) + t("folder.open_empty")


def test_open_folder_malformed_id_is_dismissed_without_edit(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "folder:abc"))
    assert env.calls("editMessageText") == []
    assert env.calls("answerCallbackQuery")[-1].get("text") is None


def test_open_missing_folder_alerts(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "folder:999"))
    params = env.calls("answerCallbackQuery")[-1]
    assert params["text"] == t("toast.folder_not_found")
    assert params["show_alert"] is True


# ─────────────────────────────── rename folder (callback prompt + FSM) ───────────────────────────────


def test_renamefolder_prompt_then_name_renames(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "renamefolder:1"))
    assert _sent(env) == t("folder.rename_prompt", name=md_escape("Kino"))
    assert env.state(OWNER_TG) == fm.FileManagerStates.waiting_rename_folder.state

    env.send(text(OWNER_TG, "Filmlar"))
    assert _sent(env) == t("folder.renamed", name=md_escape("Filmlar"))
    assert env.state(OWNER_TG) is None
    assert _folder_rows(env)[0] == (1, "Filmlar", None)


def test_renamefolder_unknown_folder_alerts_without_prompt(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "renamefolder:999"))
    assert env.calls("sendMessage") == []
    assert env.calls("answerCallbackQuery")[-1]["text"] == t("toast.folder_not_found")
    assert env.state(OWNER_TG) is None


def test_renamefolder_malformed_id_is_dismissed(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "renamefolder:abc"))
    assert env.calls("sendMessage") == []
    assert env.calls("answerCallbackQuery")[-1].get("text") is None
    assert env.state(OWNER_TG) is None


def test_rename_folder_cancel_keeps_name(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "renamefolder:1"))
    env.send(text(OWNER_TG, "/cancel"))
    assert _sent(env) == t("rename.cancelled")
    assert _folder_rows(env)[0] == (1, "Kino", None)
    assert env.state(OWNER_TG) is None


def test_rename_folder_deleted_meanwhile_reports_not_found(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "renamefolder:2"))

    async def _drop(s: AsyncSession) -> None:
        await s.delete(await s.get(Folder, 2))
        await s.commit()

    env.db(_drop)
    env.send(text(OWNER_TG, "Yangi"))
    assert _sent(env) == t("folder.not_found")


# ─────────────────────────────── delete folder with confirmation ───────────────────────────────


def test_deletefolder_without_name_shows_usage(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(text(OWNER_TG, "/deletefolder"))
    assert _sent(env) == t("deletefolder.usage")


def test_deletefolder_unknown_name_reports_not_found(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(text(OWNER_TG, "/deletefolder Yoq"))
    assert _sent(env) == t("folder.not_found_named", name=md_escape("Yoq"))


def test_deletefolder_known_name_asks_confirmation(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(text(OWNER_TG, "/deletefolder Kino"))
    assert _sent(env) == t("folder.delete_confirm", name=md_escape("Kino"))
    assert buttons(env.calls("sendMessage")[-1]) == [
        (t("btn.yes_delete"), "confirmdelfolder:1"),
        (t("btn.cancel"), "canceldel"),
    ]
    assert len(_folder_rows(env)) == 2


def test_delfolder_callback_counts_files_in_confirmation(env: Env) -> None:
    seed(env, folders=base_folders(), files=[make_file(1, folder_id=1), make_file(2, folder_id=1)])
    env.send(callback(OWNER_TG, "delfolder:1"))
    assert _edited(env) == (
        t("folder.delete_confirm_base", name=md_escape("Kino")) + t("folder.delete_confirm_count", count=2)
    )
    assert buttons(env.calls("editMessageText")[-1]) == [
        (t("btn.yes_delete"), "confirmdelfolder:1"),
        (t("btn.cancel"), "back_folders"),
    ]


def test_delfolder_callback_without_files_has_no_count_line(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "delfolder:2"))
    assert _edited(env) == t("folder.delete_confirm_base", name=md_escape("Musiqa"))


def test_confirm_delete_folder_moves_files_to_root_and_removes_folder(env: Env) -> None:
    seed(env, folders=base_folders(), files=[make_file(1, folder_id=1), make_file(2, folder_id=2)])
    env.send(callback(OWNER_TG, "confirmdelfolder:1"))
    assert _edited(env) == t("folder.deleted", name=md_escape("Kino"))
    params = env.calls("answerCallbackQuery")[-1]
    assert params["text"] == t("toast.folder_deleted")
    assert params["show_alert"] is True
    assert _folder_rows(env) == [(2, "Musiqa", None)]
    assert _file_rows(env) == [(1, None), (2, 2)]


def test_confirm_delete_missing_folder_alerts(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "confirmdelfolder:999"))
    assert env.calls("editMessageText") == []
    assert env.calls("answerCallbackQuery")[-1]["text"] == t("toast.folder_not_found")
    assert len(_folder_rows(env)) == 2


def test_cancel_delete_callback_edits_to_cancel_text(env: Env) -> None:
    seed(env, folders=base_folders())
    env.send(callback(OWNER_TG, "canceldel"))
    assert _edited(env) == t("cancel.deletion")
    assert len(_folder_rows(env)) == 2
