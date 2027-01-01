from contextlib import asynccontextmanager
import os
from pathlib import Path
from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from .db import database
from .admin import router
from .intake import request_engine
from .schedule import venue_id

ROOT = Path(__file__).resolve().parents[2]


@asynccontextmanager
async def lifespan(app):
    for key, value in dotenv_values(ROOT / ".env", interpolate=False).items():
        if value and key in ("VK_GROUP_ID", "VK_ADMIN_IDS", "ADMIN_PASSWORD", "BOT_DB_PATH",
                             "POLZA_API_KEY", "POLZA_MODEL"):
            os.environ.setdefault(key, value)
    app.state.venue = None
    local = not os.getenv("POSTGRES_PASSWORD") and not os.getenv("DATABASE_URL")
    app.state.engine = request_engine() if local else database()
    app.state.requests = app.state.engine
    group = os.getenv("VK_GROUP_ID")
    if group and group.isdecimal() and int(group):
        if os.getenv("BOT_DB_PATH") and not local:
            app.state.requests = request_engine()
        with Session(app.state.requests) as db, db.begin():
            app.state.venue = venue_id(db, int(group))
    try:
        yield
    finally:
        app.state.engine.dispose()
        if app.state.requests is not app.state.engine:
            app.state.requests.dispose()


app = FastAPI(title="VK AI Restaurant Assistant", version="0.1.0", lifespan=lifespan)
app.include_router(router)


@app.get("/api/health")
def health():
    try:
        with app.state.engine.connect() as conn:
            conn.execute(text("SELECT id FROM booking_requests LIMIT 0"))
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable") from None
    return {"version": app.version, "database": "ok", "ai": "unchecked"}


dist = ROOT / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True))
