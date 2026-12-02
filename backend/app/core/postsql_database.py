from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import config
from app.core.logger import logger
from app.models.base import Base as Base
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker


engine = create_engine(
    config.DATABASE_URL.replace("postgresql://", "postgresql+psycopg://"),
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    pool_recycle=600,
    echo=config.DEBUG,
)

async_engine = create_async_engine(
    config.DATABASE_URL.replace("postgresql://", "postgresql+psycopg://"),
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    pool_recycle=600,
    echo=config.DEBUG,
)

SessionLocal = sessionmaker(autocommit=False,autoflush=False,bind=engine)

#使用async_sessionmaker + expire_on_commit = False
AsyncSessionLocal = async_sessionmaker(
    bind = async_engine,
    expire_on_commit = False,
    autoflush = False,
)

async def get_async_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()  #异常时回滚
            raise

        finally:
            await session.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
