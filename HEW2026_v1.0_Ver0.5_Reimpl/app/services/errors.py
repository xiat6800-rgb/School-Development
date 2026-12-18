"""業務例外。

ルートはこれらの例外を捕捉し、利用者向けの日本語メッセージとして表示する。
``code`` は画面側の分岐（保存猶予切れの再試行可否など）に使う。
"""

from __future__ import annotations


class BusinessError(ValueError):
    """利用者にそのまま表示してよい業務ルール違反。"""

    def __init__(
        self,
        message: str,
        *,
        code: str = "business_error",
        status_code: int = 400,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class ValidationError(BusinessError):
    """入力値の検証で見つかった業務ルール違反。"""

    def __init__(self, message: str, *, code: str = "validation_error") -> None:
        super().__init__(message, code=code, status_code=400)


class NotFoundError(BusinessError):
    """対象が存在しない。"""

    def __init__(self, message: str = "対象が見つかりません。"):
        super().__init__(message, code="not_found", status_code=404)


class PermissionDeniedError(BusinessError):
    """操作権限がない。"""

    def __init__(self, message: str = "この操作を行う権限がありません。"):
        super().__init__(message, code="forbidden", status_code=403)


class ConflictError(BusinessError):
    """状態の競合により操作できない。"""

    def __init__(self, message: str, *, code: str = "conflict"):
        super().__init__(message, code=code, status_code=409)


class InsufficientPointsError(BusinessError):
    """ポイント残高が不足している。"""

    def __init__(
        self, message: str = "ポイント残高が不足しています。"
    ):
        super().__init__(
            message, code="insufficient_balance", status_code=400
        )
