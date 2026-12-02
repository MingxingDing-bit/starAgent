"""使用本地 BGE-M3 和 Milvus 保存、检索知识分块的稠密与稀疏向量。"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from functools import cached_property
from pathlib import Path
from uuid import UUID

from pymilvus import AnnSearchRequest, DataType, MilvusClient, RRFRanker

from app.core.config import config


@dataclass(frozen=True)
class VectorChunk:
    """由 PostgreSQL 读取的分块及文档元数据，text 仅用于生成向量。"""

    chunk_id: UUID
    document_id: UUID
    doc_key: str
    document_version: int
    chunk_no: int
    doc_type: str
    content_hash: str
    updated_at_epoch: int  # UTC 时间戳，单位为毫秒
    text: str
    language: str = "zh-CN"
    scope_type: str = "ALL"
    department_id: UUID | None = None
    is_active: bool = False  # 草稿先入库，发布后由业务层传 True
    embedding_model: str = "BAAI/bge-m3"
    embedding_version: int = 1


class VectorStore:
    def __init__(
        self,
        collection_name: str = config.MILVUS_COLLECTION,   #集合名
        host: str = config.MILVUS_HOST,
        port: int = config.MILVUS_PORT,
        database: str = config.MILVUS_DB_NAME,
        *,
        model_path: str | Path = config.EMBEDDING_MODEL,    #嵌入模型路径
    ) -> None:
        self.uri = f"http://{host}:{port}"
        self.database = database
        self.collection_name = collection_name
        self.dimension = config.MILVUS_VECTOR_SIZE
        self.model_path = Path(model_path)

    @cached_property
    def client(self) -> MilvusClient:
        return MilvusClient(uri=self.uri, db_name=self.database, timeout=10)

    @cached_property
    def embedding_model(self):
        # 首次生成向量时才载入权重，初始化 Collection 不占用显存。
        from FlagEmbedding import BGEM3FlagModel
        from torch.cuda import is_available

        model_path = self.model_path.resolve()
        if not model_path.is_dir():
            raise FileNotFoundError(f"BGE-M3 模型目录不存在：{model_path}")
        use_cuda = is_available()
        return BGEM3FlagModel(
            str(model_path), devices="cuda:0" if use_cuda else "cpu", use_fp16=use_cuda
        )

    def ensure_collection(self) -> None:
        """显式初始化数据库和双向量 Collection，可重复执行。"""
        if self.database != "default":
            admin = MilvusClient(uri=self.uri, timeout=10)
            try:
                if self.database not in admin.list_databases():
                    admin.create_database(self.database)
            finally:
                admin.close()

        schema = self._schema()
        if self.client.has_collection(self.collection_name):
            existing = self.client.describe_collection(self.collection_name)
            #返回结果是一个数据库介绍的字典
            existing_fields = {field["name"]: field["type"] for field in existing["fields"]}
            required_fields = {field.name: field.dtype for field in schema.fields}
            if existing_fields != required_fields:
                raise ValueError(
                    f"Collection {self.collection_name} 的字段与双向量设计不符，"
                    "请使用新的 Collection 名并从 PostgreSQL 回填。"
                )
            dense_field = next(f for f in existing["fields"] if f["name"] == "dense_vector")
            if int(dense_field["params"]["dim"]) != self.dimension:
                raise ValueError(f"Collection {self.collection_name} 的稠密向量维度不匹配。")
            self.client.load_collection(self.collection_name)
            return

        indexes = self.client.prepare_index_params()
        indexes.add_index(
            field_name="dense_vector",
            index_type="HNSW",
            metric_type="COSINE",
            params={"M": 16, "efConstruction": 200},
        )
        # BGE-M3 输出词元权重，用内积计算稀疏相似度。
        indexes.add_index(
            field_name="sparse_vector", index_type="SPARSE_INVERTED_INDEX", metric_type="IP"
        )
        for field in ("document_id", "department_id"):
            indexes.add_index(field_name=field, index_type="INVERTED")    #针对标量字段的倒排索引
        for field in ("doc_type", "scope_type", "is_active", "embedding_version"):
            indexes.add_index(field_name=field, index_type="AUTOINDEX")   #自动选择索引
        self.client.create_collection(self.collection_name, schema=schema, index_params=indexes)

    def _schema(self):
        schema = MilvusClient.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("chunk_id", DataType.VARCHAR, max_length=36, is_primary=True)
        for name, length in {
            "document_id": 36,
            "doc_key": 128,
            "doc_type": 32,
            "language": 16,
            "scope_type": 16,
            "department_id": 36,
            "content_hash": 64,
            "embedding_model": 128,
        }.items():
            schema.add_field(name, DataType.VARCHAR, max_length=length)
        schema.add_field("document_version", DataType.INT64)
        schema.add_field("chunk_no", DataType.INT32)
        schema.add_field("embedding_version", DataType.INT32)
        schema.add_field("updated_at_epoch", DataType.INT64)
        schema.add_field("is_active", DataType.BOOL)
        schema.add_field("dense_vector", DataType.FLOAT_VECTOR, dim=self.dimension)
        schema.add_field("sparse_vector", DataType.SPARSE_FLOAT_VECTOR)
        return schema

    def _encode(self, texts: list[str]) -> list[tuple[list[float], dict[int, float]]]:
        if any(not entry.strip() for entry in texts):
            raise ValueError("待编码的文本不能为空。")
        output = self.embedding_model.encode(
            texts,
            batch_size=16,
            max_length=8192,
            return_dense=True,
            return_sparse=True,
            return_colbert_vecs=False,
        )
        return [
            (
                [float(value) for value in dense],
                {int(token): float(weight) for token, weight in sparse.items()},
            )
            for dense, sparse in zip(output["dense_vecs"], output["lexical_weights"], strict=True)
        ]

    def upsert_chunks(self, chunks: Sequence[VectorChunk]) -> None:
        """批量按分块 UUID 写入双向量，允许用相同主键重试。"""
        if not chunks:
            return
        for chunk in chunks:
            if (chunk.scope_type, chunk.department_id is not None) not in {
                ("ALL", False),
                ("DEPARTMENT", True),
            }:
                raise ValueError("全员文档的部门须留空，部门文档须提供部门 ID。")

        rows = []
        embeddings = self._encode([chunk.text for chunk in chunks])
        for chunk, (dense, sparse) in zip(chunks, embeddings, strict=True):
            if len(dense) != self.dimension or not sparse:
                raise ValueError(f"分块 {chunk.chunk_id} 的稠密维度不符或稀疏向量为空。")
            row = asdict(chunk)
            del row["text"]  # 正文留在 PostgreSQL，由业务层校验权限后读取。
            row.update(
                chunk_id=str(chunk.chunk_id),
                document_id=str(chunk.document_id),
                department_id=str(chunk.department_id) if chunk.department_id else "",
                dense_vector=dense,
                sparse_vector=sparse,
            )
            rows.append(row)
        self.client.upsert(self.collection_name, rows)
        self.client.flush(self.collection_name)  # upsert 不保证立即可见，flush 后检索才能读到

    def search(
        self,
        query: str,
        *,
        department_id: UUID | None = None,
        embedding_version: int = 1,
        limit: int = 20,
    ) -> list[dict]:
        """返回含 chunk_id、score 和元数据的候选。部门须来自认证身份，调用方须回 PG 校验 ACL。"""
        if not 1 <= limit <= 16_384 or embedding_version < 1:
            raise ValueError("limit 须在 1 到 16384 之间，向量版本须大于 0。")
        visibility = 'scope_type == "ALL"'
        values: dict[str, int | str] = {"version": embedding_version}
        if department_id is not None:
            visibility += ' or (scope_type == "DEPARTMENT" and department_id == {dept})'
            values["dept"] = str(department_id)
        filters = f"is_active == true and embedding_version == {{version}} and ({visibility})"

        (dense, sparse), = self._encode([query])
        if len(dense) != self.dimension:
            raise ValueError("查询向量的稠密维度不符。")
        dense_params = {"metric_type": "COSINE", "params": {"ef": max(64, limit)}}
        output_fields = ["document_id", "document_version", "chunk_no", "content_hash"]
        if not sparse:
            # 少数输入没有有效词元，仍可使用稠密向量查询，并沿用相同访问范围。
            result = self.client.search(
                self.collection_name,
                data=[dense],
                anns_field="dense_vector",
                search_params=dense_params,
                filter=filters,
                filter_params=values,
                limit=limit,
                output_fields=output_fields,
            )
        else:
            result = self.client.hybrid_search(
                self.collection_name,
                reqs=[
                    AnnSearchRequest(
                        [dense], "dense_vector", dense_params, limit, expr=filters, expr_params=values
                    ),
                    AnnSearchRequest(
                        [sparse],
                        "sparse_vector",
                        {"metric_type": "IP"},
                        limit,
                        expr=filters,
                        expr_params=values,
                    ),
                ],
                ranker=RRFRanker(),
                limit=limit,
                output_fields=output_fields,
            )
        # PyMilvus 版本之间的主键返回名可能不同，业务层统一读取 chunk_id。
        return [
            {
                "chunk_id": hit["chunk_id"] if "chunk_id" in hit else hit["id"],
                "score": hit["distance"],
                **hit["entity"],
            }
            for hit in result[0]
        ]

    def delete_chunks(self, chunk_ids: Sequence[UUID]) -> None:
        """按主键删除向量投影，业务层应先在 PostgreSQL 撤回文档。"""
        if chunk_ids:
            self.client.delete(self.collection_name, ids=[str(chunk_id) for chunk_id in chunk_ids])


if __name__ == "__main__":
    # 冒烟测试：真实连 Milvus + 本地 BGE-M3，写入并检索几条知识分块。
    # 运行：cd backend && python -m app.core.vector_store
    import time
    from uuid import uuid4

    store = VectorStore()
    store.ensure_collection()

    dept = uuid4()

    def _chunk(doc_key: str, text: str, department_id: UUID | None = None) -> VectorChunk:
        return VectorChunk(
            chunk_id=uuid4(),
            document_id=uuid4(),
            doc_key=doc_key,
            document_version=1,
            chunk_no=0,
            doc_type="ACCESS_POLICY",
            content_hash="0" * 64,
            updated_at_epoch=int(time.time() * 1000),
            text=text,
            scope_type="DEPARTMENT" if department_id else "ALL",
            department_id=department_id,
            is_active=True,
        )

    test_chunks = [
        _chunk("vpn-policy", "员工申请 VPN 权限默认 7 天，需直属主管审批。"),
        _chunk("vpn-troubleshoot", "VPN 连接失败先检查网络连通性，再重新登录客户端。"),
        _chunk("dev-vpn", "研发部可申请最长 30 天 VPN 权限，用于远程调试。", department_id=dept),
    ]
    store.upsert_chunks(test_chunks)

    print("全员检索：", [h["chunk_id"][:8] for h in store.search("怎么申请 VPN", limit=5)])
    print("部门检索：", [h["chunk_id"][:8] for h in store.search("VPN 最长时长", department_id=dept, limit=5)])

    store.delete_chunks([c.chunk_id for c in test_chunks])
    print("已清理测试数据")
