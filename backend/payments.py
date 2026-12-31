"""Local single-customer simulator. Only Razorpay test credentials are accepted."""
import hashlib
import hmac
import os
from uuid import UUID

import httpx
from dotenv import dotenv_values
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from settings import ROOT, STORE


def keys():
    if os.getenv("RENDER"):
        raise HTTPException(403,"Gateway disabled in cloud demo")
    config = dotenv_values(ROOT / ".env", interpolate=False)
    key, secret = [os.getenv(k) or config.get(k) for k in
                   ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET")]
    if not key or not key.startswith("rzp_test_") or not secret:
        raise HTTPException(503, "Razorpay test credentials required")
    return key, secret


def gateway(path, body=None):
    try:
        response = httpx.request("GET" if body is None else "POST",
            "https://api.razorpay.com/v1/" + path, auth=keys(), json=body,
            timeout=12, trust_env=False)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Test gateway unavailable. Check status before retrying.") from None


class Proof(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str = Field(pattern=r"^pay_[a-zA-Z0-9]+$")
    razorpay_signature: str = Field(pattern=r"^[0-9a-f]{64}$")


def install(app, db, Basket, bill):
    class Request(Basket):
        attempt: UUID
        total: int

    def read(c, attempt):
        return c.execute(text("SELECT * FROM checkout WHERE id=:id FOR UPDATE"),
                         {"id": str(attempt)}).mappings().first()

    @app.post("/api/checkout")
    def create(req: Request):
        key, _ = keys()
        ident = str(req.attempt)
        with db.begin() as c:
            c.execute(text("SELECT pg_advisory_xact_lock(hashtext(:id))"), {"id":ident})
            row = read(c, ident)
            if row:
                if (row["area"], row["items"], row["amount"]) != (req.area, req.quantities, req.total):
                    raise HTTPException(409, "Basket changed. Review the previous attempt.")
                return {**row, "key":key}
            try:
                amount = bill(req)["total"]
            except ValueError as exc:
                raise HTTPException(409, str(exc))
            if amount != req.total:
                raise HTTPException(409, "Price changed. Refresh the basket.")
            order = gateway("orders", dict(amount=amount, currency="INR", receipt=ident,
                                           notes={"simulator":STORE}))
            if order.get("amount") != amount or order.get("currency") != "INR" or not order.get("id"):
                raise HTTPException(502, "Gateway order mismatch")
            import json
            c.execute(text("""INSERT INTO checkout(id,area,items,amount,provider_id)
                VALUES (:id,:area,CAST(:items AS jsonb),:amount,:provider)"""),
                dict(id=ident, area=req.area, items=json.dumps(req.quantities),
                     amount=amount, provider=order["id"]))
            return {**read(c, ident), "key":key}

    @app.get("/api/orders")
    def history():
        with db.connect() as c:
            return [dict(row) for row in c.execute(text(
                "SELECT * FROM checkout ORDER BY created DESC LIMIT 30")).mappings()]

    @app.post("/api/orders/{attempt}/verify")
    def verify(attempt: UUID, proof: Proof | None = None):
        with db.begin() as c:
            row = read(c, attempt)
            if not row:
                raise HTTPException(404, "Unknown order")
            if c.scalar(text("SELECT 1 FROM agent_run WHERE data->>'id'=:id"),dict(id=str(attempt))):
                raise HTTPException(409,"Check this order in Agent Wallet")
            oid = row["provider_id"]
            if proof:
                signed = f"{oid}|{proof.razorpay_payment_id}".encode()
                expected = hmac.new(keys()[1].encode(), signed, hashlib.sha256).hexdigest()
                if oid != proof.razorpay_order_id or not hmac.compare_digest(expected, proof.razorpay_signature):
                    raise HTTPException(400, "Invalid payment confirmation")
            if row["state"] in ("PAID", "REVIEW"):
                return dict(row)
            if proof:
                payments = [gateway("payments/" + proof.razorpay_payment_id)]
                if payments[0].get("id") != proof.razorpay_payment_id:
                    raise HTTPException(409, "Payment reference mismatch")
            else:
                payments = gateway(f"orders/{oid}/payments").get("items", [])
            paid = next((p for p in payments if p.get("status")=="captured"), None)
            state = "PENDING"
            payment = None
            if paid:
                if (paid.get("order_id"), paid.get("currency"), paid.get("amount")) != (oid,"INR",row["amount"]):
                    raise HTTPException(409, "Payment does not match this order")
                payment = paid["id"]
                state = "PAID"
                # Roll back all stock changes together if any line is unavailable.
                with c.begin_nested() as savepoint:
                    for sku,n in sorted(row["items"].items()):
                        updated = c.execute(text("""UPDATE offer SET stock=stock-:n
                            WHERE sku=:sku AND area=:area AND stock>=:n"""),
                            dict(n=n,sku=sku,area=row["area"]))
                        if not updated.rowcount:
                            savepoint.rollback()
                            state = "REVIEW"
                            break
            elif payments and all(p.get("status")=="failed" for p in payments):
                state = "FAILED"
            c.execute(text("UPDATE checkout SET state=:state,payment=:payment WHERE id=:id"),
                      dict(state=state,payment=payment,id=str(attempt)))
            return dict(read(c, attempt))
