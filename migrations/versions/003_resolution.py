"""Index ledger lines and keep correction and receipt history separately."""

import json

from alembic import op
from sqlalchemy import text

from resolution import record_lines

revision = "003"
down_revision = "002"


def upgrade():
    db = op.get_bind()
    for statement in (
        """CREATE TABLE ledger_lines (
            batch_id BIGINT NOT NULL REFERENCES batches(id), line_no INTEGER NOT NULL,
            first_line INTEGER NOT NULL, supplier TEXT NOT NULL, po TEXT NOT NULL,
            sku TEXT NOT NULL, invoice TEXT NOT NULL, billed INTEGER NOT NULL,
            received INTEGER NOT NULL, PRIMARY KEY (batch_id,line_no))""",
        "CREATE INDEX ledger_po_line ON ledger_lines(supplier,po,sku)",
        """CREATE TABLE invoice_corrections (
            original_batch BIGINT NOT NULL, original_line INTEGER NOT NULL,
            new_batch BIGINT NOT NULL, new_line INTEGER NOT NULL, reason TEXT NOT NULL,
            PRIMARY KEY(original_batch,original_line), UNIQUE(new_batch,new_line),
            FOREIGN KEY(original_batch,original_line) REFERENCES invoice_index(batch_id,first_line),
            FOREIGN KEY(new_batch,new_line) REFERENCES invoice_index(batch_id,first_line))""",
        """CREATE TABLE receipt_updates (
            supplier TEXT NOT NULL, po TEXT NOT NULL, sku TEXT NOT NULL,
            reference TEXT NOT NULL, received INTEGER NOT NULL,
            PRIMARY KEY(supplier,po,sku,reference))""",
    ):
        db.execute(text(statement))
    for batch, payload in db.execute(text("SELECT id,data FROM batches ORDER BY id")):
        record_lines(db, batch, json.loads(payload))


def downgrade():
    raise RuntimeError(
        "Restore a pre-upgrade backup to preserve invoice resolution history."
    )
