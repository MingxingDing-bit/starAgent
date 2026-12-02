from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BaseModel, IdentityPrimaryKey, JsonObject, Versioned


class AccessGrant(Versioned, BaseModel):
    __tablename__ = "access_grants"
    __table_args__ = (
        #表级约束声明
        UniqueConstraint("source_request_id"),
        CheckConstraint(
            "status IN ('PENDING', 'ACTIVE', 'GRANT_FAILED', 'REVOKE_PENDING', 'REVOKED', "
            "'REVOKE_FAILED')",
            name="status",
        ),
        CheckConstraint(
            "(valid_from IS NULL AND valid_until IS NULL) OR "
            "(valid_from IS NOT NULL AND valid_until IS NOT NULL AND valid_until > valid_from)",
            name="valid_window",
        ),
        CheckConstraint(
            "status NOT IN ('ACTIVE', 'REVOKE_PENDING', 'REVOKED', 'REVOKE_FAILED') "
            "OR (valid_from IS NOT NULL AND valid_until IS NOT NULL)",
            name="effective_window_required",
        ),
        CheckConstraint("status <> 'ACTIVE' OR granted_at IS NOT NULL", name="granted_at"),
        CheckConstraint(
            "status <> 'REVOKED' OR (revoked_at IS NOT NULL AND revoke_reason IS NOT NULL)",
            name="revocation_required",
        ),
        CheckConstraint(
            "revoke_reason IN ('EXPIRED', 'MANUAL', 'REQUEST_CANCELLED', 'SECURITY')",
            name="revoke_reason",
        ),
        CheckConstraint("version > 0", name="version"),
        Index("ix_access_grants_employee_resource_status", "employee_id", "resource_id", "status"),
        Index("ix_access_grants_provider_grant_id", "provider_grant_id"),
        # 待回收和回收失败仍可能占用外部权限，需要继续阻止重复授权。
        Index(
            "uq_access_grants_live_employee_resource",
            "employee_id",
            "resource_id",
            unique=True,
            postgresql_where=text(
                "status IN ('PENDING', 'ACTIVE', 'REVOKE_PENDING', 'REVOKE_FAILED')"
            ),
        ),
        Index("ix_access_grants_expiry", "valid_until", postgresql_where=text("status = 'ACTIVE'")),
        {"comment": "从服务台视角记录权限发放、实际有效期和回收结果"},
    )

    employee_id: Mapped[UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), comment="接收权限的员工"
    )
    resource_id: Mapped[UUID] = mapped_column(
        ForeignKey("access_resources.id", ondelete="RESTRICT"), comment="授予访问权限的资源"
    )
    source_request_id: Mapped[UUID] = mapped_column(
        ForeignKey("service_requests.id", ondelete="RESTRICT"), comment="产生本授权的服务申请"
    )
    status: Mapped[str] = mapped_column(
        String(24), server_default="PENDING", comment="授权与回收状态，确认回收成功才记为 REVOKED"
    )
    valid_from: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="外部权限系统确认的实际生效时间"
    )
    valid_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="实际生效时间加申请时长，用于到期回收扫描"
    )
    provider_grant_id: Mapped[str | None] = mapped_column(String(128), comment="提供方返回的授权编号")
    granted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="记录授权成功的时间"
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="确认回收成功的时间"
    )
    revoke_reason: Mapped[str | None] = mapped_column(String(32), comment="触发回收的业务原因")
    last_error: Mapped[str | None] = mapped_column(Text, comment="最近一次授权或回收错误的脱敏摘要")


class ExecutionTask(Versioned, BaseModel):
    __tablename__ = "execution_tasks"
    __table_args__ = (
        UniqueConstraint("idempotency_key"),
        CheckConstraint(
            "task_type IN ('GRANT_ACCESS', 'REVOKE_ACCESS', 'INSTALL_SOFTWARE')", name="type"
        ),
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'RETRY_WAIT', 'SUCCEEDED', "
            "'DEAD_LETTER', 'CANCELLED')",
            name="status",
        ),
        CheckConstraint(
            "max_attempts > 0 AND attempt_count BETWEEN 0 AND max_attempts", name="attempt_budget"
        ),
        CheckConstraint(
            "task_type NOT IN ('GRANT_ACCESS', 'REVOKE_ACCESS') OR grant_id IS NOT NULL",
            name="grant_required",
        ),
        CheckConstraint(
            "status <> 'RUNNING' OR (lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL)",
            name="running_lease",
        ),
        CheckConstraint("status <> 'SUCCEEDED' OR completed_at IS NOT NULL", name="completed_at"),
        CheckConstraint("version > 0", name="version"),
        # 每条授权的同类任务只创建一次，重试记录在 execution_attempts。
        Index(
            "uq_execution_tasks_grant_type",
            "grant_id",
            "task_type",
            unique=True,
            postgresql_where=text("grant_id IS NOT NULL"),
        ),
        Index(
            "ix_execution_tasks_ready",
            "status",
            "next_attempt_at",
            postgresql_where=text("status IN ('PENDING', 'RETRY_WAIT')"),
        ),
        Index(
            "ix_execution_tasks_lease",
            "lease_expires_at",
            postgresql_where=text("status = 'RUNNING'"),
        ),
        Index("ix_execution_tasks_request_created", "request_id", "created_at"),
        Index("ix_execution_tasks_external_operation_id", "external_operation_id"),
        {"comment": "持久化的授权、回收和软件安装任务，供 Worker 领取与重试"},
    )

    request_id: Mapped[UUID] = mapped_column(
        ForeignKey("service_requests.id", ondelete="RESTRICT"), comment="触发任务的服务申请"
    )
    grant_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("access_grants.id", ondelete="RESTRICT"), comment="授权或回收所操作的权限记录"
    )
    task_type: Mapped[str] = mapped_column(String(32), comment="授权、回收或软件安装")
    status: Mapped[str] = mapped_column(
        String(24), server_default="PENDING", comment="任务状态，包含等待重试和重试耗尽"
    )
    idempotency_key: Mapped[str] = mapped_column(String(160), comment="外部调用重试时原样复用的幂等键")
    attempt_count: Mapped[int] = mapped_column(
        server_default=text("0"), comment="已记录的执行尝试次数"
    )
    max_attempts: Mapped[int] = mapped_column(server_default=text("3"), comment="允许的尝试总次数")
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="最早可以领取任务的时间"
    )
    lease_owner: Mapped[str | None] = mapped_column(String(128), comment="当前领取任务的 Worker 标识")
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="任务租约到期时间，过期后可由恢复流程处理"
    )
    external_operation_id: Mapped[str | None] = mapped_column(
        String(128), comment="外部系统返回的操作编号，用于查询与对账"
    )
    request_payload: Mapped[JsonObject] = mapped_column(
        JSONB(none_as_null=True), server_default=text("'{}'::jsonb"), comment="已校验和脱敏的执行参数"
    )
    result_payload: Mapped[JsonObject | None] = mapped_column(
        JSONB(none_as_null=True), comment="脱敏后的任务执行结果"
    )
    last_error_code: Mapped[str | None] = mapped_column(String(64), comment="最近一次任务错误码")
    last_error_message: Mapped[str | None] = mapped_column(Text, comment="最近一次任务错误的脱敏摘要")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), comment="任务开始时间")
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="任务完成时间"
    )


class ExecutionAttempt(IdentityPrimaryKey, Base):
    __tablename__ = "execution_attempts"
    __table_args__ = (
        UniqueConstraint("task_id", "attempt_no"),
        CheckConstraint("attempt_no > 0", name="attempt_no"),
        CheckConstraint("status IN ('RUNNING', 'SUCCEEDED', 'FAILED', 'UNKNOWN')", name="status"),
        CheckConstraint("http_status BETWEEN 100 AND 599", name="http_status"),
        CheckConstraint("duration_ms >= 0", name="duration_ms"),
        {"comment": "外部工具的逐次调用记录，保留失败和结果未知的尝试"},
    )

    task_id: Mapped[UUID] = mapped_column(
        ForeignKey("execution_tasks.id", ondelete="RESTRICT"), comment="所属的逻辑执行任务"
    )
    attempt_no: Mapped[int] = mapped_column(comment="任务内的尝试序号，从 1 开始")
    status: Mapped[str] = mapped_column(
        String(16), comment="本次调用状态，超时且无法判断外部结果时记录为 UNKNOWN"
    )
    provider_request_id: Mapped[str | None] = mapped_column(String(128), comment="提供方的请求编号")
    http_status: Mapped[int | None] = mapped_column(comment="HTTP 响应状态码，未收到响应时留空")
    request_payload: Mapped[JsonObject | None] = mapped_column(
        JSONB(none_as_null=True), comment="本次调用发送的脱敏请求"
    )
    response_payload: Mapped[JsonObject | None] = mapped_column(
        JSONB(none_as_null=True), comment="本次调用收到的脱敏响应"
    )
    error_code: Mapped[str | None] = mapped_column(String(64), comment="本次尝试的错误码")
    error_message: Mapped[str | None] = mapped_column(Text, comment="本次尝试的脱敏错误信息")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), comment="本次调用开始时间")
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="本次调用结束时间"
    )
    duration_ms: Mapped[int | None] = mapped_column(comment="本次调用耗时，单位为毫秒")
