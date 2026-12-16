"""M3 お気に入り: 作品と競売の分離・重複・権限・アカウント表示。"""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Artwork, ArtworkFavorite, Auction, AuctionFavorite, User
from app.timeutil import utcnow
from tests.helpers import create_listed_artwork, logout, register


def _setup(client, app):
    register(client, username="artist01")
    artwork_id, auction_id = create_listed_artwork(
        app, username="artist01", title="お気に入り対象"
    )
    logout(client)
    register(client, username="artist02")
    return artwork_id, auction_id


def test_artwork_and_auction_favorites_are_independent(client, app):
    artwork_id, auction_id = _setup(client, app)

    artwork_response = client.post(
        f"/favorites/artworks/{artwork_id}",
        data={"next": f"/auctions/{auction_id}"},
    )
    assert artwork_response.status_code == 302
    assert artwork_response.headers["Location"].endswith(
        f"/auctions/{auction_id}"
    )

    with app.app_context():
        assert ArtworkFavorite.query.count() == 1
        assert AuctionFavorite.query.count() == 0

    auction_response = client.post(
        f"/favorites/auctions/{auction_id}",
        data={"next": f"/auctions/{auction_id}"},
    )
    assert auction_response.status_code == 302

    with app.app_context():
        assert ArtworkFavorite.query.count() == 1
        assert AuctionFavorite.query.count() == 1

    account = client.get("/account/")
    html = account.get_data(as_text=True)
    assert account.status_code == 200
    assert "お気に入り作品" in html
    assert "お気に入りオークション" in html
    assert "お気に入り対象" in html

    client.post(f"/favorites/artworks/{artwork_id}/remove")
    with app.app_context():
        assert ArtworkFavorite.query.count() == 0
        assert AuctionFavorite.query.count() == 1

    client.post(f"/favorites/auctions/{auction_id}/remove")
    with app.app_context():
        assert AuctionFavorite.query.count() == 0


def test_duplicate_favorite_is_blocked(client, app):
    artwork_id, auction_id = _setup(client, app)

    first = client.post(f"/favorites/artworks/{artwork_id}")
    second = client.post(
        f"/favorites/artworks/{artwork_id}", follow_redirects=True
    )
    assert first.status_code == 302
    assert "既にお気に入り" in second.get_data(as_text=True)

    client.post(f"/favorites/auctions/{auction_id}")
    client.post(
        f"/favorites/auctions/{auction_id}", follow_redirects=True
    )

    with app.app_context():
        assert ArtworkFavorite.query.count() == 1
        assert AuctionFavorite.query.count() == 1


def test_favorite_unique_constraints_are_enforced(app):
    with app.app_context():
        user = User(
            username="constraint",
            disp_name="constraint",
            point_balance=0,
            auth_version=0,
        )
        user.set_password("password123")
        db.session.add(user)
        db.session.flush()
        artwork = Artwork(
            artist_id=user.id,
            title="制約テスト",
            status="listed",
            official_saved_at=utcnow(),
            original_png_path="originals/test.png",
            layer_zip_path="layers/test.zip",
        )
        db.session.add(artwork)
        db.session.flush()
        auction = Auction(
            artwork_id=artwork.id,
            attempt_no=1,
            duration_minutes=10,
            start_price=0,
            current_price=0,
            status="active",
            start_time=utcnow(),
            end_time=utcnow(),
        )
        db.session.add(auction)
        db.session.commit()
        user_id = user.id
        artwork_id = artwork.id
        auction_id = auction.id

        db.session.add_all(
            [
                ArtworkFavorite(user_id=user_id, artwork_id=artwork_id),
                ArtworkFavorite(user_id=user_id, artwork_id=artwork_id),
            ]
        )
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

        db.session.add_all(
            [
                AuctionFavorite(user_id=user_id, auction_id=auction_id),
                AuctionFavorite(user_id=user_id, auction_id=auction_id),
            ]
        )
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_cannot_favorite_draft_or_hidden_artwork(client, app):
    _setup(client, app)
    with app.app_context():
        user = User.query.filter_by(username="artist01").one()
        draft = Artwork(
            artist_id=user.id,
            title="下書き",
            status="draft",
            official_saved_at=utcnow(),
            original_png_path="originals/draft.png",
            layer_zip_path="layers/draft.zip",
        )
        hidden = Artwork(
            artist_id=user.id,
            title="非表示",
            status="listed",
            visibility="hidden",
            official_saved_at=utcnow(),
            original_png_path="originals/hidden.png",
            layer_zip_path="layers/hidden.zip",
        )
        db.session.add_all([draft, hidden])
        db.session.commit()
        draft_id = draft.id
        hidden_id = hidden.id

    assert client.post(f"/favorites/artworks/{draft_id}").status_code == 404
    assert client.post(f"/favorites/artworks/{hidden_id}").status_code == 404
    with app.app_context():
        assert ArtworkFavorite.query.count() == 0


def test_guest_favorite_requires_login(client, app):
    register(client, username="artist01")
    artwork_id, auction_id = create_listed_artwork(
        app, username="artist01", title="ゲスト確認"
    )
    logout(client)
    with app.app_context():
        assert Artwork.query.count() == 1

    artwork_response = client.post(f"/favorites/artworks/{artwork_id}")
    auction_response = client.post(f"/favorites/auctions/{auction_id}")
    assert artwork_response.status_code == 302
    assert auction_response.status_code == 302
    assert "/auth/login" in artwork_response.headers["Location"]
    assert "/auth/login" in auction_response.headers["Location"]
