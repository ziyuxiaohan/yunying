from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json

from sqlalchemy import select
from sqlalchemy.inspection import inspect

from app.core.errors import BusinessError, require
from app.core.context import request_id
from app.db.models import Audit


def wire(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: wire(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [wire(v) for v in value]
    if hasattr(value, "__table__"):
        return {
            c.key: wire(getattr(value, c.key))
            for c in inspect(value).mapper.column_attrs
            if c.key not in {"password_hash", "token_hash", "csrf_token"}
        }
    return value


def digest(value) -> str:
    return hashlib.sha256(json.dumps(wire(value), ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def decimal(value, places: int | None = None) -> Decimal:
    require(not isinstance(value, (float, bool)), "金额和数量请使用十进制字符串")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise BusinessError("请输入有效的十进制数值") from None
    require(
        result.is_finite() and len(result.as_tuple().digits) <= 100 and abs(result.as_tuple().exponent) <= 100,
        "数值超出支持范围",
    )
    if places is not None:
        with localcontext() as context:
            context.prec = max(210, len(result.as_tuple().digits) + abs(result.as_tuple().exponent) + places + 2)
            require(result == result.quantize(Decimal(1).scaleb(-places)), f"金额最多保留 {places} 位小数")
    return result


def product(qty: Decimal, price: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = max(40, len(qty.as_tuple().digits) + len(price.as_tuple().digits) + 2)
        return qty * price


def sum_money(*values):
    with localcontext() as context:
        context.prec = 220
        return sum(values, Decimal(0))


def audit(db, user, action: str, entity: str, entity_id: str, before=None, after=None):
    db.add(
        Audit(
            actor_id=user.id if user else None,
            actor_name=user.display_name if user else "系统任务",
            action=action,
            entity_type=entity,
            entity_id=entity_id,
            before=wire(before),
            after=wire(after),
            request_id=request_id.get(),
        )
    )


def get(db, model, key: str, active: bool = False):
    obj = db.get(model, key)
    require(obj is not None, "记录不存在或已删除", 404, "NOT_FOUND")
    if active:
        require(getattr(obj, "is_active", True), "所选资料已停用，请重新选择")
    return obj


def check_version(obj, data: dict):
    require(data.get("version") == obj.version, "记录已被其他操作更新，请刷新后重试", 409, "VERSION_CONFLICT")


def manager(user):
    require(user.role in {"supervisor", "finance_manager"}, "此操作仅公司主管和财务负责人可用", 403, "FORBIDDEN")


def setting(db, key: str):
    from app.db.models import Setting

    obj = db.scalar(select(Setting).where(Setting.key == key))
    return obj.value if obj else None
