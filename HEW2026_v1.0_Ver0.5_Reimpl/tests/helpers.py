"""テスト用の操作ヘルパー。"""

from __future__ import annotations

import json
import re
import struct
import zlib
from datetime import timedelta

DEFAULT_PASSWORD = "password123"

_RECOVERY_CODE_PATTERN = re.compile(
    r'class="recovery-code"[^>]*>\s*([A-Z0-9\-]+)\s*<'
)


def extract_recovery_code(response) -> str:
    """復旧コード表示ページからコードを取り出す。"""
    html = response.get_data(as_text=True)
    match = _RECOVERY_CODE_PATTERN.search(html)
    assert match, "復旧コードが画面に表示されていません"
    return match.group(1)


def register(
    client,
    username: str = "artist01",
    password: str = DEFAULT_PASSWORD,
) -> str:
    """登録してログイン状態にし、復旧コードを返す。"""
    response = client.post(
        "/auth/register",
        data={
            "username": username,
            "password": password,
            "password_confirm": password,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    return extract_recovery_code(response)


def login(
    client, username: str = "artist01", password: str = DEFAULT_PASSWORD
):
    """ログインする。"""
    return client.post(
        "/auth/login",
        data={"username": username, "password": password},
        follow_redirects=True,
    )


def logout(client):
    """ログアウトする。"""
    return client.post("/auth/logout", follow_redirects=True)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def solid_png(
    width: int = 1024, height: int = 1024, rgb: tuple[int, int, int] = (255, 255, 255)
) -> bytes:
    """単色塗りの PNG を生成する（描画テスト用）。"""
    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(raw))
        + _png_chunk(b"IEND", b"")
    )


def png_with_padding(extra_bytes: int, **kwargs) -> bytes:
    """PNG の末尾に余分なバイトを付けたデータ（容量超過テスト用）。

    PNG の署名と IHDR は有効なままなので、容量判定だけを試せる。
    """
    return solid_png(**kwargs) + b"\x00" * extra_bytes


class FakeUpload:
    """``read`` だけを持つ簡易アップロード（サービス単体テスト用）。"""

    def __init__(self, data: bytes, filename: str = "upload.png") -> None:
        self._data = data
        self._position = 0
        self.filename = filename

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            chunk = self._data[self._position:]
            self._position = len(self._data)
            return chunk
        chunk = self._data[self._position:self._position + size]
        self._position += len(chunk)
        return chunk


def layer_manifest(count: int = 1) -> str:
    """レイヤー構成情報（manifest）を生成する。"""
    return json.dumps(
        {
            "version": 1,
            "width": 1024,
            "height": 1024,
            "layers": [
                {
                    "name": f"レイヤー{index + 1}",
                    "order": index + 1,
                    "visible": True,
                    "opacity": 1.0,
                }
                for index in range(count)
            ],
        }
    )


def make_saved_artwork(app, username: str = "artist01", now=None) -> int:
    """描画から正式保存まで実行し、作品 ID を返す。"""
    from app.extensions import db
    from app.models.user import User
    from app.services import artwork_service

    with app.app_context():
        user = User.query.filter_by(username=username).one()
        artwork, session = artwork_service.start_drawing_session(
            user, 60, now=now
        )
        artwork_service.finish_drawing_session(session, now=now)
        png = solid_png()
        artwork_service.save_draft_assets(
            user,
            artwork,
            png_file=FakeUpload(png),
            layer_files=[FakeUpload(png)],
            manifest_raw=layer_manifest(1),
            now=now,
        )
        db.session.commit()
        return artwork.id


def create_listed_artwork(    app,
    username: str = "artist01",
    *,
    title: str = "公開作品",
    tag_names=(),
    status: str = "listed",
    visibility: str = "public",
    with_auction: bool = True,
    end_in_minutes: int = 10,
    start_price: int = 100,
) -> tuple[int, int | None]:
    """公開作品と開催中競売を直接作成する（閲覧・検索テスト用）。"""
    from app.extensions import db
    from app.models.artwork import Artwork
    from app.models.auction import Auction
    from app.models.tag import ArtworkTag, Tag
    from app.models.user import User
    from app.timeutil import utcnow

    with app.app_context():
        user = User.query.filter_by(username=username).one()
        now = utcnow()
        artwork = Artwork(
            artist_id=user.id,
            title=title,
            description=f"{title} の説明",
            status=status,
            visibility=visibility,
            preview_path="previews/test.png",
            original_png_path="originals/test.png",
            layer_zip_path="layers/test.zip",
            layer_count=1,
            png_bytes=100,
            zip_bytes=200,
            official_saved_at=now,
        )
        db.session.add(artwork)
        db.session.flush()

        for name in tag_names:
            tag = Tag.query.filter_by(name=name).first()
            if tag is None:
                tag = Tag(name=name)
                db.session.add(tag)
                db.session.flush()
            db.session.add(
                ArtworkTag(artwork_id=artwork.id, tag_id=tag.id)
            )

        auction_id = None
        if with_auction:
            auction = Auction(
                artwork_id=artwork.id,
                attempt_no=1,
                duration_minutes=10,
                start_price=start_price,
                current_price=start_price,
                status="active",
                start_time=now - timedelta(minutes=1),
                end_time=now + timedelta(minutes=end_in_minutes),
            )
            db.session.add(auction)
            db.session.flush()
            auction_id = auction.id

        db.session.commit()
        return artwork.id, auction_id


def set_user_balance(app, username: str, balance: int) -> None:
    """テスト用に利用者のポイント残高を設定する。"""
    from app.extensions import db
    from app.models.user import User

    with app.app_context():
        user = User.query.filter_by(username=username).one()
        user.point_balance = balance
        db.session.commit()
