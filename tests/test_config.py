"""技术约定用例：连接串只认 PostgreSQL，缺失即失败，不存在 SQLite 回退。"""

from __future__ import annotations

import pytest

from app.core.config import Settings, database_url_from_env, validate_database_url

PG_URL = "postgresql+psycopg://app:secret@127.0.0.1:5432/member_space"


def test_postgresql_url_accepted():
    assert validate_database_url(PG_URL) == PG_URL
    assert Settings(database_url=PG_URL).database_url == PG_URL


@pytest.mark.parametrize(
    "url",
    [
        "sqlite+pysqlite:///./demo.db",
        "sqlite:///:memory:",
        "mysql+pymysql://app:secret@127.0.0.1:3306/db",
    ],
)
def test_non_postgresql_url_rejected(url: str):
    with pytest.raises(ValueError) as excinfo:
        validate_database_url(url)
    message = str(excinfo.value)
    assert "PostgreSQL" in message
    assert "SQLite" in message


def test_empty_url_rejected():
    with pytest.raises(ValueError):
        validate_database_url("   ")


def test_missing_env_raises_instead_of_falling_back(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError) as excinfo:
        database_url_from_env()
    assert "DATABASE_URL" in str(excinfo.value)
    assert "SQLite" in str(excinfo.value)


def test_settings_has_no_database_default():
    with pytest.raises(TypeError):
        Settings()  # type: ignore[call-arg]


def test_settings_from_env_uses_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", PG_URL)
    monkeypatch.setenv("DB_SCHEMA", "tenant_a")
    settings = Settings.from_env()
    assert settings.database_url == PG_URL
    assert settings.db_schema == "tenant_a"


def test_settings_rejects_invalid_schema_name():
    with pytest.raises(ValueError):
        Settings(database_url=PG_URL, db_schema="bad schema;drop")
