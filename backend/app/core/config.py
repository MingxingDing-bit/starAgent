from pathlib import Path

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend 项目根目录（backend/app/core/config.py 向上三层）
BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Config(BaseSettings):
    """应用配置，从 backend/.env 读取（模板见 backend/.env.example）。"""
    DEBUG: bool = True


    model_config = SettingsConfigDict(
        env_file=BASE_DIR / '.env',
        env_file_encoding='utf-8',
        case_sensitive=True,
        extra='ignore',
    )

    # ---------- PostgreSQL 数据库 ----------
    POSTGRES_USER: str = 'postgres'
    POSTGRES_PASSWORD: str = '123456'
    POSTGRES_HOST: str = 'localhost'
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = 'star_com'

    @computed_field
    @property
    def DATABASE_URL(self) -> str:
        return (
            f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    # ---------- Service Desk 应用账号（star_com 非超级用户）----------
    # 应用运行时与 Alembic 均不得使用 postgres 超级用户；此账号仅拥有 star_com 库权限，
    # 用于权限测试证明其无法跨库 CONNECT 到 star_mock_iam。
    STAR_COM_APP_USER: str = 'star_com_app'
    STAR_COM_APP_PASSWORD: str = 'change-me'

    @computed_field
    @property
    def STAR_COM_APP_DATABASE_URL(self) -> str:
        return (
            f"postgresql://{self.STAR_COM_APP_USER}:{self.STAR_COM_APP_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    # ---------- 模拟企业权限服务（star_mock_iam，独立非超级用户）----------
    # 模拟权限系统被当作独立外部系统，使用独立数据库与独立账号，Service Desk 只能走 HTTP。
    MOCK_IAM_POSTGRES_USER: str = 'star_mock_iam_app'
    MOCK_IAM_POSTGRES_PASSWORD: str = 'change-me'
    MOCK_IAM_POSTGRES_HOST: str = 'localhost'
    MOCK_IAM_POSTGRES_PORT: int = 5432
    MOCK_IAM_POSTGRES_DB: str = 'star_mock_iam'

    @computed_field
    @property
    def MOCK_IAM_DATABASE_URL(self) -> str:
        return (
            f"postgresql://{self.MOCK_IAM_POSTGRES_USER}:{self.MOCK_IAM_POSTGRES_PASSWORD}"
            f"@{self.MOCK_IAM_POSTGRES_HOST}:{self.MOCK_IAM_POSTGRES_PORT}"
            f"/{self.MOCK_IAM_POSTGRES_DB}"
        )

    # ---------- Redis ----------
    REDIS_HOST: str = 'localhost'
    REDIS_PORT: int = 6379
    REDIS_PASSWD: str = ''
    REDIS_DB: int = 0

    @computed_field
    @property
    def REDIS_URL(self) -> str:
        auth = f":{self.REDIS_PASSWD}@" if self.REDIS_PASSWD else ""
        return f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    # ---------- Milvus ----------
    MILVUS_HOST: str = '127.0.0.1'
    MILVUS_PORT: int = 19530
    MILVUS_DB_NAME: str = 'star_com'
    MILVUS_COLLECTION: str = 'star'
    MILVUS_VECTOR_SIZE: int = 1024

    # ---------- LLM ----------
    MODEL_NAME: str = 'deepseek-flash'
    MODEL_BASEURL: str = 'https://api.deepseek.com'
    API_KEY: str = ''

    # ---------- 模拟 SSO / 签名 JWT ----------
    # V1 不自建密码系统：模拟身份服务签发短期 JWT，后端只验证签名与声明。
    JWT_SECRET_KEY: str = ''
    JWT_ALGORITHM: str = 'HS256'
    JWT_ISSUER: str = 'star-mock-iam'
    JWT_AUDIENCE: str = 'star-service-desk'
    JWT_EXPIRE_MINUTES: int = 60

    #日志文件
    LOG_FILE:str = r'D:\workspace\agent\starAgent\logs\app.log'
    #向量嵌入模型（本地权重目录，需包含 BGE-M3 的 pytorch_model.bin 与配置）
    EMBEDDING_MODEL: str = str(BASE_DIR / "app" / "bge-m3")


config = Config()
