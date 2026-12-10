# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Factory Inventory Management System Demo with GitHub integration - Full-stack application with Vue 3 frontend, Python FastAPI backend, and in-memory mock data (no database).

> ⚠️ **This repository and any fork you create are PUBLIC.** Do not commit credentials, internal hostnames, or private registry URLs. `client/.npmrc` pins the public npm registry and `client/package-lock.json` is gitignored to prevent locally-configured registries from leaking into commits — leave both in place.

## Critical Tool Usage Rules

### Subagents
Use the Task tool with these specialized subagents for appropriate tasks:

- **vue-expert**: Use for Vue 3 frontend features, UI components, styling, and client-side functionality
  - Examples: Creating components, fixing reactivity issues, performance optimization, complex state management
  - **MANDATORY RULE: ANY time you need to create or significantly modify a .vue file, you MUST delegate to vue-expert**
- **code-reviewer**: Use after writing significant code to review quality and best practices
- **Explore**: Use for understanding codebase structure, searching for patterns, or answering questions about how components work
- **general-purpose**: Use for complex multi-step tasks or when other agents don't fit

### Skills
- **backend-api-test** skill: Use when writing or modifying tests in `tests/backend` directory with pytest and FastAPI TestClient

### MCP Tools
- **ALWAYS use GitHub MCP tools** (`mcp__github__*`) for ALL GitHub operations
  - Exception: Local branches only - use `git checkout -b` instead of `mcp__github__create_branch`
- **ALWAYS use Playwright MCP tools** (`mcp__playwright__*`) for browser testing
  - Test against: `http://localhost:3000` (frontend), `http://localhost:8001` (API)

## Stack
- **Frontend**: Vue 3 + Composition API + Vite (port 3000)
- **Backend**: Python FastAPI (port 8001)
- **Data**: JSON files in `server/data/` loaded via `server/mock_data.py`

`client/CLAUDE.md` and `server/CLAUDE.md` hold the frontend and backend conventions; read them before working in either directory.

## Commands

```bash
# Both servers (macOS/Linux): ./scripts/start.sh, ./scripts/stop.sh

# Backend (http://localhost:8001, API docs at /docs)
cd server && uv sync && uv run python main.py

# Frontend (http://localhost:3000)
cd client && npm install && npm run dev
cd client && npm run build      # production build to client/dist/

# Backend tests: run from server/ so uv uses the server venv (pytest is a uv dev dependency)
cd server && uv run pytest ../tests
cd server && uv run pytest ../tests/backend/test_inventory.py::TestInventoryEndpoints::test_get_all_inventory
```

`cd tests && uv run pytest` (as written in `tests/README.md`) fails: `tests/` has no pyproject, so uv cannot find pytest. There is no linter and no frontend test suite.

## Architecture

**Backend**: everything lives in `server/main.py` (Pydantic models, routes, filter helpers). `mock_data.py` loads every `server/data/*.json` file into module-level lists once at import; data is read-only in memory and a restart reloads it. `generate_data.py` regenerates the JSON sample data (spread across 2025).

**Filtering**: `apply_filters()` handles warehouse/category/status (case-insensitive, `'all'` or missing means no filter). `filter_by_month()` matches `order_date` against `YYYY-MM` or a quarter key from `QUARTER_MAP` (hardcoded to 2025, as are the month options in `FilterBar.vue`).

**Frontend state**: composables in `client/src/composables/` hold module-level refs, so they act as global singletons:
- `useFilters`: the 4 filters set in `FilterBar.vue` (rendered once in `App.vue`); views call `getCurrentFilters()` and watch the refs to refetch. The UI "location" filter maps to the API `warehouse` param, "period" to `month`.
- `useI18n`: `t('a.b')` lookups in `client/src/locales/en.js` and `ja.js` (English fallback), locale saved in localStorage. Locale also drives currency (en: USD, ja: JPY); format money via `client/src/utils/currency.js`. Every new UI string needs a key in both locale files.
- `useAuth`: mock current user.

**Routing**: routes are declared in `client/src/main.js`. `Backlog.vue` exists but has no route.

**Data Flow**: Vue filters → `client/src/api.js` (drops `'all'` values from query params) → FastAPI → in-memory filtering → Pydantic validation → computed properties
**Reactivity**: Raw data in refs (`allOrders`, `inventoryItems`), derived data in computed properties

## API Endpoints
- `GET /api/inventory` - Filters: warehouse, category
- `GET /api/orders` - Filters: warehouse, category, status, month
- `GET /api/dashboard/summary` - All filters
- `GET /api/demand`, `/api/backlog` - No filters
- `GET /api/spending/*` - Summary, monthly, categories, transactions (no filters)
- `GET /api/reports/quarterly`, `/api/reports/monthly-trends` - Computed from orders (no filters)
- `GET /api/inventory/{id}`, `/api/orders/{id}` - 404 if not found
- `GET /api/restocking/recommendations?budget=&warehouse=` - Greedy restock list from demand forecasts (largest shortfall first, skip what does not fit)
- `GET|POST /api/restocking/orders` - The only write path. Orders live in `mock_data.restocking_orders` (in memory, reset on restart); the server recomputes prices from `demand_forecasts.json`. Lead time per warehouse in `LEAD_TIME_DAYS`

## Common Issues
1. Use unique keys in v-for (not `index`) - use `sku`, `month`, etc.
2. Validate dates before `.getMonth()` calls
3. Update Pydantic models when changing JSON data structure
4. Inventory filters don't support month (no time dimension)
5. Revenue goals: $800K/month single, $9.6M YTD all months

## File Locations
- Views: `client/src/views/*.vue`
- API Client: `client/src/api.js`
- Backend: `server/main.py`, `server/mock_data.py`
- Data: `server/data/*.json`
- Styles: `client/src/App.vue`

## Design System
- Colors: Slate/gray (#0f172a, #64748b, #e2e8f0)
- Status: green/blue/yellow/red
- Charts: Custom SVG, CSS Grid for layouts
- No emojis in UI
