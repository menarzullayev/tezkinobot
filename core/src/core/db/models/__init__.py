"""core ORM modellari — trimmed barrel (FAQAT IN klasslar; ADR-003).

Bu barrel import qilinganda core.metadata aynan IN jadval bilan to'ladi (metadata gate testi).
"""

from core.db.models.base import AuditMixin, Base
from core.db.models.codes import CodePlatform, ContentCode
from core.db.models.engagement import CommentReport, ContentComment, ContentVote
from core.db.models.enums import MediaContentType, MovieFileType
from core.db.models.library import Favorite, ResumePosition
from core.db.models.media import Cartoon, Episode, MediaContent, MediaFile, Movie, Series
from core.db.models.profile import ViewerProfile
from core.db.models.user import User

__all__ = [
    "AuditMixin",
    "Base",
    "Cartoon",
    "CodePlatform",
    "CommentReport",
    "ContentCode",
    "ContentComment",
    "ContentVote",
    "Episode",
    "Favorite",
    "MediaContent",
    "MediaContentType",
    "MediaFile",
    "Movie",
    "MovieFileType",
    "ResumePosition",
    "Series",
    "User",
    "ViewerProfile",
]
