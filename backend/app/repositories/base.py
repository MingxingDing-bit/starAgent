"""通用 Repository 基类：封装单表的数据访问，不承载业务逻辑。"""

from typing import Any, TypeVar
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository:
    """持有 SQLAlchemy 会话，提供最小 CRUD。事务边界由 Service 层或依赖管理。"""

    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, obj: ModelT) -> ModelT:
        self.session.add(obj)
        return obj

    def get(self, model: type[ModelT], id: UUID | int) -> ModelT | None:
        return self.session.get(model, id)

    def flush(self) -> None:
        self.session.flush()
