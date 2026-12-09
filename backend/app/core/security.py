from datetime import timedelta
import hashlib
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Request
from sqlalchemy import select, delete, func

from app.core.config import ORIGINS
from app.core.errors import require
from app.db.models import LoginAttempt, LoginSession, User, now
from app.db.session import get_db
from app.domains.common import audit

PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY = PASSWORDS.hash(secrets.token_urlsafe(32))


def password_policy(value):
    require(
        isinstance(value, str)
        and 8 <= len(value) <= 128
        and re.search("[A-Z]", value)
        and re.search("[a-z]", value)
        and re.search("[0-9]", value),
        "密码须为 8–128 位，包含大写、小写字母和数字",
    )


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def verify_password(hashed, supplied):
    try:
        return PASSWORDS.verify(hashed, supplied)
    except (VerificationError, InvalidHashError):
        return False


def check_origin(request):
    origin = request.headers.get("origin")
    require(not origin or origin in ORIGINS, "请求来源不被允许", 403, "CSRF")


def login(db, request, username, password):
    check_origin(request)
    require(isinstance(username, str) and isinstance(password, str) and len(password) <= 128, "用户名或密码不正确", 401)
    source = token_hash(request.client.host if request.client else "unknown")
    count = db.scalar(
        select(func.count())
        .select_from(LoginAttempt)
        .where(LoginAttempt.source_hash == source, LoginAttempt.created_at > now() - timedelta(minutes=1))
    )
    require(count < 12, "登录请求过于频繁，请一分钟后重试", 429, "RATE_LIMIT")
    # Persist rate events even when authentication is rejected, without locking an employee account.
    db.add(LoginAttempt(source_hash=source))
    db.commit()
    user = db.scalar(select(User).where(User.username == username))
    valid = verify_password(user.password_hash if user else DUMMY, password)
    require(valid and user is not None and user.is_active, "用户名或密码不正确，或账号已停用", 401, "LOGIN_FAILED")
    token, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
    session = LoginSession(
        user_id=user.id, token_hash=token_hash(token), csrf_token=csrf, expires_at=now() + timedelta(hours=8)
    )
    db.add(session)
    audit(db, user, "登录", "users", user.id)
    db.flush()
    return user, session, token


def current_user(request: Request, db=Depends(get_db)):
    token = request.cookies.get("linlin_session", "")
    session = (
        db.scalar(
            select(LoginSession).where(LoginSession.token_hash == token_hash(token), LoginSession.expires_at > now())
        )
        if token
        else None
    )
    user = db.get(User, session.user_id) if session else None
    require(user and user.is_active, "请登录后继续", 401, "UNAUTHENTICATED")
    request.state.login_session = session
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_origin(request)
        header = request.headers.get("x-csrf-token", "")
        require(secrets.compare_digest(header, session.csrf_token), "登录校验已失效，请刷新页面后重试", 403, "CSRF")
    return user


def revoke(db, user_id):
    db.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
