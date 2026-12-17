"""Version one list and workflow APIs. Limits apply before loading batch payloads."""

import json
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
import schemas as s
from operations import audit, invoice_queue, live_lines


def page_params(
    limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=2147483647)
):
    return dict(limit=limit, offset=offset)


def page(db, sql, order, params, window):
    total = db.execute(
        text(f"SELECT count(*) FROM ({sql}) AS result"), params
    ).scalar_one()
    rows = db.execute(
        text(f"{sql} ORDER BY {order} LIMIT :limit OFFSET :offset"),
        {**params, **window},
    )
    return dict(items=[dict(row) for row in rows.mappings()], total=total, **window)


def search(q):
    return (
        "%"
        + q.casefold().replace("!", "!!").replace("%", "!%").replace("_", "!_")
        + "%"
    )


def routes(connection, admin, user):
    router = APIRouter(prefix="/api/v1")

    @router.get("/settings/approvals", response_model=s.Policy)
    def policy(request: Request):
        admin(request)
        with connection() as db:
            return dict(
                rules=json.loads(
                    db.execute(text("SELECT rules FROM policy WHERE id=1")).scalar_one()
                )
            )

    @router.put("/settings/approvals", response_model=s.Policy)
    def save(request: Request, data: s.Policy):
        actor = admin(request)["id"]
        last = -1
        with connection() as db:
            users = set(db.execute(text("SELECT id FROM users")).scalars())
            for rule in data.rules:
                ids = set(rule.approvers)
                if (
                    rule.threshold_paise <= last
                    or len(ids) != len(rule.approvers)
                    or not ids <= users
                ):
                    raise HTTPException(
                        422,
                        "Use increasing thresholds and distinct existing accounts per chain.",
                    )
                last = rule.threshold_paise
            rules = data.model_dump()["rules"]
            db.execute(
                text("UPDATE policy SET rules=:rules WHERE id=1"),
                dict(rules=json.dumps(rules)),
            )
            audit(db, actor, "approvals.changed", 1, rules=rules)
        return data

    @router.get("/audit", response_model=s.Page[s.Audit])
    def log(request: Request, action: str = "", window: dict = Depends(page_params)):
        admin(request)
        with connection() as db:
            result = page(
                db,
                "SELECT * FROM audit_log WHERE :action='' OR action=:action",
                "id DESC",
                dict(action=action),
                window,
            )
            for row in result["items"]:
                row["details"] = json.loads(row["details"])
            return result

    @router.get("/notifications", response_model=s.Page[s.Notification])
    def notifications(
        request: Request, unread: bool = False, window: dict = Depends(page_params)
    ):
        recipient = user(request)["id"]
        with connection() as db:
            return page(
                db,
                "SELECT * FROM notifications WHERE recipient=:uid AND seen<=:seen",
                "id DESC",
                dict(uid=recipient, seen=int(not unread)),
                window,
            )

    @router.post("/notifications/{number}/read", status_code=204)
    def read(request: Request, number: int):
        recipient = user(request)["id"]
        args = dict(uid=recipient, n=number)
        with connection() as db:
            changed = db.execute(
                text(
                    "UPDATE notifications SET seen=1 WHERE id=:n AND recipient=:uid AND seen=0"
                ),
                args,
            )
            if changed.rowcount:
                audit(db, recipient, "notification.read", number)
            elif not db.execute(
                text("SELECT id FROM notifications WHERE id=:n AND recipient=:uid"),
                args,
            ).scalar():
                raise HTTPException(404, "Unknown notification")

    @router.get("/vendors", response_model=s.Page[s.Vendor])
    def vendors(
        request: Request,
        q: str = Query("", max_length=128),
        window: dict = Depends(page_params),
    ):
        user(request)
        with connection() as db:
            return page(
                db,
                """SELECT v.id,v.name,count(*) AS invoices,sum(i.amount) AS billed_paise,
                sum(CASE WHEN i.flagged=1 OR EXISTS(SELECT 1 FROM invoice_index d
                    WHERE d.vendor_id=i.vendor_id AND d.invoice_key=i.invoice_key AND d.batch_id<>i.batch_id)
                THEN 1 ELSE 0 END) AS flagged FROM vendors v JOIN invoice_index i ON i.vendor_id=v.id
                WHERE v.normalized LIKE :q ESCAPE '!' AND NOT EXISTS (SELECT 1 FROM invoice_corrections c
                    WHERE c.original_batch=i.batch_id AND c.original_line=i.first_line) GROUP BY v.id,v.name""",
                "billed_paise DESC,v.id",
                dict(q=search(q)),
                window,
            )

    @router.get("/invoices", response_model=s.Page[s.Invoice])
    def invoices(
        request: Request,
        q: str = Query("", max_length=128),
        batch: int | None = None,
        vendor_id: int | None = None,
        status: Literal["Approved", "Rejected", "Pending", "Superseded"] | None = None,
        window: dict = Depends(page_params),
    ):
        user(request)
        sql = """SELECT i.batch_id,i.first_line FROM invoice_index i JOIN vendors v ON v.id=i.vendor_id
               LEFT JOIN invoice_corrections c ON c.original_batch=i.batch_id AND c.original_line=i.first_line
               WHERE (v.normalized LIKE :q ESCAPE '!' OR i.invoice_key LIKE :q ESCAPE '!')"""
        args = {"q": search(q)}
        for key, value in [
            ("vendor_id", vendor_id),
            ("batch_id", batch),
        ]:
            if value is not None:
                sql += f" AND i.{key}=:{key}"
                args[key] = value
        if status == "Superseded":
            sql += " AND c.new_batch IS NOT NULL"
        elif status:
            sql += " AND c.new_batch IS NULL AND i.status=:status"
            args["status"] = status
        with connection() as db:
            result = page(db, sql, "i.batch_id DESC,i.first_line", args, window)
            current = None
            for item in result["items"]:
                number = item.pop("batch_id")
                if current != number:
                    current = number
                    data, created = db.execute(
                        text("SELECT data,created FROM batches WHERE id=:id"),
                        dict(id=number),
                    ).one()
                    rows = json.loads(data)
                    queue = invoice_queue(db, number, rows)
                    rows = live_lines(db, number, rows, queue)
                group = queue[item.pop("first_line")]
                item.update(
                    group,
                    batch=number,
                    date=created,
                    items=[rows[n] for n in group["lines"]],
                )
            return result

    return router
