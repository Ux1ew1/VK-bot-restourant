from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from .db import database


@asynccontextmanager
async def lifespan(app):
    app.state.engine = database()
    try:
        yield
    finally:
        app.state.engine.dispose()


app = FastAPI(title="VK AI Restaurant Assistant", version="0.1.0", lifespan=lifespan)


@app.get("/api/health")
def health():
    try:
        with app.state.engine.connect() as conn:
            conn.execute(text("SELECT id FROM booking_requests LIMIT 0"))
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable") from None
    return {"version": app.version, "database": "ok", "ai": "stub"}
