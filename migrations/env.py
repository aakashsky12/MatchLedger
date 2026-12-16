from alembic import context
from sqlalchemy import inspect, text
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile


def backup_legacy(db):
    path = db.engine.url.database
    if not path or path == ":memory:":
        return
    tables = inspect(db)
    if not tables.has_table("batches") or tables.has_table("alembic_version"):
        return
    with tempfile.NamedTemporaryFile(
        dir=Path(path).parent, prefix="pre-phase2-", suffix=".sqlite3", delete=False
    ) as f:
        backup = Path(f.name)
    try:
        with closing(sqlite3.connect(backup)) as target:
            db.connection.driver_connection.backup(target)
            if target.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("SQLite backup verification failed")
    except Exception:
        backup.unlink(missing_ok=True)
        raise


def run(db):
    if db.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(81603021)"))
    else:
        backup_legacy(db)
        db.exec_driver_sql("BEGIN IMMEDIATE")
    context.configure(connection=db)
    with context.begin_transaction():
        context.run_migrations()


db = context.config.attributes.get("connection")
if db is None:
    from main import engine

    with engine.begin() as db:
        run(db)
else:
    run(db)
