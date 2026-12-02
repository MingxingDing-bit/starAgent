"""模拟 SSO / 签名 JWT 的最小认证契约。

V1 不自建密码系统：模拟身份服务（star_mock_iam）签发短期 JWT，后端只验证
签名、issuer、audience、expiry，再用 sub（employee_no）解析员工。
真实企业接入时替换 IdP 适配器，不改变业务表。

安全边界：身份只能来自经过签名的 token，任何请求体中的 employee_id /
department_id 都不能覆盖认证身份。
"""

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.core.config import config

_bearer = HTTPBearer(auto_error=False)


def create_access_token(
    employee_no: str,
    *,
    extra_claims: dict[str, Any] | None = None,
    expires_minutes: int | None = None,
) -> str:
    """供模拟身份服务签发短期 JWT。sub 即员工编号。"""
    now = datetime.now(timezone.utc)
    ttl = expires_minutes if expires_minutes is not None else config.JWT_EXPIRE_MINUTES
    payload: dict[str, Any] = {
        "sub": employee_no,
        "iss": config.JWT_ISSUER,
        "aud": config.JWT_AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=ttl),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, config.JWT_SECRET_KEY, algorithm=config.JWT_ALGORITHM)


def decode_token(token: str) -> dict[str, Any]:
    """验证签名与声明，失败时抛 JWTError。返回原始 claims。"""
    return jwt.decode(
        token,
        config.JWT_SECRET_KEY,
        algorithms=[config.JWT_ALGORITHM],
        audience=config.JWT_AUDIENCE,
        issuer=config.JWT_ISSUER,
    )


def get_current_employee(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    """FastAPI 依赖：从 Bearer token 解析当前员工编号，拒绝伪造身份。"""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少 Bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        claims = decode_token(credentials.credentials)
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效或过期的 token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    employee_no = claims.get("sub")
    if not employee_no:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="token 缺少 sub 声明",
        )
    return employee_no
