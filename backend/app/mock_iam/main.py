"""模拟企业权限系统（star_mock_iam）的 FastAPI 入口。

这是一个**独立**的 Web 应用，模拟真实世界里的「企业权限服务」外部系统：
- 拥有自己的数据库 star_mock_iam 和自己的非超级用户账号；
- Service Desk 只能通过 HTTP 访问它，不能直接跨库读写；
- 支持授权、回收、按幂等键查询、以及延迟/500/断连等故障注入。

所有页面与 OpenAPI 均明确标注「模拟企业权限系统」，避免与真实系统混淆。
"""

from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.mock_iam import service
from app.mock_iam.database import get_db
from app.mock_iam.schemas import GrantRequest, GrantView, OperationView, RevokeRequest
from app.mock_iam.service import DisconnectAfterCommitError, FaultSpec

# 文档标题/描述/版本：刻意强调「模拟」，OpenAPI 页面会原样展示。
app = FastAPI(
    title="模拟企业权限系统 (Mock Enterprise Permission Service)",
    description=(
        "独立部署的企业权限模拟服务。仅用于测试与演示，"
        "对外提供授权、回收、按幂等键查询等 HTTP 接口。"
    ),
    version="0.1.0",
)


@app.exception_handler(DisconnectAfterCommitError)
async def _disconnect_after_commit_handler(request, exc: DisconnectAfterCommitError):
    """「提交成功后断连」的落地：数据已提交为 SUCCEEDED，但响应主动丢失。

    对调用方而言这等价于网络断开——拿不到成功响应，必须按 idempotency_key
    重新查询 operation 才能确认结果。这里返回 500 并在响应体里说明恢复方式。
    """
    return JSONResponse(
        status_code=500,
        content={
            "detail": (
                "模拟断连：操作已成功提交，但响应在返回前丢失。"
                "请使用 GET /v1/operations/{idempotency_key} 查询最终结果。"
            ),
        },
    )


def _parse_fault(header: str | None) -> FaultSpec:
    """把 X-Mock-Fault 请求头解析为故障注入规格。

    仅用于测试/演示，格式为逗号分隔的开关，例如：
        X-Mock-Fault: delay=2000
        X-Mock-Fault: error-before-commit
        X-Mock-Fault: delay=500,error-after-commit
    未知开关会被静默忽略，保证正常请求不带该头时行为完全一致。
    """
    spec = FaultSpec()
    if not header:
        return spec

    for token in header.split(","):
        token = token.strip()
        if not token:
            continue
        if token.startswith("delay="):
            # 延迟注入：模拟外部系统慢响应，单位毫秒。
            try:
                spec.delay_ms = int(token.split("=", 1)[1])
            except ValueError:
                continue
        elif token == "error-before-commit":
            # 提交前 500：事务回滚，不落库，同 key 可重试。
            spec.error_before_commit = True
        elif token == "error-after-commit":
            # 提交后断连：数据已提交，按 key 查询可恢复。
            spec.error_after_commit = True
    return spec


@app.get("/health", tags=["health"], summary="存活探针")
def health() -> dict:
    """模拟服务的健康检查，不依赖数据库，仅确认进程存活。"""
    return {"status": "ok", "service": "模拟企业权限系统"}


@app.post("/v1/grants", response_model=GrantView, tags=["grants"], summary="授权（幂等）")
def create_grant(
    request: GrantRequest,
    x_mock_fault: str | None = Header(default=None, alias="X-Mock-Fault"),
    db: Session = Depends(get_db),
) -> GrantView:
    """为员工授予某资源的访问权限。

    幂等语义：相同 idempotency_key 重复调用只产生一份授权，直接返回首次结果；
    相同 key 携带不同请求体返回 409；提交前 500 回滚后可重试；
    提交后断连则按 key 查询到 SUCCEEDED。
    """
    fault = _parse_fault(x_mock_fault)
    return service.grant(db, request, fault)


@app.post("/v1/revokes", response_model=GrantView, tags=["grants"], summary="回收（幂等）")
def create_revoke(
    request: RevokeRequest,
    x_mock_fault: str | None = Header(default=None, alias="X-Mock-Fault"),
    db: Session = Depends(get_db),
) -> GrantView:
    """回收员工对某资源的 ACTIVE 授权，将状态置为 REVOKED。"""
    fault = _parse_fault(x_mock_fault)
    return service.revoke(db, request, fault)


@app.get(
    "/v1/employees/{employee_external_id}/grants",
    response_model=list[GrantView],
    tags=["grants"],
    summary="查询员工权限",
)
def list_employee_grants(
    employee_external_id: str,
    db: Session = Depends(get_db),
) -> list[GrantView]:
    """按员工稳定标识查询其全部授权记录（含历史与当前状态）。"""
    return service.list_grants(db, employee_external_id)


@app.get("/v1/grants/{grant_id}", response_model=GrantView, tags=["grants"], summary="查询单条授权")
def get_grant(grant_id: UUID, db: Session = Depends(get_db)) -> GrantView:
    """按授权 ID 查询单条授权，返回授权起止时间与当前状态。"""
    view = service.get_grant(db, grant_id)
    if view is None:
        raise HTTPException(status_code=404, detail="授权不存在")
    return view


@app.get(
    "/v1/operations/{idempotency_key}",
    response_model=OperationView,
    tags=["operations"],
    summary="按幂等键查询操作结果",
)
def get_operation(idempotency_key: str, db: Session = Depends(get_db)) -> OperationView:
    """按幂等键查询授权/回收操作的处理结果，用于「成功后断连」的恢复。"""
    view = service.get_operation(db, idempotency_key)
    if view is None:
        raise HTTPException(status_code=404, detail="操作不存在")
    return view
