"""Platform test path setup — makes both `app` (platform) and `core` (repo root) importable.

Sprint 1.9 integration: platform code references `core`, so tests must resolve both packages.
"""

import os
import sys

_HERE = os.path.dirname(__file__)  # platform/backend/tests
_BACKEND = os.path.dirname(_HERE)  # platform/backend
_ROOT = os.path.dirname(os.path.dirname(_BACKEND))  # repo root (has core/)

for _p in (_BACKEND, _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from hypothesis import HealthCheck, settings

settings.register_profile(
    "ci", max_examples=50, deadline=None, derandomize=True, suppress_health_check=[HealthCheck.too_slow]
)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))
