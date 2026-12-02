from unittest.mock import Mock
from uuid import uuid4

from pymilvus import DataType

from app.core.vector_store import VectorChunk, VectorStore


def test_collection_has_both_vector_fields():
    store = VectorStore(database="default")
    store.client = Mock()
    store.client.has_collection.return_value = False

    store.ensure_collection()

    kwargs = store.client.create_collection.call_args.kwargs
    fields = {field.name: field for field in kwargs["schema"].fields}
    assert fields["chunk_id"].is_primary
    assert fields["dense_vector"].dtype == DataType.FLOAT_VECTOR
    assert fields["dense_vector"].params["dim"] == 1024
    assert fields["sparse_vector"].dtype == DataType.SPARSE_FLOAT_VECTOR
    assert "dim" not in fields["sparse_vector"].params
    assert "text" not in fields
    add_index = store.client.prepare_index_params.return_value.add_index
    add_index.assert_any_call(
        field_name="sparse_vector", index_type="SPARSE_INVERTED_INDEX", metric_type="IP"
    )


def test_upsert_stores_bge_m3_weights_and_keeps_text_out_of_milvus():
    store = VectorStore()
    store.client = Mock()
    store.embedding_model = Mock()
    store.embedding_model.encode.return_value = {
        "dense_vecs": [[0.1] * store.dimension],
        "lexical_weights": [{"123": 0.4}],
    }
    chunk = VectorChunk(
        chunk_id=uuid4(),
        document_id=uuid4(),
        doc_key="vpn",
        document_version=1,
        chunk_no=0,
        doc_type="IT_MANUAL",
        content_hash="0" * 64,
        updated_at_epoch=1,
        text="VPN 连接错误",
    )

    store.upsert_chunks([chunk])

    store.embedding_model.encode.assert_called_once_with(
        [chunk.text], batch_size=16, max_length=8192, return_dense=True, return_sparse=True,
        return_colbert_vecs=False,
    )
    _, rows = store.client.upsert.call_args.args
    assert rows[0]["chunk_id"] == str(chunk.chunk_id)
    assert rows[0]["sparse_vector"] == {123: 0.4}
    assert rows[0]["dense_vector"] == [0.1] * store.dimension
    assert rows[0]["is_active"] is False
    assert "text" not in rows[0]


def test_hybrid_search_filters_both_vector_channels_and_returns_chunk_id():
    store = VectorStore()
    store.client = Mock()
    store.embedding_model = Mock()
    store.embedding_model.encode.return_value = {
        "dense_vecs": [[0.1] * store.dimension],
        "lexical_weights": [{"123": 0.4}],
    }
    department_id = uuid4()
    chunk_id = str(uuid4())
    store.client.hybrid_search.return_value = [
        [{"id": chunk_id, "distance": 0.5, "entity": {"document_version": 1}}],
    ]

    matches = store.search("VPN", department_id=department_id)

    dense, sparse = store.client.hybrid_search.call_args.kwargs["reqs"]
    assert dense.anns_field == "dense_vector"
    assert sparse.anns_field == "sparse_vector"
    assert dense.expr == sparse.expr
    assert "is_active == true" in dense.expr
    assert 'scope_type == "DEPARTMENT" and department_id == {dept}' in dense.expr
    assert dense.expr_params == sparse.expr_params == {"version": 1, "dept": str(department_id)}
    assert matches == [{"chunk_id": chunk_id, "score": 0.5, "document_version": 1}]
