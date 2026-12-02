"""模拟企业权限服务的核心业务逻辑：幂等授权/回收 + 故障注入。

幂等语义（见 docs/architecture §4.6）：
- 相同 idempotency_key + 相同请求体 -> 返回第一次结果，不重复授权；
- 相同 idempotency_key + 不同请求体 -> 409；
- 提交前故障（500）必须回滚且不持久化终态，同 key 后续可重试；
- 提交后断连时 operation 必须已是 SUCCEEDED，调用方按 key 查询即可恢复。
"""

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.mock_iam.schemas import GrantRequest, GrantView, OperationView, RevokeRequest
from app.models.mock_iam import MockIAMGrant, MockIAMOperation


class DisconnectAfterCommitError(Exception):
    """提交成功后主动断开连接，模拟「成功后断连」。

    数据已落库（operation=SUCCEEDED），但调用方拿不到成功响应，需按 key 查询恢复。
    """


@dataclass
class FaultSpec:
    """故障注入规格，由路由层从 X-Mock-Fault 请求头解析，仅用于测试/演示。"""

    delay_ms: int = 0  # 处理前延迟的毫秒数
    error_before_commit: bool = False  # 提交前抛 500（事务回滚，可重试）
    error_after_commit: bool = False  # 提交后断连（数据已提交，按 key 查询恢复）


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _request_hash(request: BaseModel) -> str:
    """对请求体做规范化序列化后取 SHA-256，用于识别「同 key 不同请求体」。"""
    payload = request.model_dump(mode="json")
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _to_grant_view(grant: MockIAMGrant) -> GrantView:
    return GrantView(
        grant_id=grant.id,
        employee_external_id=grant.employee_external_id,
        resource_key=grant.resource_key,
        status=grant.status,
        valid_from=grant.valid_from,
        valid_until=grant.valid_until,
        created_by_idempotency_key=grant.created_by_idempotency_key,
        revoked_at=grant.revoked_at,
        revoked_by_idempotency_key=grant.revoked_by_idempotency_key,
    )


def _to_operation_view(operation: MockIAMOperation) -> OperationView:
    return OperationView(
        idempotency_key=operation.idempotency_key,
        operation_type=operation.operation_type,
        status=operation.status,
        request_hash=operation.request_hash,
        employee_external_id=operation.employee_external_id,
        resource_key=operation.resource_key,
        grant_id=operation.grant_id,
        error_code=operation.error_code,
        error_message=operation.error_message,
        completed_at=operation.completed_at,
    )


def _find_operation(db: Session, idempotency_key: str) -> MockIAMOperation | None:
    return (
        db.query(MockIAMOperation)
        .filter(MockIAMOperation.idempotency_key == idempotency_key)
        .first()
    )


def grant(db: Session, request: GrantRequest, fault: FaultSpec | None = None) -> GrantView:
    """幂等授权：同一事务内写入 grant(ACTIVE) 与 operation(SUCCEEDED)。"""
    fault = fault or FaultSpec()
    request_hash = _request_hash(request)

    # 幂等：同 key 已处理过则直接返回第一次结果。
    existing = _find_operation(db, request.idempotency_key)
    if existing is not None:
        if existing.request_hash != request_hash:
            raise HTTPException(status_code=409, detail="idempotency_key 已用于不同的请求体")
        grant_row = db.get(MockIAMGrant, existing.grant_id) if existing.grant_id else None
        return _to_grant_view(grant_row)

    # 延迟注入：模拟外部系统慢响应。
    if fault.delay_ms:
        time.sleep(fault.delay_ms / 1000.0)

    grant_row = MockIAMGrant(
        employee_external_id=request.employee_external_id,
        resource_key=request.resource_key,
        status="ACTIVE",
        valid_from=request.valid_from,
        valid_until=request.valid_until,
        created_by_idempotency_key=request.idempotency_key,
    )
    db.add(grant_row)
    try:
        # 部分唯一索引 uq_mock_iam_grants_active_employee_resource 会阻止重复 ACTIVE 授权。
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该员工对该资源已有 ACTIVE 授权") from exc

    operation = MockIAMOperation(
        idempotency_key=request.idempotency_key,
        operation_type="GRANT",
        request_hash=request_hash,
        employee_external_id=request.employee_external_id,
        resource_key=request.resource_key,
        status="SUCCEEDED",
        grant_id=grant_row.id,
        completed_at=_now(),
    )
    db.add(operation)

    # 提交前 500：事务回滚，operation 与 grant 均不落库，同 key 可重试。
    if fault.error_before_commit:
        raise HTTPException(status_code=500, detail="模拟瞬时故障（提交前）")

    db.commit()

    # 提交后断连：数据已落库为 SUCCEEDED，调用方按 key 查询可恢复。
    if fault.error_after_commit:
        raise DisconnectAfterCommitError()

    return _to_grant_view(grant_row)


def revoke(db: Session, request: RevokeRequest, fault: FaultSpec | None = None) -> GrantView:
    """幂等回收：将员工+资源对应的 ACTIVE 授权置为 REVOKED。"""
    fault = fault or FaultSpec()
    request_hash = _request_hash(request)

    existing = _find_operation(db, request.idempotency_key)
    if existing is not None:
        if existing.request_hash != request_hash:
            raise HTTPException(status_code=409, detail="idempotency_key 已用于不同的请求体")
        grant_row = db.get(MockIAMGrant, existing.grant_id) if existing.grant_id else None
        return _to_grant_view(grant_row)

    if fault.delay_ms:
        time.sleep(fault.delay_ms / 1000.0)

    grant_row = (
        db.query(MockIAMGrant)
        .filter(
            MockIAMGrant.employee_external_id == request.employee_external_id,
            MockIAMGrant.resource_key == request.resource_key,
            MockIAMGrant.status == "ACTIVE",
        )
        .first()
    )
    if grant_row is None:
        raise HTTPException(status_code=404, detail="无 ACTIVE 授权可回收")

    grant_row.status = "REVOKED"
    grant_row.revoked_at = _now()
    grant_row.revoked_by_idempotency_key = request.idempotency_key

    operation = MockIAMOperation(
        idempotency_key=request.idempotency_key,
        operation_type="REVOKE",
        request_hash=request_hash,
        employee_external_id=request.employee_external_id,
        resource_key=request.resource_key,
        status="SUCCEEDED",
        grant_id=grant_row.id,
        completed_at=_now(),
    )
    db.add(operation)

    if fault.error_before_commit:
        raise HTTPException(status_code=500, detail="模拟瞬时故障（提交前）")

    db.commit()

    if fault.error_after_commit:
        raise DisconnectAfterCommitError()

    return _to_grant_view(grant_row)


def get_operation(db: Session, idempotency_key: str) -> OperationView | None:
    """按幂等键查询操作结果，用于「成功后断连」的恢复。"""
    operation = _find_operation(db, idempotency_key)
    return _to_operation_view(operation) if operation else None


def list_grants(db: Session, employee_external_id: str) -> list[GrantView]:
    """查询某员工的全部授权记录。"""
    rows = (
        db.query(MockIAMGrant)
        .filter(MockIAMGrant.employee_external_id == employee_external_id)
        .order_by(MockIAMGrant.created_at)
        .all()
    )
    return [_to_grant_view(row) for row in rows]


def get_grant(db: Session, grant_id: UUID) -> GrantView | None:
    """按授权 ID 查询单条授权。"""
    row = db.get(MockIAMGrant, grant_id)
    return _to_grant_view(row) if row else None
