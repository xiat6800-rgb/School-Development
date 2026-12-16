"""出品（競売の作成）の業務ロジック。

出品できるのは作者本人の正式保存済み下書きだけ。開始価格は 0 以上、
開催時間は 5・10・15・20 分から選ぶ。イベント終了までに開催時間を
確保できない場合は拒否する。初出品ボーナスは 1 アカウント 1 回。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy.exc import IntegrityError

from app.constants import (
    ARTWORK_DRAFT,
    ARTWORK_LISTED,
    AUCTION_ACTIVE,
    AUCTION_CLOSING,
    AUCTION_DURATIONS,
    BONUS_FIRST_LISTING,
    DEFAULT_AUCTION_MINUTES,
)
from app.extensions import db
from app.models.artwork import Artwork
from app.models.auction import Auction
from app.models.tag import ArtworkTag
from app.models.user import User
from app.services import tag_service
from app.services.errors import (
    BusinessError,
    ConflictError,
    PermissionDeniedError,
    ValidationError,
)
from app.services.point_service import grant_bonus
from app.timeutil import jst_date, utcnow

TITLE_MAX_LENGTH = 200


def _parse_start_price(value) -> int:
    """開始価格を 0 以上の整数として解釈する。"""
    if isinstance(value, bool):
        raise ValidationError("開始価格は 0 以上の整数で入力してください。")
    try:
        price = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "開始価格は 0 以上の整数で入力してください。"
        ) from exc
    if price < 0:
        raise ValidationError("開始価格は 0 以上の整数で入力してください。")
    return price


def _parse_duration(value) -> int:
    """開催時間を 5・10・15・20 分から選ぶ。未指定は 10 分。"""
    if value in (None, ""):
        return DEFAULT_AUCTION_MINUTES
    try:
        minutes = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "開催時間は 5・10・15・20 分から選択してください。"
        ) from exc
    if minutes not in AUCTION_DURATIONS:
        raise ValidationError(
            "開催時間は 5・10・15・20 分から選択してください。"
        )
    return minutes


def _parse_title(value) -> str:
    """タイトルを検証する。"""
    title = (value or "").strip()
    if not title:
        raise ValidationError("タイトルを入力してください。")
    if len(title) > TITLE_MAX_LENGTH:
        raise ValidationError(
            "タイトルは %d 文字以内で入力してください。" % TITLE_MAX_LENGTH
        )
    return title


def _ensure_event_has_time(end_time: datetime, now: datetime) -> None:
    """イベント終了までに開催時間を確保できるか確認する。"""
    event_end = current_app.config.get("EVENT_END_AT")
    if event_end is None:
        return
    if event_end <= now:
        raise BusinessError(
            "イベントは終了しています。新しく出品することはできません。"
        )
    if end_time > event_end:
        raise BusinessError(
            "イベント終了までに開催時間を確保できないため出品できません。"
        )


def create_auction(
    user: User,
    artwork: Artwork,
    *,
    title,
    description,
    tag_ids,
    start_price,
    duration_minutes=None,
    now: datetime | None = None,
) -> tuple[Auction, bool]:
    """作品を公開し、開催中の競売を作成する。

    返り値は ``(auction, first_listing_bonus_created)``。
    """
    if artwork.artist_id != user.id:
        raise PermissionDeniedError("この作品を出品する権限がありません。")
    if not artwork.is_officially_saved:
        raise BusinessError(
            "正式保存が完了していない作品は出品できません。"
        )

    current = now or utcnow()
    existing = Auction.query.filter(
        Auction.artwork_id == artwork.id,
        Auction.status.in_((AUCTION_ACTIVE, AUCTION_CLOSING)),
    ).first()
    if existing is not None:
        raise ConflictError("この作品は既に出品中です。")

    if artwork.status != ARTWORK_DRAFT:
        raise ConflictError("この作品は出品できる状態ではありません。")

    normalized_title = _parse_title(title)
    normalized_description = (description or "").strip()
    price = _parse_start_price(start_price)
    minutes = _parse_duration(duration_minutes)
    tags = tag_service.validate_tag_selection(tag_ids)

    end_time = current + timedelta(minutes=minutes)
    _ensure_event_has_time(end_time, current)

    last_attempt = (
        Auction.query.filter_by(artwork_id=artwork.id)
        .order_by(Auction.attempt_no.desc())
        .first()
    )
    attempt_no = last_attempt.attempt_no + 1 if last_attempt else 1

    artwork.title = normalized_title
    artwork.description = normalized_description
    artwork.status = ARTWORK_LISTED

    auction = Auction(
        artwork_id=artwork.id,
        attempt_no=attempt_no,
        duration_minutes=minutes,
        start_price=price,
        current_price=price,
        status=AUCTION_ACTIVE,
        start_time=current,
        end_time=end_time,
    )
    db.session.add(auction)

    ArtworkTag.query.filter_by(artwork_id=artwork.id).delete()
    for tag in tags:
        db.session.add(ArtworkTag(artwork_id=artwork.id, tag_id=tag.id))

    granted_on = jst_date(current)
    _grant, bonus_created = grant_bonus(
        user,
        bonus_type=BONUS_FIRST_LISTING,
        amount=int(
            current_app.config.get("BONUS_FIRST_LISTING_POINTS", 300)
        ),
        scope_key=f"first_listing:{user.id}",
        granted_on=granted_on,
        artwork_id=artwork.id,
    )

    try:
        db.session.flush()
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError(
            "この作品は既に出品中か、同時に出品されました。"
        ) from exc

    return auction, bonus_created
