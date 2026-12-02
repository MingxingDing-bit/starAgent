from datetime import datetime
from uuid import UUID

from sqlalchemy import CHAR, CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy import UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class KnowledgeDocument(BaseModel):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        UniqueConstraint("doc_key", "version"),
        CheckConstraint("version > 0", name="version"),
        CheckConstraint(
            "category IN ('IT_MANUAL', 'ACCESS_POLICY', 'TROUBLESHOOTING', 'INCIDENT_CASE')",
            name="category",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'IN_REVIEW', 'PUBLISHED', 'WITHDRAWN', 'ARCHIVED')",
            name="status",
        ),
        CheckConstraint("btrim(language) <> ''", name="language"),
        CheckConstraint(
            "(scope_type = 'ALL' AND scope_department_id IS NULL) OR "
            "(scope_type = 'DEPARTMENT' AND scope_department_id IS NOT NULL)",
            name="scope",
        ),
        CheckConstraint(
            "effective_until IS NULL OR "
            "(effective_from IS NOT NULL AND effective_until > effective_from)",
            name="effective_window",
        ),
        CheckConstraint(
            "status <> 'PUBLISHED' OR (approved_by_id IS NOT NULL AND published_at IS NOT NULL)",
            name="publication_required",
        ),
        # 同一逻辑文档可以保留历史版本，但检索只有一个现行发布版本。
        Index(
            "uq_knowledge_documents_published_doc_key",
            "doc_key",
            unique=True,
            postgresql_where=text("status = 'PUBLISHED'"),
        ),
        Index(
            "uq_knowledge_documents_open_ticket_draft",
            "source_ticket_id",
            unique=True,
            postgresql_where=text(
                "source_ticket_id IS NOT NULL AND status IN ('DRAFT', 'IN_REVIEW')"
            ),
        ),
        Index(
            "ix_knowledge_documents_status_category_published",
            "status",
            "category",
            text("published_at DESC"),
        ),
        Index("ix_knowledge_documents_scope", "scope_type", "scope_department_id"),
        Index("ix_knowledge_documents_source_ticket_id", "source_ticket_id"),
        {"comment": "知识文档的版本、来源、审核状态和访问范围"},
    )

    doc_key: Mapped[str] = mapped_column(String(128), comment="同一逻辑文档跨版本共用的标识")
    version: Mapped[int] = mapped_column(comment="同一文档下的内容版本，从 1 开始")
    title: Mapped[str] = mapped_column(String(255), comment="检索结果和引用中显示的标题")
    category: Mapped[str] = mapped_column(String(32), comment="区分手册、权限制度、排障资料和故障案例")
    language: Mapped[str] = mapped_column(
        String(16), server_default="zh-CN", comment="供检索索引同步使用的文档语言"
    )
    status: Mapped[str] = mapped_column(
        String(16), server_default="DRAFT", comment="审核与发布状态，检索仅使用已发布版本"
    )
    source_uri: Mapped[str | None] = mapped_column(Text, comment="可引用的原文地址，去除鉴权信息")
    source_note: Mapped[str | None] = mapped_column(Text, comment="自编、合法授权或合成数据的来源说明")
    checksum: Mapped[str] = mapped_column(CHAR(64), comment="原文的 SHA-256 校验值")
    scope_type: Mapped[str] = mapped_column(
        String(16), server_default="ALL", comment="知识可见范围，全员或指定部门"
    )
    scope_department_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), comment="部门限定的知识可见范围"
    )
    # 工单通过申请回指知识文档。建表后再添加此外键，可解除循环依赖。
    source_ticket_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("tickets.id", ondelete="RESTRICT", use_alter=True),
        comment="生成知识草稿的来源工单",
    )
    effective_from: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="文档适用期的起点"
    )
    effective_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="文档适用期的终点，留空表示无截止时间"
    )
    created_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), comment="草稿创建人，系统生成时可留空"
    )
    approved_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), comment="批准发布该版本的审核人"
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="当前版本的发布时间"
    )


class KnowledgeChunk(BaseModel):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_no"),
        CheckConstraint("chunk_no >= 0", name="chunk_no"),
        CheckConstraint("btrim(content) <> ''", name="content"),
        CheckConstraint("page_no > 0", name="page_no"),
        CheckConstraint("token_count > 0", name="token_count"),
        CheckConstraint("embedding_version > 0", name="embedding_version"),
        CheckConstraint("embedding_dim > 0", name="embedding_dim"),
        CheckConstraint(
            "embedding_status IN ('PENDING', 'INDEXED', 'FAILED', 'STALE', 'DELETED')",
            name="embedding_status",
        ),
        Index("ix_knowledge_chunks_document_hash", "document_id", "content_hash"),
        Index(
            "ix_knowledge_chunks_pending_embedding",
            "embedding_status",
            "updated_at",
            postgresql_where=text("embedding_status IN ('PENDING', 'FAILED', 'STALE')"),
        ),
        {"comment": "可供引用的文档分块正文及其 Milvus 向量同步状态，分块主键与 Milvus 一致"},
    )

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="RESTRICT"), comment="分块所属的文档版本"
    )
    chunk_no: Mapped[int] = mapped_column(comment="分块在当前文档版本内的顺序，从 0 开始")
    heading: Mapped[str | None] = mapped_column(String(255), comment="分块所在章节的标题")
    section_path: Mapped[str | None] = mapped_column(String(512), comment="用于引用的章节层级路径")
    page_no: Mapped[int | None] = mapped_column(comment="原文页码，无法取得时留空")
    content: Mapped[str] = mapped_column(Text, comment="引用时回 PostgreSQL 读取的分块正文")
    content_hash: Mapped[str] = mapped_column(CHAR(64), comment="分块正文的 SHA-256 校验值，用于对账")
    token_count: Mapped[int | None] = mapped_column(comment="分块的词元数，用于控制模型上下文长度")
    embedding_model: Mapped[str] = mapped_column(String(128), comment="生成向量所用的模型名称")
    embedding_version: Mapped[int] = mapped_column(
        server_default=text("1"), comment="生成向量的规则版本，同步到 Milvus"
    )
    embedding_dim: Mapped[int] = mapped_column(
        server_default=text("1024"), comment="向量维度，首版 BGE-M3 使用 1024 维"
    )
    embedding_status: Mapped[str] = mapped_column(
        String(16), server_default="PENDING", comment="分块向量在 Milvus 的同步状态"
    )
    indexed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="最近一次成功写入向量索引的时间"
    )
    last_error: Mapped[str | None] = mapped_column(Text, comment="最近一次向量同步错误的脱敏摘要")
