"""Entry point FastAPI untuk RESTful API Polyglot QR (MySQL db_absenqr_sql + MongoDB db_absenqr_nosql)."""

from fastapi import Depends, FastAPI
from pymongo.database import Database
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import auth
from app.database import get_mongo_db, get_sql_db
from app.routers import attendances, events, master

app = FastAPI(title="API Absensi Kegiatan Kampus — QR Dinamis (Polyglot)", version="1.0")

app.include_router(auth.router)
app.include_router(master.router)
app.include_router(events.router)
app.include_router(attendances.router)


@app.get("/health", tags=["Health"])
def health(
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
) -> dict:
    """Cek status aplikasi serta koneksi ke MySQL dan MongoDB."""
    sql_db.execute(text("SELECT 1"))
    mongo_db.command("ping")
    return {
        "status": "ok",
        "mysql": {"status": "ok", "database": sql_db.get_bind().url.database},
        "mongodb": {"status": "ok", "database": mongo_db.name},
    }
