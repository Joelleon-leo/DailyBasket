"""One local customer, one merchant, one milk run per IST day."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import logging
import time
from uuid import uuid4
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import text
import payments
from settings import STORE, FRESH

IST = timezone(timedelta(hours=5, minutes=30))
SKU = ("FM" if FRESH else "DB") + "100-1000"
AREA = "Indiranagar"
LIMIT = 12000
CONTACT = {"email":"demo@example.com","contact":"9999999999"}
TERMINAL = {"PAID","FAILED","SKIPPED","BLOCKED"}


def today():
    return datetime.now(IST).date()


def require(ok, message):
    if not ok:
        raise HTTPException(409, message)


def log(run, state, reason):
    run.update(state=state, reason=reason)
    run.setdefault("events", []).append([int(time.time()), state, reason])


def order(amount, **extra):
    result = payments.gateway("orders", dict(amount=amount, currency="INR",
        receipt=str(uuid4()), payment_capture=True, **extra))
    require((result.get("amount"),result.get("currency")) == (amount,"INR"), "Order mismatch")
    return result["id"]


def token_status(plan):
    info = payments.gateway(f"customers/{plan['customer']}/tokens/{plan['token']}")
    require(info.get("id")==plan["token"] and info.get("recurring_details",{}).get("status")=="confirmed",
            "Mandate is not confirmed")


class Consent(BaseModel):
    mode: Literal["local","razorpay"]
    consent: Literal[True]


class Decision(BaseModel):
    quote: str
    approve: bool


class Wallet:
    def __init__(self, db):
        self.db = db

    @contextmanager
    def locked(self):
        with self.db.begin() as c:
            plan = c.scalar(text("SELECT data FROM agent_plan WHERE id=1 FOR UPDATE"))
            day = today()
            run = c.scalar(text("SELECT data FROM agent_run WHERE day=:d"), {"d":day}) or {}
            yield c,plan,run
            c.execute(text("UPDATE agent_plan SET data=CAST(:p AS jsonb)"), {"p":json.dumps(plan)})
            if run:
                c.execute(text("""INSERT INTO agent_run VALUES (:d,CAST(:r AS jsonb))
                  ON CONFLICT(day) DO UPDATE SET data=EXCLUDED.data"""),dict(d=day,r=json.dumps(run)))

    def enable(self, req):
        import os
        require(not os.getenv("RENDER") or req.mode=="local","Cloud demo allows simulated debits only")
        with self.locked() as (c,p,r):
            require(not r or r["state"] in TERMINAL or req.mode==r["mode"], "Resume using the same payment mode")
            require(not self.pending(c), "Resolve pending payment first")
            if p.get("mode") != req.mode or p.get("expires",0)<=time.time():
                p.clear()
                p.update(mode=req.mode,expires=int(time.time())+30*86400)
            if req.mode=="razorpay" and not p.get("token"):
                key,_=payments.keys()
                if not p.get("customer"):
                    customer=payments.gateway("customers",dict(name="Wallet Demo",fail_existing=0,**CONTACT))
                    p["customer"]=customer["id"]
                if not p.get("registration"):
                    p["registration"]=order(100,customer_id=p["customer"],method="upi",
                        token=dict(max_amount=LIMIT,expire_at=p["expires"],frequency="as_presented"))
                return dict(key=key,order_id=p["registration"],customer_id=p["customer"])
            if req.mode=="razorpay":
                token_status(p)
            p.update(enabled=True, due=int(time.time())+8)
            return {"enabled":True}

    def confirm(self):
        with self.locked() as (_,p,r):
            require(p.get("registration") and not p.get("token"),"No pending registration")
            # Fetch directly from Razorpay. Never trust a browser-reported success.
            result=payments.gateway("orders/"+p["registration"]+"/payments")
            match=next((v for v in result["items"] if v.get("status")=="captured" and
                v.get("order_id")==p["registration"] and v.get("customer_id")==p["customer"]
                and v.get("amount")==100 and v.get("currency")=="INR" and v.get("token_id")),None)
            require(match,"Registration not captured yet. Check again after authorization.")
            p["token"]=match["token_id"]
            token_status(p)
            p.update(enabled=True,due=int(time.time())+8)

    @staticmethod
    def pending(c):
        return c.scalar(text("""SELECT day FROM agent_run WHERE data->>'state' IN
             ('SUBMITTED','RESERVED') ORDER BY day LIMIT 1"""))

    def quote(self,c):
        item=c.execute(text("""SELECT price,stock FROM offer WHERE sku=:sku AND area=:area
            FOR UPDATE"""),dict(sku=SKU,area=AREA)).one()
        return dict(store=STORE,sku=SKU,area=AREA,quantity=1,milk=item.price,
                    total=item.price+(4000 if FRESH else 2000)),item.stock

    def decide(self,decision):
        with self.locked() as (_,p,r):
            require(p.get("enabled") and r.get("state")=="PENDING_APPROVAL" and
                    decision.quote==r["quote"],"This quote is no longer awaiting approval")
            if decision.approve:
                require(r["until"]>time.time(),"Quote expired. Refresh before approving.")
                r["approved"]=decision.quote
                log(r,"APPROVED","One-time exception for this exact quote")
            else:
                log(r,"SKIPPED","User declined this quote")

    def tick(self):
        # Each call advances one durable stage. Old submissions are reconciled even when paused.
        with self.locked() as (c,p,r):
            day=self.pending(c)
            if day and day!=today():
                old=c.scalar(text("SELECT data FROM agent_run WHERE day=:d"),dict(d=day))
                if old["state"]=="SUBMITTED":
                    self.reconcile(c,old)
                else:
                    self.finish(c,old,False,"Expired before submission")
                c.execute(text("UPDATE agent_run SET data=CAST(:r AS jsonb) WHERE day=:d"),
                          dict(d=day,r=json.dumps(old)))
                return
            if r.get("state")=="SUBMITTED":
                self.reconcile(c,r)
                return
            if not p.get("enabled") or time.time()>=p["expires"]:
                if r.get("state")=="RESERVED":
                    self.finish(c,r,False,"Stopped before submission")
                p["enabled"]=False
                return
            if not r and datetime.now(IST).hour<7 and datetime.fromtimestamp(p["due"],IST).date()!=today():
                return
            if r.get("state") in TERMINAL or time.time()<p["due"]:
                return
            if r.get("state")=="RESERVED":
                if time.time()>=r["until"]:
                    self.finish(c,r,False,"Expired before submission")
                    return
                current,_=self.quote(c)
                if current!=r["offer"]:
                    self.finish(c,r,False,"Price changed before debit")
                    return
                if r["mode"]=="razorpay":
                    token_status(p)
                    r["order"]=order(current["total"])
                else:
                    r["order"]="demo_"+r["id"]
                log(r,"SUBMITTED","Debit intent saved. Reconcile before any retry.")
                c.execute(text("""INSERT INTO checkout(id,provider_id,items,area,amount)
                    VALUES(:id,:oid,CAST(:items AS jsonb),:a,:amount)"""),
                    dict(id=r["id"],oid=r["order"],items=json.dumps({SKU:1}),a=AREA,amount=current["total"]))
                return
            offer,stock=self.quote(c)
            if not r or r.get("offer")!=offer or time.time()>=r["until"]:
                r.update(id=str(uuid4()),mode=p["mode"],quote=str(uuid4()),
                         offer=offer,until=int(time.time())+900)
                r.pop("approved",None)
                log(r,"QUOTED","Fresh 1 L quote from "+STORE)
            if not stock or offer["total"]>LIMIT:
                log(r,"BLOCKED","No stock or delivered cost exceeds ₹120")
            elif offer["milk"]>7000 and r.get("approved")!=r["quote"]:
                if r["state"]!="PENDING_APPROVAL":
                    log(r,"PENDING_APPROVAL","Milk exceeds ₹70/L. No debit submitted.")
            else:
                c.execute(text("UPDATE offer SET stock=stock-1 WHERE sku=:s AND area=:a"),dict(s=SKU,a=AREA))
                log(r,"RESERVED","1 pack held. Daily spend reserved.")
        # tick returns before the payment call, which is dispatched after commit.

    def dispatch(self):
        with self.locked() as (c,p,r):
            if r.get("state")!="SUBMITTED" or r.get("sent"):
                return
            if not p.get("enabled") or min(p["expires"],r["until"])<=time.time() or self.quote(c)[0]!=r["offer"]:
                self.finish(c,r,False,"Stopped or quote changed before submission")
                return
            r["sent"]=True
            amount=r["offer"]["total"]
            oid=r["order"]
            local=r["mode"]=="local"
            if not local:
                payload=dict(**CONTACT,amount=amount,currency="INR",order_id=oid,
                    customer_id=p["customer"],token=p["token"],recurring=True,
                    method="upi",description=STORE+" milk demo")
        # Commit sent first. An ambiguous response must never initiate another debit.
        if local:
            with self.db.begin() as c:
                c.execute(text("INSERT INTO demo_capture VALUES (:id,:a) ON CONFLICT DO NOTHING"),
                          dict(id=oid,a=amount))
        else:
            payments.gateway("payments/create/recurring",payload)

    def reconcile(self,c,r):
        if not r.get("sent"):
            if r["until"]<=time.time():
                self.finish(c,r,False,"Expired before submission")
            return
        if r["mode"]=="local":
            amount=c.scalar(text("SELECT amount FROM demo_capture WHERE attempt=:id"),dict(id=r["order"]))
            if amount==r["offer"]["total"]:
                self.finish(c,r,True,"Simulated debit confirmed","sim_"+r["id"])
            return
        if r.get("poll",0)>time.time():
            return
        r["poll"]=int(time.time())+15
        items=payments.gateway("orders/"+r["order"]+"/payments")["items"]
        for item in items:
            if (item.get("order_id"),item.get("status"),item.get("currency"),item.get("amount"))==(
                    r["order"],"captured","INR",r["offer"]["total"]):
                self.finish(c,r,True,"Razorpay test capture verified",item["id"])
                return
        if items and all(i.get("status")=="failed" for i in items):
            self.finish(c,r,False,"Razorpay test debit failed")

    def finish(self,c,r,paid,reason,payment=None):
        if not paid:
            c.execute(text("UPDATE offer SET stock=stock+1 WHERE sku=:s AND area=:a"),dict(s=SKU,a=AREA))
        log(r,"PAID" if paid else "FAILED",reason)
        r["payment"]=payment
        c.execute(text("UPDATE checkout SET state=:s,payment=:p WHERE id=:id"),
                  dict(s=r["state"],p=payment,id=r["id"]))

    def worker(self,stop):
        while not stop.wait(2):
            try:
                self.tick()
                self.dispatch()
                self.problem=None
            except Exception as exc:
                self.problem=exc.detail if isinstance(exc,HTTPException) else "Worker unavailable"
                logging.warning("Agent Wallet paused on %s",type(exc).__name__)
                stop.wait(10)

    def install(self,app):
        self.problem=None
        @app.get("/api/wallet")
        def status():
            with self.db.begin() as c:
                p=c.scalar(text("SELECT data FROM agent_plan WHERE id=1"))
                runs=c.execute(text("SELECT day,data FROM agent_run ORDER BY day DESC LIMIT 10"))
                return dict(store=STORE,enabled=p.get("enabled",False),mode=p.get("mode"),
                    expires=p.get("expires"),due=p.get("due"),problem=self.problem,
                    registering=bool(p.get("registration") and not p.get("token")),
                    today=today(),runs=[dict(day=d,**v) for d,v in runs])

        @app.post("/api/wallet/pause")
        def pause(req:dict):
            with self.locked() as (_,p,r):
                p["enabled"]=False

        @app.post("/api/wallet/confirm")
        def confirm_registration(req:dict):
            self.confirm()

        app.post("/api/wallet/activate")(self.enable)
        app.post("/api/wallet/decision")(self.decide)
