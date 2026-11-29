import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';

import { Duration, Stack } from 'aws-cdk-lib';
import { PATHS, WorkshopConfig, resourceName } from './config';

import { Construct } from 'constructs';
import { DataTables } from './data-tables';
import { Guardrail } from './guardrail';

export interface ComputeProps {
  readonly cfg: WorkshopConfig;
  readonly tables: DataTables;
  readonly guardrail: Guardrail;
  /** Bedrock model id passed through to the API Lambda. */
  readonly bedrockModel: string;
}

/**
 * The two Python Lambdas, ported from `code/infra/02-api.yaml` (ApiFunction) and
 * `code/infra/04-services.yaml` (McpFunction), plus the code-packaging that
 * `deploy.sh deploy_lambda` did imperatively.
 *
 * Key differences from the legacy path (all improvements toward the
 * "visible completion" goal):
 *  - Lambda CODE is baked into the stack via `Code.fromAsset` + Docker bundling
 *    (vendors Strands for the arm64/py312 target), instead of a placeholder
 *    handler patched later by `aws lambda update-function-code`.
 *  - The AgentCore Runtime ARN, Memory id, and Gateway URL are injected as env
 *    vars in Stage 3 via `addAgentCoreEnv()`. Until then they default to "" (the
 *    Lambda already tolerates empty values and falls back to its legacy paths).
 *
 * IAM is a 1:1 port of the two role definitions.
 */
export class Compute extends Construct {
  readonly apiFunction: lambda.Function;
  readonly mcpFunction: lambda.Function;
  readonly partnerValtroveFunction: lambda.Function;

  constructor(scope: Construct, id: string, props: ComputeProps) {
    super(scope, id);
    const { cfg, tables, guardrail, bedrockModel } = props;
    const stack = Stack.of(this);

    // ===== MCP server Lambda (04-services.yaml McpFunction) =====
    this.mcpFunction = new lambda.Function(this, 'McpFunction', {
      functionName: resourceName(cfg, 'mcp-server'),
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.handler',
      architecture: lambda.Architecture.ARM_64,
      timeout: Duration.seconds(30),
      memorySize: 256,
      code: lambda.Code.fromAsset(PATHS.mcpLambda),
      environment: {
        LISTINGS_TABLE: tables.listings.tableName,
        PROFILES_TABLE: tables.profiles.tableName,
        SESSIONS_TABLE: tables.sessions.tableName,
        TRANSACTIONS_TABLE: tables.transactions.tableName,
      },
    });
    // MCP role: dynamodb read/write on project tables (Get/Put/Scan/Query).
    tables.all.forEach((t) => t.grantReadWriteData(this.mcpFunction));

    // ===== Alternate valuation provider used by Module 2's live target swap =====
    this.partnerValtroveFunction = new lambda.Function(this, 'PartnerValtroveFunction', {
      functionName: resourceName(cfg, 'partner-valtrove'),
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.handler',
      architecture: lambda.Architecture.ARM_64,
      timeout: Duration.seconds(30),
      memorySize: 256,
      code: lambda.Code.fromAsset(PATHS.partnerValtrove),
      environment: {
        LISTINGS_TABLE: tables.listings.tableName,
      },
    });
    tables.listings.grantReadData(this.partnerValtroveFunction);

    // ===== API Lambda (02-api.yaml ApiFunction) =====
    this.apiFunction = new lambda.Function(this, 'ApiFunction', {
      functionName: resourceName(cfg, 'api'),
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.handler',
      architecture: lambda.Architecture.ARM_64,
      timeout: Duration.seconds(60),
      memorySize: 512,
      tracing: lambda.Tracing.ACTIVE,
      // Vendor Strands into ./vendor at bundle time, matching deploy.sh's
      // arm64/py312 vendoring. boto3/botocore are provided by the runtime.
      // The workshop host always has Docker, so this bundles in the pinned
      // python3.12/arm64 image — no host pip involved, no drift.
      code: lambda.Code.fromAsset(PATHS.apiLambda, {
        bundling: {
          image: lambda.Runtime.PYTHON_3_12.bundlingImage,
          platform: 'linux/arm64',
          command: [
            'bash',
            '-c',
            [
              'cp -au . /asset-output',
              // Vendor deps only if a requirements.txt is present.
              'if [ -f requirements.txt ]; then ' +
                'pip install -r requirements.txt ' +
                '--target /asset-output/vendor ' +
                '--platform manylinux2014_aarch64 --python-version 3.12 ' +
                '--only-binary=:all: --upgrade -q || ' +
                'pip install -r requirements.txt --target /asset-output/vendor --upgrade -q; ' +
                'fi',
              // Drop caches to keep the package lean.
              'find /asset-output -name __pycache__ -type d -prune -exec rm -rf {} + || true',
            ].join(' && '),
          ],
        },
      }),
      environment: {
        PROJECT_NAME: cfg.projectName,
        // ALLOWED_ORIGIN is refined to the CloudFront domain in Stage 3.
        ALLOWED_ORIGIN: 'http://localhost:5173',
        GUARDRAIL_ID: guardrail.guardrailId,
        GUARDRAIL_VERSION: guardrail.guardrailVersion,
        MCP_LAMBDA: this.mcpFunction.functionName,
        BEDROCK_MODEL_ID: bedrockModel,
        // Set in Stage 3 by addAgentCoreEnv(); empty => single-agent fallback.
        AGENTCORE_RUNTIME_ARN: '',
        AGENTCORE_MEMORY_ID: '',
        // Empty means synchronous partner calls bypass the Gateway.
        GATEWAY_URL: '',
      },
    });

    // --- API role policies (1:1 with 02-api.yaml ApiFunctionRole) ---

    // bedrock-invoke: Amazon Nova foundation models + inference profiles.
    this.apiFunction.addToRolePolicy(
      new iam.PolicyStatement({
        actions: [
          'bedrock:InvokeModel',
          'bedrock:InvokeModelWithResponseStream',
        ],
        resources: [
          'arn:aws:bedrock:*::foundation-model/amazon.nova-*',
          `arn:aws:bedrock:*:${stack.account}:inference-profile/*`,
        ],
      }),
    );

    // bedrock-guardrails: ApplyGuardrail on any guardrail in-account.
    this.apiFunction.addToRolePolicy(
      new iam.PolicyStatement({
        actions: ['bedrock:ApplyGuardrail'],
        resources: [
          `arn:aws:bedrock:${stack.region}:${stack.account}:guardrail/*`,
        ],
      }),
    );

    // bedrock-agentcore: inspect memory config and access memory records/events.
    // NOTE: memory control- and data-plane calls are on the
    // `bedrock-agentcore` SERVICE, NOT `bedrock`. The legacy
    // 02-api.yaml granted `bedrock:*MemoryRecords`, which does NOT authorize the
    // boto3 `bedrock-agentcore` client memory.py uses — this is a corrected port.
    this.apiFunction.addToRolePolicy(
      new iam.PolicyStatement({
        actions: [
          'bedrock-agentcore:GetMemory',
          'bedrock-agentcore:CreateMemoryRecord',
          'bedrock-agentcore:BatchCreateMemoryRecords',
          'bedrock-agentcore:ListMemoryRecords',
          'bedrock-agentcore:GetMemoryRecord',
          'bedrock-agentcore:RetrieveMemoryRecords',
          'bedrock-agentcore:DeleteMemoryRecord',
          'bedrock-agentcore:BatchDeleteMemoryRecords',
          'bedrock-agentcore:CreateEvent',
          'bedrock-agentcore:ListEvents',
          'bedrock-agentcore:ListSessions',
          'bedrock-agentcore:ListActors',
        ],
        resources: [
          `arn:aws:bedrock-agentcore:${stack.region}:${stack.account}:memory/*`,
        ],
      }),
    );
    this.apiFunction.addToRolePolicy(
      new iam.PolicyStatement({
        actions: [
          'bedrock-agentcore:InvokeAgentRuntime',
          'bedrock-agentcore:StopRuntimeSession',
        ],
        resources: [
          `arn:aws:bedrock-agentcore:${stack.region}:${stack.account}:runtime/*`,
          `arn:aws:bedrock-agentcore:${stack.region}:${stack.account}:runtime/*/runtime-endpoint/*`,
        ],
      }),
    );
    // WebSocket @connections management (API Gateway execute-api).
    this.apiFunction.addToRolePolicy(
      new iam.PolicyStatement({
        actions: ['execute-api:ManageConnections'],
        resources: [
          `arn:aws:execute-api:${stack.region}:${stack.account}:*/production/POST/@connections/*`,
        ],
      }),
    );

    // dynamodb-access via CDK grants.
    tables.all.forEach((t) => t.grantReadWriteData(this.apiFunction));

    // Lambda-to-Lambda invoke, BOTH directions (API→MCP and MCP→API, matching
    // 02-api.yaml `invoke-mcp` and 04-services.yaml `invoke-api-lambda`).
    //
    // We must NOT use `grantInvoke` here: it references each function's ARN via
    // GetAtt, and the two grants together form a circular CloudFormation
    // dependency (ApiRole → McpFunction, McpRole → ApiFunction). The legacy
    // templates avoided this by scoping to a CONSTRUCTED ARN string, which
    // creates no dependency edge. We do the same — the function names are known
    // (resourceName), so the ARNs are deterministic.
    const apiArn = `arn:aws:lambda:${stack.region}:${stack.account}:function:${resourceName(cfg, 'api')}`;
    const mcpArn = `arn:aws:lambda:${stack.region}:${stack.account}:function:${resourceName(cfg, 'mcp-server')}`;
    this.apiFunction.addToRolePolicy(
      new iam.PolicyStatement({
        actions: ['lambda:InvokeFunction'],
        resources: [mcpArn],
      }),
    );
    this.mcpFunction.addToRolePolicy(
      new iam.PolicyStatement({
        actions: ['lambda:InvokeFunction'],
        resources: [apiArn],
      }),
    );
  }

  /**
   * Inject the AgentCore Runtime ARN, Memory id, and Gateway endpoint into the
   * API Lambda's environment. Called from Stage 3 once those resources exist.
   */
  addAgentCoreEnv(
    runtimeArn: string,
    memoryId: string,
    runtimeVersion: string,
    gatewayUrl: string,
  ): void {
    this.apiFunction.addEnvironment('AGENTCORE_RUNTIME_ARN', runtimeArn);
    this.apiFunction.addEnvironment('AGENTCORE_MEMORY_ID', memoryId);
    this.apiFunction.addEnvironment('AGENT_VERSION', runtimeVersion);
    this.apiFunction.addEnvironment('GATEWAY_URL', gatewayUrl);
  }

  /** Refine the CORS origin once the CloudFront domain is known (Stage 3). */
  setAllowedOrigin(origin: string): void {
    this.apiFunction.addEnvironment('ALLOWED_ORIGIN', origin);
  }
}
