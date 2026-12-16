"""テスト用の操作ヘルパー。"""

from __future__ import annotations

import re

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
