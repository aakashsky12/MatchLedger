"""Phase 5 invoice links and cumulative receipt and billing projections."""

import csv
import io
from collections import defaultdict

from matching import FIELDS, reconcile
from sqlalchemy import text


def lock_ledger(db):
    """Serialize imports, corrections, receipts and approvals on both engines."""
    db.execute(text("UPDATE policy SET id=id WHERE id=1"))


def line_key(row):
    return tuple(row[name].strip().casefold() for name in ("vendor", "po", "sku"))


def record_lines(db, batch, lines):
    first = {}
    refs = []
    for i, row in enumerate(lines):
        supplier, po, sku = line_key(row)
        invoice = row["invoice"].casefold()
        refs.append(
            dict(
                batch=batch,
                n=i,
                first=first.setdefault((supplier, invoice), i),
                supplier=supplier,
                po=po,
                sku=sku,
                invoice=invoice,
                billed=row["billed"],
                received=row["received"],
            )
        )
    if refs:
        db.execute(
            text("""INSERT INTO ledger_lines
            (batch_id,line_no,first_line,supplier,po,sku,invoice,billed,received)
            VALUES(:batch,:n,:first,:supplier,:po,:sku,:invoice,:billed,:received)"""),
            refs,
        )


def links(db, batch):
    return list(
        db.execute(
            text("""SELECT original_batch,original_line,new_batch,new_line,reason
        FROM invoice_corrections WHERE original_batch=:b OR new_batch=:b"""),
            {"b": batch},
        ).mappings()
    )


def effective_receipt(db, key):
    args = dict(zip(("supplier", "po", "sku"), key))
    imported = db.execute(
        text("""SELECT max(received) FROM ledger_lines
        WHERE supplier=:supplier AND po=:po AND sku=:sku"""),
        args,
    ).scalar()
    updated = db.execute(
        text("""SELECT max(received) FROM receipt_updates
        WHERE supplier=:supplier AND po=:po AND sku=:sku"""),
        args,
    ).scalar()
    return max(imported or 0, updated or 0)


def project_lines(db, batch, lines, archived):
    """Calculate the current view without rewriting the original import."""
    observed = defaultdict(int)
    claims = defaultdict(dict)
    updates = {}
    for row in db.execute(
        text("""SELECT p.supplier,p.po,p.sku,p.invoice,p.received,p.billed,
            i.status,c.new_batch
        FROM ledger_lines p JOIN invoice_index i
          ON p.batch_id=i.batch_id AND p.first_line=i.first_line
        LEFT JOIN invoice_corrections c
          ON p.batch_id=c.original_batch AND p.first_line=c.original_line
        WHERE EXISTS (SELECT 1 FROM ledger_lines t WHERE t.batch_id=:b
          AND t.supplier=p.supplier AND t.po=p.po AND t.sku=p.sku)"""),
        {"b": batch},
    ).mappings():
        key = (row["supplier"], row["po"], row["sku"])
        observed[key] = max(observed[key], row["received"])
        if row["new_batch"] is None and row["status"] != "Rejected":
            # Exact duplicates have their own warning. Count each invoice number once here.
            invoice = row["invoice"]
            claims[key][invoice] = max(claims[key].get(invoice, 0), row["billed"])

    for row in db.execute(
        text("""SELECT p.supplier,p.po,p.sku,max(p.received) AS received
        FROM receipt_updates p WHERE EXISTS (SELECT 1 FROM ledger_lines t
          WHERE t.batch_id=:b AND t.supplier=p.supplier AND t.po=p.po AND t.sku=p.sku)
        GROUP BY p.supplier,p.po,p.sku"""),
        {"b": batch},
    ).mappings():
        updates[(row["supplier"], row["po"], row["sku"])] = row["received"]

    view = []
    for i, original in enumerate(lines):
        item = {**original, "issues": list(original["issues"])}
        view.append(item)
        if i in archived:
            continue
        key = line_key(item)
        total_received = max(observed[key], updates.get(key, 0))
        if total_received > item["received"]:
            item["original_received"] = item["received"]
            item["received"] = total_received
            item["expected"] = (
                min(item["ordered"], total_received, item["billed"]) * item["price"]
            )
            item["variance"] = item["total"] - item["expected"]
            if total_received >= item["billed"]:
                item["issues"] = [
                    issue for issue in item["issues"] if issue != "Short receipt"
                ]
                item["tolerance_notes"] = [
                    note
                    for note in item.get("tolerance_notes", [])
                    if not note.startswith("Quantity above receipt")
                ]

        amounts = claims[key]
        # Also evaluate a rejected invoice as if it were reopened.
        invoice = item["invoice"].casefold()
        if len(amounts.keys() | {invoice}) > 1:
            combined = (
                sum(amounts.values())
                - amounts.get(invoice, 0)
                + max(amounts.get(invoice, 0), item["billed"])
            )
            item["combined_billed"] = combined
            if combined > min(item["received"], item["ordered"]):
                item["issues"].append("Combined billing exceeds supply")
    return view


def corrected_lines(original, invoice, changes, settings):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(FIELDS)
    for row, replacement in zip(original, changes, strict=True):
        writer.writerow(
            (
                invoice,
                row["vendor"],
                row["po"],
                row["sku"],
                row["ordered"],
                row["received"],
                replacement.billed,
                paise_text(row["price"]),
                paise_text(replacement.rate_paise),
            )
        )
    return reconcile(buffer.getvalue(), **settings)


def paise_text(value):
    return f"{value // 100}.{value % 100:02d}"
