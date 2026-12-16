"""M4 通知: 一覧・既読・詳細遷移・権限・重複防止。"""

from __future__ import annotations

from app.extensions import db
from app.models import Notification, User
from app.services import bid_service, notification_service
from tests.helpers import create_listed_artwork, login, logout, register


def _setup_with_notifications(client, app):
    register(client, username="artist01")
    _, auction_id = create_listed_artwork(
        app, username="artist01", title="通知テスト作品", start_price=100
    )
    for username in ("artist02", "artist03"):
        logout(client)
        register(client, username=username)
    logout(client)

    with app.app_context():
        bidder2 = User.query.filter_by(username="artist02").one()
        bidder3 = User.query.filter_by(username="artist03").one()
        bid_service.place_bid(
            auction_id, bidder2, 101, expected_price=100
        )
        db.session.commit()
        bid_service.place_bid(
            auction_id, bidder3, 150, expected_price=101
        )
        db.session.commit()
    return auction_id


def test_notification_list_read_and_redirect(client, app):
    auction_id = _setup_with_notifications(client, app)
    login(client, "artist01")

    page = client.get("/notifications/")
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "入札を受け付けました" in html
    assert "150" in html
    assert "未読" in html

    with app.app_context():
        seller = User.query.filter_by(username="artist01").one()
        notification = (
            Notification.query.filter_by(user_id=seller.id)
            .order_by(Notification.id.asc())
            .first()
        )
        notification_id = notification.id
        assert notification.is_read is False

    response = client.post(
        f"/notifications/{notification_id}/read",
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/auctions/{auction_id}")

    with app.app_context():
        assert db.session.get(Notification, notification_id).is_read is True

    read_all = client.post(
        "/notifications/read-all", follow_redirects=True
    )
    assert "件の通知を既読にしました" in read_all.get_data(as_text=True)
    with app.app_context():
        seller = User.query.filter_by(username="artist01").one()
        assert (
            Notification.query.filter_by(
                user_id=seller.id, is_read=False
            ).count()
            == 0
        )


def test_outbid_notification_links_to_auction(client, app):
    auction_id = _setup_with_notifications(client, app)
    login(client, "artist02")

    page = client.get("/notifications/")
    html = page.get_data(as_text=True)
    assert "高値が更新されました" in html
    assert "返還額 101pt" in html

    with app.app_context():
        user = User.query.filter_by(username="artist02").one()
        notification = Notification.query.filter_by(
            user_id=user.id, notification_type="outbid"
        ).one()
        assert notification.link_path == f"/auctions/{auction_id}"
        notification_id = notification.id

    opened = client.post(
        f"/notifications/{notification_id}/read",
        follow_redirects=False,
    )
    assert opened.status_code == 302
    assert opened.headers["Location"].endswith(f"/auctions/{auction_id}")


def test_cannot_read_another_users_notification(client, app):
    _setup_with_notifications(client, app)
    with app.app_context():
        seller = User.query.filter_by(username="artist01").one()
        notification_id = Notification.query.filter_by(
            user_id=seller.id
        ).first().id

    login(client, "artist02")
    response = client.post(f"/notifications/{notification_id}/read")
    assert response.status_code == 404
    with app.app_context():
        assert (
            db.session.get(Notification, notification_id).is_read is False
        )


def test_notification_requires_login(client):
    response = client.get("/notifications/")
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_dedupe_key_prevents_duplicate_notifications(client, app):
    _setup_with_notifications(client, app)
    with app.app_context():
        user = User.query.filter_by(username="artist01").one()
        first, created_first = notification_service.create_notification(
            user_id=user.id,
            notification_type="bid_received",
            title="重複テスト",
            message="1 回目",
            dedupe_key="dedupe:test:1",
            related_auction_id=None,
        )
        second, created_second = notification_service.create_notification(
            user_id=user.id,
            notification_type="bid_received",
            title="重複テスト",
            message="2 回目",
            dedupe_key="dedupe:test:1",
            related_auction_id=None,
        )
        db.session.commit()
        assert created_first is True
        assert created_second is False
        assert first.id == second.id
        assert (
            Notification.query.filter_by(dedupe_key="dedupe:test:1").count()
            == 1
        )
