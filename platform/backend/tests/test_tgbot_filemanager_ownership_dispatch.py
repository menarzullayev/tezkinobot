"""The file manager acts only on files and folders of the sender (dispatcher-level checks).

User B (telegram 200) sends the callbacks and FSM texts of the file manager with ids that belong to user A
(telegram 100). Each one must answer the same "not found" text as for an unknown id, change nothing, and send
nothing about A's data. The owner's own actions are covered by the folder and file test modules.
"""

from collections.abc import Iterator

import pytest
from aiogram.fsm.storage.base import StorageKey
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import File, Folder
from app.presentation.bot.i18n import t
from filemanager_dispatch_harness import (
    OTHER_TG,
    Env,
    base_folders,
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


def _arm(env: Env, uid: int, state: str, data: dict[str, int]) -> None:
    """Put a user in an FSM prompt state, as the callback that opens the prompt would have done."""
    key = StorageKey(bot_id=env.bot.id, chat_id=uid, user_id=uid)
    env.run(env.dp.storage.set_state(key, state))
    env.run(env.dp.storage.set_data(key, data))


def _snapshot(env: Env) -> tuple[list[tuple[int, str, int | None]], list[tuple[int, str, int | None]]]:
    async def _go(s: AsyncSession) -> tuple[list[tuple[int, str, int | None]], list[tuple[int, str, int | None]]]:
        folders = (await s.execute(select(Folder).order_by(Folder.id))).scalars().all()
        files = (await s.execute(select(File).order_by(File.id))).scalars().all()
        return (
            [(f.id, f.name, f.parent_id) for f in folders],
            [(f.id, f.file_name, f.folder_id) for f in files],
        )

    return env.db(_go)


def _seed_two_owners(env: Env) -> None:
    # A (user 1) owns folders 1, 2 and file 1 in folder 1. B (user 2) owns file 2 at the root.
    seed(env, folders=base_folders(), files=[make_file(1, folder_id=1), make_file(2, user_id=2)])


def _alert_texts(env: Env) -> list[str]:
    return [c["text"] for c in env.calls("answerCallbackQuery") if "text" in c]


def _assert_refused(env: Env, before: object, not_found: str) -> None:
    """Callbacks answer with an alert only: nothing is edited, sent or deleted, and A's data stay as they were."""
    assert env.calls("sendMessage") == []
    assert env.calls("editMessageText") == []
    assert env.calls("editMessageReplyMarkup") == []
    assert env.calls("deleteMessage") == []
    assert _alert_texts(env)[-1] == not_found
    assert env.deletes == []
    assert _snapshot(env) == before


def _assert_text_refused(env: Env, before: object, not_found: str) -> None:
    """Prompt texts answer with the not-found text as a plain message; nothing else changes."""
    assert [c["text"] for c in env.calls("sendMessage")] == [not_found]
    assert env.calls("editMessageText") == []
    assert env.deletes == []
    assert _snapshot(env) == before


# ─────────────────────────────── callbacks on another user's file ───────────────────────────────


def test_b_opens_a_folder_by_id_gets_not_found(env: Env) -> None:
    _seed_two_owners(env)
    before = _snapshot(env)
    env.send(callback(OTHER_TG, "folder:1"))
    assert env.calls("editMessageText") == []
    assert _alert_texts(env)[-1] == t("toast.folder_not_found")
    assert _snapshot(env) == before


def test_b_renames_a_file_prompt_gets_not_found(env: Env) -> None:
    _seed_two_owners(env)
    before = _snapshot(env)
    env.send(callback(OTHER_TG, "renamefile:1"))
    _assert_refused(env, before, t("toast.file_not_found"))
    assert env.state(OTHER_TG) is None


def test_b_renamed_text_for_a_file_is_refused(env: Env) -> None:
    _seed_two_owners(env)
    before = _snapshot(env)
    _arm(env, OTHER_TG, "FileManagerStates:waiting_rename_file", {"file_id": 1})
    env.send(text(OTHER_TG, "Hacked.mkv"))
    _assert_text_refused(env, before, t("file.not_found"))


def test_b_renames_a_folder_prompt_gets_not_found(env: Env) -> None:
    _seed_two_owners(env)
    before = _snapshot(env)
    env.send(callback(OTHER_TG, "renamefolder:1"))
    assert env.calls("sendMessage") == []
    assert _alert_texts(env)[-1] == t("toast.folder_not_found")
    assert _snapshot(env) == before


def test_b_renamed_text_for_a_folder_is_refused(env: Env) -> None:
    _seed_two_owners(env)
    before = _snapshot(env)
    _arm(env, OTHER_TG, "FileManagerStates:waiting_rename_folder", {"folder_id": 1})
    env.send(text(OTHER_TG, "Hacked"))
    _assert_text_refused(env, before, t("folder.not_found"))


def test_b_deletes_a_file_prompt_gets_not_found(env: Env) -> None:
    _seed_two_owners(env)
    before = _snapshot(env)
    env.send(callback(OTHER_TG, "delfile:1"))
    _assert_refused(env, before, t("toast.file_not_found"))


def test_b_confirms_deletion_of_a_file_gets_not_found(env: Env) -> None:
    _seed_two_owners(env)
    before = _snapshot(env)
    env.send(callback(OTHER_TG, "confirmdelfile:1"))
    _assert_refused(env, before, t("toast.file_not_found"))


def test_b_deletes_a_folder_prompt_gets_not_found(env: Env) -> None:
    _seed_two_owners(env)
    before = _snapshot(env)
    env.send(callback(OTHER_TG, "delfolder:1"))
    assert env.calls("editMessageText") == []
    assert _alert_texts(env)[-1] == t("toast.folder_not_found")
    assert _snapshot(env) == before


def test_b_confirms_deletion_of_a_folder_gets_not_found(env: Env) -> None:
    _seed_two_owners(env)
    before = _snapshot(env)
    env.send(callback(OTHER_TG, "confirmdelfolder:1"))
    assert env.calls("editMessageText") == []
    assert _alert_texts(env)[-1] == t("toast.folder_not_found")
    assert _snapshot(env) == before


def test_b_moves_a_file_gets_not_found(env: Env) -> None:
    _seed_two_owners(env)
    before = _snapshot(env)
    env.send(callback(OTHER_TG, "moveto:1:2"))
    assert _alert_texts(env)[-1] == t("toast.file_not_found")
    assert _snapshot(env) == before


def test_b_moves_own_file_into_a_folder_of_a_gets_not_found(env: Env) -> None:
    # The file is B's, the target folder is A's: the target must be refused, the file stays where it is.
    _seed_two_owners(env)
    before = _snapshot(env)
    env.send(callback(OTHER_TG, "moveto:2:1"))
    assert _alert_texts(env)[-1] == t("toast.folder_not_found")
    assert _snapshot(env) == before


def test_b_moves_own_file_to_root_still_works(env: Env) -> None:
    _seed_two_owners(env)
    env.send(callback(OTHER_TG, "moveto:2:0"))
    assert _alert_texts(env)[-1] == t("toast.file_moved")
    assert env.calls("answerCallbackQuery")[-1]["show_alert"] is True


def test_b_moves_own_file_into_own_folder_still_works(env: Env) -> None:
    _seed_two_owners(env)
    seed_extra = Folder(id=3, user_id=2, name="Bnikki")

    async def _add(s: AsyncSession) -> None:
        s.add(seed_extra)
        await s.commit()

    env.db(_add)
    env.send(callback(OTHER_TG, "moveto:2:3"))
    assert _alert_texts(env)[-1] == t("toast.file_moved")
