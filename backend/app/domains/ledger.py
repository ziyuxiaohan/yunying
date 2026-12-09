from datetime import date, datetime
from sqlalchemy import select, func

from app.core.config import TZ
from app.core.errors import require, BusinessError
from app.db.models import Account, Ledger, Operator, Shop, ShopOperator, Subject, SubjectDetail
from app.domains.common import audit, check_version, decimal, get, manager, setting, sum_money, wire

FIELDS = {
    "account_id",
    "subject_id",
    "detail_id",
    "income_amount",
    "expense_amount",
    "entry_date",
    "actual_date",
    "expense_attribution",
    "shop_id",
    "operator_id",
    "content",
    "reference_no",
}


def activation(db):
    config = setting(db, "activation")
    require(config and config.get("date"), "请由主管或财务负责人先设置系统启用日")
    return date.fromisoformat(config["date"])


def validate_dates(actual: date, entry: date, start: date, today: date):
    require(start <= actual <= today, "实际日期必须在系统启用日至今天之间")
    require(entry <= today, "入账日期不得为未来日期")


def clean(db, data, existing=None):
    require(not set(data) - FIELDS - {"version"}, "包含不允许修改的字段")
    values = {k: data.get(k, getattr(existing, k, None) if existing else None) for k in FIELDS}
    values = {k: None if v == "" else v for k, v in values.items()}
    for k in ["account_id", "subject_id", "detail_id", "entry_date", "actual_date", "content"]:
        require(values[k] is not None, "账户、科目、明细、日期及内容均为必填项")
    has_income, has_expense = values["income_amount"] is not None, values["expense_amount"] is not None
    require(has_income != has_expense, "收入和支出必须且只能填写一项（0 元也视为已填写）")
    for k in ["income_amount", "expense_amount"]:
        if values[k] is not None:
            values[k] = decimal(values[k], 2)
    try:
        for k in ["entry_date", "actual_date"]:
            values[k] = date.fromisoformat(str(values[k]))
    except ValueError:
        raise BusinessError("日期请使用 YYYY-MM-DD 格式") from None
    validate_dates(values["actual_date"], values["entry_date"], activation(db), datetime.now(TZ).date())
    for k, model in [("account_id", Account), ("subject_id", Subject), ("detail_id", SubjectDetail)]:
        get(db, model, values[k], active=not (existing and getattr(existing, k) == values[k]))
    detail = get(db, SubjectDetail, values["detail_id"])
    require(detail.subject_id == values["subject_id"], "二级明细不属于所选科目")
    require(
        isinstance(values["content"], str) and bool(values["content"].strip()) and len(values["content"]) <= 2000,
        "内容不能为空且最多 2000 字",
    )
    if values["reference_no"] is not None:
        require(isinstance(values["reference_no"], str) and len(values["reference_no"]) <= 200, "单据号最多 200 字")
    if has_income:
        require(
            not any(values[k] for k in ["expense_attribution", "shop_id", "operator_id"]),
            "收入不填写费用归属、店铺或运营",
        )
    else:
        require(values["expense_attribution"] in {None, "分摊", "指定"}, "费用归属只能为空、分摊或指定")
        if values["expense_attribution"] == "指定":
            require(bool(values["shop_id"]), "指定支出必须选择店铺")
            get(db, Shop, values["shop_id"], active=True)
            if values["operator_id"]:
                get(db, Operator, values["operator_id"], active=True)
                relation = db.scalar(
                    select(ShopOperator).where(
                        ShopOperator.shop_id == values["shop_id"],
                        ShopOperator.operator_id == values["operator_id"],
                        ShopOperator.is_active.is_(True),
                    )
                )
                require(relation is not None, "运营未与该店铺建立有效关联")
        else:
            require(not values["shop_id"] and not values["operator_id"], "仅指定店铺的支出可选择店铺或运营")
    return values


def save(db, user, data, key=None):
    obj = None
    if key:
        manager(user)
        obj = db.scalar(select(Ledger).where(Ledger.id == key).with_for_update())
        require(obj is not None, "流水不存在", 404)
        require(obj.status == "valid", "已作废或删除的流水不可修改")
        check_version(obj, data)
    values = clean(db, data, obj)
    before = wire(obj) if obj else None
    if obj:
        for key, value in values.items():
            setattr(obj, key, value)
        obj.version += 1
    else:
        obj = Ledger(**values, created_by=user.id)
        db.add(obj)
    db.flush()
    audit(db, user, "修改流水" if before else "录入流水", "ledger", obj.id, before, wire(obj))
    return wire(obj)


def void(db, user, key, version, deleted=False):
    obj = db.scalar(select(Ledger).where(Ledger.id == key).with_for_update())
    require(obj is not None, "流水不存在", 404)
    require(user.role != "finance" or obj.created_by == user.id, "财务人员只能作废或删除本人录入的流水", 403)
    check_version(obj, {"version": version})
    require(obj.status == "valid", "流水已经作废或删除", 409)
    before = wire(obj)
    obj.status = "deleted" if deleted else "void"
    obj.version += 1
    audit(db, user, "删除流水" if deleted else "作废流水", "ledger", key, before, wire(obj))
    return wire(obj)


def balance(db, key, query_date):
    account = get(db, Account, key)
    start = activation(db)
    require(start <= query_date <= datetime.now(TZ).date(), "余额查询日期须在启用日至今天之间")
    income, expense = db.execute(
        select(
            func.coalesce(func.sum(Ledger.income_amount), 0), func.coalesce(func.sum(Ledger.expense_amount), 0)
        ).where(
            Ledger.account_id == key,
            Ledger.actual_date >= start,
            Ledger.actual_date <= query_date,
            Ledger.status == "valid",
        )
    ).one()
    return wire(
        {
            "account_id": key,
            "short_name": account.short_name,
            "date": query_date,
            "activation_date": start,
            "opening_balance": account.opening_balance,
            "income_amount": income,
            "expense_amount": expense,
            "balance": sum_money(account.opening_balance, income, -expense),
        }
    )
