from pathlib import Path

from sqlalchemy import create_mock_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import configure_mappers

from app.models import Base, MockIAMBase, ServiceRequest, Ticket


def test_model_metadata_are_isolated():
    configure_mappers()

    assert set(Base.metadata.tables) == {
        "departments",
        "employees",
        "access_resources",
        "service_requests",
        "approval_steps",
        "access_grants",
        "execution_tasks",
        "execution_attempts",
        "tickets",
        "knowledge_documents",
        "knowledge_chunks",
        "audit_events",
        "outbox_events",
    }
    assert set(MockIAMBase.metadata.tables) == {"mock_iam_operations", "mock_iam_grants"}
    for metadata in (Base.metadata, MockIAMBase.metadata):
        for table in metadata.tables.values():
            assert all(constraint.name for constraint in table.constraints)
            for foreign_key in table.foreign_keys:
                assert foreign_key.column.table.metadata is metadata
                assert foreign_key.ondelete == "RESTRICT"


def test_model_columns_match_design():
    design = Path(__file__).resolve().parents[1] / "docs/architecture/it-service-desk-data-design.md"
    headings = {}
    current_table = None
    for line in design.read_text(encoding="utf-8").splitlines():
        if line.startswith("#### "):
            current_table = line.split(maxsplit=2)[-1]
            headings[current_table] = set()
        elif line.startswith("| ") and current_table:
            headings[current_table].add(line.split("|")[1].strip())

    for metadata in (Base.metadata, MockIAMBase.metadata):
        for table in metadata.tables.values():
            assert set(table.columns.keys()) == headings[table.name] - {"字段"}


def test_postgresql_ddl_supports_cycle_and_partial_indexes():
    statements = []

    def collect(statement, *args, **kwargs):
        statements.append(str(statement.compile(dialect=engine.dialect)))

    engine = create_mock_engine("postgresql://", collect)
    Base.metadata.create_all(engine)
    Base.metadata.drop_all(engine)
    MockIAMBase.metadata.create_all(engine)
    MockIAMBase.metadata.drop_all(engine)

    assert sum("CREATE TABLE" in statement for statement in statements) == 15
    for metadata in (Base.metadata, MockIAMBase.metadata):
        for table in metadata.tables.values():
            assert table.comment
            assert f"COMMENT ON TABLE {table.name} IS '{table.comment}'" in statements
            for column in table.columns:
                assert column.comment
                assert (
                    f"COMMENT ON COLUMN {table.name}.{column.name} IS '{column.comment}'"
                    in statements
                )

    add_fk = next(
        statement
        for statement in statements
        if "ADD CONSTRAINT fk_knowledge_documents_source_ticket_id" in statement
    )
    assert "REFERENCES tickets (id) ON DELETE RESTRICT" in add_fk
    assert any("DROP CONSTRAINT fk_knowledge_documents_source_ticket_id" in s for s in statements)
    live_grants = next(s for s in statements if "uq_access_grants_live_employee_resource" in s)
    assert "CREATE UNIQUE INDEX" in live_grants and "WHERE status IN" in live_grants
    mock_grants = next(s for s in statements if "uq_mock_iam_grants_active_employee_resource" in s)
    assert "CREATE UNIQUE INDEX" in mock_grants and "WHERE status = 'ACTIVE'" in mock_grants


def test_orm_version_and_postgresql_defaults_are_mapped():
    assert ServiceRequest.__mapper__.version_id_col is ServiceRequest.__table__.c.version
    assert not ServiceRequest.__table__.c.status.nullable
    assert ServiceRequest.__table__.c.status.server_default.arg == "DRAFT"
    assert ServiceRequest.__table__.c.requested_duration_seconds.nullable
    assert isinstance(Ticket.__table__.c.attempted_actions.type, JSONB)
