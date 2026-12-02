"""Service Desk 后端入口：挂载健康检查与业务路由。"""

from fastapi import FastAPI
from sqlalchemy import text

from app.core.config import config
from app.core.postsql_database import engine
from app.core.redisManager import RedisManager
from app.core.vector_store import VectorStore

app = FastAPI(title="starAgent Service Desk", version="0.1.0")

redis_manager = RedisManager()
vector_store = VectorStore()


@app.get("/health/liveness")
def liveness() -> dict:
    """进程存活探针，不依赖任何外部组件。"""
    return {"status": "ok"}


@app.get("/health/dependencies")
def dependencies_health() -> dict:
    """报告 PG / Redis / Milvus / BGE-M3 四类依赖的状态与版本。"""
    return {
        "postgres": _check_postgres(),
        "redis": _check_redis(),
        "milvus": _check_milvus(),
        "bge_m3": _check_bge_m3(),
    }


def _check_postgres() -> dict:
    try:
        with engine.connect() as conn:
            version = conn.execute(text("SELECT version()")).scalar_one()
        return {"status": "ok", "version": version.split(" on ")[0]}
    except Exception as exc:  # noqa: BLE001 - 健康检查需吞掉所有异常并上报
        return {"status": "unhealthy", "error": str(exc)}


def _check_redis() -> dict:
    client = redis_manager.client
    if client is None:
        return {"status": "unhealthy", "error": "Redis 连接不可用"}
    try:
        info = client.info()
        return {"status": "ok", "version": info.get("redis_version")}
    except Exception as exc:  # noqa: BLE001
        return {"status": "unhealthy", "error": str(exc)}


def _check_milvus() -> dict:
    try:
        version = vector_store.client.get_server_version()
        return {"status": "ok", "version": version}
    except Exception as exc:  # noqa: BLE001
        return {"status": "unhealthy", "error": str(exc)}


def _check_bge_m3() -> dict:
    # 健康检查不加载模型权重（避免占用显存），只报告路径与配置是否就绪。
    model_dir = vector_store.model_path
    if not model_dir.is_dir():
        return {"status": "unhealthy", "error": f"模型目录不存在：{model_dir}"}
    return {
        "status": "ok",
        "model": "BAAI/bge-m3",
        "dimension": config.MILVUS_VECTOR_SIZE,
        "path": str(model_dir),
    }
