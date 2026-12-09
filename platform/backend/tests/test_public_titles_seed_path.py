"""The seed file must be found from the moved module's location, in the repo and in the container image.

The moved module sits three folders deeper than before (app/modules/access_entitlement/infrastructure), so the
relative candidates had to change. A wrong candidate made `find_seed_path()` return None and the seed load silently
empty; these tests make that failure loud.
"""

from pathlib import Path

from app.modules.access_entitlement.infrastructure import public_titles


def test_the_repo_seed_file_is_found_and_loads_entries() -> None:
    seed = public_titles.find_seed_path()
    assert seed is not None
    assert seed == Path(__file__).resolve().parents[1] / "data" / "public_titles.json"
    assert public_titles.load_seed_entries(seed)


def test_the_image_layout_points_at_app_data_without_an_index_error() -> None:
    here = Path("/app/app/modules/access_entitlement/infrastructure/public_titles.py")
    candidates = public_titles._seed_candidates(here)
    assert candidates[0] == Path("/app/data/public_titles.json")
    assert candidates  # shallow locations return an empty list, never an IndexError
    assert public_titles._seed_candidates(Path("/x/y.py")) == []
