from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class Department(BaseModel):
    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint("code"),
        CheckConstraint("parent_id <> id", name="not_own_parent"),
        Index("ix_departments_parent_id", "parent_id"),
        {"comment": "组织部门及上下级关系，用于员工归属和知识访问范围判断"},
    )

    code: Mapped[str] = mapped_column(String(64), comment="部门的唯一业务编码")
    name: Mapped[str] = mapped_column(String(128), comment="界面展示的部门名称")
    parent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), comment="上级部门，顶层部门留空"
    )
    is_active: Mapped[bool] = mapped_column(server_default=text("true"), comment="部门是否启用")


class Employee(BaseModel):
    __tablename__ = "employees"

    employee_no: Mapped[str] = mapped_column(String(32), comment="工号，用于匹配已认证的员工身份")
    display_name: Mapped[str] = mapped_column(String(100), comment="界面展示的员工姓名")
    email: Mapped[str] = mapped_column(String(254), comment="工作邮箱，忽略大小写后仍须唯一")
    department_id: Mapped[UUID] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), comment="员工当前所属部门"
    )
    manager_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), comment="直属主管，用于分配主管审批"
    )
    title: Mapped[str | None] = mapped_column(String(100), comment="员工岗位名称")
    status: Mapped[str] = mapped_column(String(20), server_default="ACTIVE", comment="员工账号状态")
    authz_version: Mapped[int] = mapped_column(
        BigInteger, server_default=text("0"), comment="权限变化时递增，用于区分新旧缓存"
    )

    __table_args__ = (
        UniqueConstraint("employee_no"),
        CheckConstraint("status IN ('ACTIVE', 'INACTIVE', 'ON_LEAVE')", name="status"),
        CheckConstraint("manager_id <> id", name="not_own_manager"),
        CheckConstraint("authz_version >= 0", name="authz_version"),
        Index("ix_employees_lower_email", func.lower(email), unique=True),
        Index("ix_employees_department_status", "department_id", "status"),
        Index("ix_employees_manager_status", "manager_id", "status"),
        {"comment": "服务台的员工身份、所属部门和直属主管"},
    )
