# SmartStock AI — frontend

React 19 + TypeScript + Vite, styled with Bootstrap 5 (CSS only) and Bootstrap Icons. Project setup: [../docs/SETUP.md](../docs/SETUP.md); structure and conventions: [../docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md#6-frontend).

| Command | Does |
|---|---|
| `npm install` | Install dependencies |
| `npm run dev` | Dev server on http://localhost:5173; `/api` is proxied to the backend on port 8000 |
| `npm test` | Unit and component tests (Vitest, jsdom, Testing Library) |
| `npm run test:watch` | Tests in watch mode |
| `npm run lint` | Oxlint |
| `npm run build` | Type-check (including tests) and build into `dist/` |

Conventions:

- API calls live in `src/services/` (one module per resource); request and response types in `src/types/` mirror the API exactly.
- Figures such as totals, statuses and risk levels come from the API. The frontend only formats them (`src/utils/format.ts`: ₹ with Indian digit grouping).
- Every data section handles loading, empty and error states (`useApi`, `LoadingState`, `EmptyState`, `ErrorState`).
- Tests sit next to the code as `*.test.ts(x)` and mock the service modules; they never call the backend.

In Docker, `Dockerfile` builds the app and serves it with nginx (`nginx.conf`), which also forwards `/api` and `/docs` to the API container.
