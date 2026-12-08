from src.main import app as old_entry_point
from vegetable_store.main import app


def test_old_entry_point_uses_the_same_app() -> None:
    assert old_entry_point is app
