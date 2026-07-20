"""core ORM modellari — trimmed barrel (FAQAT IN klasslar; ADR-003).

Bu barrel import qilinganda core.metadata aynan 9 IN jadval bilan to'ladi (metadata gate testi).
"""

from core.db.models.base import AuditMixin, Base
from core.db.models.codes import CodePlatform, ContentCode
from core.db.models.enums import MediaContentType, MovieFileType
from core.db.models.library import Favorite, ResumePosition
from core.db.models.media import Cartoon, Episode, MediaContent, MediaFile, Movie, Series
from core.db.models.user import User

__all__ = [
    "Base",
    "AuditMixin",
    "MediaContentType",
    "MovieFileType",
    "CodePlatform",
    "ContentCode",
    "User",
    "MediaContent",
    "Movie",
    "Series",
    "Cartoon",
    "MediaFile",
    "Episode",
    "Favorite",
    "ResumePosition",
]
