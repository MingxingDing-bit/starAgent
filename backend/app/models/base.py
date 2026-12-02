from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, Identity, MetaData, func, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

# 约束名保持稳定，方便 Alembic 在回退迁移时定位并删除约束。
CONSTRAINT_NAMES = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
}

JsonObject = dict[str, Any]


class Base(DeclarativeBase):
    """服务台数据库 star_com 的模型注册入口。"""

    metadata = MetaData(naming_convention=CONSTRAINT_NAMES)


class MockIAMBase(DeclarativeBase):
    """模拟权限数据库的模型注册入口，供独立的 Alembic 迁移使用。"""

    metadata = MetaData(naming_convention=CONSTRAINT_NAMES)


class UUIDPrimaryKey:
    id: Mapped[UUID] = mapped_column(
        PG_UUID(), primary_key=True, server_default=func.gen_random_uuid(), comment="记录的唯一标识"
    )


class IdentityPrimaryKey:
    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True, comment="数据库生成的流水编号"
    )


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="记录创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        comment="记录的最近更新时间",
    )


class Versioned:
    version: Mapped[int] = mapped_column(server_default=text("1"), comment="并发更新的乐观锁版本号")

    # ORM 刷新时用旧版本匹配更新，防止两个操作者互相覆盖。批量 SQL 需自行校验版本。
    @declared_attr.directive
    def __mapper_args__(cls) -> dict[str, Any]:
        return {"version_id_col": cls.version}


class BaseModel(UUIDPrimaryKey, Timestamps, Base):
    __abstract__ = True
