"""M4 自動入札: 即時判定・代理競り・同額優先・残高不足停止。"""

from __future__ import annotations

import pytest

from app.extensions import db
from app.models import AutoBidSetting, Bid, Notification, User
from app.services import bid_service
from app.services.errors import (
    InsufficientPointsError,
    ValidationError,
)
from tests.helpers import (
    create_listed_artwork,
    login,
    logout,
    register,
    set_user_balance,
)


def _setup(client, app):
    register(client, username="artist01")
    artwork_id, auction_id = create_listed_artwork(
        app,
        username="artist01",
        title="自動入札テスト作品",
        start_price=100,
    )
    for username in ("artist02", "artist03", "artist04"):
        logout(client)
        register(client, username=username)
    logout(client)
    return artwork_id, auction_id


def _bid(app, auction_id, username, amount, expected_price):
    with app.app_context():
        user = User.query.filter_by(username=username).one()
        bid_service.place_bid(
            auction_id,
            user,
            amount,
            expected_price=expected_price,
        )
        db.session.commit()


def _configure(app, auction_id, username, max_amount):
    with app.app_context():
        user = User.query.filter_by(username=username).one()
        setting, placed = bid_service.configure_auto_bid(
            user, auction_id, max_amount
        )
        db.session.commit()
        return setting.id, [bid.bid_amount for bid in placed]


def test_setting_without_bids_waits(client, app):
    _, auction_id = _setup(client, app)
    setting_id, placed = _configure(app, auction_id, "artist02", 500)

    with app.app_context():
        setting = db.session.get(AutoBidSetting, setting_id)
        assert setting.is_active is True
        assert placed == []
        assert Bid.query.count() == 0
        assert (
            db.session.get(bid_service.Auction, auction_id).current_price
            == 100
        )


def test_setting_bids_immediately_against_other_highest(client, app):
    _, auction_id = _setup(client, app)
    _bid(app, auction_id, "artist02", 101, 100)

    setting_id, placed = _configure(app, auction_id, "artist03", 500)
    assert placed == [102]

    with app.app_context():
        auction = db.session.get(bid_service.Auction, auction_id)
        winner = User.query.filter_by(username="artist03").one()
        previous = User.query.filter_by(username="artist02").one()
        bid = Bid.query.filter_by(bidder_id=winner.id).one()
        previous_bid = Bid.query.filter_by(bidder_id=previous.id).one()

        assert auction.current_price == 102
        assert bid.is_auto_bid is True
        assert bid.bid_amount == 102
        assert winner.point_balance == 898
        assert previous.point_balance == 1000
        assert previous_bid.refund_amount == 101
        assert db.session.get(AutoBidSetting, setting_id).is_active is True

        seller = User.query.filter_by(username="artist01").one()
        assert Notification.query.filter_by(
            user_id=seller.id, notification_type="bid_received"
        ).count() == 2


def test_proxy_bid_jumps_to_amount_needed_to_beat_other_cap(client, app):
    _, auction_id = _setup(client, app)
    _configure(app, auction_id, "artist02", 300)
    _configure(app, auction_id, "artist03", 500)
    _bid(app, auction_id, "artist04", 101, 100)

    with app.app_context():
        auction = db.session.get(bid_service.Auction, auction_id)
        winner = User.query.filter_by(username="artist03").one()
        bid = Bid.query.filter_by(bidder_id=winner.id).one()
        assert auction.current_price == 301
        assert bid.bid_amount == 301
        assert bid.is_auto_bid is True
        assert winner.point_balance == 699
        assert Bid.query.filter_by(
            bidder_id=User.query.filter_by(username="artist02").one().id
        ).count() == 0


def test_same_max_earlier_setting_wins(client, app):
    _, auction_id = _setup(client, app)
    _configure(app, auction_id, "artist02", 500)
    _configure(app, auction_id, "artist03", 500)
    _bid(app, auction_id, "artist04", 101, 100)

    with app.app_context():
        auction = db.session.get(bid_service.Auction, auction_id)
        earlier = User.query.filter_by(username="artist02").one()
        later = User.query.filter_by(username="artist03").one()
        earlier_bid = Bid.query.filter_by(bidder_id=earlier.id).one()
        assert auction.current_price == 500
        assert earlier_bid.bid_amount == 500
        assert earlier_bid.is_auto_bid is True
        assert Bid.query.filter_by(bidder_id=later.id).count() == 0


def test_insufficient_balance_stops_and_notifies(client, app):
    _, auction_id = _setup(client, app)
    set_user_balance(app, "artist02", 150)
    setting_id, _ = _configure(app, auction_id, "artist02", 500)
    _configure(app, auction_id, "artist03", 400)
    _bid(app, auction_id, "artist04", 101, 100)

    with app.app_context():
        setting = db.session.get(AutoBidSetting, setting_id)
        stopped_user = User.query.filter_by(username="artist02").one()
        auction = db.session.get(bid_service.Auction, auction_id)
        winner = User.query.filter_by(username="artist03").one()

        assert setting.is_active is False
        assert setting.stop_reason == "insufficient_balance"
        assert setting.stopped_at is not None
        assert auction.current_price == 102
        assert (
            Bid.query.filter_by(bidder_id=winner.id).one().bid_amount == 102
        )
        assert Bid.query.filter_by(bidder_id=stopped_user.id).count() == 0

        notification = Notification.query.filter_by(
            user_id=stopped_user.id,
            notification_type="auto_bid_stopped",
        ).one()
        assert "残高不足" in notification.message

        duplicate = Notification.query.filter_by(
            dedupe_key=notification.dedupe_key
        ).count()
        assert duplicate == 1


def test_setting_requires_payment_for_next_bid(client, app):
    _, auction_id = _setup(client, app)
    set_user_balance(app, "artist02", 50)

    with app.app_context():
        user = User.query.filter_by(username="artist02").one()
        with pytest.raises(InsufficientPointsError):
            bid_service.configure_auto_bid(user, auction_id, 500)
        db.session.rollback()

    set_user_balance(app, "artist02", 1000)
    _bid(app, auction_id, "artist02", 101, 100)
    _, placed = _configure(app, auction_id, "artist02", 150)
    assert placed == []


def test_max_cannot_drop_below_accepted_bid(client, app):
    _, auction_id = _setup(client, app)
    _bid(app, auction_id, "artist02", 300, 100)
    _configure(app, auction_id, "artist02", 400)

    with app.app_context():
        user = User.query.filter_by(username="artist02").one()
        with pytest.raises(ValidationError):
            bid_service.configure_auto_bid(user, auction_id, 299)
        db.session.rollback()


def test_stop_keeps_accepted_bids(client, app):
    _, auction_id = _setup(client, app)
    _bid(app, auction_id, "artist02", 101, 100)
    setting_id, _ = _configure(app, auction_id, "artist02", 500)

    with app.app_context():
        user = User.query.filter_by(username="artist02").one()
        bid_service.stop_auto_bid(user, auction_id)
        db.session.commit()

        setting = db.session.get(AutoBidSetting, setting_id)
        assert setting.is_active is False
        assert setting.stop_reason == "manual"
        assert Bid.query.filter_by(bidder_id=user.id).count() == 1
        assert (
            db.session.get(bid_service.Auction, auction_id).current_price
            == 101
        )


def test_changing_max_triggers_immediate_bid(client, app):
    _, auction_id = _setup(client, app)
    _bid(app, auction_id, "artist02", 101, 100)
    _configure(app, auction_id, "artist03", 150)

    with app.app_context():
        assert (
            db.session.get(bid_service.Auction, auction_id).current_price
            == 102
        )

    _, placed = _configure(app, auction_id, "artist02", 500)
    assert placed == [151]

    with app.app_context():
        auction = db.session.get(bid_service.Auction, auction_id)
        bidder = User.query.filter_by(username="artist02").one()
        assert auction.current_price == 151
        assert bidder.point_balance == 849
        assert (
            Bid.query.filter_by(bidder_id=bidder.id)
            .order_by(Bid.id.desc())
            .first()
            .bid_amount
            == 151
        )


def test_auto_bid_routes_and_permissions(client, app):
    _, auction_id = _setup(client, app)
    login(client, "artist02")

    response = client.post(
        f"/auctions/{auction_id}/auto-bid",
        data={"max_amount": "500"},
        follow_redirects=True,
    )
    assert "自動入札を設定しました" in response.get_data(as_text=True)
    with app.app_context():
        user = User.query.filter_by(username="artist02").one()
        setting = AutoBidSetting.query.filter_by(
            auction_id=auction_id, user_id=user.id
        ).one()
        assert setting.is_active is True

    stopped = client.post(
        f"/auctions/{auction_id}/auto-bid/stop", follow_redirects=True
    )
    assert "自動入札を停止しました" in stopped.get_data(as_text=True)
    with app.app_context():
        assert (
            AutoBidSetting.query.filter_by(auction_id=auction_id)
            .one()
            .is_active
            is False
        )

    logout(client)
    login(client, "artist01")
    author = client.post(
        f"/auctions/{auction_id}/auto-bid",
        data={"max_amount": "500"},
        follow_redirects=True,
    )
    assert "自分の作品には入札できません" in author.get_data(as_text=True)


def test_guest_cannot_configure_auto_bid(client, app):
    _, auction_id = _setup(client, app)
    response = client.post(
        f"/auctions/{auction_id}/auto-bid",
        data={"max_amount": "500"},
    )
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]
