"""Migrate, provision the first admin, and optionally seed a demo database."""

import csv
import io
import json
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

import main
from guard import password_policy
from matching import FIELDS, reconcile
from operations import audit, index_batch


def demo_batches(today):
    """Create five dated imports, including a repeat of the last month's invoice."""
    for period in range(5):
        imported = today - timedelta(days=(4 - period) * 30)
        suffix = imported.strftime("%y%m%d")
        invoice = f"DEMO-{suffix}"
        order = f"DEMO-PO-{suffix}"
        rows = [
            (
                invoice + "-01",
                "Nila Office Supply",
                order + "-1",
                "Task lamp",
                24,
                24,
                24,
                1450,
                1450,
            ),
            (
                invoice + "-01",
                "Nila Office Supply",
                order + "-1",
                "LED bulb",
                24,
                24,
                24,
                100,
                100,
            ),
            (
                invoice + "-02",
                "Mango Tree Packaging",
                order + "-2",
                "Export carton",
                650,
                600 - period * 5,
                650,
                54,
                54,
            ),
            (
                invoice + "-03",
                "Lavasa Technology",
                order + "-3",
                "USB-C dock",
                16,
                16,
                16,
                5400,
                5790 - period * 30,
            ),
            (
                invoice + "-04",
                "Copperleaf Facilities",
                order + "-4",
                "Filter cartridge",
                40,
                40,
                40,
                870,
                870,
            ),
            (
                invoice + "-05",
                "Banyan Electric",
                order + "-5",
                "Industrial isolator",
                60,
                60,
                65,
                460,
                460,
            ),
            (
                invoice + "-06",
                "Aranya Safety",
                order + "-6",
                "Safety goggle",
                75,
                75,
                75,
                245,
                245,
            ),
        ]
        if period == 3:
            previous_invoice = rows[-1]
        if period == 4:
            rows.append(previous_invoice)
        source = io.StringIO()
        writer = csv.writer(source)
        writer.writerow(FIELDS)
        writer.writerows(rows)
        yield imported, reconcile(source.getvalue())


def prepare(email, password, seed_demo=False):
    main.validate_security_settings()
    main.init_db()
    with main.connection() as db:
        db.execute(text("UPDATE policy SET id=id WHERE id=1"))
        if not db.execute(text("SELECT COUNT(*) FROM users")).scalar_one():
            password_policy(email, password)
            admin_id = db.execute(
                text("""INSERT INTO users(email,password_hash,role)
                     VALUES(:email,:password,'admin') RETURNING id"""),
                {"email": email, "password": main.password_hash(password)},
            ).scalar_one()
            audit(db, admin_id, "admin.provisioned", admin_id)
        else:
            admin_id = db.execute(
                text("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1")
            ).scalar()
            if admin_id is None:
                raise RuntimeError("Existing workspace has no administrator")
        if (
            not seed_demo
            or db.execute(text("SELECT COUNT(*) FROM batches")).scalar_one()
        ):
            return 0
        for imported, lines in demo_batches(
            datetime.now(timezone.utc).replace(tzinfo=None)
        ):
            batch_id = db.execute(
                text("""INSERT INTO batches(created,created_by,data)
                    VALUES(:created,:admin,:data) RETURNING id"""),
                {"created": imported, "admin": admin_id, "data": json.dumps(lines)},
            ).scalar_one()
            index_batch(db, batch_id, lines, admin_id)
        return 5


if __name__ == "__main__":
    from fastapi import HTTPException

    try:
        count = prepare(
            os.getenv("ML_ADMIN_EMAIL", "").strip().lower(),
            os.getenv("ML_ADMIN_PASSWORD", ""),
            seed_demo=os.getenv("ML_SEED_DEMO", "").lower() == "true",
        )
    except HTTPException as error:
        raise SystemExit(f"Administrator setup failed. {error.detail}") from None
    print(f"Database ready. Demo batches added: {count}.")
