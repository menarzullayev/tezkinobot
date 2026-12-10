"""Web and mini-app entry links for a bot user: the access token and the authenticated URL.

Moved verbatim from app/bot_common.py (0007 item 2).
"""

from urllib.parse import quote

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.infrastructure.database import async_session
from app.modules.identity_auth.infrastructure.auth_session import get_auth_version
from app.modules.identity_auth.infrastructure.tokens import create_access_token

settings = get_settings()


async def mint_web_login_token(db: AsyncSession, telegram_id: int) -> str:
    """Mint a web/mini-app access token carrying telegram_id's CURRENT auth_version (SEC2).

    Without the version claim, ``get_current_user`` treats the token as ``ver=0`` and rejects it after any
    logout-all. Passing the live version lets bot-minted links behave like every other session token.
    """
    version = await get_auth_version(db, telegram_id)
    return create_access_token(telegram_id, version=version)


async def build_web_auth_url(telegram_id: int) -> str:
    """Mint a token and build the authenticated web/mini-app entry URL (``/auth?token=...``)."""
    async with async_session() as db:
        token = await mint_web_login_token(db, telegram_id)
    encoded_token = quote(token, safe="")
    return f"{settings.web_base_url}/auth?token={encoded_token}"
