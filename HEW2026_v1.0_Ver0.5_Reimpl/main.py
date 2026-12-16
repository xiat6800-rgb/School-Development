"""開発用の起動エントリーポイント。

本番では Gunicorn などから ``app:create_app()`` を読み込む。
"""

from __future__ import annotations

import argparse

from app import create_app

app = create_app()


def main() -> None:
    """開発サーバーを起動する。"""
    parser = argparse.ArgumentParser(description="HEW2026 Ver0.5 開発サーバー")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    app.run(host=args.host, port=args.port, debug=app.config.get("DEBUG", False))


if __name__ == "__main__":
    main()
