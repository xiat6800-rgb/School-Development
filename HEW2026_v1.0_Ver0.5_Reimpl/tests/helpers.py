"""テスト用の操作ヘルパー。"""

from __future__ import annotations

import re
import struct
import zlib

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
