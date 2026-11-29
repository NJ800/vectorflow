import os
from pathlib import Path
from sqlalchemy import create_engine
from dotenv import load_dotenv

ENV_PATH = Path(__file__).parent.parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)

_engine = None  # module-level singleton -- created once, reused by every caller

def get_engine():
    global _engine
    if _engine is not None:
        return _engine

    # Hosted deploys (Render + Neon) hand over a single connection string;
    # local dev keeps using the POSTGRES_* parts from .env.
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        if database_url.startswith("postgres://"):
            database_url = "postgresql://" + database_url[len("postgres://"):]
        if database_url.startswith("postgresql://"):
            database_url = "postgresql+psycopg2://" + database_url[len("postgresql://"):]
        _engine = create_engine(
            database_url,
            pool_size=int(os.getenv("DB_POOL_SIZE", "3")),
            max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "2")),
            pool_pre_ping=True,
        )
        return _engine

    user = os.getenv("POSTGRES_USER")
    password = os.getenv("POSTGRES_PASSWORD")
    host = os.getenv("POSTGRES_HOST")
    port = os.getenv("POSTGRES_PORT")
    db = os.getenv("POSTGRES_DB")

    missing = [name for name, val in [
        ("POSTGRES_USER", user), ("POSTGRES_PASSWORD", password),
        ("POSTGRES_HOST", host), ("POSTGRES_PORT", port), ("POSTGRES_DB", db)
    ] if not val]

    if missing:
        raise RuntimeError(
            f"Missing env vars: {missing}. "
            f"Check that .env exists at {ENV_PATH} and is filled in correctly."
        )

    conn_str = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"
    _engine = create_engine(conn_str, pool_size=10, max_overflow=20, pool_pre_ping=True)
    return _engine