"""申请聚合根的 Service 层：承载业务规则，事务边界交给外层依赖统一提交/回滚。"""

from uuid import UUID

from sqlalchemy.orm import Session

from app.models.requests import ServiceRequest
from app.repositories.base import BaseRepository


class ServiceRequestService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.requests = BaseRepository(session)

    def create_draft(
        self,
        *,
        request_no: str,
        client_request_key: str,
        requester_id: UUID,
        request_type: str,
        summary: str,
    ) -> ServiceRequest:
        """创建草稿申请并 flush 以获得数据库生成的 id。

        不在此提交：commit/rollback 由 FastAPI 依赖 get_db 在请求结束后统一处理，
        保证同一业务操作要么整体成功、要么整体回滚。
        """
        request = ServiceRequest(
            request_no=request_no,
            client_request_key=client_request_key,
            requester_id=requester_id,
            request_type=request_type,
            summary=summary,
            status="DRAFT",
        )
        self.requests.add(request)
        self.requests.flush()
        return request
