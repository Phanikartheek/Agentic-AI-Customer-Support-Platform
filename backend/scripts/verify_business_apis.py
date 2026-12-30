"""Repeatable live API verification script for SupportIQ Module 2.3.3 Phase B."""

import argparse
import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx2
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.db.session import create_db_engine, create_session_factory  # noqa: E402

APPROVED_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
EXPECTED_READ_ONLY_CHECKS = 33


def _validate_loopback_url(url: str) -> str:
    """Reject non-loopback or credential-bearing URLs before loading secrets."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme '{parsed.scheme}'. Only http/https allowed.")
    if parsed.username or parsed.password:
        raise ValueError("Refusing URL containing embedded credentials.")
    if parsed.hostname not in APPROVED_LOOPBACK_HOSTS:
        raise ValueError(
            f"Refusing non-loopback target '{parsed.hostname}'. "
            f"Allowed hosts: {sorted(APPROVED_LOOPBACK_HOSTS)}."
        )
    return url.rstrip("/")


def _load_local_env_files() -> None:
    """Load local .env files only after target URL validation succeeds."""
    for env_path in (BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"):
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            os.environ.setdefault(key, val)


DEMO_ACCOUNTS = {
    "maya": ("maya.demo@shopease.synthetic", "DEMO_CUSTOMER_PASSWORD", "customer"),
    "arjun": ("arjun.demo@shopease.synthetic", "DEMO_CUSTOMER_PASSWORD", "customer"),
    "agent": ("priya.agent@shopease.synthetic", "DEMO_AGENT_PASSWORD", "agent"),
    "admin": ("marcus.admin@shopease.synthetic", "DEMO_ADMIN_PASSWORD", "admin"),
}


@dataclass
class CheckResult:
    """Single live API verification result without secrets."""

    endpoint: str
    method: str
    role: str
    scenario: str
    expected_status: int
    actual_status: int
    duration_ms: float
    outcome: str
    note: str = ""


def _timed_request(
    client: httpx2.Client,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
) -> tuple[httpx2.Response, float]:
    t0 = time.perf_counter()
    resp = client.request(method, path, headers=headers, json=json_body, timeout=10.0)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    return resp, elapsed_ms


async def _fetch_db_ground_truth(settings: Any) -> dict[str, Any]:
    engine = create_db_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as db:
            ord1 = (
                (
                    await db.execute(
                        text(
                            "SELECT o.order_number, o.status, o.carrier, o.tracking_number, "
                            "oi.id AS item_id, oi.category_snapshot "
                            "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
                            "WHERE o.order_number = 'ORD-DEMO-001' ORDER BY oi.id LIMIT 1"
                        )
                    )
                )
                .mappings()
                .first()
            )
            ord2 = (
                (
                    await db.execute(
                        text(
                            "SELECT o.order_number, oi.id AS item_id "
                            "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
                            "WHERE o.order_number = 'ORD-DEMO-002' ORDER BY oi.id LIMIT 1"
                        )
                    )
                )
                .mappings()
                .first()
            )
            ord9 = (
                (
                    await db.execute(
                        text(
                            "SELECT o.order_number, oi.id AS item_id "
                            "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
                            "WHERE o.order_number = 'ORD-DEMO-009' ORDER BY oi.id LIMIT 1"
                        )
                    )
                )
                .mappings()
                .first()
            )
            ref1 = (
                (
                    await db.execute(
                        text(
                            "SELECT refund_number, status, amount "
                            "FROM refunds WHERE refund_number = 'REF-DEMO-001'"
                        )
                    )
                )
                .mappings()
                .first()
            )
            ref3 = (
                (
                    await db.execute(
                        text(
                            "SELECT refund_number, status "
                            "FROM refunds WHERE refund_number = 'REF-DEMO-003'"
                        )
                    )
                )
                .mappings()
                .first()
            )
            tkt_open = (
                (
                    await db.execute(
                        text(
                            "SELECT id, ticket_number, status FROM tickets "
                            "WHERE ticket_number = 'TKT-DEMO-001'"
                        )
                    )
                )
                .mappings()
                .first()
            )
            tkt_res = (
                (
                    await db.execute(
                        text(
                            "SELECT id, ticket_number, status FROM tickets "
                            "WHERE ticket_number = 'TKT-DEMO-002'"
                        )
                    )
                )
                .mappings()
                .first()
            )
            return {
                "ord1": dict(ord1) if ord1 else None,
                "ord2": dict(ord2) if ord2 else None,
                "ord9": dict(ord9) if ord9 else None,
                "ref1": dict(ref1) if ref1 else None,
                "ref3": dict(ref3) if ref3 else None,
                "tkt_open": dict(tkt_open) if tkt_open else None,
                "tkt_res": dict(tkt_res) if tkt_res else None,
            }
    finally:
        await engine.dispose()


def run_verification(base_url: str) -> list[CheckResult]:
    """Execute read-only live API verification against running SupportIQ server."""
    safe_url = _validate_loopback_url(base_url)
    _load_local_env_files()
    settings = get_settings()
    if settings.app_env not in {"local", "dev", "test"}:
        raise RuntimeError(f"Refusing to run live verification in APP_ENV='{settings.app_env}'.")
    db_host = urlparse(settings.database_url).hostname
    if db_host not in APPROVED_LOOPBACK_HOSTS:
        raise RuntimeError(f"Refusing non-local database host '{db_host}'.")

    truth = asyncio.run(_fetch_db_ground_truth(settings))
    missing_truth = [k for k, v in truth.items() if v is None]
    if missing_truth:
        raise RuntimeError(f"Missing required synthetic demo records in DB: {missing_truth}")

    results: list[CheckResult] = []
    client = httpx2.Client(base_url=safe_url, trust_env=False, follow_redirects=False)

    def _record(
        endpoint: str,
        method: str,
        role: str,
        scenario: str,
        expected: int,
        resp: httpx2.Response,
        ms: float,
        extra_ok: bool = True,
        note: str = "",
    ) -> None:
        ok = resp.status_code == expected and extra_ok
        results.append(
            CheckResult(
                endpoint=endpoint,
                method=method,
                role=role,
                scenario=scenario,
                expected_status=expected,
                actual_status=resp.status_code,
                duration_ms=ms,
                outcome="PASS" if ok else "FAIL",
                note=note,
            )
        )

    try:
        # 1. Health & OpenAPI
        for path in (
            "/health",
            "/health/ready",
            "/api/v1/health",
            "/api/v1/health/ready",
            "/openapi.json",
        ):
            r, ms = _timed_request(client, "GET", path)
            _record(path, "GET", "public", "Liveness/Readiness/OpenAPI", 200, r, ms)

        # 2. Authentication
        tokens: dict[str, str] = {}
        for key, (email, env_var, expected_role) in DEMO_ACCOUNTS.items():
            pw = os.getenv(env_var, "")
            if not pw:
                raise RuntimeError(f"Missing {env_var} in environment/.env.")
            r, ms = _timed_request(
                client, "POST", "/api/v1/auth/login", json_body={"email": email, "password": pw}
            )
            ok_role = r.status_code == 200 and r.json().get("user", {}).get("role") == expected_role
            _record(
                "/api/v1/auth/login", "POST", expected_role, f"Login ({key})", 200, r, ms, ok_role
            )
            if r.status_code == 200:
                tokens[key] = r.json()["access_token"]

        bad_r, bad_ms = _timed_request(
            client,
            "POST",
            "/api/v1/auth/login",
            json_body={"email": DEMO_ACCOUNTS["maya"][0], "password": "WrongPassword999"},
        )
        _record(
            "/api/v1/auth/login", "POST", "anonymous", "Invalid credentials", 401, bad_r, bad_ms
        )

        no_auth_r, no_auth_ms = _timed_request(client, "GET", "/api/v1/auth/me")
        _record(
            "/api/v1/auth/me",
            "GET",
            "anonymous",
            "Missing Bearer token",
            401,
            no_auth_r,
            no_auth_ms,
        )

        for key, (_, _, expected_role) in DEMO_ACCOUNTS.items():
            hdr = {"Authorization": f"Bearer {tokens[key]}"}
            r, ms = _timed_request(client, "GET", "/api/v1/auth/me", headers=hdr)
            _record(
                "/api/v1/auth/me",
                "GET",
                expected_role,
                f"Profile ({key})",
                200,
                r,
                ms,
                r.status_code == 200 and r.json().get("role") == expected_role,
            )

        maya_hdr = {"Authorization": f"Bearer {tokens['maya']}"}
        arjun_hdr = {"Authorization": f"Bearer {tokens['arjun']}"}
        agent_hdr = {"Authorization": f"Bearer {tokens['agent']}"}
        admin_hdr = {"Authorization": f"Bearer {tokens['admin']}"}

        # 3. Orders List & Tracking
        r_ord_list, ms = _timed_request(
            client, "GET", "/api/v1/orders?page=1&page_size=5", headers=maya_hdr
        )
        _record("/api/v1/orders", "GET", "customer", "Maya paginated orders", 200, r_ord_list, ms)

        r_ord_agent, ms = _timed_request(client, "GET", "/api/v1/orders", headers=agent_hdr)
        _record(
            "/api/v1/orders", "GET", "agent", "Agent denied customer orders", 403, r_ord_agent, ms
        )

        r_ord_bad_pg, ms = _timed_request(client, "GET", "/api/v1/orders?page=0", headers=maya_hdr)
        _record("/api/v1/orders", "GET", "customer", "Invalid page=0", 422, r_ord_bad_pg, ms)

        ord1 = truth["ord1"]
        r_trk, ms = _timed_request(
            client, "GET", f"/api/v1/orders/{ord1['order_number']}", headers=maya_hdr
        )
        trk_ok = (
            r_trk.status_code == 200
            and r_trk.json().get("status") == ord1["status"]
            and r_trk.json().get("tracking_number") == ord1["tracking_number"]
            and len(r_trk.json().get("items", [])) >= 1
        )
        _record(
            "/api/v1/orders/{order_number}",
            "GET",
            "customer",
            "Maya ORD-DEMO-001",
            200,
            r_trk,
            ms,
            trk_ok,
        )

        r_trk_cross, ms = _timed_request(
            client, "GET", "/api/v1/orders/ORD-DEMO-010", headers=maya_hdr
        )
        _record(
            "/api/v1/orders/{order_number}",
            "GET",
            "customer",
            "Maya blocked from Arjun ORD-DEMO-010",
            404,
            r_trk_cross,
            ms,
        )

        # 4. Return Eligibility (read-only deterministic calculation)
        r_ret1, ms = _timed_request(
            client,
            "POST",
            f"/api/v1/orders/{ord1['order_number']}/return-check",
            headers=maya_hdr,
            json_body={"order_item_id": str(ord1["item_id"]), "is_damaged": False},
        )
        _record(
            "/api/v1/orders/{order_number}/return-check",
            "POST",
            "customer",
            "Eligible item (ORD-DEMO-001)",
            200,
            r_ret1,
            ms,
            r_ret1.status_code == 200 and r_ret1.json().get("eligible") is True,
        )

        ord2 = truth["ord2"]
        r_ret2, ms = _timed_request(
            client,
            "POST",
            f"/api/v1/orders/{ord2['order_number']}/return-check",
            headers=maya_hdr,
            json_body={"order_item_id": str(ord2["item_id"]), "is_damaged": False},
        )
        _record(
            "/api/v1/orders/{order_number}/return-check",
            "POST",
            "customer",
            "Expired electronics 7d (ORD-DEMO-002)",
            200,
            r_ret2,
            ms,
            r_ret2.status_code == 200 and r_ret2.json().get("eligible") is False,
        )

        ord9 = truth["ord9"]
        r_ret_dmg, ms = _timed_request(
            client,
            "POST",
            f"/api/v1/orders/{ord9['order_number']}/return-check",
            headers=maya_hdr,
            json_body={"order_item_id": str(ord9["item_id"]), "is_damaged": True},
        )
        _record(
            "/api/v1/orders/{order_number}/return-check",
            "POST",
            "customer",
            "Damaged digital -> human review",
            200,
            r_ret_dmg,
            ms,
            r_ret_dmg.status_code == 200
            and r_ret_dmg.json().get("requires_human_review") is True
            and r_ret_dmg.json().get("eligible") is False,
        )

        # 5. Refunds
        ref1 = truth["ref1"]
        r_ref1, ms = _timed_request(
            client, "GET", f"/api/v1/refunds/{ref1['refund_number']}", headers=maya_hdr
        )
        ref1_ok = (
            r_ref1.status_code == 200
            and r_ref1.json().get("status") == "approved"
            and r_ref1.json().get("eta_from") is not None
            and r_ref1.json().get("eta_to") is not None
        )
        _record(
            "/api/v1/refunds/{refund_number}",
            "GET",
            "customer",
            "Approved REF-DEMO-001",
            200,
            r_ref1,
            ms,
            ref1_ok,
        )

        ref3 = truth["ref3"]
        r_ref3, ms = _timed_request(
            client, "GET", f"/api/v1/refunds/{ref3['refund_number']}", headers=maya_hdr
        )
        ref3_ok = (
            r_ref3.status_code == 200
            and r_ref3.json().get("status") == "rejected"
            and r_ref3.json().get("eta_from") is None
        )
        _record(
            "/api/v1/refunds/{refund_number}",
            "GET",
            "customer",
            "Rejected REF-DEMO-003",
            200,
            r_ref3,
            ms,
            ref3_ok,
        )

        r_ref_cross, ms = _timed_request(
            client, "GET", f"/api/v1/refunds/{ref1['refund_number']}", headers=arjun_hdr
        )
        _record(
            "/api/v1/refunds/{refund_number}",
            "GET",
            "customer",
            "Arjun blocked from Maya refund",
            404,
            r_ref_cross,
            ms,
        )

        # 6. Tickets (read-only on dev DB; mutation safety checked on resolved ticket)
        r_tkt_list, ms = _timed_request(client, "GET", "/api/v1/tickets", headers=agent_hdr)
        _record("/api/v1/tickets", "GET", "agent", "Agent queue list", 200, r_tkt_list, ms)

        tkt_open = truth["tkt_open"]
        r_tkt_det, ms = _timed_request(
            client, "GET", f"/api/v1/tickets/{tkt_open['id']}", headers=maya_hdr
        )
        _record(
            "/api/v1/tickets/{id}", "GET", "customer", "Maya owns TKT-DEMO-001", 200, r_tkt_det, ms
        )

        r_tkt_cross, ms = _timed_request(
            client, "GET", f"/api/v1/tickets/{tkt_open['id']}", headers=arjun_hdr
        )
        _record(
            "/api/v1/tickets/{id}",
            "GET",
            "customer",
            "Arjun blocked from Maya ticket",
            404,
            r_tkt_cross,
            ms,
        )

        r_tkt_adm, ms = _timed_request(
            client, "GET", f"/api/v1/tickets/{tkt_open['id']}", headers=admin_hdr
        )
        _record(
            "/api/v1/tickets/{id}",
            "GET",
            "admin",
            "Admin views escalated ticket",
            200,
            r_tkt_adm,
            ms,
        )

        # Safe negative mutation checks (no DB modification occurs!)
        r_res_cust, ms = _timed_request(
            client,
            "PATCH",
            f"/api/v1/tickets/{tkt_open['id']}/resolve",
            headers=maya_hdr,
            json_body={"resolution_note": "Customer cannot resolve"},
        )
        _record(
            "/api/v1/tickets/{id}/resolve",
            "PATCH",
            "customer",
            "Customer denied resolve",
            403,
            r_res_cust,
            ms,
        )

        tkt_res = truth["tkt_res"]
        r_rep_res, ms = _timed_request(
            client,
            "POST",
            f"/api/v1/tickets/{tkt_res['id']}/replies",
            headers=maya_hdr,
            json_body={"content": "Reply to already resolved ticket"},
        )
        _record(
            "/api/v1/tickets/{id}/replies",
            "POST",
            "customer",
            "Resolved ticket rejects reply",
            409,
            r_rep_res,
            ms,
        )

        r_res_dup, ms = _timed_request(
            client,
            "PATCH",
            f"/api/v1/tickets/{tkt_res['id']}/resolve",
            headers=agent_hdr,
            json_body={"resolution_note": "Duplicate resolve"},
        )
        _record(
            "/api/v1/tickets/{id}/resolve",
            "PATCH",
            "agent",
            "Resolved ticket rejects re-resolve",
            409,
            r_res_dup,
            ms,
        )
    finally:
        client.close()

    return results


def main() -> int:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(description="Live verification for SupportIQ Business APIs.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Target FastAPI URL.")
    args = parser.parse_args()

    results = run_verification(args.base_url)
    passed = sum(1 for r in results if r.outcome == "PASS")
    failed = sum(1 for r in results if r.outcome != "PASS")
    missing_checks = max(0, EXPECTED_READ_ONLY_CHECKS - len(results))
    payload = {
        "total": len(results),
        "expected_total": EXPECTED_READ_ONLY_CHECKS,
        "passed": passed,
        "failed": failed,
        "missing_checks": missing_checks,
        "results": [r.__dict__ for r in results],
    }
    print(json.dumps(payload, indent=2))
    return 0 if (failed == 0 and missing_checks == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
