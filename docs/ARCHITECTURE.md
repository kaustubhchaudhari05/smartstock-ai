# Architecture

SmartStock AI watches stock levels and sales, warns before products run out, asks an LLM to explain the situation and suggest an order, and turns accepted suggestions into purchase orders that a person approves.

**Core principle:** the LLM advises, the backend decides. Stock levels, sales figures, risk levels, allowed order quantities, prices and totals are all computed by deterministic Python code. The LLM receives these figures and writes an explanation and a suggested quantity, which the backend validates before saving. Nothing the LLM returns changes stock, and no order is approved without a named person.

Setup and commands: [SETUP.md](SETUP.md).

- [1. Containers](#1-containers)
- [2. Backend layers](#2-backend-layers)
- [3. Data model](#3-data-model)
- [4. Main flows](#4-main-flows)
- [5. Background automation](#5-background-automation)
- [6. Frontend](#6-frontend)
- [7. Design decisions](#7-design-decisions)
- [8. Testing](#8-testing)

## 1. Containers

```mermaid
flowchart LR
    user([Browser]) -->|:8080| web["web<br/>nginx + React build"]
    web -->|/api, /docs| api["api<br/>FastAPI (uvicorn)"]
    api --> db[(PostgreSQL 16)]
    api --> redis[(Redis 8)]
    api -->|HTTPS| llm{{"LLM provider<br/>(Groq, OpenAI-compatible)"}}
    beat["beat<br/>Celery scheduler"] -->|schedules tasks| redis
    redis -->|tasks| worker["worker<br/>Celery"]
    worker --> db
    worker -->|HTTPS| llm
    migrate["migrate<br/>alembic upgrade head<br/>(runs once)"] --> db
```

| Service | Image | Role |
|---|---|---|
| `web` | `frontend/Dockerfile` (Node build, nginx 1.30) | Serves the React app; forwards `/api` and `/docs` to the API |
| `api` | `backend/Dockerfile` (`smartstock-backend`) | REST API, business rules, on-demand AI recommendations |
| `worker` | same backend image | Runs background tasks (monitoring, automatic AI) |
| `beat` | same backend image | Schedules the periodic tasks; exactly one instance |
| `migrate` | same backend image | Applies database migrations, then exits; `api` and `worker` wait for it |
| `db` | postgres:16-alpine | All business data |
| `redis` | redis:8.6.8-alpine | Task broker and results, task locks, task status, daily AI budget |
| `seed` | same backend image (tool) | `docker compose run --rm seed` loads the sample data |

## 2. Backend layers

```text
backend/app/
├── api/routes/      HTTP only: parse the request, call a service, shape the response
├── services/        Business rules and calculations; raise NotFound / Forbidden / Conflict / BusinessRule errors
├── repositories/    Database queries (SQLAlchemy 2.0)
├── models/          Tables, enums and constraints
├── schemas/         Pydantic request/response models (unknown fields are rejected)
├── ai/              LLM client, prompts, response schemas, recommendation and auto-recommendation services
├── workers/         Celery app, tasks, locks, task status
└── core/            Settings, database, Redis, limits, logging
```

`main.py` maps service errors to HTTP status codes (404, 403, 409, 422) and LLM errors to 429/502/503/504, always as `{"detail": "..."}`. The API contract is checked by `tests/test_api_contract.py`, which fails if a route is added or removed without updating the documented list.

## 3. Data model

```mermaid
erDiagram
    SUPPLIER ||--o{ PRODUCT : supplies
    SUPPLIER ||--o{ PURCHASE_ORDER : receives
    PRODUCT ||--o{ INVENTORY_TRANSACTION : "stock movements"
    PRODUCT ||--o{ SALE : sold
    PRODUCT ||--o{ INVENTORY_ALERT : raises
    PRODUCT ||--o{ AI_RECOMMENDATION : "advised on"
    INVENTORY_ALERT |o--o{ AI_RECOMMENDATION : "answered by"
    PURCHASE_ORDER ||--|{ PURCHASE_ORDER_ITEM : contains
    PRODUCT ||--o{ PURCHASE_ORDER_ITEM : ordered
    AI_RECOMMENDATION |o--o| PURCHASE_ORDER_ITEM : "drafted as"
    PURCHASE_ORDER ||--o{ PURCHASE_ORDER_STATUS_HISTORY : "audit trail"

    PRODUCT {
        string sku UK
        int current_stock
        int reorder_point
        int minimum_stock
        int reorder_quantity
        numeric unit_cost
        bool is_active
    }
    SUPPLIER {
        string name
        string email
        int lead_time_days
        bool is_active
    }
    INVENTORY_TRANSACTION {
        string transaction_type "STOCK_IN, STOCK_OUT, ADJUSTMENT, RETURN"
        int quantity
        string reference
    }
    SALE {
        int quantity_sold
        numeric unit_price
        timestamp sale_date
    }
    INVENTORY_ALERT {
        string alert_type "LOW_STOCK, OUT_OF_STOCK, STOCKOUT_RISK"
        string severity "CRITICAL, HIGH, MEDIUM, LOW"
        string status "OPEN, ACKNOWLEDGED, RESOLVED"
    }
    AI_RECOMMENDATION {
        string risk_level "decided by the backend"
        string urgency
        int suggested_quantity
        text reasoning
        jsonb context "exact data the LLM saw"
        string status "PENDING_REVIEW, ACCEPTED, REJECTED"
    }
    PURCHASE_ORDER {
        string po_number UK "PO-year-00001"
        string status "DRAFT ... APPROVED, REJECTED"
        numeric total_amount
    }
    PURCHASE_ORDER_ITEM {
        int quantity
        numeric unit_price
        numeric total_price
    }
    PURCHASE_ORDER_STATUS_HISTORY {
        string from_status
        string to_status
        string changed_by
    }
```

- Statuses and types are strings guarded by database CHECK constraints.
- History tables (stock movements, sales, PO status history) cannot be deleted through their parent (`ON DELETE RESTRICT`). Products and suppliers are deactivated, never deleted.
- A partial unique index allows only one unresolved alert per product and alert type.
- Each recommendation can be drafted into at most one order line (unique `recommendation_id`).
- Money is `NUMERIC` and Python `Decimal` end to end; the API returns it as decimal strings.
- Schema changes are Alembic migrations in `backend/migrations/versions/`.

## 4. Main flows

### Stock changes and alerts

Every stock change goes through one function, `inventory_service.apply_movement()`. In one database transaction it locks the product row (`SELECT … FOR UPDATE`), rejects changes that would make stock negative, writes the audit row, updates the stock, and re-checks the product's alerts. A sale is a sale row plus a `STOCK_OUT` movement in the same transaction.

| Stock level | Status | Alert |
|---|---|---|
| 0 | OUT_OF_STOCK | OUT_OF_STOCK, CRITICAL |
| ≤ minimum stock | LOW_STOCK | LOW_STOCK, HIGH |
| ≤ reorder point | LOW_STOCK | LOW_STOCK, MEDIUM |
| above reorder point, but will not last the supplier lead time | HEALTHY | STOCKOUT_RISK, HIGH (hourly check) |
| above reorder point and covers the lead time | HEALTHY | none |

Alerts are created, updated and resolved only by the backend. When stock recovers, the alert resolves itself. People can acknowledge alerts but cannot resolve them.

### Sales analytics

`services/sales_analytics.py` computes rolling 7- and 30-day windows (the last N × 24 hours): units sold, average daily demand (30-day units / 30), days of stock remaining (stock × 30 / 30-day units; empty without sales), and a trend (7-day vs 30-day daily average: above +15 % increasing, below −15 % decreasing).

### AI recommendation

```mermaid
sequenceDiagram
    actor U as User or worker
    participant S as Recommendation service
    participant L as LLM
    participant D as Database
    U->>S: generate(product, alert?)
    S->>D: product, supplier, sales, open alert
    S->>S: metrics, risk level, allowed quantity range
    S->>L: system prompt + JSON context + strict JSON schema
    L-->>S: urgency, recommendation, suggested_quantity, reasoning[]
    S->>S: validate (schema, quantity range, urgency rules)
    alt answer breaks a rule
        S->>L: ask again once, with the reason
    end
    S->>D: save as PENDING_REVIEW, with the context snapshot
    S-->>U: recommendation
```

- **Context.** The LLM gets product figures, sales metrics and the daily series, the supplier's name and lead time (no contact details), the alert, the backend's risk assessment with explicit comparisons (for example "stock covers the lead time: false"), and the allowed quantity range.
- **Risk level is deterministic** (`reorder_service.assess_risk`): CRITICAL if out of stock or the stock will not last the supplier lead time, HIGH if at or below the minimum, MEDIUM if at or below the reorder point, otherwise LOW. The LLM explains it but cannot change it.
- **Validation.** The answer must match the strict JSON schema. The quantity must be within 0 … max(3 × reorder quantity, 90 days of demand). Urgency NONE goes with quantity 0 and the reverse. CRITICAL or HIGH risk needs urgency IMMEDIATE or SOON.
- **Failures.** Timeouts, rate limits and unavailable services map to 504/429/503; an unusable answer after the retry maps to 502. Nothing is saved on failure, and the alert and stock data are unaffected.
- **Usage logging.** One log line per LLM call with model, latency, tokens and cost, without prompts, answers or keys. Token counts are stored on the recommendation.

### Purchase orders

1. A person reviews a recommendation and creates a **draft** from it (quantity and price can be changed). The recommendation becomes ACCEPTED. Drafts can also be created by hand with up to 100 lines.
2. The backend checks that the supplier is active and supplies every product, and computes line totals and the order total with `Decimal`. The order number is `PO-<year>-<id>`.
3. A person **approves or rejects** it, giving their name. The name must be in `PO_APPROVERS`; matching ignores case and extra spaces, and the configured spelling is recorded. Approval re-checks the supplier and products. Rejection needs a reason.
4. Every status change is appended to the order's status history with name, time and comment. Concurrent decisions are serialised by a row lock, and a second decision gets 409.

Approval never changes stock and never contacts the supplier. Received goods are recorded as a `STOCK_IN` movement, which resolves the alert.

## 5. Background automation

| Task | When | Does |
|---|---|---|
| `smartstock.run_inventory_check` | every `MONITOR_INTERVAL_MINUTES` (15) | Re-checks every product's stock alerts |
| `smartstock.run_stockout_risk_check` | every `STOCKOUT_CHECK_INTERVAL_MINUTES` (60) | Raises or resolves STOCKOUT_RISK alerts from 30-day demand × lead time |
| `smartstock.run_auto_recommendations` | queued after each check | Asks the LLM about CRITICAL and HIGH alerts that never had a recommendation, for products without one waiting for review; one per product per run; at most `AI_AUTO_DAILY_LIMIT` calls per day |

Results of automatic recommendations still wait for a person; nothing is ordered automatically.

- **No overlapping runs.** Each task holds a Redis lock (`SET NX EX`, released only by its owner). A second copy skips.
- **Retries.** Temporary database or Redis errors are retried 3 times with exponential backoff (about 30 s, 1 min, 2 min). Programming errors are not retried.
- **Visibility.** Each outcome is recorded in Redis, and `GET /api/health/tasks` reports the last run, last error type and whether a scheduled task is overdue (no success for two intervals).
- Celery uses JSON only, acknowledges tasks after they finish (a crashed worker's task is redelivered), and has a 10-minute hard time limit.

## 6. Frontend

React 19 + TypeScript + Vite, styled with Bootstrap 5 (CSS only) and Bootstrap Icons; dark or light mode follows the operating system.

```text
frontend/src/
├── pages/        Dashboard, Products, Inventory, Sales, Alerts, AI Insights, Purchase Orders
├── components/   Shared UI: modal, status badge, stat card, loading / empty / error states, sales chart
├── services/     One module per API resource, on top of a small fetch wrapper (api.ts)
├── types/        TypeScript interfaces matching the API exactly
├── hooks/        useApi (loading, error, retry, refresh), useDebouncedValue
└── utils/        Display formatting (₹, Indian digit grouping), browser storage
```

The frontend never calculates authoritative figures: totals, statuses, risk levels and order values come from the API, and the browser only formats them. Every section shows loading, empty and error states with a retry, and the layout works down to phone width.

## 7. Design decisions

| Decision | Reason |
|---|---|
| The backend decides risk; the LLM only explains | Early testing showed the model misjudging risk and misreading comparisons |
| Strict JSON schema plus backend validation | Quantities and rules are checked before anything is saved |
| Context snapshot stored with each recommendation | Every suggestion can be audited against the exact data the model saw |
| One function for all stock changes, with a row lock | No lost updates, no negative stock, and a complete audit trail |
| Rolling time windows for sales | Calendar windows that include a partial "today" made every trend look like it was falling |
| Approver list instead of user accounts | Enough to prove "a named, authorised person approved" for the MVP; real login can replace it later |
| One automatic AI call per alert, with a daily limit | Keeps the free LLM tier usable and avoids asking again every 15 minutes |
| Soft delete for products and suppliers | History (sales, movements, orders) keeps its references |
| Overstock is out of scope | The product focuses on preventing stockouts |

## 8. Testing

| Level | Where | What |
|---|---|---|
| Backend unit and service tests | `backend/tests/` (pytest) | Business rules, edge cases, concurrency (parallel stock changes, parallel drafts and decisions), LLM validation and failures with a scripted fake LLM, task retries and locks |
| API tests | `backend/tests/test_*_api.py`, `test_api_contract.py`, `test_api_workflow.py` | Every endpoint, the documented route list, error shapes, and the whole replenishment story through HTTP |
| Demo data | `backend/tests/test_seed.py` | The sample data loads and still sets up the demo |
| Frontend | `frontend/src/**/*.test.ts(x)` (Vitest) | Formatting, API error handling, the data hook, badges, the approval dialog |
| End-to-end | `backend/scripts/e2e_check.py` | The story against the running stack, with the real database, Redis, worker and LLM |

The tests never call the real LLM and never send real background tasks.
