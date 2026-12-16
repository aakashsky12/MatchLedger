"""Add operational records and preserve previously reviewed invoices."""

from alembic import op
from sqlalchemy import text
import json

revision = "002"
down_revision = "001"


def upgrade():
    db = op.get_bind()
    identity = (
        "INTEGER PRIMARY KEY"
        if db.dialect.name == "sqlite"
        else "BIGSERIAL PRIMARY KEY"
    )
    for ddl in [
        f"CREATE TABLE vendors (id {identity}, name TEXT NOT NULL, normalized TEXT UNIQUE NOT NULL)",
        """CREATE TABLE policy (id INTEGER PRIMARY KEY CHECK(id=1), rules TEXT NOT NULL)""",
        "INSERT INTO policy VALUES(1,'[]')",
        """CREATE TABLE invoice_index (
            batch_id BIGINT NOT NULL REFERENCES batches(id), first_line INTEGER NOT NULL,
            vendor_id BIGINT NOT NULL REFERENCES vendors(id), invoice_key TEXT NOT NULL,
            amount BIGINT NOT NULL, flagged INTEGER NOT NULL, chain TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('Approved','Pending','Rejected')),
            PRIMARY KEY(batch_id,first_line), UNIQUE(vendor_id,invoice_key,batch_id))""",
        "CREATE INDEX decisions_by_status ON invoice_index(status,batch_id)",
        f"""CREATE TABLE audit_log (id {identity}, actor BIGINT REFERENCES users(id),
           action TEXT NOT NULL, target TEXT NOT NULL, details TEXT NOT NULL,
           created TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        f"""CREATE TABLE notifications (id {identity}, recipient BIGINT NOT NULL REFERENCES users(id),
            message TEXT NOT NULL, batch_id BIGINT NOT NULL REFERENCES batches(id),
            first_line INTEGER, seen INTEGER NOT NULL DEFAULT 0,
            created TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        "CREATE INDEX inbox ON notifications(recipient,seen,id)",
    ]:
        db.execute(text(ddl))
    for batch, payload in db.execute(text("SELECT id,data FROM batches ORDER BY id")):
        statuses = dict(
            db.execute(
                text(
                    "SELECT first_line,status FROM invoice_reviews WHERE batch_id=:b ORDER BY revision"
                ),
                {"b": batch},
            ).all()
        )
        grouped = {}
        for i, line in enumerate(json.loads(payload)):
            key = line["vendor"].casefold(), line["invoice"].casefold()
            group = grouped.setdefault(key, [i, line["vendor"], 0, 0])
            group[2] += line["total"]
            group[3] |= int(bool(line["issues"]))
        for (name, key), (i, label, total, flag) in grouped.items():
            args = dict(
                b=batch,
                i=i,
                name=name,
                label=label,
                k=key,
                total=total,
                flag=flag,
                status=statuses.get(i, "Pending"),
            )
            db.execute(
                text(
                    "INSERT INTO vendors(name,normalized) VALUES(:label,:name) ON CONFLICT(normalized) DO NOTHING"
                ),
                args,
            )
            db.execute(
                text("""INSERT INTO invoice_index
                SELECT :b,:i,id,:k,:total,:flag,'[]',:status FROM vendors WHERE normalized=:name"""),
                args,
            )
    db.execute(
        text(
            "INSERT INTO audit_log(action,target,details) VALUES('migration','002','{}')"
        )
    )


def downgrade():
    raise RuntimeError("Restore a pre-upgrade backup to retain data integrity.")
