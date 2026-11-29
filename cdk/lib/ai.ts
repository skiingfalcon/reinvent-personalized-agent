import * as agentCore from 'aws-cdk-lib/aws-bedrockagentcore';
import * as fs from 'fs';
import * as lambda from 'aws-cdk-lib/aws-lambda';

import { AGENTCORE, PATHS } from './config';
import { BundlingOptions, DockerImage, Duration } from 'aws-cdk-lib';
import { Effect, PolicyStatement } from 'aws-cdk-lib/aws-iam';
import { IGrantable } from 'aws-cdk-lib/aws-iam';

import { Construct } from 'constructs';
import path from 'path';
import { spawnSync } from 'child_process';

interface AgentCoreProps {
  bedrockModel: string;
  /**
   * The MCP server Lambda the gateway targets route to. Passed as the real
   * function (not a constructed ARN string) so CloudFormation gets a dependency
   * edge from every GatewayTarget to the function. Without it, a fresh create
   * races: AgentCore validates the Lambda exists at target-create time and fails
   * with "Lambda function not found". There is no cycle at the resource level —
   * the API Lambda depends on the runtime/memory, and the targets depend on the
   * MCP Lambda, which depends only on the DynamoDB tables.
   */
  mcpFunction: lambda.IFunction;
  /** Alternate valuation provider that participants point the valuation target at in Module 2. */
  partnerValtroveFunction: lambda.IFunction;
}

const gatewayTargets = [
  'property',
  'credit',
  'valuation',
  'title',
  'insurance',
  'openBanking',
  'session',
];

/** A JSON-schema node from tool-schemas/*.json, before it becomes the L2's typed form. */
interface JsonSchemaNode {
  type: string;
  description?: string;
  items?: JsonSchemaNode;
  properties?: Record<string, JsonSchemaNode>;
  required?: string[];
}

function toSchemaDefinition(node: JsonSchemaNode): agentCore.SchemaDefinition {
  return {
    type: agentCore.SchemaDefinitionType.of(node.type),
    description: node.description,
    items: node.items && toSchemaDefinition(node.items),
    properties:
      node.properties &&
      Object.fromEntries(
        Object.entries(node.properties).map(([key, value]) => [key, toSchemaDefinition(value)]),
      ),
    required: node.required,
  };
}

/**
 * Register a target's tools inline rather than as an S3 asset. Module 2 has participants open
 * "View inline schema" in the console and query toolSchema.inlinePayload from the CLI; an
 * S3-backed schema shows `{}` in the first and null in the second.
 */
function inlineToolSchema(file: string): agentCore.ToolSchema {
  const tools = JSON.parse(fs.readFileSync(file, 'utf-8')) as {
    name: string;
    description: string;
    inputSchema: JsonSchemaNode;
  }[];
  return agentCore.ToolSchema.fromInline(
    tools.map((tool) => ({
      name: tool.name,
      description: tool.description,
      inputSchema: toSchemaDefinition(tool.inputSchema),
    })),
  );
}

const AGENT_RUNTIME = agentCore.AgentCoreRuntime.PYTHON_3_12;
const AGENT_PYTHON_VERSION = '3.12';

function agentCodeBundling(): BundlingOptions {
  const uvInstall = (target: string) => [
    'pip',
    'install',
    '--quiet',
    '--target',
    target,
    '--python-version',
    AGENT_PYTHON_VERSION,
    '--python-platform',
    'aarch64-manylinux2014',
    '--only-binary',
    ':all:',
    '--upgrade',
    '-r',
    'agentcore/requirements.txt',
  ];

  return {
    // Docker fallback only — the `local` bundler below is what normally runs.
    image: DockerImage.fromRegistry(
      `public.ecr.aws/sam/build-python${AGENT_PYTHON_VERSION}:latest-arm64`,
    ),
    platform: 'linux/arm64',
    command: [
      'bash',
      '-c',
      [
        'cp agentcore/agent.py /asset-output/agent.py',
        'cp agentcore/gateway_auth.py /asset-output/gateway_auth.py',
        'cp -a api/agents /asset-output/agents',
        'cp -a api/partners /asset-output/partners',
        'cp -a api/intelligence /asset-output/intelligence',
        'cp api/config.py /asset-output/config.py',
        `pip install -r agentcore/requirements.txt --target /asset-output ` +
          `--platform manylinux2014_aarch64 --python-version ${AGENT_PYTHON_VERSION} ` +
          '--only-binary=:all: --upgrade -q',
        'find /asset-output -name __pycache__ -type d -prune -exec rm -rf {} + || true',
      ].join(' && '),
    ],
    local: {
      tryBundle(outputDir: string): boolean {
        const uv = spawnSync('uv', ['--version'], { stdio: 'ignore' });
        if (uv.error || uv.status !== 0) {
          console.warn(
            'agent bundling: `uv` not found on PATH, falling back to Docker bundling',
          );
          return false;
        }

        // 1. Assemble the direct-code AgentCore artifact. The entry point is
        // flattened to the artifact root, while the shared orchestrator packages
        // retain the import paths used by the API Lambda.
        fs.copyFileSync(
          path.join(PATHS.agentRuntime, 'agent.py'),
          path.join(outputDir, 'agent.py'),
        );
        // agent.py imports gateway_auth (SigV4 signing for the Gateway's IAM
        // auth), so it ships beside the entry point at the artifact root.
        fs.copyFileSync(
          path.join(PATHS.agentRuntime, 'gateway_auth.py'),
          path.join(outputDir, 'gateway_auth.py'),
        );
        for (const packageName of ['agents', 'partners', 'intelligence']) {
          fs.cpSync(
            path.join(PATHS.apiLambda, packageName),
            path.join(outputDir, packageName),
            { recursive: true },
          );
        }
        fs.copyFileSync(
          path.join(PATHS.apiLambda, 'config.py'),
          path.join(outputDir, 'config.py'),
        );

        // 2. Dependencies vendored next to the source, cross-compiled for arm64.
        const res = spawnSync('uv', uvInstall(outputDir), {
          cwd: PATHS.backend,
          stdio: 'inherit',
        });
        if (res.status !== 0) {
          throw new Error(
            `agent bundling: uv pip install failed with status ${res.status}`,
          );
        }
        return true;
      },
    },
  };
}

export class AgentCore extends Construct {
  public readonly runtimeArn: string;
  public readonly runtimeVersion: string;
  public readonly memoryId: string;
  public readonly gatewayUrl: string;
  private readonly gateway: agentCore.Gateway;

  constructor(scope: Construct, id: string, props: AgentCoreProps) {
    super(scope, id);

    const toolsFn = props.mcpFunction;

    // Fixed names, because the workshop pages look the gateway and runtime up by
    // name. The cost: CloudFormation creates a replacement before deleting the
    // original, so any change that forces replacement of one of these three
    // fails on the name clash. Change its construct id AND its name together.
    // The gateway's construct id changed when it gained its name: CloudFormation
    // treats Gateway Name as updatable, but the service rejects it ("Name cannot
    // be updated for an existing gateway"), so only a replacement can rename it.
    const gateway = new agentCore.Gateway(this, 'agentcore-named-gateway', {
      gatewayName: AGENTCORE.gatewayName,
      description: 'MCP Gateway for housing ecosystem partner APIs',
      // IAM (SigV4) inbound auth: a caller must sign with credentials that hold
      // bedrock-agentcore:InvokeGateway on this gateway. The Runtime and the API
      // Lambda are granted below; the participant's Code Editor role (the swap
      // page's curl) already has it through the broad workshop console role.
      // Switching the authorizer type forces a gateway replacement, same as a
      // rename - CloudFormation creates the new one before deleting the old.
      authorizerConfiguration: new agentCore.IamAuthorizer(),
    });

    // Direct code deploy: a zip in a CDK-managed S3 bucket instead of a
    // container image in ECR. No Dockerfile, no image build, no ECR pull perms.
    // The entrypoint is the script the Runtime execs with its own interpreter —
    // the equivalent of the old `CMD ["python", "agent.py"]`.
    const runtimeArtifact = agentCore.AgentRuntimeArtifact.fromCodeAsset({
      // Bundling starts at backend/ because Sachin's runtime entrypoint imports
      // the orchestrator and specialists from backend/api.
      path: PATHS.backend,
      runtime: AGENT_RUNTIME,
      entrypoint: ['agent.py'],
      bundling: agentCodeBundling(),
    });

    const memory = new agentCore.Memory(this, 'agentcore-memory', {
      memoryName: AGENTCORE.memoryName,
      description: 'Housing Ecosystem demo conversation memory',
      expirationDuration: Duration.days(30),
      // Module 4 inspects this strategy in the console rather than creating it. The name is what
      // backend/api/memory.py looks the strategy ID up by; the namespace keeps one actor's
      // preferences apart from another's and is shared across that actor's sessions.
      memoryStrategies: [
        agentCore.MemoryStrategy.usingUserPreference({
          strategyName: 'homePreferences',
          namespaces: ['/strategies/{memoryStrategyId}/actors/{actorId}/preferences'],
        }),
      ],
    });

    // Construct id deliberately differs from the original 'agentcore-runtime':
    // AgentCore refuses to switch an existing runtime from a container artifact
    // to code ("Agent artifact type cannot be updated"), so the move to direct
    // code deploy has to be a replacement, not an in-place update.
    const runtime = new agentCore.Runtime(this, 'agentcore-code-runtime', {
      runtimeName: AGENTCORE.runtimeName,
      agentRuntimeArtifact: runtimeArtifact,
      environmentVariables: {
        GATEWAY_URL: gateway.gatewayUrl || '',
        MCP_LAMBDA: toolsFn.functionName,
        BEDROCK_MODEL_ID: props.bedrockModel,
      },
    });

    gateway.grantInvoke(runtime);
    memory.grantFullAccess(runtime);
    toolsFn.grantInvoke(runtime);
    props.partnerValtroveFunction.grantInvoke(gateway.role);

    runtime.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ['bedrock:InvokeModel*'],
        resources: ['*'],
      }),
    );
    // agent.py re-reads the target list so a target added or edited after the agent was built
    // (Module 2's walkTimes, the swap-partner edit) reaches the cached agent. See _gateway_catalogue.
    runtime.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ['bedrock-agentcore:ListGatewayTargets'],
        resources: [gateway.gatewayArn],
      }),
    );

    for (const name of gatewayTargets) {
      const target = agentCore.GatewayTarget.forLambda(this, `${name}-tool`, {
        gateway,
        gatewayTargetName: name,
        description: `${name} partner tools`,
        lambdaFunction: toolsFn,
        toolSchema: inlineToolSchema(path.join(__dirname, '..', 'tool-schemas', `${name}.json`)),
      });
      // AgentCore validates the gateway role's lambda:InvokeFunction grant when
      // the target is created. The L2 adds that grant to the role's DefaultPolicy
      // but no dependency on it, so on a fresh create the target can race ahead
      // of the policy. Depending on the role construct covers its DefaultPolicy.
      target.node.addDependency(gateway.role);
    }

    this.memoryId = memory.memoryId;
    this.runtimeArn = runtime.agentRuntimeArn;
    this.runtimeVersion = runtime.agentRuntimeVersion ?? '1';
    this.gatewayUrl = gateway.gatewayUrl ?? '';
    this.gateway = gateway;
  }

  /**
   * Grant bedrock-agentcore:InvokeGateway on the MCP Gateway. The API Lambda
   * needs it because its synchronous Simulate path signs its own Gateway calls
   * now that inbound auth is IAM, not NoAuth.
   */
  public grantGatewayInvoke(grantee: IGrantable): void {
    this.gateway.grantInvoke(grantee);
  }
}
