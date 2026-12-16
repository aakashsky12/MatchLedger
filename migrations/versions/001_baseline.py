from alembic import op
from sqlalchemy import text

revision = "001"
down_revision = None


def upgrade():
    db = op.get_bind()
    identity = (
        "INTEGER PRIMARY KEY AUTOINCREMENT"
        if db.dialect.name == "sqlite"
        else "BIGSERIAL PRIMARY KEY"
    )
    db.execute(
        text(f"""CREATE TABLE IF NOT EXISTS users (
            id {identity}, email VARCHAR(254) UNIQUE NOT NULL,
            password_hash VARCHAR(256) NOT NULL,
            role VARCHAR(24) NOT NULL CHECK(role IN ('admin','reviewer')),
            created TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    )
    batch_id = (
        "INTEGER PRIMARY KEY AUTOINCREMENT"
        if db.dialect.name == "sqlite"
        else "BIGSERIAL PRIMARY KEY"
    )
    db.execute(
        text(f"""CREATE TABLE IF NOT EXISTS batches (
            id {batch_id}, created TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            created_by INTEGER REFERENCES users(id), data TEXT NOT NULL)""")
    )
    db.execute(
        text("""CREATE TABLE IF NOT EXISTS matching_settings (
            id INTEGER PRIMARY KEY CHECK(id=1),
            price_tolerance_bps INTEGER NOT NULL DEFAULT 0,
            quantity_tolerance_bps INTEGER NOT NULL DEFAULT 0)""")
    )
    db.execute(
        text("""INSERT INTO matching_settings(id) VALUES(1)
            ON CONFLICT(id) DO NOTHING""")
    )
    db.execute(
        text("""CREATE TABLE IF NOT EXISTS invoice_reviews (
            batch_id INTEGER NOT NULL REFERENCES batches(id),
            first_line INTEGER NOT NULL, revision INTEGER NOT NULL,
            reviewer INTEGER NOT NULL REFERENCES users(id),
            status TEXT NOT NULL CHECK(status IN ('Approved','Rejected')),
            comment TEXT NOT NULL, created TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(batch_id,first_line,revision))""")
    )
    if db.dialect.name == "sqlite":
        columns = {row[1] for row in db.execute(text("PRAGMA table_info(batches)"))}
    else:
        columns = {
            row[0]
            for row in db.execute(
                text(
                    "SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='batches'"
                )
            )
        }
    if "created_by" not in columns:
        db.execute(
            text(
                "ALTER TABLE batches ADD COLUMN created_by INTEGER REFERENCES users(id)"
            )
        )


def downgrade():
    raise RuntimeError("Restore a pre-upgrade backup.")
