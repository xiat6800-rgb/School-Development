"""モデルをまとめて公開する。

``create_app`` からこのパッケージを import することで、
Alembic の autogenerate と ``db.create_all`` が全テーブルを認識する。
"""

from __future__ import annotations

from app.models.artwork import Artwork, DrawingSession
from app.models.auction import Auction
from app.models.auto_bid import AutoBidSetting
from app.models.bid import Bid
from app.models.bonus import BonusGrant
from app.models.favorite import ArtworkFavorite, AuctionFavorite
from app.models.notification import Notification
from app.models.tag import ArtworkTag, Tag
from app.models.user import User
from app.models.wallet import WalletTransaction

__all__ = [
    "Artwork",
    "ArtworkFavorite",
    "ArtworkTag",
    "Auction",
    "AuctionFavorite",
    "AutoBidSetting",
    "Bid",
    "BonusGrant",
    "DrawingSession",
    "Notification",
    "Tag",
    "User",
    "WalletTransaction",
]
