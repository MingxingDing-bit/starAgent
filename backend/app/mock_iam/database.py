"""模拟企业权限服务的独立数据库连接（star_mock_iam）。

使用独立非超级用户 star_mock_iam_app 与独立库，和 Service Desk 的 star_com 完全隔离。
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import config

# 统一走 Psycopg 3 驱动，与运行时连接一致。
engine = create_engine(
    config.MOCK_IAM_DATABASE_URL.replace("postgresql://", "postgresql+psycopg://"),
    pool_pre_ping=True,
    echo=config.DEBUG,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """FastAPI 依赖：提供一个会话，事务边界由 service 层显式控制。

    不在此自动 commit：故障注入需要精确决定「提交前回滚」还是「提交后断连」。
    session.close() 会回滚未提交事务。
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
