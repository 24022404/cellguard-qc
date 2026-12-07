"""Stateless HMAC-signed tokens; no extra dependency."""
import base64, hashlib, hmac, json, time
from fastapi import Depends, HTTPException, Request
from . import config


def _sign(payload: bytes) -> str:
    return hmac.new(config.SECRET_KEY.encode(), payload, hashlib.sha256).hexdigest()


def make_token(username: str) -> str:
    u = config.USERS[username]
    body = json.dumps({"u": username, "r": u["role"], "exp": int(time.time()) + config.TOKEN_TTL_HOURS * 3600}).encode()
    b = base64.urlsafe_b64encode(body).decode()
    return f"{b}.{_sign(body)}"


def parse_token(token: str) -> dict | None:
    try:
        b, sig = token.split(".", 1)
        body = base64.urlsafe_b64decode(b.encode())
        if not hmac.compare_digest(sig, _sign(body)):
            return None
        data = json.loads(body)
        if data["exp"] < time.time() or data["u"] not in config.USERS:
            return None
        return {"username": data["u"], "role": data["r"], "name": config.USERS[data["u"]]["name"]}
    except Exception:
        return None


def current_user(request: Request) -> dict:
    token = ""
    h = request.headers.get("authorization", "")
    if h.lower().startswith("bearer "):
        token = h[7:]
    token = token or request.query_params.get("token", "")
    user = parse_token(token) if token else None
    if not user:
        raise HTTPException(401, "Chưa đăng nhập hoặc phiên đã hết hạn")
    return user


def require_lead(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "lead":
        raise HTTPException(403, "Chỉ Trưởng QC được thực hiện thao tác này")
    return user


def require_admin(request: Request, user: dict = Depends(current_user)) -> dict:
    """Quản trị ẩn: cần đăng nhập (vai nào cũng được) + giao diện đã mở khóa (header X-Admin-Unlock: 1).
    Đây là ẩn giao diện phục vụ trình bày, không phải bảo mật mạnh; mọi thao tác vẫn vào nhật ký kiểm toán."""
    if request.headers.get("x-admin-unlock") != "1":
        raise HTTPException(403, "Chức năng quản trị đang ẩn")
    return user
