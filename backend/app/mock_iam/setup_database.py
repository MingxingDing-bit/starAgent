"""一次性初始化：创建 star_mock_iam 库、两个非超级用户及各自库内权限。

设计边界（见 docs/architecture §4.6）：
- star_com 与 star_mock_iam 各用独立非超级用户 + 独立连接 URL；
- 每个账号只拥有自己库的 CONNECT / schema / table 权限，不能跨库 CONNECT；
- 应用运行时与 Alembic 均不得使用 postgres 超级用户。

本脚本用 postgres 超级用户执行一次，可重复运行（幂等）。
"""

import psycopg
from psycopg import sql

from app.core.config import config


def _admin_dsn(database: str) -> str:
    """用 postgres 超级用户连接指定库的 DSN。"""
    return (
        f"postgresql://{config.POSTGRES_USER}:{config.POSTGRES_PASSWORD}"
        f"@{config.POSTGRES_HOST}:{config.POSTGRES_PORT}/{database}"
    )


def ensure_database() -> None:
    """不存在则创建 star_mock_iam 库。CREATE DATABASE 不能在事务内执行，故用 autocommit。"""
    with psycopg.connect(_admin_dsn("postgres"), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s",
                (config.MOCK_IAM_POSTGRES_DB,),
            )
            if cur.fetchone() is None:
                # sql.Identifier 防止库名注入；DDL 不支持参数化，只能用安全拼接。
                cur.execute(
                    sql.SQL("CREATE DATABASE {}").format(
                        sql.Identifier(config.MOCK_IAM_POSTGRES_DB)
                    )
                )


def ensure_role(name: str, password: str) -> None:
    """不存在则创建可登录角色。密码用 sql.Literal 正确转义。"""
    with psycopg.connect(_admin_dsn("postgres"), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,))
            if cur.fetchone() is None:
                cur.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(name), sql.Literal(password)
                    )
                )


def revoke_public_connect(database: str) -> None:
    """撤销 PUBLIC 对该库的默认 CONNECT，只有被显式授权的角色才能连接。

    PostgreSQL 默认把数据库的 CONNECT 授予 PUBLIC，导致任何角色都能连任意库。
    要满足「Service Desk 无跨库权限」，必须先撤掉 PUBLIC，再按账号单独授权。
    """
    with psycopg.connect(_admin_dsn(database), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(
                    sql.Identifier(database)
                )
            )


def grant_connect(database: str, role: str) -> None:
    """授予角色对指定数据库的 CONNECT 权限。"""
    with psycopg.connect(_admin_dsn("postgres"), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(database), sql.Identifier(role)
                )
            )


def grant_schema_privileges(database: str, role: str) -> None:
    """在目标库内授予 schema 与表/序列权限，供 Alembic 建表与运行时读写。"""
    with psycopg.connect(_admin_dsn(database), autocommit=True) as conn:
        with conn.cursor() as cur:
            # USAGE 允许使用 schema；CREATE 允许 Alembic 迁移建表（PG15+ 需显式授予）。
            cur.execute(
                sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(
                    sql.Identifier(role)
                )
            )
            # 对已有表的读写权限（库刚创建时无表，为 no-op，保证脚本可重复执行）。
            cur.execute(
                sql.SQL(
                    "GRANT SELECT, INSERT, UPDATE, DELETE "
                    "ON ALL TABLES IN SCHEMA public TO {}"
                ).format(sql.Identifier(role))
            )
            cur.execute(
                sql.SQL(
                    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}"
                ).format(sql.Identifier(role))
            )
            # 未来新表/新序列也保持同样授权。
            cur.execute(
                sql.SQL(
                    "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
                ).format(sql.Identifier(role))
            )
            cur.execute(
                sql.SQL(
                    "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                    "GRANT USAGE, SELECT ON SEQUENCES TO {}"
                ).format(sql.Identifier(role))
            )


def main() -> None:
    ensure_database()
    ensure_role(config.STAR_COM_APP_USER, config.STAR_COM_APP_PASSWORD)
    ensure_role(config.MOCK_IAM_POSTGRES_USER, config.MOCK_IAM_POSTGRES_PASSWORD)

    # 先撤销 PUBLIC 的默认 CONNECT，再按账号显式授权，才能实现跨库隔离。
    revoke_public_connect(config.POSTGRES_DB)
    revoke_public_connect(config.MOCK_IAM_POSTGRES_DB)

    grant_connect(config.POSTGRES_DB, config.STAR_COM_APP_USER)
    grant_connect(config.MOCK_IAM_POSTGRES_DB, config.MOCK_IAM_POSTGRES_USER)

    grant_schema_privileges(config.POSTGRES_DB, config.STAR_COM_APP_USER)
    grant_schema_privileges(config.MOCK_IAM_POSTGRES_DB, config.MOCK_IAM_POSTGRES_USER)

    print("已初始化：star_mock_iam 库 + 两个非超级用户及库内权限（含跨库 CONNECT 隔离）")


if __name__ == "__main__":
    main()
