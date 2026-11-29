import * as path from 'path';
import { Construct } from 'constructs';

/**
 * Single source of truth for cross-stack configuration.
 *
 * Mirrors the values that `code/scripts/deploy.sh` + `code/environments.json` +
 * `static/cfn/*.yaml` hand-maintain today. Keeping them here means the IDE stack
 * and the App stack cannot drift from each other.
 */

/** Resource name prefix — every stack resource is named `${PROJECT}-*`. */
export const PROJECT = 'housing-ecosystem';

/**
 * Asset paths. The CDK app lives at `<repo>/code/cdk`, and the application
 * source it packages is its PARENT dir `<repo>/code` (backend/, frontend/,
 * data/). Everything is resolved from this file's location (`code/cdk/lib`) so
 * `cdk synth` works regardless of CWD.
 */
// __dirname = <repo>/code/cdk/lib → up two = <repo>/code (the app source root).
export const CODE_DIR = path.resolve(__dirname, '..', '..');
const REPO_ROOT = path.resolve(CODE_DIR, '..');

export const PATHS = {
  repoRoot: REPO_ROOT,
  code: CODE_DIR,
  backend: path.join(CODE_DIR, 'backend'),
  apiLambda: path.join(CODE_DIR, 'backend', 'api'),
  mcpLambda: path.join(CODE_DIR, 'backend', 'mcp_server'),
  partnerValtrove: path.join(CODE_DIR, 'backend', 'partner_valtrove'),
  agentRuntime: path.join(CODE_DIR, 'backend', 'agentcore'),
  frontend: path.join(CODE_DIR, 'frontend'),
  data: path.join(CODE_DIR, 'data'),
  /** CDK-owned Lambda handler assets (not part of the app source tree). */
  setupHandler: path.join(__dirname, '..', 'lambda', 'setup'),
} as const;

/**
 * Workshop-tunable settings, read from cdk.json `context` (with safe defaults).
 * Resolved once via `WorkshopConfig.of(scope)` and threaded into both stacks.
 */
export interface WorkshopConfig {
  /** Resource name prefix (default `housing-ecosystem`). */
  readonly projectName: string;
  /**
   * Bedrock model id. MUST be an Amazon-owned model — Workshop Studio blocks
   * Marketplace subscriptions at the SCP level, so Anthropic/Meta/etc. return
   * AccessDenied on Converse. Keep in sync with code/environments.json.
   */
  readonly bedrockModel: string;
  /** Linux user that owns the Code Editor + home folder. */
  readonly codeEditorUser: string;
  /** Folder opened in Code Editor and where the source tree lands. */
  readonly homeFolder: string;
  /** EC2 instance type for the IDE box (Graviton by default). */
  readonly instanceType: string;
  /** Root volume size (GB) for the IDE box. */
  readonly instanceVolumeSize: number;
  /** IDE OS: AmazonLinux-2023 | Ubuntu-22 | Ubuntu-24. */
  readonly instanceOperatingSystem: string;
}

function ctx<T>(scope: Construct, key: string, fallback: T): T {
  const v = scope.node.tryGetContext(key);
  return (v === undefined || v === null || v === '') ? fallback : (v as T);
}

/** Resolve the workshop config from CDK context (cdk.json / -c overrides). */
export function resolveWorkshopConfig(scope: Construct): WorkshopConfig {
  return {
    projectName: ctx(scope, 'projectName', PROJECT),
    bedrockModel: resolveBedrockModel(scope),
    codeEditorUser: ctx(scope, 'codeEditorUser', 'participant'),
    homeFolder: ctx(scope, 'homeFolder', '/workshop'),
    instanceType: ctx(scope, 'instanceType', 'm8g.large'),
    instanceVolumeSize: ctx(scope, 'instanceVolumeSize', 40),
    instanceOperatingSystem: ctx(scope, 'instanceOperatingSystem', 'AmazonLinux-2023'),
  };
}

/**
 * Resolve the Bedrock model id, REGION-AWARE.
 *
 * Nova on-demand Converse requires a CROSS-REGION INFERENCE PROFILE, and the
 * profile id is geo-prefixed: `us.`, `eu.`, or `apac.`. A `us.`-prefixed id
 * (e.g. `us.amazon.nova-pro-v1:0`) is INVALID outside US regions and the agent
 * fails at runtime with "The provided model identifier is invalid" (this bit
 * us in ap-southeast-2, where the correct id is `apac.amazon.nova-pro-v1:0`).
 *
 * Resolution:
 *   1. Explicit `-c bedrockModel=...` context → used verbatim (author override).
 *   2. Otherwise derive `<geo>.amazon.nova-pro-v1:0` from the deploy region
 *      (region from `-c region=` context, else CDK_DEFAULT_REGION, else us-east-1).
 * Must be an Amazon-owned model (Workshop Studio blocks Marketplace at SCP level).
 */
export function resolveBedrockModel(scope: Construct): string {
  const explicit = scope.node.tryGetContext('bedrockModel');
  if (explicit) return explicit as string;
  const region =
    (scope.node.tryGetContext('region') as string) ||
    process.env.CDK_DEFAULT_REGION ||
    process.env.AWS_REGION ||
    'us-east-1';
  return `${bedrockGeoPrefix(region)}.amazon.nova-pro-v1:0`;
}

/** Cross-region inference-profile geo prefix for a region: us | eu | apac. */
export function bedrockGeoPrefix(region: string): 'us' | 'eu' | 'apac' {
  if (region.startsWith('eu-')) return 'eu';
  if (region.startsWith('ap-')) return 'apac';
  // us-*, ca-*, sa-* and anything else default to the US profile family.
  return 'us';
}

/** Consistent resource naming: `${projectName}-<suffix>`. */
export function resourceName(cfg: WorkshopConfig, suffix: string): string {
  return `${cfg.projectName}-${suffix}`;
}

/**
 * AgentCore resource names.
 *
 * Convention is kebab-case, BUT the AgentCore CFN resources constrain the charset:
 *  - Gateway `Name` allows hyphens (`^([0-9a-zA-Z][-]?){1,48}$`) → kebab-case. ✅
 *  - Runtime `AgentRuntimeName` and Memory `Name` are `[a-zA-Z][a-zA-Z0-9_]{0,47}`
 *    — hyphens are REJECTED by the resource, so kebab-case is impossible. These
 *    two use camelCase as the closest legal form (underscores are the only other
 *    option and are less conventional). This is an AWS constraint, not a style choice.
 */
export const AGENTCORE = {
  // Hyphens forbidden by the CFN pattern — cannot be kebab-case.
  runtimeName: 'housingEcosystemAgent',
  // Hyphens allowed, but kept camelCase: Module 2's pages look the gateway up by
  // this exact name (`items[?name=='housingEcosystemGateway']`) and its console
  // screenshots show it. Renaming it means updating those pages too.
  gatewayName: 'housingEcosystemGateway',
  // Hyphens forbidden by the CFN pattern — cannot be kebab-case.
  memoryName: 'housingEcosystem',
} as const;
