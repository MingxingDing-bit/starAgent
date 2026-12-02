from datetime import datetime
from uuid import UUID

from sqlalchemy import CHAR, CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy import UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import JsonObject, MockIAMBase, Timestamps, UUIDPrimaryKey, Versioned


class MockIAMOperation(UUIDPrimaryKey, Timestamps, MockIAMBase):
    __tablename__ = "mock_iam_operations"
    __table_args__ = (
        UniqueConstraint("idempotency_key"),
        CheckConstraint("operation_type IN ('GRANT', 'REVOKE')", name="type"),
        CheckConstraint("status IN ('PROCESSING', 'SUCCEEDED', 'FAILED')", name="status"),
        CheckConstraint(
            "status NOT IN ('SUCCEEDED', 'FAILED') OR completed_at IS NOT NULL",
            name="completed_at",
        ),
        Index("ix_mock_iam_operations_status_created", "status", "created_at"),
        {"comment": "模拟企业权限系统的操作台账，按幂等键记录授权和回收结果"},
    )

    idempotency_key: Mapped[str] = mapped_column(String(160), comment="调用方传入的操作幂等键")
    operation_type: Mapped[str] = mapped_column(String(16), comment="授权或回收操作")
    request_hash: Mapped[str] = mapped_column(CHAR(64), comment="请求内容摘要，用于识别同键不同请求")
    employee_external_id: Mapped[str] = mapped_column(String(64), comment="调用方提供的合成员工标识")
    resource_key: Mapped[str] = mapped_column(String(128), comment="模拟系统识别资源的编码")
    status: Mapped[str] = mapped_column(
        String(16), server_default="PROCESSING", comment="操作状态，FAILED 表示不可重试的业务失败"
    )
    grant_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("mock_iam_grants.id", ondelete="RESTRICT"), comment="本次操作对应的模拟授权"
    )
    response_payload: Mapped[JsonObject | None] = mapped_column(
        JSONB(none_as_null=True), comment="重复调用或按幂等键查询时返回的稳定结果"
    )
    error_code: Mapped[str | None] = mapped_column(String(64), comment="模拟系统返回的业务错误码")
    error_message: Mapped[str | None] = mapped_column(Text, comment="模拟系统返回的错误摘要")
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="操作到达终态的时间"
    )


class MockIAMGrant(Versioned, UUIDPrimaryKey, Timestamps, MockIAMBase):
    __tablename__ = "mock_iam_grants"
    __table_args__ = (
        UniqueConstraint("created_by_idempotency_key"),
        UniqueConstraint("revoked_by_idempotency_key"),
        CheckConstraint("status IN ('ACTIVE', 'REVOKED')", name="status"),
        CheckConstraint("valid_until > valid_from", name="valid_window"),
        CheckConstraint(
            "status <> 'REVOKED' OR "
            "(revoked_at IS NOT NULL AND revoked_by_idempotency_key IS NOT NULL)",
            name="revocation_required",
        ),
        CheckConstraint("version > 0", name="version"),
        Index(
            "uq_mock_iam_grants_active_employee_resource",
            "employee_external_id",
            "resource_key",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
        Index(
            "ix_mock_iam_grants_expiry",
            "valid_until",
            postgresql_where=text("status = 'ACTIVE'"),
        ),
        {"comment": "模拟企业权限系统中的实际权限状态，独立于服务台的授权记录"},
    )

    employee_external_id: Mapped[str] = mapped_column(String(64), comment="取得权限的合成员工标识")
    resource_key: Mapped[str] = mapped_column(String(128), comment="已授予访问权限的模拟资源编码")
    status: Mapped[str] = mapped_column(
        String(16), server_default="ACTIVE", comment="模拟系统中已开通或已回收的状态"
    )
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), comment="模拟系统确认的实际生效时间"
    )
    valid_until: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), comment="模拟权限的有效期终点"
    )
    created_by_idempotency_key: Mapped[str] = mapped_column(
        String(160), comment="创建本授权的操作幂等键"
    )
    revoked_by_idempotency_key: Mapped[str | None] = mapped_column(
        String(160), comment="回收本授权的操作幂等键，尚未回收时留空"
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="模拟系统完成权限回收的时间"
    )
