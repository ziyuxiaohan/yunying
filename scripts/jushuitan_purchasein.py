#!/usr/bin/env python3
"""Bounded, read-only purchase-in probe. This is not a production sync job."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib import error, parse, request

try:
    from .jushuitan_token import ROOT, NoRedirect, TokenError, load_credentials, make_sign
except ImportError:
    from jushuitan_token import ROOT, NoRedirect, TokenError, load_credentials, make_sign


URL = "https://openapi.jushuitan.com/open/webapi/wmsapi/purchasein/purchaseinquery"
SKU_URL = "https://openapi.jushuitan.com/open/sku/query"
STATUSES = ("WaitConfirm", "Confirmed", "Cancelled", "Delete", "Archive", "OuterConfirming")
HEAD_FIELDS = ("io_id", "io_date", "supplier_name", "supplier_id", "status", "modified", "ts")
ITEM_FIELDS = ("ioi_id", "sku_id", "i_id", "name", "properties_value", "qty", "cost_price")


class ProbeError(Exception):
    pass


def save_private(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temp_name = tempfile.mkstemp(prefix=".probe-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, default=str)
            handle.write("\n")
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def time_windows(begin, end):
    """Six-day overlapping boundaries, always below the documented seven-day cap."""
    if begin >= end:
        raise ProbeError("开始时间必须早于结束时间。")
    while begin < end:
        stop = min(begin + timedelta(days=6), end)
        yield begin, stop
        begin = stop


def build_biz(begin, end, page_index=1, page_size=50, date_type=0):
    if not 1 <= page_size <= 50 or page_index < 1 or date_type not in (0, 2):
        raise ProbeError("分页或日期类型参数无效。")
    if not timedelta(0) < end - begin <= timedelta(days=7):
        raise ProbeError("每次查询窗口必须大于 0 且不超过 7 天。")
    return {
        "modified_begin": begin.strftime("%Y-%m-%d %H:%M:%S"),
        "modified_end": end.strftime("%Y-%m-%d %H:%M:%S"),
        "date_type": date_type,
        "page_index": page_index,
        "page_size": page_size,
        "statuss": list(STATUSES),
        "is_get_total": True,
    }


def platform_failure(result):
    code = result.get("code") if isinstance(result, dict) else None
    safe_code = str(code) if type(code) is int else "未知"
    # Only extract the platform's known whitelist diagnostic; do not echo arbitrary messages.
    msg = str(result.get("msg", "")) if isinstance(result, dict) else ""
    if code == 110 and "白名单" in msg:
        match = re.search(r"(?:\d{1,3}\.){3}\d{1,3}", msg)
        suffix = f"（出口 IP {match.group()}）" if match else ""
        return f"聚水潭 IP 白名单拒绝，错误码 110{suffix}。"
    return f"聚水潭未返回成功结果，错误码 {safe_code}；原响应仅保存到私有目录。"


class PurchaseClient:
    def __init__(self, app_key, app_secret, access_token):
        self.app_key = app_key
        self.app_secret = app_secret
        self.access_token = access_token

    def query(self, biz):
        return self._request(URL, biz)

    def query_skus(self, sku_ids):
        if not 1 <= len(sku_ids) <= 20 or any(not isinstance(x, str) or not x or "," in x for x in sku_ids):
            raise ProbeError("商品查询每批需 1—20 个有效 SKU，编码不能包含逗号。")
        return self._request(SKU_URL, {"sku_ids": ",".join(sku_ids), "page_index": 1, "page_size": 100})

    def _request(self, endpoint, biz):
        if endpoint not in (URL, SKU_URL):
            raise ProbeError("不允许的查询接口。")
        params = {
            "app_key": self.app_key, "access_token": self.access_token,
            "timestamp": str(int(time.time())), "charset": "utf-8", "version": "2",
            "biz": json.dumps(biz, ensure_ascii=False, separators=(",", ":")),
        }
        params["sign"] = make_sign(self.app_secret, params)
        req = request.Request(
            endpoint, data=parse.urlencode(params).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"},
        )
        try:
            with request.build_opener(NoRedirect).open(req, timeout=30) as response:
                return json.load(response, parse_float=Decimal)
        except error.HTTPError as exc:
            raise ProbeError(f"只读查询返回 HTTP {exc.code}，未输出响应正文。") from None
        except (error.URLError, OSError, TimeoutError):
            raise ProbeError("只读查询网络失败或超时，未自动重试。") from None
        except (ValueError, UnicodeError):
            raise ProbeError("只读查询响应不是有效 JSON。") from None
        except TokenError:
            raise ProbeError("查询发生重定向，已停止请求。") from None


def collect(client, begin, end, output_dir, page_size=50, max_requests=100, date_type=0, interval=1, resume=False):
    """Capture each page before validation; return aggregate metadata without business values."""
    output_dir = Path(output_dir)
    summary = {
        "endpoint": URL, "begin": str(begin), "end": str(end), "date_type": date_type,
        "statuses_requested": list(STATUSES), "complete": False, "requests": 0,
        "network_requests": 0, "cached_pages": 0,
        "received_documents": 0, "received_items": 0, "duplicates": 0,
        "changed_duplicate_documents": 0, "missing_document_id": 0,
        "missing_item_id": 0, "missing_item_container": 0, "empty_item_documents": 0,
        "status_counts": {}, "head_field_presence": {}, "item_field_presence": {},
        "price_empty": 0, "price_zero": 0, "price_negative": 0,
        "price_invalid": 0, "price_max_decimal_places": 0, "page_metrics": [],
        "boundary_policy": "overlap_and_deduplicate; boundary inclusivity requires live verification",
        "pagination": "page_index; start_ts progression is not assumed verified",
    }
    statuses, head_fields, item_fields = Counter(), Counter(), Counter()
    seen_documents, seen_items = {}, set()
    try:
        for start, stop in time_windows(begin, end):
            page = 1
            page_fingerprints = set()
            while True:
                if summary["requests"] >= max_requests:
                    raise ProbeError("达到请求数量上限；本批次不完整，不能推进同步水位。")
                biz = build_biz(start, stop, page, page_size, date_type)
                started = time.monotonic()
                evidence_path = output_dir / f"page-{summary['requests'] + 1:04}.json"
                cached_success = False
                if resume and evidence_path.exists():
                    saved = json.loads(evidence_path.read_text())
                    if saved.get("query") != biz:
                        raise ProbeError("缓存页查询条件不同，拒绝混合日期、状态或分页参数。")
                    cached_result = saved.get("response")
                    cached_success = (isinstance(cached_result, dict)
                                      and type(cached_result.get("code")) is int
                                      and cached_result["code"] == 0)
                if cached_success:
                    result = cached_result
                    summary["cached_pages"] += 1
                else:
                    if summary["network_requests"] and interval:
                        time.sleep(interval)
                    result = client.query(biz)
                    summary["network_requests"] += 1
                    save_private(evidence_path, {"query": biz, "response": result})
                summary["requests"] += 1
                elapsed = round(time.monotonic() - started, 3)
                if not isinstance(result, dict) or type(result.get("code")) is not int or result["code"] != 0:
                    raise ProbeError(platform_failure(result))
                data = result.get("data")
                if not isinstance(data, dict):
                    raise ProbeError("响应缺少 data 对象。")
                if type(data.get("has_next")) is not bool:
                    raise ProbeError("响应缺少布尔 has_next，不能安全判定分页结束。")
                rows = data.get("datas")
                # The live endpoint returns null (rather than []) on an empty final page.
                if "datas" in data and rows is None and data["has_next"] is False:
                    rows = []
                if not isinstance(rows, list):
                    raise ProbeError("响应缺少 data.datas 数组，或空结果仍声明有后续页。")
                fingerprint = hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()
                if rows and fingerprint in page_fingerprints:
                    raise ProbeError("连续分页重复返回相同数据；停止以避免无限翻页。")
                page_fingerprints.add(fingerprint)
                summary["page_metrics"].append({
                    "window_begin": str(start), "window_end": str(stop), "page": page,
                    "documents": len(rows), "elapsed_seconds": elapsed,
                    "reported_total": data.get("data_count"), "has_next": data["has_next"],
                })
                for row in rows:
                    if not isinstance(row, dict):
                        raise ProbeError("单据格式无效。")
                    summary["received_documents"] += 1
                    for key in row:
                        if row[key] is not None:
                            head_fields[key] += 1
                    status = row.get("status")
                    statuses[status if status in STATUSES else "unknown_or_missing"] += 1
                    identity = (row.get("wms_co_id"), row.get("owner_co_id"), row.get("io_id"))
                    if row.get("io_id") is None:
                        summary["missing_document_id"] += 1
                    else:
                        digest = hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest()
                        if identity in seen_documents:
                            summary["duplicates"] += 1
                            if seen_documents[identity] != digest:
                                summary["changed_duplicate_documents"] += 1
                        seen_documents[identity] = digest
                    items = row.get("items")
                    if not isinstance(items, list):
                        summary["missing_item_container"] += 1
                        items = []
                    if not items:
                        summary["empty_item_documents"] += 1
                    for item in items:
                        if not isinstance(item, dict):
                            raise ProbeError("单据明细格式无效。")
                        summary["received_items"] += 1
                        for key in item:
                            if item[key] is not None:
                                item_fields[key] += 1
                        if item.get("ioi_id") is None:
                            summary["missing_item_id"] += 1
                        else:
                            seen_items.add(identity + (item["ioi_id"],))
                        value = item.get("cost_price")
                        if value is None or value == "":
                            summary["price_empty"] += 1
                        else:
                            try:
                                price = Decimal(str(value))
                                if not price.is_finite():
                                    raise ValueError()
                                summary["price_zero"] += price == 0
                                summary["price_negative"] += price < 0
                                summary["price_max_decimal_places"] = max(
                                    summary["price_max_decimal_places"], max(0, -price.as_tuple().exponent))
                            except (ValueError, ArithmeticError):
                                summary["price_invalid"] += 1
                if not data["has_next"]:
                    break
                if not rows:
                    raise ProbeError("分页为空但 has_next 为真，停止并保留不完整状态。")
                page += 1
        summary["complete"] = True
    except ProbeError as exc:
        summary["error"] = str(exc)
    finally:
        summary.update({
            "status_counts": dict(statuses), "head_field_presence": dict(head_fields),
            "item_field_presence": dict(item_fields), "unique_documents": len(seen_documents),
            "unique_items": len(seen_items), "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        })
        save_private(output_dir / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description="聚水潭采购入库只读联调，所有状态显式查询")
    parser.add_argument("--begin", required=True, help="北京时间 YYYY-MM-DD 或 YYYY-MM-DDTHH:MM:SS")
    parser.add_argument("--end", required=True)
    parser.add_argument("--date-type", type=int, choices=(0, 2), default=0)
    parser.add_argument("--page-size", type=int, choices=range(1, 51), default=50)
    parser.add_argument("--max-requests", type=int, default=100)
    parser.add_argument("--resume", type=Path, help="继续 .secrets/purchasein 下已有批次；查询条件必须一致")
    args = parser.parse_args()
    try:
        begin, end = datetime.fromisoformat(args.begin), datetime.fromisoformat(args.end)
        if begin.tzinfo or end.tzinfo or not 0 < (end - begin).total_seconds() <= 31 * 86400:
            raise ProbeError("请输入不带时区的北京时间，单次运行范围不超过 31 天且结束晚于开始。")
        if not 1 <= args.max_requests <= 1000:
            raise ProbeError("max-requests 必须在 1 到 1000 之间。")
        app_key, app_secret = load_credentials(ROOT / ".env.local")
        token = json.loads((ROOT / ".secrets/jushuitan-token.json").read_text())
        if datetime.fromisoformat(token["expires_at"]) <= datetime.now(timezone.utc):
            raise ProbeError("本地令牌已过期；本工具不会自动重新授权。")
        output = ROOT / ".secrets/purchasein" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        if args.resume:
            output = args.resume.resolve()
            if not output.is_dir() or output.parent != (ROOT / ".secrets/purchasein").resolve():
                raise ProbeError("续跑目录必须是本项目 .secrets/purchasein 下已有批次目录。")
        summary = collect(PurchaseClient(app_key, app_secret, token["access_token"]),
                          begin, end, output, args.page_size, args.max_requests, args.date_type, resume=bool(args.resume))
    except (ProbeError, TokenError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (KeyError, ValueError, OSError):
        print("配置、日期参数或本地文件无效；未输出敏感内容。", file=sys.stderr)
        return 1
    print(f"私有联调记录：{output}")
    print(f"完成：{summary['complete']}；请求：{summary['requests']}；单据：{summary['unique_documents']}；明细：{summary['unique_items']}")
    if "error" in summary:
        print(summary["error"], file=sys.stderr)
    return 0 if summary["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
