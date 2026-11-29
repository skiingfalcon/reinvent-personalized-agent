# FSI Housing Ecosystem

## Vision

Build an intent-driven AI home buying partner that infers lifestyle from transaction data, scores suburbs and properties against life priorities, and orchestrates the entire journey from "I'm ready" to settlement — positioning the bank as the customer's housing ecosystem orchestrator, not just their mortgage provider.

**Deployed in your own AWS account.** Run `./scripts/deploy.sh outputs` for your URLs.

## The Opportunity

Banks process mortgages but own none of the journey. Customers search on property portals, get valuations from valuation providers, insure with home insurers and settle with a conveyancer. The bank is invisible until the last step — reduced to a rate sheet with no relationship data and no lifecycle value.

## Value Proposition

| For the bank | For the customer |
|---|---|
| Owns the full housing lifecycle | One place for the entire journey |
| Pre-approval in minutes (Open Banking) | No payslips, no bank statements |
| Embedded insurance + conveyancing | Protection and settlement without shopping around |
| Rate monitoring + retention triggers | Never overpay — bank watches for you |
| Life event intelligence (baby → schools) | Your home search adapts as life changes |
| 22/25 application fields pre-filled | 6-week process → 6-minute conversation |

## Why AWS

> "AWS gives you the building blocks to become a housing ecosystem orchestrator. AgentCore for multi-agent orchestration. Bedrock for conversational AI that extracts constraints from natural language. MCP for plugging in any partner — credit bureaus, valuers, insurers — as a tool. DynamoDB for millions of profiles at zero idle cost. This is what your bank could ship in 12 weeks."

## Proposition

> "The bank that owns the housing journey owns the customer relationship for life."

No property app knows your income, savings trajectory, spending habits, or can pre-approve you on the spot. The bank is uniquely positioned as financial advisor, lifestyle matcher, and ecosystem orchestrator.

## Journey Stages

```
═══════════════════════════════════════════════════════════
  LIFECYCLE — the relationship that compounds over decades.
  Buy → settle → live → refinance → upsize → invest ↺
═══════════════════════════════════════════════════════════
  Ready → Dream → Discover → Finance → Settle → Live
═══════════════════════════════════════════════════════════
```

| Stage | What the bank does | Revenue |
|-------|-------------------|---------|
| **Ready** | Readiness score from transactions + savings trajectory | Retention |
| **Dream** | Life profile inferred from spending (dog, commute, schools) | Engagement |
| **Discover** | Suburbs + properties scored against lifestyle constraints | Affiliate |
| **Finance** | Pre-approval, affordability, settlement costs, equity projection | Mortgage |
| **Settle** | Conveyancing, insurance, title — orchestrated | Commission |
| **Live** | Rate monitoring, life events, refinance triggers | Retention |

## Architecture

```
Experience:     Banking App → AI Agent → Identity (Cognito)
Integration:    CloudFront → API Gateway → Lambda → DynamoDB
Intelligence:   AgentCore (🤖) → Bedrock (🧠) → Scoring → State
Ecosystem:      MCP Gateway → Open Banking | Credit | Valuations | Insurance | Title
```

```
backend/api/
├── index.py + middleware.py  — router + auth
├── services/                 — REST handlers (state, simulate, search, settings)
├── workflows/                — orchestration (ecosystem, lifecycle, life profile, constraints)
├── intelligence/             — scoring engine, intent, engage, cache
└── partners/                 — MCP integrations
```

Pattern: `Route → Service → Workflow → (Partners + Intelligence) → State → Response`

## Key Patterns

- **Transaction Detectors → Priorities → Scoring** — 12 detectors infer lifestyle from spending
- **Constraint Evaluation** — per-suburb, per-property, with dynamic weighting from life DNA
- **Gap Detection** — identify what the agent can't infer, drive conversation
- **Score Caching** — constraint_hash invalidation (skip re-score when unchanged)
- **Scored IDs + Join** — score IDs in intelligence, join with base data at read time
- **AgentCore + Inline Fallback** — chat works even when AgentCore cold starts

## Stack

| Layer | Tech |
|-------|------|
| Frontend | React + Vite |
| Backend | Python Lambda |
| AI | Bedrock Amazon Nova Pro + AgentCore + Strands |
| Data | DynamoDB (6 tables) |
| Auth | Cognito + JWT |
| IaC | AWS CDK (TypeScript, one application stack) |
| Regions | UK, AU, US, SG, FR, BE, ES, BR, NL (20 personas) |

## Docs

| Doc | What |
|-----|------|
| `docs/backlog.md` | Roadmap and feature status |
| `docs/patterns.md` | Reusable architecture patterns |
| `docs/demo-playbook.md` | How to demo (8-12 min talk track) |
| `docs/demo-chat-scenarios.md` | Chat conversation scripts |
| `docs/api.yaml` | OpenAPI spec |
| `CONTRIBUTING.md` | Dev guide: adding features, events, regions, personas |
| `.kiro/steering/development.md` | Development workflow and golden rules |

## Getting Started

```bash
cd frontend && npm install && cd ..
./scripts/deploy.sh all      # Deploy the complete CDK application stack
./scripts/deploy.sh setup    # Deploy the stack, including demo user + seed setup
# Demo credentials printed on completion
```

Day-to-day:
```bash
./scripts/deploy.sh api        # Fast update of the workshop Lambdas
./scripts/deploy.sh frontend   # Fast build + S3 sync, using CDK stack outputs
./scripts/deploy.sh agentcore  # CDK direct-code Runtime update
./scripts/deploy.sh seed       # Re-seed all data
```

## What's Built

- 7-tab guided experience (Journey, Dream, Discover, Finance, Insights, Simulate, Chat)
- 12 transaction detectors inferring lifestyle from Open Banking data
- Constraint scoring with per-suburb and per-property evaluation
- Multi-region support (9 regions, 20 personas)
- AI agent with MCP tool discovery, persistent memory, gap resolution
- Life events that shift priorities and trigger proactive messages
- Full demo playbook for 8-12 minute customer conversations

See `docs/backlog.md` for full roadmap.
