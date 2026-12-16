"""M4 同時実行: 同額入札と残高競合を MySQL の行ロックで検証する。"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.extensions import db
from app.models import Auction, Bid, User, WalletTransaction
from app.services import bid_service
from app.services.errors import BusinessError
from tests.helpers import (
    create_listed_artwork,
    logout,
    register,
    set_user_balance,
)


def _require_mysql(app):
    with app.app_context():
        if db.engine.dialect.name != "mysql":
            pytest.skip("同時実行テストは MySQL でのみ実行します")


def _prepare_users(client, app):
    register(client, username="artist01")
    for username in ("artist02", "artist03"):
        logout(client)
        register(client, username=username)
    logout(client)
    with app.app_context():
        return {
            user.username: user.id for user in User.query.all()
        }


def _run_concurrently(workers, app):
    barrier = threading.Barrier(len(workers))

    def run(worker):
        with app.app_context():
            barrier.wait(timeout=15)
            return worker()

    with ThreadPoolExecutor(max_workers=len(workers)) as executor:
        futures = [executor.submit(run, worker) for worker in workers]
        return [future.result(timeout=30) for future in futures]


def test_two_same_amount_bids_have_one_winner(client, app):
    _require_mysql(app)
    user_ids = _prepare_users(client, app)
    _, auction_id = create_listed_artwork(
        app, username="artist01", title="同額競合", start_price=100
    )

    def bid_as(user_id):
        def worker():
            user = db.session.get(User, user_id)
            try:
                bid = bid_service.place_bid(
                    auction_id, user, 101, expected_price=100
                )
                db.session.commit()
                return ("ok", bid.id)
            except BusinessError as error:
                db.session.rollback()
                return ("error", error.code)

        return worker

    results = _run_concurrently(
        [bid_as(user_ids["artist02"]), bid_as(user_ids["artist03"])], app
    )
    successes = [result for result in results if result[0] == "ok"]
    failures = [result for result in results if result[0] == "error"]
    assert len(successes) == 1
    assert len(failures) == 1
    assert failures[0][1] in {"price_changed", "validation_error"}

    with app.app_context():
        auction = db.session.get(Auction, auction_id)
        assert auction.current_price == 101
        assert Bid.query.filter_by(auction_id=auction_id).count() == 1
        balances = {
            user.username: user.point_balance for user in User.query.all()
        }
        assert balances["artist01"] == 1000
        assert sorted(
            [balances["artist02"], balances["artist03"]]
        ) == [899, 1000]
        assert WalletTransaction.query.filter_by(
            transaction_type="bid"
        ).count() == 1


def test_concurrent_bids_cannot_overdraw_balance(client, app):
    _require_mysql(app)
    user_ids = _prepare_users(client, app)
    _, first_auction = create_listed_artwork(
        app, username="artist01", title="残高競合1", start_price=100
    )
    _, second_auction = create_listed_artwork(
        app, username="artist01", title="残高競合2", start_price=100
    )
    set_user_balance(app, "artist02", 150)

    def bid_on(auction_id):
        def worker():
            user = db.session.get(User, user_ids["artist02"])
            try:
                bid = bid_service.place_bid(
                    auction_id, user, 101, expected_price=100
                )
                db.session.commit()
                return ("ok", bid.id)
            except BusinessError as error:
                db.session.rollback()
                return ("error", error.code)

        return worker

    results = _run_concurrently(
        [bid_on(first_auction), bid_on(second_auction)], app
    )
    successes = [result for result in results if result[0] == "ok"]
    failures = [result for result in results if result[0] == "error"]
    assert len(successes) == 1
    assert len(failures) == 1
    assert failures[0][1] == "insufficient_balance"

    with app.app_context():
        user = db.session.get(User, user_ids["artist02"])
        assert user.point_balance == 49
        assert Bid.query.count() == 1
        auctions = Auction.query.order_by(Auction.id.asc()).all()
        assert sorted(auction.current_price for auction in auctions) == [
            100,
            101,
        ]
        assert WalletTransaction.query.filter_by(
            user_id=user.id, transaction_type="bid"
        ).count() == 1
