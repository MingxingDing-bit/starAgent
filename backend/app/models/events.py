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

from app.models.base import Base, BaseModel, IdentityPrimaryKey, JsonObject


class AuditEvent(IdentityPrimaryKey, Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint(
            "actor_type IN ('EMPLOYEE', 'SYSTEM', 'WORKER', 'PROVIDER')", name="actor_type"
        ),
        CheckConstraint(
            "actor_type <> 'EMPLOYEE' OR actor_employee_id IS NOT NULL", name="employee_actor"
        ),
        Index("ix_audit_events_request_time", "request_id", "occurred_at"),
        Index("ix_audit_events_entity_time", "entity_type", "entity_id", "occurred_at"),
        Index(
            "ix_audit_events_trace",
            "trace_id",
            postgresql_where=text("trace_id IS NOT NULL"),
        ),
        Index("ix_audit_events_actor_time", "actor_employee_id", "occurred_at"),
        {"comment": "关键业务操作的追加式审计记录，用于追踪操作者、对象和结果"},
    )

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="审计事件发生时间"
    )
    request_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("service_requests.id", ondelete="RESTRICT"), comment="关联的申请，独立事件可留空"
    )
    actor_type: Mapped[str] = mapped_column(String(16), comment="区分员工、系统、Worker 和外部提供方")
    actor_employee_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), comment="实际操作的员工，员工事件必填"
    )
    action: Mapped[str] = mapped_column(String(64), comment="稳定的业务动作编码")
    entity_type: Mapped[str] = mapped_column(String(32), comment="本次操作涉及的业务实体类型")
    entity_id: Mapped[UUID | None] = mapped_column(comment="受影响实体的标识，和实体类型一起定位")
    success: Mapped[bool] = mapped_column(comment="本次操作是否成功")
    trace_id: Mapped[str | None] = mapped_column(String(64), comment="关联应用日志的链路标识")
    before_data: Mapped[JsonObject | None] = mapped_column(
        JSONB(none_as_null=True), comment="变更前的脱敏字段快照"
    )
    after_data: Mapped[JsonObject | None] = mapped_column(
        JSONB(none_as_null=True), comment="变更后的脱敏字段快照"
    )
    error_code: Mapped[str | None] = mapped_column(String(64), comment="失败时记录的错误码")
    error_message: Mapped[str | None] = mapped_column(Text, comment="失败时记录的脱敏错误摘要")


class OutboxEvent(BaseModel):
    __tablename__ = "outbox_events"
    __table_args__ = (
        UniqueConstraint("dedupe_key"),
        CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'RETRY_WAIT', 'PUBLISHED', 'DEAD_LETTER')",
            name="status",
        ),
        CheckConstraint(
            "max_attempts > 0 AND attempt_count BETWEEN 0 AND max_attempts", name="attempt_budget"
        ),
        CheckConstraint(
            "status <> 'PROCESSING' OR (lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL)",
            name="processing_lease",
        ),
        CheckConstraint("status <> 'PUBLISHED' OR published_at IS NOT NULL", name="published_at"),
        Index(
            "ix_outbox_events_ready",
            "status",
            "available_at",
            postgresql_where=text("status IN ('PENDING', 'RETRY_WAIT')"),
        ),
        Index(
            "ix_outbox_events_lease",
            "lease_expires_at",
            postgresql_where=text("status = 'PROCESSING'"),
        ),
        Index("ix_outbox_events_aggregate", "aggregate_type", "aggregate_id"),
        {"comment": "与业务变更同事务写入的异步事件，用于驱动索引同步和缓存失效"},
    )

    aggregate_type: Mapped[str] = mapped_column(String(32), comment="产生事件的业务对象类型")
    aggregate_id: Mapped[UUID] = mapped_column(comment="产生事件的业务对象标识")
    event_type: Mapped[str] = mapped_column(String(64), comment="用于分派处理器的事件编码")
    dedupe_key: Mapped[str] = mapped_column(
        String(160), comment="事件去重键，包含操作类型及对象版本"
    )
    payload: Mapped[JsonObject] = mapped_column(
        JSONB(none_as_null=True), comment="处理事件需要的定位信息和非敏感快照"
    )
    status: Mapped[str] = mapped_column(
        String(16), server_default="PENDING", comment="异步事件的派发、重试或完成状态"
    )
    attempt_count: Mapped[int] = mapped_column(server_default=text("0"), comment="已处理的尝试次数")
    max_attempts: Mapped[int] = mapped_column(server_default=text("10"), comment="允许的尝试总次数")
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="最早可以领取事件的时间"
    )
    lease_owner: Mapped[str | None] = mapped_column(String(128), comment="当前领取事件的 Worker 标识")
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="事件租约到期时间"
    )
    last_error: Mapped[str | None] = mapped_column(Text, comment="最近一次派发错误的脱敏摘要")
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="事件成功派发或处理的时间"
    )
