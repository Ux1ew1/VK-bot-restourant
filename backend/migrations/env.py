from alembic import context
from app.db import database
from app.models import Base

engine = context.config.attributes.get("engine") or database()
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
