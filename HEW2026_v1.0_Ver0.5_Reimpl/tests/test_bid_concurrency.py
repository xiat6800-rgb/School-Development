"""M4 同時実行: 同額入札と残高競合を MySQL の行ロックで検証する。"""

from __future__ import annotations

import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy.exc import OperationalError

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


def _run_concurrently(workers, app, timeout=60):
    barrier = threading.Barrier(len(workers))

    def run(worker):
        with app.app_context():
            barrier.wait(timeout=15)
            return worker()

    with ThreadPoolExecutor(max_workers=len(workers)) as executor:
        futures = [executor.submit(run, worker) for worker in workers]
        return [future.result(timeout=timeout) for future in futures]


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


def _create_stress_users(app, count=20):
    """同時入札用の利用者を直接作成する（登録ボーナスなし）。"""
    with app.app_context():
        users = []
        for index in range(count):
            user = User(
                username=f"stress{index:02d}",
                disp_name=f"Stress {index}",
                password_hash="test-only",
                point_balance=1000,
            )
            db.session.add(user)
            users.append(user)
        db.session.commit()
        return [(user.id, user.username) for user in users]


def test_twenty_concurrent_bidders_keep_balance_and_ledger(client, app):
    """20 人が同時に 1pt ずつ競り上げても、残高・台帳・最高価格が壊れない。"""
    _require_mysql(app)
    register(client, username="artist01")
    bidders = _create_stress_users(app, 20)
    _, auction_id = create_listed_artwork(
        app,
        username="artist01",
        title="20 人同時入札",
        start_price=100,
        end_in_minutes=60,
    )

    def worker(user_id):
        def run():
            for _attempt in range(300):
                try:
                    auction = (
                        Auction.query.filter_by(id=auction_id)
                        .populate_existing()
                        .one()
                    )
                    current = auction.current_price
                    user = db.session.get(User, user_id)
                    bid_service.place_bid(
                        auction_id,
                        user,
                        current + 1,
                        expected_price=current,
                    )
                    db.session.commit()
                    return ("ok", user_id)
                except BusinessError as error:
                    db.session.rollback()
                    if error.code in {"price_changed", "validation_error"}:
                        time.sleep(random.uniform(0.001, 0.004))
                        continue
                    return ("error", error.code)
                except OperationalError:
                    db.session.rollback()
                    time.sleep(0.02)
                    continue
            return ("exhausted", user_id)

        return run

    results = _run_concurrently(
        [worker(user_id) for user_id, _ in bidders], app, timeout=180
    )
    assert all(result[0] == "ok" for result in results), results

    with app.app_context():
        auction = db.session.get(Auction, auction_id)
        assert auction.current_price == 120

        accepted = (
            Bid.query.filter_by(
                auction_id=auction_id, bid_status="accepted"
            )
            .order_by(Bid.id.asc())
            .all()
        )
        assert len(accepted) == 20
        assert len({bid.bidder_id for bid in accepted}) == 20
        assert sorted(bid.bid_amount for bid in accepted) == list(
            range(101, 121)
        )
        highest = max(bid.bid_amount for bid in accepted)
        assert sum(1 for bid in accepted if bid.bid_amount == highest) == 1

        users = (
            User.query.filter(User.username.like("stress%"))
            .order_by(User.id.asc())
            .all()
        )
        assert len(users) == 20
        assert all((user.point_balance or 0) >= 0 for user in users)
        assert sum(user.point_balance for user in users) == 20 * 1000 - 120

        winner = next(
            bid for bid in accepted if bid.bid_amount == highest
        ).bidder_id
        for user in users:
            transactions = (
                WalletTransaction.query.filter_by(user_id=user.id)
                .order_by(WalletTransaction.id.asc())
                .all()
            )
            assert transactions
            assert transactions[-1].balance_after == user.point_balance
            if user.id == winner:
                assert len(transactions) == 1
                assert transactions[0].transaction_type == "bid"
                assert user.point_balance == 880
            else:
                assert len(transactions) == 2
                assert transactions[0].transaction_type == "bid"
                assert transactions[1].transaction_type == "refund"
                assert transactions[0].amount == -transactions[1].amount
                assert transactions[0].balance_after == (
                    1000 + transactions[0].amount
                )
                assert transactions[1].balance_after == 1000
                assert user.point_balance == 1000

        assert WalletTransaction.query.filter_by(
            transaction_type="bid"
        ).count() == 20
        assert WalletTransaction.query.filter_by(
            transaction_type="refund"
        ).count() == 19
