"""Read-only JST adapter. Tokens stay local; responses never enter ordinary logs."""

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import time
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import URLError, HTTPError

from app.core.config import ENV, ROOT
from app.core.errors import BusinessError

STATUSES = ["Confirmed", "WaitConfirm", "Cancelled", "Delete", "Archive", "OuterConfirming"]
PATHS = {"purchase": "/open/webapi/wmsapi/purchasein/purchaseinquery", "sku": "/open/sku/query"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise BusinessError("聚水潭发生重定向，已停止查询")


class Client:
    def __init__(self):
        self.last_request = 0.0

    def call(self, kind, biz):
        if kind not in PATHS:
            raise BusinessError("仅允许聚水潭只读查询")
        try:
            token = json.loads((ROOT / ".secrets/jushuitan-token.json").read_text())
            if datetime.fromisoformat(token["expires_at"]) <= datetime.now(timezone.utc):
                raise BusinessError("聚水潭授权已过期，请处理授权后重试")
            key, secret = ENV["JST_APP_KEY"], ENV["JST_APP_SECRET"]
        except (KeyError, OSError, ValueError):
            raise BusinessError("聚水潭授权配置不可用") from None
        params = {
            "app_key": key,
            "access_token": token["access_token"],
            "timestamp": str(int(time.time())),
            "charset": "utf-8",
            "version": "2",
            "biz": json.dumps(biz, ensure_ascii=False, separators=(",", ":")),
        }
        raw = secret + "".join(k + str(params[k]) for k in sorted(params))
        params["sign"] = hashlib.md5(raw.encode()).hexdigest()
        delay = 1.0 - (time.monotonic() - self.last_request)
        if delay > 0:
            time.sleep(delay)
        self.last_request = time.monotonic()
        req = Request(
            "https://openapi.jushuitan.com" + PATHS[kind],
            data=urlencode(params).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"},
            method="POST",
        )
        try:
            with build_opener(NoRedirect).open(req, timeout=30) as response:
                payload = json.loads(response.read(), parse_float=Decimal)
        except (HTTPError, URLError, OSError, ValueError):
            raise BusinessError("聚水潭请求失败，批次未完成，请稍后重试") from None
        if not isinstance(payload, dict) or payload.get("code") != 0:
            code = payload.get("code") if isinstance(payload, dict) else None
            suffix = str(code) if isinstance(code, int) else "未知"
            raise BusinessError("聚水潭未返回成功，错误码 " + suffix)
        data = payload.get("data")
        if not isinstance(data, dict):
            raise BusinessError("聚水潭响应结构无效")
        return data
