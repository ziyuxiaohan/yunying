from dataclasses import dataclass, asdict
from app.db.models import Account, BusinessType, Operator, Price, Shop, ShopOperator, Subject, SubjectDetail, Supplier


@dataclass
class Field:
    key: str
    label: str
    kind: str = "text"
    required: bool = True
    ref: str | None = None
    options: tuple = ()


F = Field
CATALOG = {
    "business-types": (BusinessType, "业务分类", [F("name", "分类名称")], ["name"]),
    "suppliers": (
        Supplier,
        "供应商",
        [
            F("supplier_code", "供应商编码"),
            F("name", "供应商名称"),
            F("settlement_type", "结算方式", "select", options=("现金", "月结")),
            F("business_type_id", "业务类型", "reference", ref="business-types"),
            F("source_supplier_id", "聚水潭供应商ID", required=False),
        ],
        ["supplier_code"],
    ),
    "accounts": (
        Account,
        "资金账户",
        [
            F("short_name", "账户简称"),
            F("type", "账户类型"),
            F("holder", "持卡人"),
            F("account_number", "账号"),
            F("bank_name", "开户行"),
            F("opening_balance", "期初余额", "money"),
        ],
        ["short_name"],
    ),
    "subjects": (Subject, "会计科目", [F("name", "科目名称")], ["name"]),
    "subject-details": (
        SubjectDetail,
        "二级明细",
        [F("name", "明细名称"), F("subject_id", "所属科目", "reference", ref="subjects")],
        ["name"],
    ),
    "shops": (Shop, "店铺", [F("name", "店铺名称")], ["name"]),
    "operators": (Operator, "运营人员", [F("name", "运营名称")], ["name"]),
    "shop-operators": (
        ShopOperator,
        "店铺与运营关联",
        [F("shop_id", "店铺", "reference", ref="shops"), F("operator_id", "运营", "reference", ref="operators")],
        ["shop_id", "operator_id"],
    ),
    "prices": (
        Price,
        "供应商价格",
        [
            F("supplier_id", "供应商", "reference", ref="suppliers"),
            F("style_code", "款式编号"),
            F("supplier_style_code", "供应商款号"),
            F("properties_value", "颜色及规格"),
            F("price", "采购价格", "money"),
            F("effective_date", "生效日期", "date"),
        ],
        ["supplier_id", "style_code", "properties_value", "effective_date"],
    ),
}


def metadata():
    return {
        key: {
            "title": label,
            "fields": [asdict(field) for field in fields],
            "identity": identity,
            "manager_only": key in {"operators", "shop-operators"},
        }
        for key, (_, label, fields, identity) in CATALOG.items()
    }
