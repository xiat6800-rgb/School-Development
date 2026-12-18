"""作品・競売のお気に入り。

作品と競売は別テーブルで管理し、片方の登録・解除がもう片方に
影響しない。登録は一意制約で重複を防ぎ、再送は登録済みとして扱う。
"""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.artwork import Artwork
from app.models.auction import Auction
from app.models.favorite import ArtworkFavorite, AuctionFavorite
from app.models.user import User
from app.services import browse_service


def add_artwork_favorite(
    user: User, artwork_id: int
) -> tuple[ArtworkFavorite, bool]:
    """公開作品をお気に入りに登録する。"""
    artwork = browse_service.get_public_artwork(artwork_id)
    existing = ArtworkFavorite.query.filter_by(
        user_id=user.id, artwork_id=artwork.id
    ).first()
    if existing is not None:
        return existing, False

    favorite = ArtworkFavorite(user_id=user.id, artwork_id=artwork.id)
    db.session.add(favorite)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        existing = ArtworkFavorite.query.filter_by(
            user_id=user.id, artwork_id=artwork.id
        ).one()
        return existing, False
    return favorite, True


def remove_artwork_favorite(user: User, artwork_id: int) -> bool:
    """作品のお気に入りを解除する。"""
    favorite = ArtworkFavorite.query.filter_by(
        user_id=user.id, artwork_id=artwork_id
    ).first()
    if favorite is None:
        return False
    db.session.delete(favorite)
    db.session.flush()
    return True


def add_auction_favorite(
    user: User, auction_id: int
) -> tuple[AuctionFavorite, bool]:
    """公開作品の競売をお気に入りに登録する。"""
    auction = browse_service.get_public_auction(auction_id)
    existing = AuctionFavorite.query.filter_by(
        user_id=user.id, auction_id=auction.id
    ).first()
    if existing is not None:
        return existing, False

    favorite = AuctionFavorite(user_id=user.id, auction_id=auction.id)
    db.session.add(favorite)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        existing = AuctionFavorite.query.filter_by(
            user_id=user.id, auction_id=auction.id
        ).one()
        return existing, False
    return favorite, True


def remove_auction_favorite(user: User, auction_id: int) -> bool:
    """競売のお気に入りを解除する。"""
    favorite = AuctionFavorite.query.filter_by(
        user_id=user.id, auction_id=auction_id
    ).first()
    if favorite is None:
        return False
    db.session.delete(favorite)
    db.session.flush()
    return True


def list_artwork_favorites(user: User) -> list[ArtworkFavorite]:
    """公開中の作品お気に入りを新しい順で返す。"""
    return (
        ArtworkFavorite.query.join(
            Artwork, ArtworkFavorite.artwork_id == Artwork.id
        )
        .filter(
            ArtworkFavorite.user_id == user.id,
            browse_service.public_artwork_conditions(),
        )
        .order_by(ArtworkFavorite.created_at.desc(), ArtworkFavorite.id.desc())
        .all()
    )


def list_auction_favorites(user: User) -> list[AuctionFavorite]:
    """公開作品の競売お気に入りを新しい順で返す。"""
    return (
        AuctionFavorite.query.join(
            Auction, AuctionFavorite.auction_id == Auction.id
        )
        .join(Artwork, Auction.artwork_id == Artwork.id)
        .filter(
            AuctionFavorite.user_id == user.id,
            browse_service.public_artwork_conditions(),
        )
        .order_by(AuctionFavorite.created_at.desc(), AuctionFavorite.id.desc())
        .all()
    )


def is_artwork_favorited(user: User, artwork_id: int) -> bool:
    """作品がお気に入り登録済みかを返す。"""
    return (
        ArtworkFavorite.query.filter_by(
            user_id=user.id, artwork_id=artwork_id
        ).first()
        is not None
    )


def is_auction_favorited(user: User, auction_id: int) -> bool:
    """競売がお気に入り登録済みかを返す。"""
    return (
        AuctionFavorite.query.filter_by(
            user_id=user.id, auction_id=auction_id
        ).first()
        is not None
    )
