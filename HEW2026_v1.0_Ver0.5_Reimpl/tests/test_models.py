"""M0 スキーマ: 13 テーブルと主要な一意制約・外部キーの確認。"""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.exc import DataError, IntegrityError, OperationalError

from app.extensions import db
from app.models import (
    Artwork,
    Auction,
    Bid,
    BonusGrant,
    Notification,
    User,
    WalletTransaction,
)
from app.timeutil import jst_today, utcnow

EXPECTED_TABLES = {
    "artwork_bookmarks",
    "artwork_tags",
    "artworks",
    "auctions",
    "auto_bid_settings",
    "bids",
    "bonus_grants",
    "bookmarks",
    "drawing_sessions",
    "notifications",
    "tags",
    "users",
    "wallet_transactions",
}


def make_user(username: str = "artist01", points: int = 0) -> User:
    user = User(
        username=username,
        disp_name=username,
        point_balance=points,
        auth_version=0,
    )
    user.set_password("password123")
    db.session.add(user)
    db.session.commit()
    return user


def make_artwork(artist: User, title: str = "作品") -> Artwork:
    artwork = Artwork(artist_id=artist.id, title=title, status="draft")
    db.session.add(artwork)
    db.session.commit()
    return artwork


def make_auction(artwork: Artwork, attempt_no: int = 1) -> Auction:
    auction = Auction(
        artwork_id=artwork.id,
        attempt_no=attempt_no,
        duration_minutes=10,
        start_price=0,
        current_price=0,
        status="active",
        start_time=utcnow(),
        end_time=utcnow(),
    )
    db.session.add(auction)
    db.session.commit()
    return auction


def test_all_thirteen_tables_exist(app_ctx):
    tables = set(inspect(db.engine).get_table_names())
    assert EXPECTED_TABLES.issubset(tables)


def test_tables_use_innodb_and_utf8mb4(app_ctx):
    rows = db.session.execute(
        sa.text(
            "SELECT table_name, engine, table_collation "
            "FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_name <> 'alembic_version'"
        )
    ).all()
    assert len(rows) >= len(EXPECTED_TABLES)
    for _name, engine, collation in rows:
        assert engine == "InnoDB"
        assert collation.startswith("utf8mb4")


def test_only_one_active_auction_per_artwork(app_ctx):
    artist = make_user()
    artwork = make_artwork(artist)

    first = make_auction(artwork, attempt_no=1)

    with pytest.raises(IntegrityError):
        make_auction(artwork, attempt_no=2)
    db.session.rollback()

    first.status = "ended"
    db.session.commit()

    second = make_auction(artwork, attempt_no=2)
    assert second.id is not None


def test_multiple_bids_per_auction_are_stored(app_ctx):
    seller = make_user("artist01")
    bidder = make_user("bidder01")
    artwork = make_artwork(seller)
    auction = make_auction(artwork)

    db.session.add_all(
        [
            Bid(
                auction_id=auction.id,
                bidder_id=bidder.id,
                bid_amount=10,
                charged_amount=10,
            ),
            Bid(
                auction_id=auction.id,
                bidder_id=bidder.id,
                bid_amount=20,
                charged_amount=10,
            ),
        ]
    )
    db.session.commit()

    assert Bid.query.filter_by(auction_id=auction.id).count() == 2


def test_wallet_idempotency_key_is_unique(app_ctx):
    user = make_user()
    db.session.add(
        WalletTransaction(
            user_id=user.id,
            transaction_type="bonus",
            amount=100,
            balance_after=100,
            idempotency_key="bonus:1",
        )
    )
    db.session.commit()

    db.session.add(
        WalletTransaction(
            user_id=user.id,
            transaction_type="bonus",
            amount=100,
            balance_after=200,
            idempotency_key="bonus:1",
        )
    )
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_bonus_scope_key_is_unique(app_ctx):
    user = make_user()
    db.session.add(
        BonusGrant(
            user_id=user.id,
            bonus_type="signup",
            amount=1000,
            scope_key=f"signup:{user.id}",
            granted_on=jst_today(),
        )
    )
    db.session.commit()

    db.session.add(
        BonusGrant(
            user_id=user.id,
            bonus_type="signup",
            amount=1000,
            scope_key=f"signup:{user.id}",
            granted_on=jst_today(),
        )
    )
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_notification_dedupe_key_is_unique(app_ctx):
    user = make_user()
    for _ in range(2):
        db.session.add(
            Notification(
                user_id=user.id,
                notification_type="bonus_granted",
                title="ボーナス",
                message="付与しました",
                dedupe_key="bonus:signup:1",
            )
        )
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_point_balance_is_never_negative(app_ctx):
    user = make_user(points=10)

    column = next(
        column
        for column in inspect(db.engine).get_columns("users")
        if column["name"] == "point_balance"
    )
    assert getattr(column["type"], "unsigned", False) is True

    try:
        db.session.execute(
            sa.text("UPDATE users SET point_balance = -1 WHERE id = :id"),
            {"id": user.id},
        )
        db.session.commit()
    except (IntegrityError, DataError, OperationalError):
        db.session.rollback()

    db.session.expire_all()
    assert db.session.get(User, user.id).point_balance >= 0


def test_auction_winner_bid_foreign_key_exists(app_ctx):
    foreign_keys = {
        fk["name"] for fk in inspect(db.engine).get_foreign_keys("auctions")
    }
    assert "fk_auctions_winner_bid" in foreign_keys
