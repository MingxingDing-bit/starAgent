"""真实 Milvus + BGE-M3 集成冒烟：写入几条知识分块并验证双向量检索。

用法：D:/anaconda/envs/staragent/python.exe test/test_vector_store_integration.py
前置：Milvus（19530）已运行，backend/app/bge-m3 权重就绪。
"""

import sys
import time
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.core.vector_store import VectorChunk, VectorStore


def _chunk(doc_key, text, *, department_id=None):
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


def main():
    dept = uuid4()
    chunks = [
        _chunk("vpn-policy", "员工申请 VPN 权限时，默认时长为 7 天，需要直属主管审批。"),
        _chunk("vpn-troubleshoot", "VPN 连接失败时，先检查网络连通性，再重新登录客户端。"),
        _chunk("dev-vpn", "研发部员工可申请最长 30 天的 VPN 权限，用于远程调试。", department_id=dept),
    ]

    store = VectorStore()
    store.ensure_collection()
    store.upsert_chunks(chunks)

    print("=== 全员检索：怎么申请 VPN ===")
    for hit in store.search("怎么申请 VPN 权限", limit=5):
        print(f"  {hit['chunk_id'][:8]}  score={hit['score']:.4f}")

    print("=== 部门检索：VPN 最长时长 ===")
    for hit in store.search("VPN 最长时长", department_id=dept, limit=5):
        print(f"  {hit['chunk_id'][:8]}  score={hit['score']:.4f}")

    store.delete_chunks([c.chunk_id for c in chunks])
    print("=== 已清理测试数据 ===")


if __name__ == "__main__":
    main()