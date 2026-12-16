"""M4 手動入札: 検証・差額・返還・通知。"""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.extensions import db
from app.models import Auction, Bid, Notification, User, WalletTransaction
from app.services import bid_service, notification_service
from app.services.errors import (
    ConflictError,
    InsufficientPointsError,
    PermissionDeniedError,
    ValidationError,
)
from app.timeutil import utcnow
from tests.helpers import (
    create_listed_artwork,
    login,
    logout,
    register,
    set_user_balance,
)


def _setup(client, app, *, users=("artist02", "artist03"), start_price=100):
    register(client, username="artist01")
    artwork_id, auction_id = create_listed_artwork(
        app,
        username="artist01",
        title="入札テスト作品",
        start_price=start_price,
    )
    for username in users:
        logout(client)
        register(client, username=username)
    logout(client)
    return artwork_id, auction_id


def _bid(app, auction_id, username, amount, expected_price):
    with app.app_context():
        user = User.query.filter_by(username=username).one()
        bid = bid_service.place_bid(
            auction_id,
            user,
            amount,
            expected_price=expected_price,
        )
        db.session.commit()
        return bid.id


def test_manual_bid_accepts_minimum_and_updates_wallet(client, app):
    _, auction_id = _setup(client, app)
    bid_id = _bid(app, auction_id, "artist02", 101, 100)

    with app.app_context():
        auction = db.session.get(Auction, auction_id)
        user = User.query.filter_by(username="artist02").one()
        bid = db.session.get(Bid, bid_id)
        assert auction.current_price == 101
        assert bid.bid_amount == 101
        assert bid.charged_amount == 101
        assert bid.bid_status == "accepted"
        assert bid.is_auto_bid is False
        assert user.point_balance == 899

        transaction = WalletTransaction.query.filter_by(
            user_id=user.id, transaction_type="bid"
        ).one()
        assert transaction.amount == -101
        assert transaction.balance_after == 899
        assert transaction.idempotency_key == f"bid:{auction_id}:{bid.id}"

        with pytest.raises(ValidationError):
            bidder = User.query.filter_by(username="artist03").one()
            bid_service.place_bid(
                auction_id, bidder, 101, expected_price=101
            )
        db.session.rollback()


def test_manual_bid_rejects_self_low_amount_and_expired(client, app):
    _, auction_id = _setup(client, app)

    with app.app_context():
        artist = User.query.filter_by(username="artist01").one()
        with pytest.raises(PermissionDeniedError):
            bid_service.place_bid(
                auction_id, artist, 101, expected_price=100
            )
        db.session.rollback()

        bidder = User.query.filter_by(username="artist02").one()
        with pytest.raises(ValidationError):
            bid_service.place_bid(
                auction_id, bidder, 100, expected_price=100
            )
        db.session.rollback()

        auction = db.session.get(Auction, auction_id)
        auction.end_time = utcnow() - timedelta(seconds=1)
        db.session.commit()

        with pytest.raises(ConflictError):
            bid_service.place_bid(
                auction_id, bidder, 101, expected_price=100
            )
        db.session.rollback()

        assert Bid.query.count() == 0


def test_expected_price_change_is_rejected_without_side_effects(client, app):
    _, auction_id = _setup(client, app)
    _bid(app, auction_id, "artist02", 101, 100)

    with app.app_context():
        bidder = User.query.filter_by(username="artist03").one()
        with pytest.raises(ConflictError) as exc:
            bid_service.place_bid(
                auction_id, bidder, 120, expected_price=100
            )
        assert exc.value.code == "price_changed"
        db.session.rollback()

        assert Bid.query.count() == 1
        assert bidder.point_balance == 1000
        assert (
            db.session.get(Auction, auction_id).current_price
            == 101
        )


def test_self_increase_charges_only_the_difference(client, app):
    _, auction_id = _setup(client, app)
    _bid(app, auction_id, "artist02", 101, 100)
    _bid(app, auction_id, "artist02", 150, 101)

    with app.app_context():
        user = User.query.filter_by(username="artist02").one()
        bids = (
            Bid.query.filter_by(bidder_id=user.id)
            .order_by(Bid.id.asc())
            .all()
        )
        assert [bid.bid_amount for bid in bids] == [101, 150]
        assert [bid.charged_amount for bid in bids] == [101, 49]
        assert all(bid.refunded_at is None for bid in bids)
        assert user.point_balance == 850
        assert (
            WalletTransaction.query.filter_by(
                user_id=user.id, transaction_type="bid"
            ).count()
            == 2
        )


def test_outbid_refunds_every_unrefunded_bid(client, app):
    _, auction_id = _setup(client, app)
    _bid(app, auction_id, "artist02", 101, 100)
    _bid(app, auction_id, "artist02", 150, 101)
    _bid(app, auction_id, "artist03", 200, 150)

    with app.app_context():
        previous = User.query.filter_by(username="artist02").one()
        winner = User.query.filter_by(username="artist03").one()
        previous_bids = (
            Bid.query.filter_by(bidder_id=previous.id)
            .order_by(Bid.id.asc())
            .all()
        )
        assert [bid.refund_amount for bid in previous_bids] == [101, 49]
        assert all(bid.refunded_at is not None for bid in previous_bids)
        assert previous.point_balance == 1000
        assert winner.point_balance == 800

        refunds = WalletTransaction.query.filter_by(
            user_id=previous.id, transaction_type="refund"
        ).all()
        assert sorted(refund.amount for refund in refunds) == [49, 101]
        assert (
            db.session.get(Auction, auction_id).current_price
            == 200
        )


def test_insufficient_balance_is_rejected(client, app):
    _, auction_id = _setup(client, app)
    set_user_balance(app, "artist02", 50)

    with app.app_context():
        bidder = User.query.filter_by(username="artist02").one()
        with pytest.raises(InsufficientPointsError):
            bid_service.place_bid(
                auction_id, bidder, 101, expected_price=100
            )
        db.session.rollback()

        assert Bid.query.count() == 0
        assert bidder.point_balance == 50
        assert (
            db.session.get(Auction, auction_id).current_price
            == 100
        )


def test_notifications_for_bid_and_outbid_are_deduped(client, app):
    _, auction_id = _setup(client, app)
    _bid(app, auction_id, "artist02", 101, 100)
    _bid(app, auction_id, "artist03", 150, 101)

    with app.app_context():
        seller = User.query.filter_by(username="artist01").one()
        previous = User.query.filter_by(username="artist02").one()
        seller_notifications = Notification.query.filter_by(
            user_id=seller.id, notification_type="bid_received"
        ).all()
        assert len(seller_notifications) == 2
        assert all(
            item.link_path == f"/auctions/{auction_id}"
            for item in seller_notifications
        )

        outbid = Notification.query.filter_by(
            user_id=previous.id, notification_type="outbid"
        ).one()
        assert "返還額 101pt" in outbid.message
        assert Notification.query.count() == 3

        existing, created = notification_service.create_notification(
            user_id=seller.id,
            notification_type="bid_received",
            title="重複",
            message="重複",
            dedupe_key=seller_notifications[0].dedupe_key,
        )
        assert created is False
        assert existing.id == seller_notifications[0].id
        db.session.commit()
        assert Notification.query.count() == 3


def test_bid_routes_use_three_step_form_and_expected_price(client, app):
    _, auction_id = _setup(client, app)
    login(client, "artist02")

    detail = client.get(f"/auctions/{auction_id}")
    html = detail.get_data(as_text=True)
    assert detail.status_code == 200
    assert 'id="bid-form"' in html
    assert 'name="expected_price"' in html
    assert 'value="100"' in html
    assert "確認へ" in html
    assert "detail.js" in html

    response = client.post(
        f"/auctions/{auction_id}/bids",
        data={"bid_amount": "120", "expected_price": "100"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "120pt で入札を受け付けました" in body
    with app.app_context():
        assert (
            db.session.get(Auction, auction_id).current_price
            == 120
        )

    logout(client)
    login(client, "artist03")
    stale = client.post(
        f"/auctions/{auction_id}/bids",
        data={"bid_amount": "150", "expected_price": "100"},
        follow_redirects=True,
    )
    assert "現在価格が変わりました" in stale.get_data(as_text=True)
    with app.app_context():
        assert (
            db.session.get(Auction, auction_id).current_price
            == 120
        )


def test_bid_route_blocks_author_and_guest(client, app):
    _, auction_id = _setup(client, app)

    guest = client.post(
        f"/auctions/{auction_id}/bids",
        data={"bid_amount": "101", "expected_price": "100"},
    )
    assert guest.status_code == 302
    assert "/auth/login" in guest.headers["Location"]

    login(client, "artist01")
    author = client.post(
        f"/auctions/{auction_id}/bids",
        data={"bid_amount": "101", "expected_price": "100"},
        follow_redirects=True,
    )
    assert "自分の作品には入札できません" in author.get_data(as_text=True)
