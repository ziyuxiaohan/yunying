import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.core.errors import BusinessError
from app.db.models import Notification, now
from app.integrations.jushuitan import tokens


def test_renewal_failure_notifies_once_and_stops_repeated_rotation(db, admin, tmp_path, monkeypatch):
    folder = tmp_path / ".secrets"
    folder.mkdir()
    (folder / "jushuitan-token.json").write_text(
        json.dumps(
            {
                "access_token": "synthetic",
                "refresh_token": "synthetic",
                "expires_at": (now() + timedelta(hours=1)).isoformat(),
            }
        )
    )
    monkeypatch.setattr(tokens, "ROOT", tmp_path)
    monkeypatch.setitem(tokens.ENV, "JST_APP_KEY", "synthetic")
    monkeypatch.setitem(tokens.ENV, "JST_APP_SECRET", "synthetic")
    calls = []

    def fetch(*args):
        calls.append(True)
        raise RuntimeError("synthetic refresh failure")

    helper = SimpleNamespace(
        refresh_due=lambda t: True,
        build_refresh_params=lambda *a: {},
        fetch_token=fetch,
        save_token=lambda *a: None,
        REFRESH_URL="unused",
    )
    monkeypatch.setattr(tokens.importlib.util, "module_from_spec", lambda spec: helper)
    monkeypatch.setattr(
        tokens.importlib.util,
        "spec_from_file_location",
        lambda *a: SimpleNamespace(loader=SimpleNamespace(exec_module=lambda m: None)),
    )
    for _ in range(2):
        with pytest.raises(BusinessError):
            tokens.ensure_token(db)
    assert len(calls) == 1
    assert db.scalar(select(func.count()).select_from(Notification)) == 1
