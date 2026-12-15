import pytest


@pytest.fixture(scope="session", autouse=True)
def _app_database():
    """Create the app database schema so tests that build MainWindow work on a fresh clone."""
    from core.persistence.database import init_db

    init_db()
