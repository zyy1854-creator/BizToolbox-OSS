import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

engine = create_async_engine(
    os.environ["BIZ_DATABASE_URL"],
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=3,
    pool_timeout=5,
    hide_parameters=True,
    connect_args={"timeout": 4, "command_timeout": 10},
)


async def one(db: AsyncConnection, query: str, **params):
    return (await db.execute(text(query), params)).mappings().one_or_none()


async def audit(db, actor, action, target=None):
    await db.execute(
        text(
            "INSERT INTO audit_logs(actor_id,action,target_id) VALUES (:actor,:action,:target)"
        ),
        {"actor": actor, "action": action, "target": target},
    )
