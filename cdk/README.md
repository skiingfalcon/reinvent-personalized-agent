# Housing Ecosystem CDK app

This TypeScript CDK app is the deployment source of truth for the workshop
application. It replaces the retired split CloudFormation stacks and the
imperative AgentCore container/ECR deployment.

The active stack is `housing-ecosystem-app`. It provisions DynamoDB, Cognito,
the Bedrock guardrail, API and MCP Lambdas, AgentCore Memory/Gateway/targets,
the direct-code AgentCore Runtime, HTTP and WebSocket APIs, the frontend, and
the setup custom resource.

## Deploy

From a workshop checkout:

```bash
./scripts/cdk-deploy.sh app
```

Or use the participant-facing aliases:

```bash
./scripts/deploy.sh api
./scripts/deploy.sh frontend
./scripts/deploy.sh agentcore
```

`api` updates the three workshop Lambda code packages directly and `frontend`
rebuilds/syncs the SPA while preserving CDK's generated `/config.js`. Those are
the short participant loops. `agentcore` deploys the CDK application stack
because the direct-code Runtime artifact and its version are CloudFormation
resources. Fresh provisioning, IAM, environment variables, routes, and all
resource definitions remain CDK-owned.

The deploy helper selects a running Docker daemon or Finch as CDK's
Docker-compatible asset builder. AgentCore itself is not deployed as a
container: `lib/ai.ts` assembles a Python code asset and
`AgentRuntimeArtifact.fromCodeAsset` publishes it through CDK. A container
engine is still used by other CDK bundling steps for reproducible Lambda,
frontend, and setup artifacts.

## AgentCore code layout

`lib/ai.ts` bundles from `../backend` and creates this Runtime artifact:

```text
agent.py
agents/
partners/
intelligence/
config.py
third-party Python dependencies
```

The source entrypoint is `../backend/agentcore/agent.py`. Shared orchestrator
modules come from `../backend/api`, so the Runtime and API fallback execute the
same specialist code. The Runtime version produced by CDK is passed to the API
Lambda as `AGENT_VERSION`; session IDs include it so a code deployment is
picked up without waiting for an old warm Runtime session to expire.

## Configuration

Workshop settings live in `cdk.json` context and are resolved by
`lib/config.ts`. Account and region come from `CDK_DEFAULT_ACCOUNT` and
`CDK_DEFAULT_REGION`, which `scripts/cdk-deploy.sh` derives from the active AWS
credentials.

The Bedrock model defaults to the region-appropriate Amazon Nova cross-region
inference profile. Override it with:

```bash
CDK_MODEL=us.amazon.nova-lite-v1:0 ./scripts/cdk-deploy.sh app
```

## Validate

```bash
cd cdk
npm ci
npm run build
CDK_DOCKER=finch npx cdk synth
```

`uv` is used first for the AgentCore Python bundle. If it is unavailable,
`lib/ai.ts` has a Docker-compatible fallback. The other application assets use
CDK bundling and therefore require a running Docker-compatible engine such as
Finch for a full synth or deploy.

## Layout

```text
cdk/
├── bin/app.ts
├── lib/
│   ├── app-stack.ts
│   ├── ai.ts
│   ├── apis.ts
│   ├── auth.ts
│   ├── compute.ts
│   ├── config.ts
│   ├── data-tables.ts
│   ├── frontend.ts
│   ├── guardrail.ts
│   └── setup.ts
├── lambda/setup/setup_handler.py
└── tool-schemas/
```
