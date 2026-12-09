#!/usr/bin/env python3
"""Probe supplier_i_id for at most twenty SKUs already seen in a private purchase run."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

try:
    from .jushuitan_token import ROOT, TokenError, load_credentials
    from .jushuitan_purchasein import PurchaseClient, ProbeError, platform_failure, save_private
except ImportError:
    from jushuitan_token import ROOT, TokenError, load_credentials
    from jushuitan_purchasein import PurchaseClient, ProbeError, platform_failure, save_private


def main():
    parser = argparse.ArgumentParser(description="最多 20 个已见 SKU 的供应商款号只读联调")
    parser.add_argument("--purchase-run", type=Path, required=True)
    args = parser.parse_args()
    try:
        run = args.purchase_run.resolve()
        if not run.is_dir() or run.parent != (ROOT / ".secrets/purchasein").resolve():
            raise ProbeError("数据来源必须是本项目 .secrets/purchasein 下已有联调目录。")
        skus = []
        for path in sorted(run.glob("page-*.json")):
            response = json.loads(path.read_text()).get("response", {})
            if response.get("code") != 0:
                continue
            for row in (response.get("data") or {}).get("datas") or []:
                for item in row.get("items") or []:
                    value = item.get("sku_id")
                    if isinstance(value, str) and value and value not in skus:
                        skus.append(value)
                    if len(skus) >= 20:
                        break
                if len(skus) >= 20:
                    break
            if len(skus) >= 20:
                break
        if not skus:
            raise ProbeError("来源目录没有可查询的 SKU。")
        key, secret = load_credentials(ROOT / ".env.local")
        token = json.loads((ROOT / ".secrets/jushuitan-token.json").read_text())
        if datetime.fromisoformat(token["expires_at"]) <= datetime.now(timezone.utc):
            raise ProbeError("本地令牌已过期。")
        result = PurchaseClient(key, secret, token["access_token"]).query_skus(skus)
        path = ROOT / ".secrets/sku" / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json")
        save_private(path, {"query_sku_ids": skus, "response": result})
        print(f"私有证据：{path}")
        if not isinstance(result, dict) or type(result.get("code")) is not int or result["code"] != 0:
            if isinstance(result, dict) and result.get("code") == 190:
                raise ProbeError("商品查询错误码 190：无 API 权限，需开通 /open/sku/query。")
            raise ProbeError(platform_failure(result))
        data = result.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("datas"), list) or data.get("has_next") is not False:
            raise ProbeError("商品查询结果为空或格式异常/分页未结束，字段验证不通过。")
        rows = data["datas"]
        print(f"请求 SKU：{len(skus)}；返回：{len(rows)}；供应商款号非空：{sum(bool(r.get('supplier_i_id')) for r in rows)}")
        return 0
    except (ProbeError, TokenError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError, TypeError):
        print("本地配置、来源数据或响应格式无效；未输出敏感内容。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
