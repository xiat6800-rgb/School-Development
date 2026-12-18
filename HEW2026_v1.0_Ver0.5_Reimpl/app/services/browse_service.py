"""公開作品・開催中競売の取得。

公開条件は「正式保存済み・公開・出品中または落札済み」とする。
下書きや非公開作品はゲストにも作者以外にも返さない。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_

from app.constants import (
    ARTWORK_LISTED,
    ARTWORK_SOLD,
    AUCTION_ACTIVE,
    AUCTION_CLOSING,
    VISIBILITY_PUBLIC,
)
from app.models.artwork import Artwork
from app.models.auction import Auction
from app.models.bid import Bid
from app.models.tag import Tag
from app.services.errors import NotFoundError
from app.timeutil import utcnow


def public_artwork_conditions():
    """公開作品の SQL 条件を返す。"""
    return and_(
        Artwork.official_saved_at.isnot(None),
        Artwork.original_png_path.isnot(None),
        Artwork.layer_zip_path.isnot(None),
        Artwork.visibility == VISIBILITY_PUBLIC,
        Artwork.status.in_((ARTWORK_LISTED, ARTWORK_SOLD)),
    )


def list_public_artworks(limit: int | None = None) -> list[Artwork]:
    """公開作品を新しい順に返す。"""
    query = (
        Artwork.query.filter(public_artwork_conditions())
        .order_by(Artwork.official_saved_at.desc(), Artwork.id.desc())
    )
    if limit:
        query = query.limit(limit)
    return query.all()


def list_active_auctions(
    *, now: datetime | None = None, limit: int | None = None
) -> list[Auction]:
    """終了前の開催中競売を、終了が近い順で返す。"""
    current = now or utcnow()
    query = (
        Auction.query.join(Artwork, Auction.artwork_id == Artwork.id)
        .filter(
            Auction.status.in_((AUCTION_ACTIVE, AUCTION_CLOSING)),
            Auction.end_time > current,
            public_artwork_conditions(),
        )
        .order_by(Auction.end_time.asc(), Auction.id.asc())
    )
    if limit:
        query = query.limit(limit)
    return query.all()


def search_public_artworks(tag_ids: list[int]) -> list[Artwork]:
    """指定タグをすべて持つ公開作品を返す（AND 検索）。"""
    query = Artwork.query.filter(public_artwork_conditions())
    for tag_id in tag_ids:
        query = query.filter(Artwork.tags.any(Tag.id == tag_id))
    return query.order_by(
        Artwork.official_saved_at.desc(), Artwork.id.desc()
    ).all()


def get_public_artwork(artwork_id: int) -> Artwork:
    """公開作品を 1 件取得する。非公開・下書きは 404 相当。"""
    artwork = Artwork.query.filter(
        Artwork.id == artwork_id, public_artwork_conditions()
    ).first()
    if artwork is None:
        raise NotFoundError("作品が見つかりません。")
    return artwork


def get_public_auction(auction_id: int) -> Auction:
    """公開作品に属する競売を 1 件取得する。"""
    auction = (
        Auction.query.join(Artwork, Auction.artwork_id == Artwork.id)
        .filter(Auction.id == auction_id, public_artwork_conditions())
        .first()
    )
    if auction is None:
        raise NotFoundError("オークションが見つかりません。")
    return auction


def list_auction_bids(auction_id: int) -> list[Bid]:
    """競売の入札履歴を新しい順に返す。"""
    return (
        Bid.query.filter_by(auction_id=auction_id, bid_status="accepted")
        .order_by(Bid.created_at.desc(), Bid.id.desc())
        .all()
    )


def list_user_artworks(user_id: int) -> list[Artwork]:
    """作者本人の出品履歴（出品中・落札済み）を返す。"""
    return (
        Artwork.query.filter(
            Artwork.artist_id == user_id,
            Artwork.status.in_((ARTWORK_LISTED, ARTWORK_SOLD)),
        )
        .order_by(Artwork.official_saved_at.desc(), Artwork.id.desc())
        .all()
    )
