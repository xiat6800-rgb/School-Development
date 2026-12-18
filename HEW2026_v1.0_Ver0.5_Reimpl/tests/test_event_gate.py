"""イベント終了後の新規登録・描画開始の停止を確認する。"""

from __future__ import annotations

from datetime import timedelta

from app.models.artwork import Artwork
from app.models.user import User
from app.timeutil import utcnow
from tests.helpers import register


def _set_event_end(app, value):
    original = app.config.get("EVENT_END_AT")
    app.config["EVENT_END_AT"] = value
    return original


def test_registration_is_blocked_after_event_end(client, app):
    original = _set_event_end(app, utcnow() - timedelta(seconds=1))
    try:
        response = client.post(
            "/auth/register",
            data={
                "username": "lateuser",
                "password": "password123",
                "password_confirm": "password123",
            },
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        assert response.status_code == 200
        assert "新規登録できません" in html
        with app.app_context():
            assert User.query.count() == 0
    finally:
        app.config["EVENT_END_AT"] = original


def test_drawing_start_is_blocked_after_event_end(client, app):
    register(client, username="artist01")
    original = _set_event_end(app, utcnow() - timedelta(seconds=1))
    try:
        response = client.post(
            "/artworks/draw/start",
            data={"duration_seconds": "60"},
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        assert response.status_code == 200
        assert "描画を開始できません" in html
        with app.app_context():
            assert Artwork.query.count() == 0
    finally:
        app.config["EVENT_END_AT"] = original
