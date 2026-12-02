from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel, JsonObject, Versioned


class AccessResource(BaseModel):
    __tablename__ = "access_resources"
    __table_args__ = (
        UniqueConstraint("code"),
        UniqueConstraint("provider", "provider_resource_key"),
        CheckConstraint("resource_type IN ('VPN', 'SOFTWARE', 'ENVIRONMENT')", name="type"),
        CheckConstraint("provider = 'MOCK'", name="provider"),
        CheckConstraint("default_duration_days > 0", name="default_duration"),
        CheckConstraint("max_duration_days > 0", name="max_duration"),
        CheckConstraint("default_duration_days <= max_duration_days", name="duration_order"),
        CheckConstraint("rule_version > 0", name="rule_version"),
        Index("ix_access_resources_type_active", "resource_type", "is_active"),
        {"comment": "VPN、软件和环境等可申请资源及后端执行的申请规则"},
    )

    code: Mapped[str] = mapped_column(String(64), comment="服务台内部的唯一资源编码")
    name: Mapped[str] = mapped_column(String(128), comment="用户可见的资源名称")
    resource_type: Mapped[str] = mapped_column(String(24), comment="资源类别，区分 VPN、软件和环境")
    description: Mapped[str | None] = mapped_column(Text, comment="资源用途及申请说明")
    provider: Mapped[str] = mapped_column(
        String(32), server_default="MOCK", comment="授权提供方，首版固定为模拟权限系统"
    )
    provider_resource_key: Mapped[str] = mapped_column(String(128), comment="提供方识别资源的编码")
    default_duration_days: Mapped[int | None] = mapped_column(comment="默认申请时长，单位为天")
    max_duration_days: Mapped[int | None] = mapped_column(comment="申请时长上限，单位为天")
    requires_manager_approval: Mapped[bool] = mapped_column(
        server_default=text("true"), comment="是否需要直属主管审批"
    )
    rule_version: Mapped[int] = mapped_column(
        server_default=text("1"), comment="结构化规则的版本，供申请快照记录"
    )
    policy_document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="RESTRICT", use_alter=True),
        comment="资源对应的制度文档版本",
    )
    attributes: Mapped[JsonObject] = mapped_column(
        JSONB(none_as_null=True), server_default=text("'{}'::jsonb"), comment="非核心扩展属性"
    )
    is_active: Mapped[bool] = mapped_column(
        server_default=text("true"), comment="资源是否开放申请"
    )


class ServiceRequest(Versioned, BaseModel):
    __tablename__ = "service_requests"

    request_no: Mapped[str] = mapped_column(String(32), comment="申请人可查询的业务编号")
    client_request_key: Mapped[str] = mapped_column(
        String(128), comment="同一员工的一次创建请求中可重复使用的幂等键"
    )
    requester_id: Mapped[UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), comment="发起申请的已认证员工"
    )
    request_type: Mapped[str] = mapped_column(String(32), comment="区分访问、软件安装和故障请求")
    resource_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("access_resources.id", ondelete="RESTRICT", use_alter=True),
        comment="本次申请的资源，草稿可留空",
    )
    status: Mapped[str] = mapped_column(
        String(32), server_default="DRAFT", comment="当前申请状态，从草稿到审批和执行结果"
    )
    summary: Mapped[str] = mapped_column(String(255), comment="供申请人和审批人确认的简要说明")
    justification: Mapped[str | None] = mapped_column(Text, comment="员工申请资源的业务用途")
    details: Mapped[JsonObject] = mapped_column(
        JSONB(none_as_null=True), server_default=text("'{}'::jsonb"), comment="各类申请特有的补充字段"
    )
    requested_duration_seconds: Mapped[int | None] = mapped_column(
        comment="期望访问时长，单位为秒，七天对应 604800 秒"
    )
    requested_start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="申请所依据的期望开始时间"
    )
    requested_end_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="申请所依据的期望结束时间，实际到期时间记在授权表"
    )
    policy_document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="RESTRICT", use_alter=True),
        comment="申请依据的主要制度文档版本",
    )
    policy_snapshot: Mapped[JsonObject | None] = mapped_column(
        JSONB(none_as_null=True), comment="提交时的规则版本和引用分块，供事后追溯"
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="员工确认申请内容的时间"
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="申请提交审批的时间"
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="申请处理成功的时间"
    )

    __table_args__ = (
        UniqueConstraint("request_no"),
        UniqueConstraint("requester_id", "client_request_key"),
        CheckConstraint("request_type IN ('ACCESS', 'SOFTWARE_INSTALL', 'INCIDENT')", name="type"),
        CheckConstraint(
            "status IN ('DRAFT', 'AWAITING_CONFIRMATION', 'PENDING_APPROVAL', 'APPROVED', "
            "'EXECUTING', 'COMPLETED', 'REJECTED', 'FAILED', 'CANCELLED')",
            name="status",
        ),
        CheckConstraint(
            # 草稿用于持久化追问进度，因此允许字段不全后直接取消。
            "status IN ('DRAFT', 'CANCELLED') OR request_type = 'INCIDENT' "
            "OR resource_id IS NOT NULL",
            name="resource_required",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'CANCELLED') OR request_type <> 'ACCESS' "
            "OR (requested_duration_seconds IS NOT NULL AND requested_start_at IS NOT NULL "
            "AND requested_end_at IS NOT NULL)",
            name="access_window_required",
        ),
        CheckConstraint("requested_duration_seconds > 0", name="duration_positive"),
        CheckConstraint(
            "requested_end_at IS NULL OR "
            "(requested_start_at IS NOT NULL AND requested_end_at > requested_start_at)",
            name="window_order",
        ),
        CheckConstraint(
            "EXTRACT(EPOCH FROM (requested_end_at - requested_start_at)) "
            "= requested_duration_seconds",
            name="duration_matches_window",
        ),
        CheckConstraint("status <> 'COMPLETED' OR completed_at IS NOT NULL", name="completed_at"),
        CheckConstraint("version > 0", name="version"),
        Index("ix_service_requests_requester_created", "requester_id", text("created_at DESC")),
        Index("ix_service_requests_status_updated", "status", "updated_at"),
        Index("ix_service_requests_type_status", "request_type", "status"),
        Index(
            "ix_service_requests_inflight",
            "status",
            "updated_at",
            postgresql_where=text("status IN ('PENDING_APPROVAL', 'APPROVED', 'EXECUTING')"),
        ),
        {"comment": "员工服务申请及其处理状态，申请主键也用于定位流程检查点"},
    )


class ApprovalStep(Versioned, BaseModel):
    __tablename__ = "approval_steps"
    __table_args__ = (
        UniqueConstraint("request_id", "step_no"),
        CheckConstraint("step_no > 0", name="step_no"),
        CheckConstraint("approval_type IN ('MANAGER', 'RESOURCE_OWNER', 'SECURITY')", name="type"),
        CheckConstraint(
            "status IN ('BLOCKED', 'PENDING', 'APPROVED', 'REJECTED', 'SKIPPED', 'CANCELLED')",
            name="status",
        ),
        CheckConstraint(
            "status NOT IN ('APPROVED', 'REJECTED') "
            "OR (decided_by_id IS NOT NULL AND decided_at IS NOT NULL)",
            name="decision_required",
        ),
        CheckConstraint("decided_by_id = approver_id", name="decision_actor"),
        CheckConstraint("version > 0", name="version"),
        Index("ix_approval_steps_approver_status_created", "approver_id", "status", "created_at"),
        Index("ix_approval_steps_request_status", "request_id", "status"),
        Index(
            "ix_approval_steps_pending",
            "approver_id",
            "created_at",
            postgresql_where=text("status = 'PENDING'"),
        ),
        {"comment": "服务申请的逐步审批记录，包含审批人和最终决定"},
    )

    request_id: Mapped[UUID] = mapped_column(
        ForeignKey("service_requests.id", ondelete="RESTRICT"), comment="本步骤对应的申请"
    )
    step_no: Mapped[int] = mapped_column(SmallInteger, comment="申请内的审批顺序，从 1 开始")
    approval_type: Mapped[str] = mapped_column(String(24), comment="主管、资源负责人或安全审批")
    approver_id: Mapped[UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), comment="提交申请时指定的审批人"
    )
    status: Mapped[str] = mapped_column(
        String(20), server_default="BLOCKED", comment="审批状态，进入待办时设为 PENDING"
    )
    decided_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), comment="实际操作的审批人，首版须为指定审批人"
    )
    decision_comment: Mapped[str | None] = mapped_column(Text, comment="审批意见或拒绝原因")
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="批准或拒绝操作的时间"
    )
