"""初始化 LangGraph Checkpointer 的 4 张技术表。

使用固定版本 langgraph-checkpoint-postgres 的 PostgresSaver.setup()，幂等创建
checkpoint_migrations / checkpoints / checkpoint_blobs / checkpoint_writes 四张表。
放在一次性的初始化/部署步骤执行，不要由每个 Web Worker 启动时并发执行。
"""

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver

from app.core.config import config


def setup_checkpointer() -> None:
    """幂等创建 Checkpointer 技术表，可重复调用。"""
    with psycopg.connect(config.DATABASE_URL, autocommit=True) as conn:
        PostgresSaver(conn).setup()


if __name__ == "__main__":
    setup_checkpointer()
    print("Checkpointer 技术表已就绪")
