from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from .config import settings

_engine: Engine | None = None

def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_engine(settings.mssql_url, future=True)
        # quick connectivity check
        with _engine.connect() as c:
            c.execute(text("SELECT 1"))
    return _engine

def dispose_engine():
    global _engine
    if _engine is not None:
        _engine.dispose()
        _engine = None
