#!/usr/bin/env python3
"""Get a merchant self-developed application's token per Jushuitan docId=23/70."""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import string
import sys
import tempfile
import time
from urllib import error, parse, request


ROOT = Path(__file__).resolve().parents[1]
TOKEN_URL = "https://openapi.jushuitan.com/openWeb/auth/getInitToken"
REFRESH_URL = "https://openapi.jushuitan.com/openWeb/auth/refreshToken"


class TokenError(Exception):
    pass


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise TokenError("授权接口发生重定向，已停止请求。")


def load_credentials(env_file):
    values = {}
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            key, sep, value = line.partition("=")
            if sep and key.strip() in ("JST_APP_KEY", "JST_APP_SECRET"):
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                values[key.strip()] = value
    credentials = [os.environ.get(key) or values.get(key, "")
                   for key in ("JST_APP_KEY", "JST_APP_SECRET")]
    if not all(credentials):
        raise TokenError("缺少 JST_APP_KEY 或 JST_APP_SECRET，请配置 .env.local 或环境变量。")
    return credentials


def make_sign(app_secret, params):
    payload = app_secret + "".join(
        key + str(params[key]) for key in sorted(params) if key != "sign"
    )
    return hashlib.md5(payload.encode("utf-8")).hexdigest()


def build_params(app_key, app_secret):
    params = {
        "app_key": app_key,
        "timestamp": str(int(time.time())),
        "grant_type": "authorization_code",
        "charset": "utf-8",
        "code": "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(6)),
    }
    params["sign"] = make_sign(app_secret, params)
    return params


def build_refresh_params(app_key, app_secret, refresh_token):
    params = {
        "app_key": app_key,
        "timestamp": str(int(time.time())),
        "grant_type": "refresh_token",
        "charset": "utf-8",
        "refresh_token": refresh_token,
        "scope": "all",
    }
    params["sign"] = make_sign(app_secret, params)
    return params


def refresh_due(token, now=None):
    """Only refresh in the final 24 hours; do not refresh expired/early tokens."""
    now = now or datetime.now(timezone.utc)
    remaining = datetime.fromisoformat(token["expires_at"]) - now
    if remaining.total_seconds() <= 0:
        raise TokenError("本地令牌已过期，停止刷新；需按商家自研流程重新获取初始令牌。")
    return remaining <= timedelta(hours=24)


def fetch_token(params, url=TOKEN_URL):
    if url not in (TOKEN_URL, REFRESH_URL):
        raise TokenError("不支持的授权接口地址。")
    req = request.Request(
        url,
        data=parse.urlencode(params).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"},
        method="POST",
    )
    try:
        with request.build_opener(NoRedirect).open(req, timeout=30) as response:
            result = json.load(response)
    except error.HTTPError as exc:
        raise TokenError(f"授权接口返回 HTTP {exc.code}；未输出响应正文。") from None
    except (error.URLError, TimeoutError, OSError):
        raise TokenError("授权请求连接失败或超时；未自动重试，请先检查网络及平台授权状态。") from None
    except (ValueError, UnicodeError):
        raise TokenError("授权接口返回内容不是有效 JSON。") from None
    if not isinstance(result, dict):
        raise TokenError("授权接口返回格式不符合文档。")
    if type(result.get("code")) is not int or result["code"] != 0:
        code = result.get("code")
        suffix = f"，错误码 {code}" if type(code) is int else ""
        raise TokenError(f"平台未返回成功授权{suffix}；请对照官方错误码说明检查。")
    data = result.get("data")
    if not isinstance(data, dict) or not all(
        isinstance(data.get(key), str) and data[key]
        for key in ("access_token", "refresh_token")
    ):
        raise TokenError("授权响应缺少有效的 access_token 或 refresh_token。")
    if type(data.get("expires_in")) is not int or not 0 < data["expires_in"] <= 315360000:
        raise TokenError("授权响应的 expires_in 无效。")
    now = datetime.now(timezone.utc)
    return {
        "access_token": data["access_token"],
        "refresh_token": data["refresh_token"],
        "scope": data.get("scope"),
        "expires_in": data["expires_in"],
        "obtained_at": now.isoformat(),
        "expires_at": (now + timedelta(seconds=data["expires_in"])).isoformat(),
    }


def save_token(output, data):
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix=".jst-token-", dir=output.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(name, output)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def main():
    parser = argparse.ArgumentParser(description="获取聚水潭商家自研应用 access_token")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env.local")
    parser.add_argument("--refresh", action="store_true", help="仅在到期前 24 小时内刷新；早于此窗口不请求接口")
    args = parser.parse_args()
    output = ROOT / ".secrets" / "jushuitan-token.json"
    try:
        app_key, app_secret = load_credentials(args.env_file)
        # Check that the destination is writable before requesting a new token.
        output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryFile(dir=output.parent):
            pass
        if args.refresh:
            try:
                previous = json.loads(output.read_text(encoding="utf-8"))
                if not refresh_due(previous):
                    print("令牌尚未进入到期前 24 小时窗口，未调用刷新接口。")
                    return 0
                refresh_value = previous["refresh_token"]
                if not isinstance(refresh_value, str) or not refresh_value:
                    raise ValueError()
            except (KeyError, ValueError, TypeError):
                raise TokenError("本地令牌文件无效，不能刷新。") from None
            token = fetch_token(build_refresh_params(app_key, app_secret, refresh_value), REFRESH_URL)
        else:
            token = fetch_token(build_params(app_key, app_secret))
        save_token(output, token)
    except TokenError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, UnicodeError):
        print("本地配置读取或令牌保存失败，请检查文件权限、编码及磁盘空间。", file=sys.stderr)
        return 1
    print(f"令牌已保存：{output}")
    print(f"有效期至（UTC）：{token['expires_at']}")
    print("access_token 和 refresh_token 未输出到终端。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
