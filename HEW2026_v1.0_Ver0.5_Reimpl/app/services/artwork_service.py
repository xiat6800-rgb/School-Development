"""描画・正式保存の業務ロジック。

仕様決定事項 2・3 章：
- 制限時間は 10 秒・30 秒・1 分・5 分。開始後の変更は不可
- 開始時刻と期限はサーバーで記録する
- 完成・期限で描画を固定し、保存だけ 60 秒再試行できる
- 合成 PNG とレイヤー ZIP の両方を保存できた時点で正式保存成功
- 正式保存後は加筆不可。描画ボーナスは日本時間で 1 日 1 回
"""

from __future__ import annotations

from datetime import datetime, timedelta

from flask import current_app

from app.constants import (
    ARTWORK_DRAFT,
    ARTWORK_MAKING,
    AUCTION_ACTIVE,
    AUCTION_CLOSING,
    AUCTION_ENDED,
    BONUS_DAILY_DRAW,
    DRAW_DURATIONS,
    DRAWING_ACTIVE,
    DRAWING_EXPIRED,
    DRAWING_FINISHED,
    DRAWING_SAVED,
)
from app.extensions import db
from app.models.artwork import Artwork, DrawingSession
from app.models.auction import Auction
from app.models.user import User
from app.services.errors import (
    BusinessError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.services.event_service import is_event_closed
from app.services.image_service import (
    read_upload,
    remove_saved,
    save_png,
    validate_png,
)
from app.services.layer_service import save_layer_archive, validate_layer_assets
from app.services.point_service import grant_bonus
from app.timeutil import jst_date, utcnow


def _grace_seconds() -> int:
    """保存猶予の秒数を設定から取得する。"""
    return int(current_app.config.get("SAVE_GRACE_SECONDS", 60))


def start_drawing_session(
    user: User,
    duration_seconds,
    *,
    now: datetime | None = None,
) -> tuple[Artwork, DrawingSession]:
    """描画を開始し、作品と描画セッションを作る。

    制限時間は 10・30・60・300 秒のいずれか。開始後に変更する
    メソッドは用意しない（期限はこの時点で確定する）。
    """
    try:
        seconds = int(duration_seconds)
    except (TypeError, ValueError) as exc:
        raise ValidationError("描画時間を選択してください。") from exc
    if seconds not in DRAW_DURATIONS:
        raise ValidationError(
            "描画時間は 10秒・30秒・1分・5分から選択してください。"
        )

    started_at = now or utcnow()
    if is_event_closed(started_at):
        raise BusinessError(
            "イベントは終了したため、描画を開始できません。"
        )
    artwork = Artwork(
        artist_id=user.id,
        title="",
        description=None,
        status=ARTWORK_MAKING,
    )
    db.session.add(artwork)
    db.session.flush()

    session = DrawingSession(
        artwork_id=artwork.id,
        user_id=user.id,
        duration_seconds=seconds,
        started_at=started_at,
        deadline_at=started_at + timedelta(seconds=seconds),
        status=DRAWING_ACTIVE,
    )
    db.session.add(session)
    db.session.flush()
    return artwork, session


def get_artwork(artwork_id: int) -> Artwork:
    """作品を 1 件取得する。存在しなければ 404 相当の例外。"""
    artwork = db.session.get(Artwork, artwork_id)
    if artwork is None:
        raise NotFoundError("作品が見つかりません。")
    return artwork


def get_owned_artwork(artwork_id: int, user: User) -> Artwork:
    """作者本人にだけ作品を返す。"""
    artwork = get_artwork(artwork_id)
    if artwork.artist_id != user.id:
        raise PermissionDeniedError("この作品を操作する権限がありません。")
    return artwork


def refresh_drawing_session(
    session: DrawingSession,
    *,
    now: datetime | None = None,
) -> DrawingSession:
    """経過時間に応じて描画セッションの状態を進める。

    - 期限到達で完成扱いに固定し、保存猶予を設定する
    - 保存猶予を過ぎたら期限切れにする（出品・ボーナス不可）
    """
    if session.status in (DRAWING_SAVED, DRAWING_EXPIRED):
        return session

    current = now or utcnow()
    if session.status == DRAWING_ACTIVE and current >= session.deadline_at:
        session.finished_at = session.deadline_at
        session.save_grace_until = session.deadline_at + timedelta(
            seconds=_grace_seconds()
        )
        session.status = DRAWING_FINISHED

    if (
        session.status == DRAWING_FINISHED
        and session.save_grace_until is not None
        and current > session.save_grace_until
    ):
        session.status = DRAWING_EXPIRED

    return session


def finish_drawing_session(
    session: DrawingSession,
    *,
    now: datetime | None = None,
) -> DrawingSession:
    """完成操作または期限到達で描画を固定する。

    2 回目以降の呼び出しでは期限・猶予を変更しない（冪等）。
    """
    if session.status in (DRAWING_SAVED, DRAWING_EXPIRED):
        return session
    if session.status == DRAWING_FINISHED:
        return session

    current = now or utcnow()
    finished_at = min(current, session.deadline_at)
    session.finished_at = finished_at
    session.save_grace_until = finished_at + timedelta(seconds=_grace_seconds())
    session.status = DRAWING_FINISHED
    return session


def drawing_state(
    artwork: Artwork,
    *,
    now: datetime | None = None,
) -> dict:
    """画面表示用に描画状態をまとめる。

    呼び出し前に :func:`refresh_drawing_session` で状態を進めておく。
    """
    session = artwork.drawing_session
    current = now or utcnow()
    if session is None:
        return {
            "status": None,
            "can_draw": False,
            "can_save": False,
            "saved": artwork.official_saved_at is not None,
            "expired": False,
            "remaining_seconds": 0,
            "grace_remaining_seconds": 0,
        }

    remaining = 0
    if session.deadline_at is not None:
        remaining = max(0, int((session.deadline_at - current).total_seconds()))

    grace_remaining = 0
    if session.save_grace_until is not None:
        grace_remaining = max(
            0, int((session.save_grace_until - current).total_seconds())
        )

    saved = artwork.official_saved_at is not None
    return {
        "status": session.status,
        "can_draw": (
            not saved
            and session.status == DRAWING_ACTIVE
            and current < session.deadline_at
        ),
        "can_save": (
            not saved
            and session.status == DRAWING_FINISHED
            and session.save_grace_until is not None
            and current <= session.save_grace_until
        ),
        "saved": saved,
        "expired": session.status == DRAWING_EXPIRED,
        "remaining_seconds": remaining,
        "grace_remaining_seconds": grace_remaining,
    }


def list_user_drafts(user: User) -> list[Artwork]:
    """本人の制作中・下書き作品を新しい順に返す。"""
    return (
        Artwork.query.filter(
            Artwork.artist_id == user.id,
            Artwork.status.in_((ARTWORK_MAKING, ARTWORK_DRAFT)),
        )
        .order_by(Artwork.created_at.desc(), Artwork.id.desc())
        .all()
    )


def save_draft_assets(
    user: User,
    artwork: Artwork,
    *,
    png_file,
    layer_files,
    manifest_raw: str | None,
    now: datetime | None = None,
) -> tuple[Artwork, bool, object | None]:
    """合成 PNG とレイヤー ZIP を保存して正式保存を完了する。

    返り値は ``(artwork, created, bonus_grant)``。同じ作品の再送では
    ファイルを書き換えず、ボーナスも重複付与しない（``created=False``）。
    """
    if artwork.artist_id != user.id:
        raise PermissionDeniedError("この作品を操作する権限がありません。")

    # 同時送信で二重保存・二重付与にならないよう作品行をロックする。
    db.session.refresh(artwork, with_for_update=True)

    if artwork.official_saved_at is not None:
        return artwork, False, None
    if artwork.status != ARTWORK_MAKING:
        raise ConflictError("この作品は保存できる状態ではありません。")

    session = artwork.drawing_session
    if session is None:
        raise BusinessError("描画セッションが見つかりません。")

    current = now or utcnow()
    refresh_drawing_session(session, now=current)
    if session.status == DRAWING_ACTIVE:
        # 完成操作を経ずに保存した場合も、その時点で描画を固定する。
        finish_drawing_session(session, now=current)

    if session.status != DRAWING_FINISHED:
        if session.status == DRAWING_EXPIRED:
            raise ConflictError(
                "保存猶予が切れました。この作品は出品できません。",
                code="grace_expired",
            )
        raise ConflictError("この作品は保存できる状態ではありません。")

    if session.save_grace_until is None or current > session.save_grace_until:
        session.status = DRAWING_EXPIRED
        raise ConflictError(
            "保存猶予が切れました。この作品は出品できません。",
            code="grace_expired",
        )

    canvas_size = int(current_app.config["CANVAS_SIZE"])
    png_data = read_upload(
        png_file, max_bytes=int(current_app.config["MAX_IMAGE_BYTES"])
    )
    validate_png(png_data, expected_size=canvas_size)
    layers = validate_layer_assets(layer_files, manifest_raw)

    saved_paths: list[str] = []
    try:
        preview_path = save_png(png_data, "previews")
        saved_paths.append(preview_path)
        original_path = save_png(png_data, "originals")
        saved_paths.append(original_path)
        zip_path, zip_bytes = save_layer_archive(
            layers, artwork_id=artwork.id, saved_at=current
        )
        saved_paths.append(zip_path)
    except Exception:
        remove_saved(saved_paths)
        raise

    artwork.preview_path = preview_path
    artwork.original_png_path = original_path
    artwork.layer_zip_path = zip_path
    artwork.layer_count = len(layers)
    artwork.png_bytes = len(png_data)
    artwork.zip_bytes = zip_bytes
    artwork.official_saved_at = current
    artwork.status = ARTWORK_DRAFT

    session.status = DRAWING_SAVED
    session.finished_at = session.finished_at or current

    bonus_grant = None
    granted_on = jst_date(current)
    grant, created_bonus = grant_bonus(
        user,
        bonus_type=BONUS_DAILY_DRAW,
        amount=int(current_app.config.get("BONUS_DRAW_POINTS", 100)),
        scope_key=f"daily_draw:{user.id}:{granted_on.isoformat()}",
        granted_on=granted_on,
        artwork_id=artwork.id,
    )
    if created_bonus:
        bonus_grant = grant

    db.session.flush()
    return artwork, True, bonus_grant


def can_download_assets(artwork: Artwork, user) -> bool:
    """原寸 PNG・レイヤー ZIP のダウンロード権限を判定する。

    開催中・確定待ちの競売がある間は誰も取得できない。確定後は作者と
    落札者だけが取得できる。下書きなど競売のない作品は作者のみ取得できる。
    """
    if not getattr(user, "is_authenticated", False):
        return False
    open_auction = Auction.query.filter(
        Auction.artwork_id == artwork.id,
        Auction.status.in_((AUCTION_ACTIVE, AUCTION_CLOSING)),
    ).first()
    if open_auction is not None:
        return False
    if artwork.artist_id == user.id:
        return True
    return (
        Auction.query.filter_by(
            artwork_id=artwork.id,
            status=AUCTION_ENDED,
            winner_id=user.id,
        ).first()
        is not None
    )
