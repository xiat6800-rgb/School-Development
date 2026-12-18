"""M2 描画: 制限時間・サーバー期限・固定・完成操作。"""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.extensions import db
from app.models import Artwork, DrawingSession
from app.timeutil import utcnow
from tests.helpers import login, logout, register


def _latest_artwork_id(app) -> int:
    with app.app_context():
        return Artwork.query.order_by(Artwork.id.desc()).first().id


def _start(client, seconds: int):
    return client.post(
        "/artworks/draw/start", data={"duration_seconds": seconds}
    )


def test_guest_is_redirected_to_login(client):
    response = client.get("/artworks/draw")
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_setup_page_shows_four_durations(client):
    register(client)
    response = client.get("/artworks/draw")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    for label in ("10秒", "30秒", "1分", "5分"):
        assert label in html
    assert 'value="300"' in html


@pytest.mark.parametrize("seconds", [10, 30, 60, 300])
def test_each_duration_starts_with_server_deadline(client, app, seconds):
    register(client)
    response = _start(client, seconds)
    assert response.status_code == 302
    assert "/canvas" in response.headers["Location"]

    with app.app_context():
        artwork = Artwork.query.one()
        session = artwork.drawing_session
        assert artwork.status == "making"
        assert session.status == "active"
        assert session.duration_seconds == seconds
        delta = session.deadline_at - session.started_at
        assert delta == timedelta(seconds=seconds)


def test_invalid_duration_is_rejected(client, app):
    register(client)
    response = client.post(
        "/artworks/draw/start",
        data={"duration_seconds": 15},
        follow_redirects=True,
    )
    assert "10秒・30秒・1分・5分" in response.get_data(as_text=True)
    with app.app_context():
        assert Artwork.query.count() == 0


def test_duration_and_deadline_cannot_be_changed_after_start(client, app):
    register(client)
    _start(client, 30)
    artwork_id = _latest_artwork_id(app)

    with app.app_context():
        original = Artwork.query.one().drawing_session
        original_deadline = original.deadline_at
        original_duration = original.duration_seconds

    # 画面側から時間を変えようとしても、サーバーの期限は変わらない。
    client.get(f"/artworks/{artwork_id}/canvas?duration_seconds=300")
    client.post(f"/artworks/{artwork_id}/finish")
    client.post(f"/artworks/{artwork_id}/finish")

    with app.app_context():
        session = DrawingSession.query.one()
        assert session.duration_seconds == original_duration == 30
        assert session.deadline_at == original_deadline


def test_canvas_is_only_visible_to_author(client, app):
    register(client, username="artist01")
    _start(client, 60)
    artwork_id = _latest_artwork_id(app)
    assert client.get(f"/artworks/{artwork_id}/canvas").status_code == 200

    logout(client)
    register(client, username="artist02")
    response = client.get(f"/artworks/{artwork_id}/canvas")
    assert response.status_code == 403

    logout(client)
    guest = client.get(f"/artworks/{artwork_id}/canvas")
    assert guest.status_code == 302
    assert "/auth/login" in guest.headers["Location"]


def test_finish_freezes_and_is_idempotent(client, app):
    register(client)
    _start(client, 60)
    artwork_id = _latest_artwork_id(app)

    first = client.post(f"/artworks/{artwork_id}/finish")
    assert first.status_code == 200
    data = first.get_json()
    assert data["ok"] is True
    assert data["status"] == "finished"
    assert data["can_save"] is True
    assert data["save_grace_until"]

    with app.app_context():
        session = DrawingSession.query.one()
        finished_at = session.finished_at
        grace_until = session.save_grace_until
        assert grace_until == finished_at + timedelta(seconds=60)

    second = client.post(f"/artworks/{artwork_id}/finish")
    assert second.status_code == 200
    with app.app_context():
        session = DrawingSession.query.one()
        assert session.finished_at == finished_at
        assert session.save_grace_until == grace_until


def test_deadline_fixes_drawing_without_client_action(client, app):
    register(client)
    _start(client, 10)
    artwork_id = _latest_artwork_id(app)

    with app.app_context():
        session = DrawingSession.query.one()
        past = utcnow() - timedelta(seconds=11)
        session.started_at = past
        session.deadline_at = past + timedelta(seconds=10)
        db.session.commit()
        deadline = session.deadline_at

    assert client.get(f"/artworks/{artwork_id}/canvas").status_code == 200
    with app.app_context():
        session = DrawingSession.query.one()
        assert session.status == "finished"
        assert session.finished_at == deadline
        assert session.save_grace_until == deadline + timedelta(seconds=60)


def test_grace_expiry_marks_session_expired(client, app):
    register(client)
    _start(client, 10)
    artwork_id = _latest_artwork_id(app)

    with app.app_context():
        session = DrawingSession.query.one()
        past = utcnow() - timedelta(seconds=120)
        session.started_at = past
        session.deadline_at = past + timedelta(seconds=10)
        session.finished_at = session.deadline_at
        session.save_grace_until = session.deadline_at + timedelta(seconds=60)
        session.status = "finished"
        db.session.commit()

    assert client.get(f"/artworks/{artwork_id}/canvas").status_code == 200
    with app.app_context():
        session = DrawingSession.query.one()
        assert session.status == "expired"


def test_login_required_for_finish(client):
    response = client.post("/artworks/1/finish")
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_canvas_restores_after_login(client, app):
    register(client)
    _start(client, 60)
    artwork_id = _latest_artwork_id(app)
    logout(client)
    login(client)
    response = client.get(f"/artworks/{artwork_id}/canvas")
    assert response.status_code == 200
    assert "drawing-app" in response.get_data(as_text=True)
