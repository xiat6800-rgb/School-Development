"""M0 基礎: 画面・エラー・時刻ユーティリティ・CSRF の確認。"""

from __future__ import annotations

from datetime import datetime

from app import create_app
from app.timeutil import format_jst, jst_today, to_jst, utcnow


def test_home_page_is_japanese(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "HEW2026" in html
    assert "一枚の絵に" in html
    assert 'name="viewport"' in html


def test_health_endpoint(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_unknown_page_uses_custom_404(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert "ページが見つかりません" in response.get_data(as_text=True)


def test_guest_cannot_open_account(client):
    response = client.get("/account/")
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_csrf_is_enabled_for_a_normal_app(app):
    protected = create_app(
        "testing",
        {"WTF_CSRF_ENABLED": True, "SECRET_KEY": "csrf-test-secret"},
    )
    assert protected.config["WTF_CSRF_ENABLED"] is True

    response = protected.test_client().post(
        "/auth/register",
        data={
            "username": "artist01",
            "password": "password123",
            "password_confirm": "password123",
        },
    )
    assert response.status_code == 400
    assert "リクエストを確認できません" in response.get_data(as_text=True)


def test_testing_config_uses_dedicated_database(app):
    assert app.config["SQLALCHEMY_DATABASE_URI"].endswith(
        "/hew_ver05_test?charset=utf8mb4"
    )


def test_utc_naive_now_and_jst_conversion():
    now = utcnow()
    assert now.tzinfo is None

    converted = to_jst(datetime(2026, 1, 1, 0, 0, 0))
    assert converted.hour == 9
    assert converted.year == 2026

    assert format_jst(datetime(2026, 1, 1, 15, 30)) == "2026/01/02 00:30"
    assert format_jst(None) == ""
    assert isinstance(jst_today().year, int)
