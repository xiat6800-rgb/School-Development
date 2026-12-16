"""M5 落札確定: 二段階処理・入金・通知・冪等・ダウンロード権限。"""

from __future__ import annotations

from datetime import timedelta

from app.constants import (
    NOTIFICATION_AUCTION_NO_BID,
    NOTIFICATION_AUCTION_SOLD,
    NOTIFICATION_AUCTION_WON,
)
from app.extensions import db
from app.models import (
    Artwork,
    Auction,
    Bid,
    Notification,
    User,
    WalletTransaction,
)
from app.services import auction_service, bid_service
from app.timeutil import utcnow
from tests.helpers import (
    create_listed_artwork,
    login,
    logout,
    make_saved_artwork,
    register,
)


def _setup(client, app, *, with_bid: bool = True):
    register(client, username="artist01")
    artwork_id, auction_id = create_listed_artwork(
        app,
        username="artist01",
        title="落札テスト作品",
        start_price=100,
    )
    for username in ("artist02", "artist03"):
        logout(client)
        register(client, username=username)
    logout(client)

    if with_bid:
        with app.app_context():
            bidder = User.query.filter_by(username="artist02").one()
            bid_service.place_bid(
                auction_id, bidder, 101, expected_price=100
            )
            db.session.commit()

    with app.app_context():
        auction = db.session.get(Auction, auction_id)
        auction.end_time = utcnow() - timedelta(seconds=1)
        db.session.commit()
    return artwork_id, auction_id


def test_expired_active_auction_moves_to_closing(client, app):
    _, auction_id = _setup(client, app)

    with app.app_context():
        ids = auction_service.mark_expired_auctions_as_closing()
        db.session.commit()
        assert ids == [auction_id]
        assert db.session.get(Auction, auction_id).status == "closing"

    detail = client.get(f"/auctions/{auction_id}")
    assert "終了・結果確定待ち" in detail.get_data(as_text=True)

    with app.app_context():
        auction, changed = auction_service.close_auction(auction_id)
        db.session.commit()
        assert changed is True
        assert auction.status == "ended"


def test_close_with_bid_pays_seller_once_and_notifies(client, app):
    artwork_id, auction_id = _setup(client, app)

    with app.app_context():
        seller_before = User.query.filter_by(username="artist01").one()
        winner_before = User.query.filter_by(username="artist02").one()
        assert seller_before.point_balance == 1000
        assert winner_before.point_balance == 899
        seller_balance = seller_before.point_balance
        winner_balance = winner_before.point_balance

        auction, changed = auction_service.close_auction(auction_id)
        db.session.commit()

        assert changed is True
        assert auction.status == "ended"
        assert auction.closed_reason == "time_expired"
        assert auction.final_price == 101
        assert auction.winner.username == "artist02"
        assert auction.winner_bid_id is not None
        assert db.session.get(Artwork, artwork_id).status == "sold"

        seller = User.query.filter_by(username="artist01").one()
        winner = User.query.filter_by(username="artist02").one()
        assert seller.point_balance == seller_balance + 101
        assert winner.point_balance == winner_balance

        payout = WalletTransaction.query.filter_by(
            transaction_type="payout", related_auction_id=auction_id
        ).one()
        assert payout.amount == 101
        assert payout.balance_after == seller_balance + 101
        assert payout.idempotency_key == f"payout:{auction_id}"

        assert Notification.query.filter_by(
            user_id=winner.id,
            notification_type=NOTIFICATION_AUCTION_WON,
        ).count() == 1
        assert Notification.query.filter_by(
            user_id=seller.id,
            notification_type=NOTIFICATION_AUCTION_SOLD,
        ).count() == 1

        again, changed_again = auction_service.close_auction(auction_id)
        db.session.commit()
        assert changed_again is False
        assert again.status == "ended"
        assert (
            User.query.filter_by(username="artist01").one().point_balance
            == seller_balance + 101
        )
        assert WalletTransaction.query.filter_by(
            transaction_type="payout", related_auction_id=auction_id
        ).count() == 1
        assert Notification.query.filter_by(
            notification_type=NOTIFICATION_AUCTION_SOLD,
            related_auction_id=auction_id,
        ).count() == 1


def test_close_without_bid_keeps_public_history(client, app):
    artwork_id, auction_id = _setup(client, app, with_bid=False)

    with app.app_context():
        auction, changed = auction_service.close_auction(auction_id)
        db.session.commit()

        assert changed is True
        assert auction.status == "ended"
        assert auction.winner_id is None
        assert auction.winner_bid_id is None
        assert auction.final_price is None
        assert auction.closed_reason == "no_bid"
        assert db.session.get(Artwork, artwork_id).status == "listed"

        seller = User.query.filter_by(username="artist01").one()
        assert seller.point_balance == 1000
        assert Notification.query.filter_by(
            user_id=seller.id,
            notification_type=NOTIFICATION_AUCTION_NO_BID,
        ).count() == 1
        assert WalletTransaction.query.filter_by(
            transaction_type="payout"
        ).count() == 0

        _, changed_again = auction_service.close_auction(auction_id)
        db.session.commit()
        assert changed_again is False
        assert Notification.query.filter_by(
            notification_type=NOTIFICATION_AUCTION_NO_BID
        ).count() == 1


def test_same_amount_tie_goes_to_earlier_bid(client, app):
    _, auction_id = _setup(client, app, with_bid=False)

    with app.app_context():
        auction = db.session.get(Auction, auction_id)
        first = User.query.filter_by(username="artist02").one()
        second = User.query.filter_by(username="artist03").one()
        now = utcnow()
        db.session.add_all(
            [
                Bid(
                    auction_id=auction_id,
                    bidder_id=first.id,
                    bid_amount=120,
                    charged_amount=120,
                    bid_status="accepted",
                    created_at=now - timedelta(seconds=2),
                ),
                Bid(
                    auction_id=auction_id,
                    bidder_id=second.id,
                    bid_amount=120,
                    charged_amount=120,
                    bid_status="accepted",
                    created_at=now - timedelta(seconds=1),
                ),
            ]
        )
        auction.current_price = 120
        db.session.commit()

        auction, changed = auction_service.close_auction(auction_id)
        db.session.commit()
        assert changed is True
        assert auction.winner_id == first.id
        assert auction.final_price == 120


def test_close_expired_auctions_is_retryable(client, app):
    _, first_auction = _setup(client, app)
    _, second_auction = create_listed_artwork(
        app,
        username="artist01",
        title="二件目の作品",
        end_in_minutes=-1,
    )
    with app.app_context():
        second = db.session.get(Auction, second_auction)
        second.status = "closing"
        db.session.commit()
        second_id = second.id

    with app.app_context():
        results = auction_service.close_expired_auctions()

    assert {auction_id for auction_id, _ in results} == {
        first_auction,
        second_id,
    }
    assert all(changed for _, changed in results)

    with app.app_context():
        assert (
            Auction.query.filter_by(status="ended").count() == 2
        )
        seller = User.query.filter_by(username="artist01").one()
        assert (
            WalletTransaction.query.filter_by(
                user_id=seller.id, transaction_type="payout"
            ).count()
            == 1
        )

        assert auction_service.close_expired_auctions() == []

    with app.app_context():
        seller = User.query.filter_by(username="artist01").one()
        assert (
            WalletTransaction.query.filter_by(
                user_id=seller.id, transaction_type="payout"
            ).count()
            == 1
        )


def test_close_auctions_cli(client, app):
    _, auction_id = _setup(client, app)
    runner = app.test_cli_runner()
    result = runner.invoke(args=["close-auctions"])
    assert result.exit_code == 0, result.output
    assert "確定 1 件" in result.output

    with app.app_context():
        assert db.session.get(Auction, auction_id).status == "ended"


def _post_listing(client, artwork_id: int, title: str):
    return client.post(
        f"/artworks/{artwork_id}/listing",
        data={
            "title": title,
            "description": "落札ダウンロード確認",
            "tag_ids": [],
            "start_price": "100",
            "duration_minutes": "10",
        },
    )


def test_download_permissions_before_and_after_close(client, app):
    register(client, username="artist01")
    artwork_id = make_saved_artwork(app, "artist01")
    assert _post_listing(client, artwork_id, "ダウンロード権限").status_code == 302

    with app.app_context():
        auction_id = Auction.query.filter_by(artwork_id=artwork_id).one().id

    logout(client)
    register(client, username="artist02")
    logout(client)
    register(client, username="artist03")
    logout(client)

    login(client, "artist01")
    assert client.get(
        f"/artworks/{artwork_id}/download/original"
    ).status_code == 403
    logout(client)

    login(client, "artist02")
    assert client.get(
        f"/artworks/{artwork_id}/download/original"
    ).status_code == 403
    logout(client)

    login(client, "artist03")
    assert client.get(
        f"/artworks/{artwork_id}/download/original"
    ).status_code == 403
    logout(client)

    login(client, "artist02")
    bid_service_response = client.post(
        f"/auctions/{auction_id}/bids",
        data={"bid_amount": "101", "expected_price": "100"},
        follow_redirects=True,
    )
    assert "101pt で入札を受け付けました" in bid_service_response.get_data(
        as_text=True
    )
    logout(client)

    with app.app_context():
        auction = db.session.get(Auction, auction_id)
        auction.end_time = utcnow() - timedelta(seconds=1)
        db.session.commit()
        auction_service.close_auction(auction_id)
        db.session.commit()

    login(client, "artist01")
    author_original = client.get(
        f"/artworks/{artwork_id}/download/original"
    )
    assert author_original.status_code == 200
    assert author_original.data.startswith(b"\x89PNG")
    assert client.get(
        f"/artworks/{artwork_id}/download/layers"
    ).status_code == 200
    logout(client)

    login(client, "artist02")
    winner_original = client.get(
        f"/artworks/{artwork_id}/download/original"
    )
    assert winner_original.status_code == 200
    assert winner_original.data.startswith(b"\x89PNG")
    assert client.get(
        f"/artworks/{artwork_id}/download/layers"
    ).status_code == 200
    detail = client.get(f"/auctions/{auction_id}")
    detail_html = detail.get_data(as_text=True)
    assert "落札者" in detail_html
    assert "101 pt" in detail_html
    assert "作品データ" in detail_html
    logout(client)

    login(client, "artist03")
    assert client.get(
        f"/artworks/{artwork_id}/download/original"
    ).status_code == 403
    third_detail = client.get(f"/auctions/{auction_id}")
    assert "作者と落札者のみ" in third_detail.get_data(as_text=True)
    logout(client)

    guest = client.get(f"/artworks/{artwork_id}/download/original")
    assert guest.status_code == 302
    assert "/auth/login" in guest.headers["Location"]


def test_ended_no_bid_allows_author_download(client, app):
    register(client, username="artist01")
    artwork_id = make_saved_artwork(app, "artist01")
    _post_listing(client, artwork_id, "未落札ダウンロード")
    with app.app_context():
        auction_id = Auction.query.filter_by(artwork_id=artwork_id).one().id
        auction = db.session.get(Auction, auction_id)
        auction.end_time = utcnow() - timedelta(seconds=1)
        db.session.commit()
        auction_service.close_auction(auction_id)
        db.session.commit()

    response = client.get(f"/artworks/{artwork_id}/download/original")
    assert response.status_code == 200
    detail = client.get(f"/auctions/{auction_id}")
    assert "落札者なし" in detail.get_data(as_text=True)
