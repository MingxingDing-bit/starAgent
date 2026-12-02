from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy import UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel, JsonObject, Versioned


class Ticket(Versioned, BaseModel):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("ticket_no"),
        UniqueConstraint("source_request_id"),
        CheckConstraint(
            "status IN ('OPEN', 'TRIAGED', 'IN_PROGRESS', 'WAITING_USER', 'RESOLVED', 'CLOSED', "
            "'CANCELLED')",
            name="status",
        ),
        CheckConstraint("priority IN ('LOW', 'MEDIUM', 'HIGH', 'URGENT')", name="priority"),
        CheckConstraint("category IN ('VPN', 'SOFTWARE', 'ACCESS', 'OTHER')", name="category"),
        CheckConstraint("jsonb_typeof(attempted_actions) = 'array'", name="actions_array"),
        CheckConstraint("status <> 'RESOLVED' OR resolved_at IS NOT NULL", name="resolved_at"),
        CheckConstraint("status <> 'CLOSED' OR closed_at IS NOT NULL", name="closed_at"),
        CheckConstraint("version > 0", name="version"),
        Index("ix_tickets_status_priority_created", "status", "priority", "created_at"),
        Index("ix_tickets_assignee_status", "assignee_id", "status"),
        Index("ix_tickets_requester_created", "requester_id", text("created_at DESC")),
        {"comment": "需人工处理的服务台工单，保留已经尝试的排障操作和处理结果"},
    )

    ticket_no: Mapped[str] = mapped_column(String(32), comment="用于查询工单的业务编号")
    source_request_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("service_requests.id", ondelete="RESTRICT", use_alter=True),
        comment="触发工单的申请，手工建单可留空",
    )
    requester_id: Mapped[UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), comment="工单的请求员工"
    )
    assignee_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), comment="当前负责处理的员工"
    )
    status: Mapped[str] = mapped_column(String(24), server_default="OPEN", comment="工单处理状态")
    priority: Mapped[str] = mapped_column(
        String(12), server_default="MEDIUM", comment="用于人工分派和处理排序的优先级"
    )
    category: Mapped[str] = mapped_column(String(32), comment="用于分派的故障或服务类别")
    subject: Mapped[str] = mapped_column(String(255), comment="工单列表展示的问题标题")
    description: Mapped[str] = mapped_column(Text, comment="故障现象和请求内容")
    attempted_actions: Mapped[list[JsonObject]] = mapped_column(
        JSONB(none_as_null=True),
        server_default=text("'[]'::jsonb"),
        comment="排障步骤及每步结果的数组，供人工接手时查看",
    )
    failure_context: Mapped[JsonObject] = mapped_column(
        JSONB(none_as_null=True), server_default=text("'{}'::jsonb"), comment="脱敏后的诊断和错误上下文"
    )
    resolution: Mapped[str | None] = mapped_column(Text, comment="人工记录的解决办法和结果")
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="问题解决时间"
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="工单关闭时间"
    )
