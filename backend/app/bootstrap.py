"""Create the first supervisor in an already migrated, isolated application schema."""

from datetime import datetime
import json
import os
import secrets
import tempfile

from sqlalchemy import select

from app.core.config import PRIVATE, TZ, ENV
from app.core.security import PASSWORDS
from app.db.models import BusinessType, User
from app.db.session import SessionLocal


def main():
    username = ENV.get("APP_ADMIN_USERNAME", "admin")
    with SessionLocal.begin() as db:
        if db.scalar(select(User.id).limit(1)):
            print("已有系统账号，未创建或重置密码。")
            return
        password = "Ll" + secrets.token_urlsafe(20) + "9"
        db.add(
            User(username=username, display_name="系统主管", role="supervisor", password_hash=PASSWORDS.hash(password))
        )
        for name in ["采购入库", "采购退货", "样衣入库", "样衣退货", "包装消耗"]:
            db.add(BusinessType(name=name))
        db.flush()
        fd, temporary = tempfile.mkstemp(prefix=".initial-admin-", dir=PRIVATE)
        with os.fdopen(fd, "w") as handle:
            json.dump(
                {"username": username, "password": password, "created_at": datetime.now(TZ).isoformat()},
                handle,
                ensure_ascii=False,
                indent=2,
            )
        os.replace(temporary, PRIVATE / "initial-admin.json")
    print("已创建主管账号；初始凭证保存在 .secrets/application/initial-admin.json（0600），未打印密码。")


if __name__ == "__main__":
    main()
