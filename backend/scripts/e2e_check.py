"""End-to-end check of a running SmartStock stack (API + database + Redis + Celery worker + LLM).

Runs the replenishment story over HTTP against real services, on its own test records
(supplier "E2E Supplier <run>", product "E2E-<run>"), so existing data is not touched:

  health -> supplier + product -> sales drain the stock -> monitoring alert -> AI recommendation
  (real LLM) -> purchase order draft -> human decision -> delivery -> alert resolved
  -> background worker runs a monitoring task -> test records deactivated

Usage (from backend/, with the Docker stack running):
    python scripts/e2e_check.py                       # stops before approval (403 check only)
    python scripts/e2e_check.py --approver "<name>"   # a name from PO_APPROVERS: approves too
    python scripts/e2e_check.py --skip-ai             # no LLM call (manual order lines instead)

Exit code 0 = every check passed. The script never prints configuration or secrets.
Test records stay in the database (deactivated); `python -m app.seed --reset` removes them.
"""

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/ for app.* imports


class CheckFailed(Exception):
    pass


def step(title: str) -> None:
    print(f"\n== {title}")


def check(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailed(message)
    print(f"  ok  {message}")


def call(client: httpx.Client, method: str, path: str, expected: int = 200, **kwargs) -> dict | list:
    res = client.request(method, path, **kwargs)
    if res.status_code != expected:
        raise CheckFailed(f"{method} {path}: expected {expected}, got {res.status_code}: {res.text[:300]}")
    return res.json()


def run(base_url: str, approver: str | None, skip_ai: bool) -> None:
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    sku = f"E2E-{run_id}"
    client = httpx.Client(base_url=base_url.rstrip("/") + "/api", timeout=60)
    created: dict[str, int] = {}
    try:
        _story(client, run_id, sku, approver, skip_ai, created)
    finally:
        _clean_up(client, sku, created)


def _story(client: httpx.Client, run_id: str, sku: str, approver: str | None, skip_ai: bool,
           created: dict[str, int]) -> None:

    step("Health")
    for path in ("/health", "/health/db", "/health/redis"):
        call(client, "GET", path)
    check(True, "API, database and Redis reachable")
    tasks = call(client, "GET", "/health/tasks")
    check(tasks["status"] in ("ok", "unknown"), f"background tasks status is {tasks['status']}")

    step("Master data")
    supplier = call(client, "POST", "/suppliers", 201, json={
        "name": f"E2E Supplier {run_id}", "email": "e2e@supplier.example", "lead_time_days": 5})
    created["supplier"] = supplier["id"]
    product = call(client, "POST", "/products", 201, json={
        "sku": sku, "name": f"E2E Barcode Scanner {run_id}", "category": "E2E Test", "current_stock": 100,
        "reorder_point": 30, "minimum_stock": 15, "reorder_quantity": 120, "unit_cost": "25.00",
        "supplier_id": supplier["id"]})
    pid = product["id"]
    created["product"] = pid
    check(product["inventory_status"] == "HEALTHY", f"product {sku} created with 100 units (HEALTHY)")

    step("Sales drain the stock")
    now = datetime.now(timezone.utc)
    for day in range(10):
        sale = call(client, "POST", "/sales", 201, json={
            "product_id": pid, "quantity_sold": 9, "unit_price": "40.00",
            "sale_date": (now - timedelta(days=day, hours=1)).isoformat()})
    check(sale["current_stock"] == 10, "10 sales of 9 units: stock 100 -> 10")
    analytics = call(client, "GET", "/sales/analytics", params={"product_id": pid})["products"][0]
    check((analytics["units_sold_30d"], analytics["average_daily_sales"], analytics["days_remaining"])
          == (90, "3.00", "3.3"), "analytics: 90 units / 30 days, 3.00 per day, 3.3 days left")

    step("Monitoring alert")
    alerts = call(client, "GET", "/alerts", params={"product_id": pid, "unresolved_only": True})
    check(len(alerts) == 1 and (alerts[0]["alert_type"], alerts[0]["severity"]) == ("LOW_STOCK", "HIGH"),
          "one HIGH LOW_STOCK alert raised with the stock change")
    alert_id = alerts[0]["id"]

    if skip_ai:
        step("Purchase order draft (manual, --skip-ai)")
        po = call(client, "POST", "/purchase-orders", 201, json={
            "supplier_id": supplier["id"], "items": [{"product_id": pid, "quantity": 120}]})
    else:
        step("AI recommendation (real LLM)")
        started = time.monotonic()
        rec = call(client, "POST", "/ai/recommendations/generate", 201, json={"product_id": pid, "alert_id": alert_id})
        seconds = time.monotonic() - started
        guidance = rec["context"]["quantity_guidance"]
        check(rec["risk_level"] == "CRITICAL", "backend risk CRITICAL (10 units < 15 needed in the 5-day lead time)")
        check(guidance["min_quantity"] <= rec["suggested_quantity"] <= guidance["max_quantity"],
              f"suggested {rec['suggested_quantity']} units, within {guidance['min_quantity']}-{guidance['max_quantity']}")
        check(rec["urgency"] in ("IMMEDIATE", "SOON") and rec["reasoning"],
              f"urgency {rec['urgency']}, {len(rec['reasoning'])} reasoning points ({rec['model_name']}, {seconds:.1f} s)")
        print(f"      \"{rec['recommendation']}\"")
        check(rec["status"] == "PENDING_REVIEW" and rec["alert_id"] == alert_id, "saved for human review, linked to the alert")

        step("Purchase order draft from the recommendation")
        po = call(client, "POST", "/purchase-orders", 201, json={"recommendation_id": rec["id"], "quantity": 120})
        rec_after = call(client, "GET", f"/ai/recommendations/{rec['id']}")
        check(rec_after["status"] == "ACCEPTED", "recommendation marked ACCEPTED")
    check((po["status"], po["total_amount"]) == ("DRAFT", "3000.00"), f"{po['po_number']}: DRAFT, total 3000.00 (120 x 25.00)")
    check(call(client, "GET", f"/products/{pid}")["current_stock"] == 10, "drafting did not change stock")

    step("Human decision")
    res = client.patch(f"/purchase-orders/{po['id']}/approve", json={"approver": f"Not An Approver {run_id}"})
    check(res.status_code == 403, "unknown approver refused (403)")
    if approver:
        approved = call(client, "PATCH", f"/purchase-orders/{po['id']}/approve",
                        json={"approver": approver, "comment": "E2E check"})
        check(approved["status"] == "APPROVED" and approved["status_history"][-1]["changed_by"],
              "approved; decision recorded in the status history")
    else:
        print(f"  --  {po['po_number']} left as DRAFT (no --approver given); approve or reject it in the UI")
    check(call(client, "GET", f"/alerts/{alert_id}")["status"] != "RESOLVED", "alert stays open until delivery")

    step("Delivery")
    received = call(client, "POST", "/inventory/transactions", 201, json={
        "product_id": pid, "transaction_type": "STOCK_IN", "quantity": 120, "reference": po["po_number"]})
    check(received["current_stock"] == 130, "120 units received: stock 10 -> 130")
    alert = call(client, "GET", f"/alerts/{alert_id}")
    check(alert["status"] == "RESOLVED", "alert resolved automatically")

    step("Background worker")
    import redis  # noqa: E402

    from app.core.redis import get_redis  # noqa: E402 (needs backend/ on sys.path)
    from app.workers.celery_app import celery_app  # noqa: E402

    try:
        get_redis().ping()
        broker_reachable = True
    except redis.RedisError:
        broker_reachable = False  # e.g. the production-style stack publishes no Redis port

    if broker_reachable:
        result = celery_app.send_task("smartstock.run_inventory_check").get(timeout=60)
        check(isinstance(result, dict) and result.get("products_checked", 0) >= 1,
              f"worker ran the monitoring task ({result.get('products_checked')} products checked)")
    else:
        print("  --  Redis is not reachable from this machine: checking the worker through the API instead")
    task = next(t for t in call(client, "GET", "/health/tasks")["tasks"] if t["task"] == "smartstock.run_inventory_check")
    if task["last_status"] is None:
        print("  --  the scheduled monitoring task has not run yet since the stack started")
    else:
        check(task["last_status"] in ("success", "skipped") and task["overdue"] is not True,
              f"scheduled monitoring task healthy (last {task['last_status']} at {task['last_run_at']})")



def _clean_up(client: httpx.Client, sku: str, created: dict[str, int]) -> None:
    """Always runs, also after a failed check: test records are deactivated (history kept)."""
    if not created:
        return
    step("Clean up")
    try:
        if "product" in created:
            client.delete(f"/products/{created['product']}").raise_for_status()
        if "supplier" in created:
            client.put(f"/suppliers/{created['supplier']}", json={"is_active": False}).raise_for_status()
        print(f"  ok  test product {sku} and its supplier deactivated (history kept)")
    except httpx.HTTPError as exc:
        print(f"  !!  clean-up failed ({exc}); deactivate {sku} on the Products page")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--approver", help="a name from PO_APPROVERS; without it the order stays DRAFT")
    parser.add_argument("--skip-ai", action="store_true", help="do not call the LLM")
    args = parser.parse_args()
    # LLM text can contain characters the Windows console code page cannot print.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        run(args.base_url, args.approver, args.skip_ai)
    except (CheckFailed, httpx.HTTPError) as exc:
        print(f"\nFAILED: {exc}")
        return 1
    print("\nAll end-to-end checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
