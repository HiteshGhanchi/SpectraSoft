import pytest


@pytest.fixture(scope="session", autouse=True)
def _app_database():
    """Create the app database schema so tests that build MainWindow work on a fresh clone."""
    from core.persistence.database import init_db

    init_db()


@pytest.fixture(autouse=True)
def _own_burn_counters(monkeypatch):
    """Burns made by a test must not add to the counters of the real database."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from core.maintenance import emission_counter
    from core.maintenance.models import BurnCounter

    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    BurnCounter.__table__.create(engine)
    monkeypatch.setattr(emission_counter, "session_factory", sessionmaker(bind=engine))
    yield
    engine.dispose()
