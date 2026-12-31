import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parent
STORE = "DailyBasket"
FRESH = STORE == "FreshMart"
PORT = 8711 if FRESH else 8712
DB_PORT = PORT + 47000

def database():
    if url := (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_CONNECTION_STRING")):
        from sqlalchemy.engine import make_url
        url = make_url(url).set(drivername="postgresql+psycopg")
        args = {}
        if os.getenv("RENDER"):
            if not url.host or not url.host.endswith(".neon.tech"):
                raise RuntimeError("Expected a Neon endpoint")
            url = url.set(host=url.host.replace("-pooler.", ".")).update_query_dict({"sslmode":"require"})
            args["options"] = "-csearch_path=" + STORE.lower()
        return create_engine(url, pool_size=3, max_overflow=2, pool_pre_ping=True, connect_args=args)
    secret = (ROOT / ".local/password").read_text().strip()
    return create_engine(URL.create("postgresql+psycopg", username="merchant",
        password=secret, host="127.0.0.1", port=DB_PORT, database="postgres"), pool_pre_ping=True)
