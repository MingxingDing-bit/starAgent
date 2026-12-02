from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import config as app_config
from app.models.base import MockIAMBase

# 导入模型，把 MockIAMOperation / MockIAMGrant 注册到 MockIAMBase.metadata。
import app.models.mock_iam  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 独立迁移历史：只管理 star_mock_iam 的两张业务表，不涉及 star_com。
target_metadata = MockIAMBase.metadata


def _database_url() -> str:
    # 模拟服务使用独立非超级用户 star_mock_iam_app 与独立库 star_mock_iam。
    return app_config.MOCK_IAM_DATABASE_URL.replace("postgresql://", "postgresql+psycopg://")


def run_migrations_offline() -> None:
    """离线模式：只生成 SQL，不连接数据库。"""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在线模式：连接数据库执行迁移。"""
    connectable = create_engine(_database_url(), poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
