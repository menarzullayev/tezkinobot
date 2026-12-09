"""The seed-file candidates must resolve to the backend and platform folders from the moved module's location.

The same code runs from the repo checkout and from the container image (/app/app/...), so the expected folders are
derived from the imported `app` package, not hard-coded.
"""

from pathlib import Path

import app
from app.modules.access_entitlement.infrastructure import public_titles


def test_seed_candidates_point_at_the_backend_and_platform_data_folders() -> None:
    backend = Path(app.__file__).resolve().parent.parent
    candidates = public_titles._seed_candidates()
    assert candidates[0] == backend / "data" / "public_titles.json"
    assert candidates[-1] == backend.parent / "data" / "public_titles.json"
