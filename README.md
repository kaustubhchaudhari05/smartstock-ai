# SmartStock AI

AI-assisted inventory monitoring and replenishment for small and medium-sized manufacturers and retailers.

SmartStock AI tracks stock and sales, raises alerts before products run out, asks an LLM to explain the risk and suggest an order quantity, and turns an accepted suggestion into a purchase order that an authorised person approves.

![Dashboard](docs/screenshots/dashboard.png)

## Why

Small businesses often manage stock in spreadsheets. Shortages are noticed late, orders go out in a hurry, and nobody has time to read the sales figures. SmartStock AI watches the stock for them and prepares the decision. A person still makes it.

**The LLM advises; the backend decides.** Every figure (stock, average demand, days of stock left, risk level, the allowed order range, order totals) is calculated by deterministic backend code. The LLM receives these figures, explains them and suggests a quantity. Its answer must match a strict JSON schema and pass business rules, or it is rejected and nothing is saved. No AI answer changes stock, and no order is approved without a named approver.

## How it works

1. **Monitor.** Every sale and stock movement updates the product's status (healthy, low stock, out of stock) and its alerts. A scheduled check runs every 15 minutes, and an hourly check warns when stock will not last the supplier's lead time.
2. **Analyse.** The backend calculates 7- and 30-day sales, average daily demand, days of stock left and the trend.
3. **Recommend.** For an alert, the LLM receives the product, sales, supplier lead time and the backend's risk assessment, and answers with a recommendation, urgency, quantity and reasons. Critical and high alerts get a recommendation automatically, up to a daily limit.
4. **Draft.** A person reviews the recommendation and accepts it as a purchase order draft. The quantity and price can be changed, and the totals are calculated by the backend.
5. **Approve.** Only names on the approver list can approve or reject an order. Every decision is recorded with the name and time.

| Alerts | AI recommendation |
|---|---|
| ![Alerts](docs/screenshots/alerts.png) | ![AI recommendation with the figures it was given](docs/screenshots/ai-recommendation.png) |
| **Purchase order approval** | **Sales analytics** |
| ![Purchase order draft with approval form](docs/screenshots/purchase-order.png) | ![Sales analytics for one product](docs/screenshots/sales-analytics.png) |

The inventory page shows current stock, thresholds and the full history of stock movements:

![Inventory](docs/screenshots/inventory.png)

## Features

- Products, suppliers, stock movements (stock in, stock out, adjustment, return) and sales, with an audit row for every stock change and protection against negative stock and concurrent updates
- Automatic low-stock, out-of-stock and stockout-risk alerts, without duplicates, resolved automatically when stock recovers
- Sales analytics: rolling 7- and 30-day demand, days of stock left, trend, daily sales chart
- AI recommendations validated against backend limits; token use and latency logged; timeouts, rate limits and invalid answers handled without losing data
- Purchase orders from recommendations or by hand, with backend-calculated totals, approve or reject by an authorised approver, and a status history
- Background tasks (Celery + Redis) with locks against overlapping runs, retries for temporary failures and a task health endpoint
- Responsive React dashboard with loading, empty and error states on every section; prices in Indian rupees

## Tech stack

| Part | Technology |
|---|---|
| Backend | Python 3.11, FastAPI, SQLAlchemy 2, Alembic, Pydantic |
| Database | PostgreSQL 16 |
| Background tasks | Celery, Redis |
| AI | Any OpenAI-compatible API (Groq `openai/gpt-oss-20b` by default) with strict JSON-schema output |
| Frontend | React 19, TypeScript, Vite, Bootstrap 5 |
| Deployment | Docker Compose: API, worker, scheduler, migrations and nginx serving the web app |
| Tests | pytest (430 tests, 98% coverage), Vitest + Testing Library (45 tests), an end-to-end script against the running stack |

## Quick start

Requirements: Docker with Compose, and an API key from an OpenAI-compatible provider ([Groq](https://console.groq.com/keys) has a free tier).

```bash
git clone https://github.com/kaustubhchaudhari05/smartstock-ai.git
cd smartstock-ai
cp .env.example .env              # set POSTGRES_PASSWORD, LLM_API_KEY and PO_APPROVERS
docker compose up -d --build
docker compose run --rm seed      # sample data
```

Open http://localhost:8080. The API documentation (Swagger) is at http://localhost:8080/docs.

To try the main story: on **Sales Analytics**, record a sale of 14 *Wireless Mouse*. Then open its alert on **Alerts** and click **Get AI recommendation**. Accept the recommendation on **AI Insights**, and approve the draft on **Purchase Orders** with a name from `PO_APPROVERS`.

## Documentation

- [Setup](docs/SETUP.md): configuration, local development, tests, production-style run, troubleshooting
- [Architecture](docs/ARCHITECTURE.md): containers, backend layers, data model, the main flows, background tasks, design decisions

## Project structure

```text
backend/     FastAPI app (api/routes → services → repositories), AI module, Celery tasks, migrations, tests
frontend/    React app (pages, components, services, types), Vitest tests, nginx config
sample_data/ CSV files loaded by the seed command
docs/        Setup and architecture documentation, screenshots
```
