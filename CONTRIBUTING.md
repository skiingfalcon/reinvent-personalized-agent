# Contributing to Housing Ecosystem Demo

## Getting Started

```bash
git clone <repo> && cd fsi-housing-ecosystem
cd frontend && npm install && cd ..
cp frontend/.env.example frontend/.env.local
# Edit .env.local with API URL, Cognito pool ID, client ID
```

Run tests to verify your setup:

```bash
python3 -m pytest tests/test_unit.py tests/test_integration.py -q
```

All 88 tests should pass. If they do, you're ready.

## Understanding the Codebase

### How It Works (30-second version)

Browser loads a React app. User clicks buttons that trigger "events" (POST /simulate). Each event mutates a JSON state blob in DynamoDB. The frontend polls GET /state and re-renders. Chat goes through AgentCore (Strands agent with MCP tool discovery) or falls back to inline Bedrock Converse.

### Architecture

```
Browser → CloudFront → API Gateway → Lambda (index.py router)
                                        │
                    ┌───────────────────┼───────────────────┐
                    ▼                   ▼                   ▼
              GET /state          POST /simulate      POST /chat
              (DynamoDB read)     (event → state)     (AgentCore or Bedrock)
                                        │                   │
                                        ▼                   ▼
                                  MCP Mock Lambda     MCP Gateway → Mock Lambda
                                  (partner tools)    (agent discovers tools)
```

Both paths hit the same MCP Mock Lambda. The agent path uses MCP protocol discovery. The simulate path invokes directly for speed (AgentCore cold starts ~30s).

### Module Map

```
backend/
  index.py              Routing only. Maps HTTP method + path to handler function.
  config.py             Constants, region configs, DynamoDB client, state read/write.
                        Contains SessionState TypedDict documenting the full state shape.
  handlers.py           Route handlers. Thin orchestrators that call events or return state.
  chat.py               AgentCore invocation + inline Bedrock Converse fallback.
  memory.py             AgentCore Memory helpers (write/recall/clear).
  middleware.py         Request timing and logging.
  events/
    __init__.py         Event registry + dispatch. Maps event names to handler functions.
    ecosystem.py        Partner connections (Open Banking, credit, valuations, insurance).
    lifecycle.py        Journey events (properties, salary, rates, settlement, resets).
    life_profile.py     Transaction inference, suburb scoring, dream brief, life changes.
    suburbs_data.py     Static suburb data by region (separated from logic).
  mocks/
    __init__.py         invoke_tool() — single gateway to MCP Mock Lambda.
  mcp_server/
    index.py            The partner tools themselves (separate Lambda). 10 tools.
  agentcore/
    agent.py            Strands Agent deployed on AgentCore Runtime.

frontend/src/
  App.jsx               Shell: auth, tabs, chat FAB, profile switcher, theme toggle.
  styles.css            Full responsive theme (light + dark mode).
  pages/                One file per tab (Dream, Explore, Finance, Journey, Alerts, Simulate).
  components/           Reusable UI (ChatPopup, Login, ArchitectureModal, SettingsModal).
  utils/                Non-components (api, auth, config, icons, format).

tests/
  test_unit.py          69 unit tests. Mocks DynamoDB and boto3.
  test_integration.py   19 integration tests. Tests event chains and region logic.
  test_smoke.py         Hits the live deployed API. Run separately, not in CI.

cdk/                    CDK app: the single housing-ecosystem-app stack (see cdk/README.md).
infra/                  Retired CloudFormation templates, kept for reference. Not deployed.
data/
  personas/             12 persona folders (profile.json + transactions.json each).
  scripts/              Seed + generate scripts (seed.py, generate_persona.py).
scripts/                deploy.sh (single entry point for deploy, seed, generate).
```

### State: The Central Concept

Everything revolves around a single JSON state blob per session, stored in DynamoDB. The full shape is documented as `SessionState` TypedDict in `config.py`. Key fields:

- `region` — drives currency, partners, terminology, market data
- `profile` — current persona (id, name, region, budget)
- `readiness` — score + signals from Open Banking
- `affordability` — income, savings, borrowing power, max property
- `life_profile` — attributes inferred from transactions + priorities
- `suburbs` — scored neighbourhoods based on life priorities
- `properties` — listings from MCP partner
- `journey` — 6 stages with status tracking
- `alerts` — proactive notifications
- `gaps` — knowledge gaps the agent should ask about

Events mutate state. The frontend reads state. That's the entire data flow.

### Request Lifecycle

```
1. Frontend calls POST /simulate with {event: "connect_open_banking"}
2. index.py routes to handle_simulate()
3. handle_simulate() calls process_event() from events/__init__.py
4. process_event() reads state, calls the event handler, saves state
5. Event handler (e.g. event_connect_open_banking) calls invoke_tool() for partner data
6. invoke_tool() invokes MCP Mock Lambda, gets response
7. Event handler mutates state with the response data
8. Frontend polls GET /state, re-renders with new data
```

## Adding Features

### New Ecosystem Partner Tool

1. Add tool function in `backend/mcp_server/index.py`
2. Add to the `tools` dispatch dict in `handler()`
3. Call it from an event via `invoke_tool("your_tool", {params})`
4. Register as AgentCore Gateway target (for agent discovery)
5. Deploy MCP Lambda

### New Life Event (Simulate button)

1. Write event handler in the appropriate events module:
```python
# backend/api/events/lifecycle.py
def event_your_feature(state):
    """One-line description of what this does."""
    result = invoke_tool("tool_name", {"param": "value"})
    state["some_key"] = result
    return state
```
2. Register in `events/__init__.py`:
```python
EVENT_HANDLERS = {
    ...
    "your_feature": event_your_feature,
}
```
3. Add button in `frontend/src/pages/Simulate.jsx`
4. Add test in `tests/test_unit.py`
5. Deploy: `./scripts/deploy.sh api`

### New Transaction Inference (Life DNA attribute)

1. Add a detector function in `backend/api/events/life_profile.py`:
```python
def _detect_your_signal(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect [what] from [which transactions]."""
    relevant_txns = [t for t in transactions if t["category"] == "your_category"]
    if not relevant_txns:
        return
    attributes.append({
        "label": "Your Label",
        "icon": "\U0001f4a1",
        "source": "description",
        "evidence": _build_evidence(relevant_txns),
    })
    priorities["relevant_priority"] = max(priorities["relevant_priority"], 80)
```
2. Add to the `detectors` list in `_infer_from_transactions()`
3. Add SVG icon to `ATTR_ICONS` in `frontend/src/utils/icons.jsx`
4. Add test transactions and assertions in `test_unit.py`

### New Region

See CLAUDE.md "Adding a New Region" for the full 8-step guide. Summary: config.py (region + profiles), profile data, transactions, listings, suburbs, frontend settings, seed, deploy.

### New Chat Tool

1. Add tool in `backend/mcp_server/index.py`
2. Register as Gateway target (agent discovers automatically)
3. Add to inline fallback in `chat.py` (`CHAT_TOOLS` + `_execute_tool()`)
4. Deploy both Lambdas

## Code Standards

### Naming

- Use descriptive variable names. `currency` not `c`. `affordability` not `a`. `suburb` not `s`.
- Single-letter variables are only acceptable in tight list comprehensions where context is immediately obvious (e.g. `[t for t in transactions if ...]`).
- Functions: verb_noun pattern. `event_connect_open_banking`, `_build_proactive_message`, `_detect_pet_owner`.
- Test helpers: descriptive. `make_test_state()` not `S()`.

### Python

- Every function has a one-line docstring (action-oriented).
- Events are thin orchestrators: call `invoke_tool()`, mutate state, return state.
- All partner logic lives in ONE place: `backend/mcp_server/index.py`.
- Use `logger` from config (never `print()`). Structured JSON: `{"action": "...", "key": "value"}`.
- State shape is documented in `config.py` as `SessionState` TypedDict.

### React (Frontend)

- Functional components with hooks.
- Currency formatting via `formatCurrency()` from `utils/format.js`.
- CSS in single `styles.css` with dark/light theme via `data-theme` attribute.
- All icons are inline SVGs (monochrome, line-art, stroke-based). Never raw emoji in UI.
- Mobile-first responsive (breakpoint at 767px).
- Error toast on failed API calls (auto-dismiss 4s).

### Visual Patterns

- Card titles: `<strong style={{ fontSize: 11 }}>`
- Match badges: green (>=85%), amber (>=70%), grey (<70%)
- Expand/collapse: chevron `▸`/`▾` with `evidence-toggle` class
- Match reasons: `✓` green (good), `△` amber (warn), `○` grey (neutral)
- Priority bars: `priority-track` + `priority-fill` with colour thresholds
- Donut charts: SVG circles with `strokeDasharray`
- Currency: always read from `state.region_config.currency`, never hardcode symbols

## Testing

```bash
# Run all mocked tests together (recommended)
python3 -m pytest tests/test_unit.py tests/test_integration.py -q

# Run with verbose output
python3 -m pytest tests/test_unit.py tests/test_integration.py -v

# Run a specific test class
python3 -m pytest tests/test_unit.py::TestLifeProfile -v

# Smoke tests (hits live API, run manually, not in CI)
python3 -m pytest tests/test_smoke.py -v
```

Tests mock DynamoDB and boto3 at module level. The `make_test_state()` helper attaches `region_config` to match production behaviour.

## Deploying

```bash
./scripts/deploy.sh api        # Fast workshop Lambda code update
./scripts/deploy.sh frontend   # Build + S3 + CloudFront invalidation
./scripts/deploy.sh agentcore  # Direct-code AgentCore Runtime through CDK
./scripts/deploy.sh all        # Complete CDK application stack
```

The deploy helper resolves the active region and the CDK-created resource names.
Use it rather than hand-building Lambda zips so all three workshop functions
stay in sync.

## Seeding Data

All data lives in DynamoDB. Seed after first deploy or when adding personas/regions:

```bash
./scripts/deploy.sh seed           # All personas + listings
./scripts/deploy.sh seed sarah     # One persona
```

## Key Design Decisions

| Decision | Why |
|----------|-----|
| MCP Gateway + Mock Lambda | Real MCP pattern. Production swap = re-register target URL. |
| AgentCore + inline fallback | AgentCore cold starts ~30s. Fallback keeps chat responsive. |
| All data in DynamoDB | Update without redeploying Lambda. Single source of truth. |
| Events return mutated state | Simple, predictable, testable. No side effects outside state. |
| Single MCP Lambda for all partners | One place to find all partner logic. Both agent and simulate use it. |
| Region drives everything | `state["region"]` determines currency, partners, terminology, market data. |
| Deep copy suburbs before scoring | Module-level data must not be mutated between requests. |
| Proactive messages built in handlers | Keeps event handlers pure (state mutation only). |
