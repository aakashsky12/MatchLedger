"""Transactional projections for imported documents, routing and review."""

import json
from sqlalchemy import text
from resolution import links, project_lines, record_lines


def audit(db, actor, action, target, **details):
    db.execute(
        text("""INSERT INTO audit_log(actor,action,target,details)
        VALUES(:actor,:action,:target,:details)"""),
        dict(
            actor=actor, action=action, target=str(target), details=json.dumps(details)
        ),
    )


def notify(db, recipient, batch, line, message):
    if recipient is None:
        return
    db.execute(
        text("""INSERT INTO notifications(recipient,batch_id,first_line,message)
        VALUES(:user,:batch,:line,:message)"""),
        dict(user=recipient, batch=batch, line=line, message=message),
    )


def groups(lines):
    grouped = {}
    for index, line in enumerate(lines):
        key = line["vendor"].casefold(), line["invoice"].casefold()
        item = grouped.setdefault(
            key,
            dict(
                id=index,
                vendor=line["vendor"],
                invoice=line["invoice"],
                total=0,
                lines=[],
                history=[],
                duplicates=[],
            ),
        )
        item["total"] += line["total"]
        item["lines"].append(index)
    return grouped


def index_batch(db, number, rows, actor):
    rules = json.loads(
        db.execute(text("SELECT rules FROM policy WHERE id=1")).scalar_one()
    )
    invoices = groups(rows)
    for (name, key), item in invoices.items():
        vendor = db.execute(
            text("""INSERT INTO vendors(name,normalized) VALUES(:name,:key)
            ON CONFLICT(normalized) DO NOTHING RETURNING id"""),
            dict(name=item["vendor"], key=name),
        ).scalar()
        if vendor is None:
            vendor = db.execute(
                text("SELECT id FROM vendors WHERE normalized=:key"), dict(key=name)
            ).scalar_one()
        else:
            audit(db, actor, "vendor.created", vendor, batch=number)
        chain = next(
            (
                r["approvers"]
                for r in reversed(rules)
                if item["total"] >= r["threshold_paise"]
            ),
            [],
        )
        flag = any(rows[n]["issues"] for n in item["lines"])
        db.execute(
            text("""INSERT INTO invoice_index(batch_id,first_line,vendor_id,invoice_key,amount,flagged,chain,status)
            VALUES(:b,:i,:v,:k,:total,:flag,:chain,'Pending')"""),
            dict(
                b=number,
                i=item["id"],
                v=vendor,
                k=key,
                total=item["total"],
                flag=int(flag),
                chain=json.dumps(chain),
            ),
        )
        if chain:
            notify(
                db,
                chain[0],
                number,
                item["id"],
                f"Review requested · {item['invoice']}",
            )
    record_lines(db, number, rows)
    notify(
        db, actor, number, None, f"Batch {number} imported · {len(invoices)} invoices"
    )
    audit(
        db,
        actor,
        "batch.imported",
        number,
        invoices=len(invoices),
        lines=len(rows),
        rules=rules,
    )


def invoice_queue(db, number, lines):
    items = {i["id"]: i for i in groups(lines).values()}
    for row in db.execute(
        text("""SELECT i.first_line,i.chain,i.status,other.batch_id AS duplicate
        FROM invoice_index i LEFT JOIN invoice_index other
        ON i.vendor_id=other.vendor_id AND i.invoice_key=other.invoice_key AND i.batch_id<>other.batch_id
        AND NOT EXISTS (SELECT 1 FROM invoice_corrections c
            WHERE c.original_batch=other.batch_id AND c.original_line=other.first_line)
        WHERE i.batch_id=:id ORDER BY other.batch_id DESC"""),
        {"id": number},
    ).mappings():
        item = items[row["first_line"]]
        item.update(chain=json.loads(row["chain"]), status=row["status"])
        if row["duplicate"] is not None:
            item["duplicates"].append(row["duplicate"])
    for event in db.execute(
        text("""SELECT r.first_line,r.status,r.comment,r.created,u.email
        FROM invoice_reviews r JOIN users u ON u.id=r.reviewer
        WHERE r.batch_id=:id ORDER BY r.revision"""),
        {"id": number},
    ).mappings():
        items[event["first_line"]]["history"].append(dict(event))
    for item in items.values():
        # A rejection ends this round. A new round starts from the first named reviewer.
        step = 0
        for event in item["history"]:
            step = step + 1 if event["status"] == "Approved" else 0
        chain = item["chain"]
        item["completed_steps"] = step if chain else 0
        item["next_user"] = chain[step] if step < len(chain) else None
    for edge in links(db, number):
        if edge["original_batch"] == number:
            item = items[edge["original_line"]]
            item.update(status="Superseded", next_user=None, duplicates=[],
                        replaced_by=f"{edge['new_batch']}-{edge['new_line']}")
        if edge["new_batch"] == number:
            item = items[edge["new_line"]]
            item.update(replaces=f"{edge['original_batch']}-{edge['original_line']}",
                        correction_reason=edge["reason"])
    return items


def live_lines(db, batch, lines, queue):
    archived = {i for item in queue.values() if item["status"] == "Superseded"
                for i in item["lines"]}
    return project_lines(db, batch, lines, archived)
