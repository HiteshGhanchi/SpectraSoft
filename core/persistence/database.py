"""
SpectraSoft — Database Configuration
"""

import os
import sys
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase


def _is_writable_folder(folder: str) -> bool:
    try:
        probe = os.path.join(folder, ".spectrasoft-write-test")
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def get_db_path() -> str:
    """
    Returns the path to data.db.

    - Packaged .exe: next to the .exe, so the whole folder can be copied to
      another laptop. If that folder cannot be written to (for example Program
      Files), it falls back to %LOCALAPPDATA%\SpectraSoft.
    - Script during development: in the project root.
    """
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)
        if not _is_writable_folder(base_dir):
            base_dir = os.path.join(
                os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "SpectraSoft"
            )
            os.makedirs(base_dir, exist_ok=True)
    else:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    return os.path.join(base_dir, "data.db")


DB_PATH = get_db_path()
DATABASE_URL = f"sqlite:///{DB_PATH}"

# print(f"[DB DEBUG] DATABASE_URL = {DATABASE_URL}", flush=True)


engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False
)


class Base(DeclarativeBase):
    pass


def init_db():
    """
    Creates all tables if they do not exist yet.

    Called once at application startup.
    Safe to call multiple times.
    It does not overwrite configured data. Empty tables or blank placeholder
    rows are initialized from the bundled import_data reference files.
    """
    # print("[DB DEBUG] init_db() started.", flush=True)

    from core.persistence import models  # imported here to register tables
    from core.maintenance import models as maintenance_models  # register maintenance journal

    # print("[DB DEBUG] Models imported successfully.", flush=True)
    # print("[DB DEBUG] Creating tables if not exists...", flush=True)

    Base.metadata.create_all(bind=engine)

    from core.persistence.reference_data import seed_reference_data
    from core.persistence.working_curve_repository import migrate_working_curve_json
    from core.persistence.matrix_correction_repository import migrate_matrix_json

    # The emission-unit setting was removed: the manual has no such setting,
    # and ATT adjustment now uses each group's own Page 1 integration time.
    # Drop its table from older databases so backups stay schema-compatible.
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE IF EXISTS instrument_configuration")

    session = SessionLocal()
    try:
        seed_reference_data(session)
        migrate_working_curve_json(session)
        migrate_matrix_json(session)
    finally:
        session.close()

    # print("[DB DEBUG] init_db() completed. Tables are ready.", flush=True)


def get_session():
    """
    Returns a new database session.

    Always close it when done:
        session = get_session()
        try:
            ...
        finally:
            session.close()
    """
    # print("[DB DEBUG] New database session created.", flush=True)
    return SessionLocal()
