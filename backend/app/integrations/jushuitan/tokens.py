"""Renew existing authorization once per token version, under an interprocess lock."""

import fcntl
import importlib.util
import json
import os
from datetime import datetime, timedelta, timezone

from app.core.config import ENV, ROOT
from app.core.errors import BusinessError


def ensure_token(db):
    from sqlalchemy import select
    from app.db.models import Notification, Setting, User

    path = ROOT / ".secrets/jushuitan-token.json"
    try:
        token = json.loads(path.read_text())
        expires = datetime.fromisoformat(token["expires_at"])
        if expires - datetime.now(timezone.utc) > timedelta(hours=24):
            return
        fingerprint = str(token["expires_at"])
        state = db.scalar(select(Setting).where(Setting.key == "token_refresh"))
        if state and state.value.get("expires_at") == fingerprint and state.value.get("failed"):
            raise BusinessError("聚水潭授权续期失败，请处理授权后重试")
        fd = os.open(path.parent / ".jst-token.lock", os.O_CREAT | os.O_RDWR, 0o600)
        with os.fdopen(fd, "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            token = json.loads(path.read_text())
            spec = importlib.util.spec_from_file_location("linlin_token_helper", ROOT / "scripts/jushuitan_token.py")
            helper = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(helper)
            try:
                if helper.refresh_due(token):
                    params = helper.build_refresh_params(
                        ENV["JST_APP_KEY"], ENV["JST_APP_SECRET"], token["refresh_token"]
                    )
                    # Commit the attempt before network IO: a crash cannot silently cause repeated rotation.
                    if not state:
                        state = Setting(key="token_refresh", value={})
                        db.add(state)
                    state.value = {
                        "expires_at": token["expires_at"],
                        "failed": True,
                        "at": datetime.now(timezone.utc).isoformat(),
                    }
                    db.commit()
                    helper.save_token(path, helper.fetch_token(params, helper.REFRESH_URL))
                    state.value = {"expires_at": token["expires_at"], "failed": False}
                    db.commit()
            except Exception:
                if not state:
                    state = Setting(key="token_refresh", value={})
                    db.add(state)
                state.value = {"expires_at": fingerprint, "failed": True}
                for user in db.scalars(select(User).where(User.role != "finance", User.is_active.is_(True))):
                    db.add(Notification(user_id=user.id, message="聚水潭授权不可用或续期失败，请处理授权后重试同步"))
                db.commit()
                raise BusinessError("聚水潭授权不可用或续期失败，请处理授权后重试") from None
    except BusinessError:
        raise
    except (OSError, KeyError, ValueError, TypeError):
        raise BusinessError("聚水潭授权配置不可用，请检查授权文件") from None
