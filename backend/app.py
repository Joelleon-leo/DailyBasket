from contextlib import asynccontextmanager
from typing import Literal, Any
from fastapi import FastAPI, HTTPException
import os
from fastapi.middleware.cors import CORSMiddleware
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field
from sqlalchemy import text
from settings import ROOT, STORE, FRESH, database

db = database()
mcp = FastMCP(STORE, host="127.0.0.1", stateless_http=True, json_response=True)
transport = mcp.streamable_http_app()
Area = Literal["Indiranagar", "Whitefield"]
# brand, name, category, illustration, pack size, unit, FreshMart INR, DailyBasket INR
items = [
 ("Amul","Full Cream Milk","Dairy","🥛",1000,"ml",76,69),
 ("Harvest","Whole Wheat Bread","Bakery","🍞",400,"g",54,58),
 ("Farmhouse","Free Range Eggs","Dairy","🥚",12,"pcs",90,95),
 ("Orchard","Royal Gala Apples","Fruit","🍎",500,"g",105,99),
 ("Local","Baby Bananas","Fruit","🍌",500,"g",45,49),
 ("Green Patch","Broccoli","Vegetables","🥦",250,"g",55,62),
 ("Amul","Toned Milk","Dairy","🥛",1000,"ml",68,65),
 ("Golden Field","Basmati Rice","Pantry","🍚",1000,"g",90,88),
 ("Local","Salad Tomatoes","Vegetables","🍅",500,"g",34,39),
 ("Orchard","Sweet Oranges","Fruit","🍊",500,"g",79,75),
 ("Harvest","Butter Croissant","Bakery","🥐",2,"pcs",79,84),
 ("Green Patch","Baby Carrots","Vegetables","🥕",500,"g",42,46),
 ("Golden Field","Sunflower Oil","Pantry","🌻",1000,"ml",110,112),
 ("Local","Mixed Vegetable Box","Vegetables","🥬",1,"box",210,215),
 ("Amul","Salted Butter","Dairy","🧈",100,"g",62,64),
 ("Orchard","Green Grapes","Fruit","🍇",500,"g",89,92),
]

def seed():
    with db.begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(8700)"))
        if c.scalar(text("SELECT count(*) FROM product")):
            return
        for i,(brand,name,category,icon,size,unit,a,b) in enumerate(items):
            pid = ("FM" if FRESH else "DB") + str(100+i)
            c.execute(text("INSERT INTO product VALUES (:pid,:brand,:name,:category,:icon)"), locals())
            packs = [(size,a if FRESH else b)]
            if i in (0,6):
                packs.append((500, (a if FRESH else b)//2+1))
            for amount,price in packs:
                sku = f"{pid}-{amount}"
                c.execute(text("INSERT INTO variant VALUES (:sku,:pid,:amount,:unit)"), locals())
                for area in ("Indiranagar","Whitefield"):
                    stock = 0 if (area=="Whitefield" and i==0) or (i==6 and not FRESH) else 8+i
                    paise = (price + (2 if area=="Whitefield" else 0))*100
                    c.execute(text("INSERT INTO offer VALUES (:sku,:area,:paise,:stock)"), locals())

def catalog(area):
    with db.connect() as c:
        rows=c.execute(text("""SELECT p.*,v.sku,v.amount,v.unit,o.price,o.stock
        FROM product p JOIN variant v ON p.id=v.product JOIN offer o USING(sku)
        WHERE area=:area ORDER BY p.id,v.amount DESC"""),dict(area=area)).mappings()
        return [dict(r) for r in rows]

def search(query, area, offset=0, category=""):
    words=query.casefold().split()
    found={}
    for p in catalog(area):
        if category and category!=p["category"]:
            continue
        label=f"{p['brand']} {p['name']} {p['category']}".casefold()
        if not all(w in label for w in words):
            continue
        group=found.setdefault(p["id"],dict(productId=p["id"],brand=p["brand"],
            displayName=p["name"],category=p["category"],icon=p["icon"],variations=[]))
        group["variations"].append(dict(skuId=p["sku"],quantityDescription=f"{p['amount']} {p['unit']}",
            pricePaise=p["price"],stock=p["stock"],isInStockAndAvailable=p["stock"]>0))
    return dict(store=STORE,area=area,products=list(found.values())[offset:offset+12],
        nextOffset=offset+12 if len(found)>offset+12 else None)

@mcp.tool()
def search_products(query:str, area:Area="Indiranagar", offset:int=Field(default=0,ge=0)) -> dict[str, Any]:
    """Search simulated groceries by name or brand. Prices in paise. No purchase."""
    if not query.strip():
        raise ValueError("Enter a product or brand")
    return search(query,area,offset)

class Basket(BaseModel):
    area: Area
    quantities: dict[str,int] = Field(min_length=1,max_length=50)

def bill(basket):
    offers={p["sku"]:p for p in catalog(basket.area)}
    subtotal=0
    for sku,n in basket.quantities.items():
        p=offers.get(sku)
        if not p or not 1<=n<=p["stock"]:
            raise ValueError(f"Check stock for {sku}")
        subtotal+=p["price"]*n
    fees=4000 if FRESH else 2000
    return dict(store=STORE,subtotal=subtotal,fees=fees,total=subtotal+fees,currency="INR",unit="paise")

@mcp.tool()
def preview_basket(basket:Basket)->dict[str, Any]:
    """Estimate delivered cost without reserving stock or paying."""
    return bill(basket)

@asynccontextmanager
async def lifespan(app):
    seed()
    import threading
    stop=threading.Event()
    worker=threading.Thread(target=wallet.worker,args=(stop,),daemon=True)
    worker.start()
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        stop.set()
        worker.join(timeout=15)
        db.dispose()

app=FastAPI(title=STORE,lifespan=lifespan)
origins = os.getenv("FRONTEND_ORIGINS", "http://127.0.0.1:5174,http://localhost:5174")
if os.getenv("RENDER"):
    import secrets
    from fastapi.responses import JSONResponse
    demo_access = os.environ["DEMO_ACCESS"]
    if len(demo_access)<24:
        raise RuntimeError("Set a strong DEMO_ACCESS value")

    @app.middleware("http")
    async def private_demo(request, call_next):
        if request.url.path.rstrip("/") == "/api/checkout":
            return JSONResponse({"detail":"Local checkout only"},status_code=403)
        if request.url.path not in ("/", "/api/products", "/api/preview"):
            supplied = request.headers.get("authorization","")
            if not secrets.compare_digest(supplied.encode(), ("Bearer "+demo_access).encode()):
                return JSONResponse({"detail":"Demo access required"}, status_code=401)
        return await call_next(request)

app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in origins.split(",")],
                   allow_methods=["GET","POST"], allow_headers=["Content-Type","Authorization"])

@app.get("/api/products")
def products(area:Area="Indiranagar",q:str="",offset:int=0,category:str=""):
    if offset<0:
        raise HTTPException(422,"Invalid offset")
    return search(q,area,offset,category)

@app.post("/api/preview")
def preview(basket:Basket):
    try:
        return bill(basket)
    except ValueError as e:
        raise HTTPException(409,str(e)) from e

@app.get("/")
def health():
    return {"store": STORE, "docs": "/docs", "mcp": "/mcp"}

import payments
payments.install(app, db, Basket, bill)

from wallet import Wallet
wallet=Wallet(db)
wallet.install(app)
app.mount("/",transport)

