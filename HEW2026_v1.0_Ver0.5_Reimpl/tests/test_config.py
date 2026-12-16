"""設定の切り替えと本番の SECRET_KEY 必須チェック。"""

from __future__ import annotations

import pytest

from app.config import DEV_SECRET_KEY, load_config
from app.config import TestingConfig as AppTestingConfig


def test_testing_config_points_to_dedicated_database(monkeypatch):
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    config = AppTestingConfig()
    assert config.SQLALCHEMY_DATABASE_URI.endswith(
        "/hew_ver05_test?charset=utf8mb4"
    )
    assert config.WTF_CSRF_ENABLED is False


def test_production_requires_secret_key(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        load_config("production")


def test_development_falls_back_to_insecure_secret(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    assert load_config("development").SECRET_KEY == DEV_SECRET_KEY


def test_unknown_config_name_is_rejected():
    with pytest.raises(ValueError):
        load_config("staging")
