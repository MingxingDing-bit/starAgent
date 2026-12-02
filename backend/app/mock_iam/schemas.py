"""模拟企业权限服务的请求/响应模型。"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class GrantRequest(BaseModel):
    """授权请求。valid_until 必须晚于 valid_from，模拟 7 天 VPN 的实际生效窗口。"""

    idempotency_key: str = Field(max_length=160, description="调用方传入的幂等键")
    employee_external_id: str = Field(max_length=64, description="合成员工稳定标识")
    resource_key: str = Field(max_length=128, description="模拟资源编码")
    valid_from: datetime = Field(description="模拟实际生效时间")
    valid_until: datetime = Field(description="模拟权限有效期终点")


class RevokeRequest(BaseModel):
    """回收请求。按员工 + 资源定位唯一 ACTIVE 授权后回收。"""

    idempotency_key: str = Field(max_length=160, description="调用方传入的幂等键")
    employee_external_id: str = Field(max_length=64, description="合成员工稳定标识")
    resource_key: str = Field(max_length=128, description="模拟资源编码")


class GrantView(BaseModel):
    """授权视图：用于查询授权起止时间与当前状态。"""

    model_config = ConfigDict(from_attributes=True)

    grant_id: UUID
    employee_external_id: str
    resource_key: str
    status: str
    valid_from: datetime
    valid_until: datetime
    created_by_idempotency_key: str
    revoked_at: datetime | None = None
    revoked_by_idempotency_key: str | None = None


class OperationView(BaseModel):
    """操作视图：按幂等键查询授权/回收的处理结果。"""

    model_config = ConfigDict(from_attributes=True)

    idempotency_key: str
    operation_type: str
    status: str
    request_hash: str
    employee_external_id: str
    resource_key: str
    grant_id: UUID | None = None
    error_code: str | None = None
    error_message: str | None = None
    completed_at: datetime | None = None
