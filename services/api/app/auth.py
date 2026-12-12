from typing import Any

from fastapi import Header, HTTPException

from . import store


def fail(status: int, code: str, message: str) -> None:
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


def current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        fail(401, "unauthorized", "缺少 Authorization: Bearer <token>")
    user = store.get_user_by_token(authorization[7:].strip())
    if not user:
        fail(401, "invalid_token", "token 无效或已失效")
    return user
