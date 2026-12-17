"""Application configuration loaded strictly from environment variables."""

import os
import secrets
from urllib.parse import quote_plus


def build_database_uri() -> str:
    """Build SQLAlchemy database URI from environment variables.

    Prefers DATABASE_URL when explicitly provided; otherwise constructs a
    MySQL+PyMySQL URI from DB_HOST, DB_PORT, DB_NAME, DB_USER, and DB_PASSWORD.
    """
    explicit_url = os.environ.get("DATABASE_URL", "").strip()
    if explicit_url:
        return explicit_url

    db_user = os.environ.get("DB_USER", "root")
    db_password = quote_plus(os.environ.get("DB_PASSWORD", ""))
    db_host = os.environ.get("DB_HOST", "127.0.0.1")
    db_port = os.environ.get("DB_PORT", "3306")
    db_name = os.environ.get("DB_NAME", "dunder_supply_chain")

    if db_password:
        return f"mysql+pymysql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}?charset=utf8mb4"
    return f"mysql+pymysql://{db_user}@{db_host}:{db_port}/{db_name}?charset=utf8mb4"


class BaseConfig:
    """Shared default configuration."""

    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }
    CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "*")
    TOKEN_EXPIRY_SECONDS = int(os.environ.get("TOKEN_EXPIRY_SECONDS", "43200"))  # 12 hours
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
    OSRM_BASE_URL = os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org")
    OSRM_TIMEOUT_SECONDS = float(os.environ.get("OSRM_TIMEOUT_SECONDS", "4.0"))
    STALE_GPS_SECONDS = int(os.environ.get("STALE_GPS_SECONDS", "30"))
    LOW_ACCURACY_METERS = float(os.environ.get("LOW_ACCURACY_METERS", "150.0"))


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    DEBUG = True
    SQLALCHEMY_DATABASE_URI = build_database_uri()


class TestingConfig(BaseConfig):
    """Isolated automated testing configuration."""

    TESTING = True
    DEBUG = False
    SECRET_KEY = os.environ.get("TEST_SECRET_KEY") or "test-ephemeral-key-" + secrets.token_hex(16)
    SQLALCHEMY_DATABASE_URI = os.environ.get("TEST_DATABASE_URL", "sqlite:///:memory:")
    SQLALCHEMY_ENGINE_OPTIONS = {}


class ProductionConfig(BaseConfig):
    """Production configuration requiring explicit SECRET_KEY."""

    DEBUG = False
    SQLALCHEMY_DATABASE_URI = build_database_uri()

    @classmethod
    def validate(cls) -> None:
        if not os.environ.get("SECRET_KEY"):
            raise RuntimeError("SECRET_KEY environment variable must be set in production.")


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
