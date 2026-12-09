"""PatchedClient overrides keep pyrogram's parameter names.

pyrogram (and the pyrotgfork fork) calls ``invoke(..., timeout=...)`` by keyword, so renaming an override parameter
breaks those calls with a TypeError that neither mypy nor the unit tests catch (the library is untyped).
"""

import inspect
from collections.abc import Callable

from pyrogram.client import Client as PyroClient

from app.infrastructure.patch import PatchedClient


def _names(fn: Callable[..., object]) -> list[str]:
    return [p for p in inspect.signature(fn).parameters if p != "self"]


def test_invoke_parameters_match_pyrogram() -> None:
    assert _names(PatchedClient.invoke) == _names(PyroClient.invoke)


def test_start_parameters_match_pyrogram() -> None:
    assert _names(PatchedClient.start) == _names(PyroClient.start)


def test_stop_forwards_positional_arguments_only() -> None:
    # PatchedClient.stop(*args) forwards nothing to pyrogram's stop(block=...); the signature is kept permissive.
    params = inspect.signature(PatchedClient.stop).parameters
    assert [p.kind for p in params.values() if p.name != "self"] == [inspect.Parameter.VAR_POSITIONAL]
