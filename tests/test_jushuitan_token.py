import io
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs

from scripts import jushuitan_token as token


class TokenTests(unittest.TestCase):
    def test_refresh_only_in_final_day_and_never_after_expiry(self):
        now = datetime(2026, 12, 7, tzinfo=timezone.utc)
        self.assertFalse(token.refresh_due({"expires_at": (now + timedelta(days=20)).isoformat()}, now))
        self.assertTrue(token.refresh_due({"expires_at": (now + timedelta(hours=12)).isoformat()}, now))
        with self.assertRaises(token.TokenError):
            token.refresh_due({"expires_at": (now - timedelta(seconds=1)).isoformat()}, now)

    def test_refresh_request_uses_signed_refresh_grant(self):
        params = token.build_refresh_params("fake-key", "fake-secret", "fake-refresh")
        self.assertEqual(params["grant_type"], "refresh_token")
        self.assertEqual(params["scope"], "all")
        self.assertEqual(params["refresh_token"], "fake-refresh")
        self.assertNotIn("fake-secret", params.values())
        self.assertEqual(params["sign"], token.make_sign("fake-secret", params))

    def test_official_signature_example(self):
        # Official published fixture: https://openweb.jushuitan.com/doc?docId=70
        params = {
            "app_key": "5b53060f23d84ddf9703056e84fa5a2d",
            "timestamp": "1639128407",
            "grant_type": "authorization_code",
            "charset": "utf-8",
            "code": "123456",
            "sign": "excluded",
        }
        self.assertEqual(
            token.make_sign("e9c5ca33fecb404b8e6cdbd0ef4a6d25", params),
            "05e3a51e19e0883afd1882ccd309e0b9",
        )

    @patch.object(token.request, "build_opener")
    def test_request_and_successful_persistence(self, build_opener):
        build_opener.return_value.open.return_value = io.BytesIO(json.dumps({
            "code": 0,
            "data": {"access_token": "fake-access", "refresh_token": "fake-refresh",
                     "expires_in": 2592000, "scope": "all"},
        }).encode())
        data = token.fetch_token(token.build_params("fake-key", "fake-secret"))
        req = build_opener.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url, token.TOKEN_URL)
        self.assertEqual(req.method, "POST")
        body = parse_qs(req.data.decode())
        self.assertEqual(body["grant_type"], ["authorization_code"])
        self.assertEqual(len(body["code"][0]), 6)
        self.assertNotIn("fake-secret", req.data.decode())
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "private" / "token.json"
            token.save_token(output, data)
            self.assertEqual(json.loads(output.read_text())["access_token"], "fake-access")
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(output.parent.stat().st_mode), 0o700)
            self.assertIn("expires_at", data)

    @patch.object(token.request, "build_opener")
    def test_failure_never_includes_platform_payload(self, build_opener):
        for payload in (
            {"code": 100, "msg": "sensitive echoed credential"},
            {"code": 0, "data": {"access_token": "sensitive echoed credential"}},
            {"code": 0, "data": {"access_token": "a", "refresh_token": "r", "expires_in": 0}},
        ):
            with self.subTest(payload=payload):
                build_opener.return_value.open.return_value = io.BytesIO(json.dumps(payload).encode())
                with self.assertRaises(token.TokenError) as caught:
                    token.fetch_token({"app_key": "fake"})
                self.assertNotIn("sensitive echoed credential", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
