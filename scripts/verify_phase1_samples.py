#!/usr/bin/env python3
"""Verify synthetic acceptance expectations and drill an isolated sample DB restore.

This is an acceptance reference calculator, not the business application.
It does not connect to Jushuitan or read credentials/customer workbooks.
"""

import argparse
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

try:
    from .jushuitan_purchasein import save_private
except ImportError:
    from jushuitan_purchasein import save_private


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/phase1-acceptance.json"


def price_reference(case):
    """Exact decimal arithmetic; fixtures avoid unconfirmed rounding boundaries."""
    candidates = [p for p in case.get("prices", [])
                  if p["style"] == case["style"] and p["properties"] == case["properties"]
                  and p["supplier"] == case["supplier"] and p.get("active", True)
                  and p["effective"] <= case["io_date"]]
    if candidates:
        chosen = max(candidates, key=lambda p: (p["effective"], p["recorded_at"]))
        unit, source = Decimal(chosen["price"]), "价格表"
    else:
        value = case.get("api_price")
        if value is None or value == "" or Decimal(value) == 0:
            return {"state": "待确认", "reason": "接口缺价或零价"}
        unit, source = Decimal(value), "聚水潭接口"
    return {
        "state": "已确认", "source": source, "unit_price": str(unit),
        "raw_amount": str(unit * Decimal(case["quantity"])),
        "counts_for_valuation": case["source_status"] == "Confirmed",
    }


def balance_reference(case):
    start, query = date.fromisoformat(case["activation"]), date.fromisoformat(case["query"])
    balance = Decimal(case["opening"])
    for event in case["events"]:
        actual = date.fromisoformat(event["actual_date"])
        if start <= actual <= query and event.get("state", "valid") == "valid":
            value = Decimal(event["amount"])
            balance += value if event["direction"] == "income" else -value
    return str(balance)


def date_reference(case):
    actual = date.fromisoformat(case["actual_date"])
    return date.fromisoformat(case["activation"]) <= actual <= date.fromisoformat(case["today"])


def verify_cases(payload):
    results = []
    for case in payload["cases"]:
        kind = case["kind"]
        if kind == "pricing":
            actual = price_reference(case)
            passed = all(actual.get(k) == v for k, v in case["expected"].items())
        elif kind == "balance":
            actual = balance_reference(case)
            passed = Decimal(actual) == Decimal(case["expected"])
        elif kind == "actual_date":
            actual = date_reference(case)
            passed = actual == case["expected"]
        elif kind == "price_table_recompute":
            actual = case["io_date"][:7] == case["today"][:7]
            passed = actual == case["expected"]
        else:
            raise ValueError("Unknown fixture kind")
        results.append({"id": case["id"], "passed": passed, "actual": actual})
    return results


def database_digest(connection):
    rows = connection.execute("SELECT id, payload FROM acceptance_cases ORDER BY id").fetchall()
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()


def restore_drill(payload, directory):
    """Only a newly-created isolated directory is accepted; never restore over live data."""
    directory = Path(directory)
    if directory.exists():
        raise ValueError("演练目录已存在，不允许覆盖。")
    directory.mkdir(parents=True, mode=0o700)
    backup, restored = directory / "sample-backup.sqlite3", directory / "sample-restored.sqlite3"
    started = time.monotonic()
    # The source exists only in memory. No production database is accessed.
    with sqlite3.connect(":memory:") as source:
        source.execute("CREATE TABLE acceptance_cases (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        source.executemany("INSERT INTO acceptance_cases VALUES (?, ?)", [
            (case["id"], json.dumps(case, ensure_ascii=False, sort_keys=True)) for case in payload["cases"]
        ])
        source.commit()
        expected_digest = database_digest(source)
        with sqlite3.connect(backup) as archive:
            backup.chmod(0o600)
            source.backup(archive)
    backup_seconds = round(time.monotonic() - started, 6)
    started = time.monotonic()
    with sqlite3.connect(backup) as archive, sqlite3.connect(restored) as target:
        restored.chmod(0o600)
        archive.backup(target)
        integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
        actual_digest = database_digest(target)
        actual_payload = {"cases": [json.loads(row[0]) for row in target.execute(
            "SELECT payload FROM acceptance_cases ORDER BY id") ]}
    results = verify_cases(actual_payload)
    restore_seconds = round(time.monotonic() - started, 6)
    return {
        "scope": "synthetic SQLite acceptance-case archive; not production recovery validation",
        "rows": len(payload["cases"]), "integrity": integrity,
        "content_digest_matches": actual_digest == expected_digest,
        "reference_checks_passed_after_restore": all(item["passed"] for item in results),
        "backup_seconds": backup_seconds, "restore_seconds": restore_seconds,
        "backup_file_sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
        "passed": integrity == "ok" and actual_digest == expected_digest and all(item["passed"] for item in results),
    }


def main():
    parser = argparse.ArgumentParser(description="一期合成验收样例校验及隔离备份恢复演练")
    parser.add_argument("--drill", action="store_true", help="只操作合成样例的隔离 SQLite 数据库")
    args = parser.parse_args()
    payload = json.loads(FIXTURES.read_text())
    results = verify_cases(payload)
    report = {"scope": "offline acceptance reference; not application end-to-end verification",
              "results": results, "passed": all(item["passed"] for item in results)}
    if args.drill:
        parent = ROOT / ".secrets/acceptance-drill"
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory = Path(tempfile.mkdtemp(prefix="run-", dir=parent))
        report["restore_drill"] = restore_drill(payload, directory / "database")
        report["passed"] &= report["restore_drill"]["passed"]
        save_private(directory / "report.json", report)
        print(f"隔离演练记录：{directory}")
    print(f"合成验收样例：{len(results)}；通过：{sum(item['passed'] for item in results)}")
    if args.drill:
        print(f"合成数据库恢复演练通过：{report['restore_drill']['passed']}")
    for result in results:
        if not result["passed"]:
            print(f"失败：{result['id']}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
