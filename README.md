# SmartStock AI

AI-assisted inventory monitoring and replenishment for small and medium-sized manufacturers and retailers.

SmartStock AI tracks stock and sales, raises alerts before products run out, asks an LLM to explain the risk and suggest an order quantity, and turns accepted suggestions into purchase orders that an authorised person approves. Every figure (stock, demand, risk level, allowed quantities, order totals) is computed by the backend; the LLM only explains and suggests, and its answers are validated before they are saved.

**Stack:** FastAPI · PostgreSQL · SQLAlchemy/Alembic · Celery + Redis · React + TypeScript (Vite, Bootstrap) · Docker Compose · any OpenAI-compatible LLM (Groq by default)

## Quick start

```bash
cp .env.example .env              # set POSTGRES_PASSWORD, LLM_API_KEY and PO_APPROVERS
docker compose up -d --build
docker compose run --rm seed      # sample data
```

Open http://localhost:8080 (API documentation: http://localhost:8080/docs).

## Documentation

- [Setup](docs/SETUP.md): requirements, configuration, local development, tests, production-style run, troubleshooting
- [Architecture](docs/ARCHITECTURE.md): containers, backend layers, data model, main flows, background tasks, design decisions
