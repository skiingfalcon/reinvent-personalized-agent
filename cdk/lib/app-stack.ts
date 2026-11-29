import { CfnOutput, Fn, Stack, StackProps } from 'aws-cdk-lib';

import { AgentCore as AI } from './ai';
import { Apis } from './apis';
import { Auth } from './auth';
import { Compute } from './compute';
import { Construct } from 'constructs';
import { DataTables } from './data-tables';
import { Frontend } from './frontend';
import { Guardrail } from './guardrail';
import { Setup } from './setup';
import { WorkshopConfig } from './config';

export interface AppStackProps extends StackProps {
  readonly workshop: WorkshopConfig;
}

/**
 * The application stack: DynamoDB, Cognito, Bedrock Guardrail, API + MCP Lambdas,
 * AgentCore (Memory / Gateway / GatewayTargets / Runtime), HTTP + WebSocket APIs,
 * S3 + CloudFront frontend, and a seed/setup custom resource.
 *
 * This stack IS the Workshop-Studio-visible completion signal: it reaches
 * CREATE_COMPLETE only once every resource — including the AgentCore Runtime
 * reaching READY, the frontend build+deploy, and data seeding — is done.
 */
export class AppStack extends Stack {
  constructor(scope: Construct, id: string, props: AppStackProps) {
    super(scope, id, props);
    const cfg = props.workshop;

    // ---- Stage 2: data / auth / guardrail / compute ----
    const guardrail = new Guardrail(this, 'Guardrail', cfg);
    const tables = new DataTables(this, 'Data', cfg);
    const auth = new Auth(this, 'Auth', cfg);
    const compute = new Compute(this, 'Compute', {
      cfg,
      tables,
      guardrail,
      bedrockModel: cfg.bedrockModel,
    });

    // ---- Stage 3: AgentCore ----
    const agentCore = new AI(this, 'ai', {
      mcpFunction: compute.mcpFunction,
      partnerValtroveFunction: compute.partnerValtroveFunction,
      bedrockModel: cfg.bedrockModel,
    });

    // Inject AgentCore endpoints into the API Lambda. The Gateway URL is required
    // by synchronous Simulate events so partner target swaps affect the UI as well
    // as chat requests handled by the Runtime.
    compute.addAgentCoreEnv(
      agentCore.runtimeArn,
      agentCore.memoryId,
      agentCore.runtimeVersion,
      agentCore.gatewayUrl,
    );
    // The Gateway now requires SigV4 inbound auth, so the API Lambda's Simulate
    // path must be allowed to sign its own Gateway calls.
    agentCore.grantGatewayInvoke(compute.apiFunction);

    // ---- Stage 3: frontend hosting (bucket + distribution first) ----
    const frontend = new Frontend(this, 'Frontend', { cfg });

    // ---- Stage 3: APIs (CORS allows the CloudFront domain) ----
    const cloudFrontOrigin = Fn.sub('https://${Domain}', {
      Domain: frontend.domain,
    });
    const apis = new Apis(this, 'Apis', {
      cfg,
      apiFunction: compute.apiFunction,
      userPool: auth.userPool,
      userPoolClient: auth.userPoolClient,
      allowOrigins: [
        cloudFrontOrigin,
        'http://localhost:5173',
        'http://localhost:3000',
      ],
    });
    // Now the CloudFront domain is known → refine the Lambda's CORS origin.
    compute.setAllowedOrigin(cloudFrontOrigin);

    // ---- Stage 3: build + deploy the SPA (endpoints now exist) ----
    frontend.deploy({
      apiUrl: apis.httpApiUrl,
      wsUrl: apis.webSocketUrl,
      userPoolId: auth.userPool.userPoolId,
      userPoolClientId: auth.userPoolClient.userPoolClientId,
      region: this.region,
    });

    // ---- Stage 3: setup (Cognito demo user + seed data) ----
    new Setup(this, 'Setup', {
      cfg,
      userPool: auth.userPool,
      tables,
    });

    // ---- Outputs (mirror deploy.sh print_config) ----
    new CfnOutput(this, 'DemoUrl', {
      value: frontend.url,
      description: 'Public URL of the housing ecosystem demo UI',
    });
    new CfnOutput(this, 'ApiUrl', {
      value: apis.httpApiUrl,
      description: 'HTTP API endpoint',
    });
    new CfnOutput(this, 'WebSocketUrl', {
      value: apis.webSocketUrl,
      description: 'WebSocket API endpoint',
    });
    new CfnOutput(this, 'UserPoolId', { value: auth.userPool.userPoolId });
    new CfnOutput(this, 'UserPoolClientId', {
      value: auth.userPoolClient.userPoolClientId,
    });
    new CfnOutput(this, 'AgentRuntimeArn', { value: agentCore.runtimeArn });
    new CfnOutput(this, 'AgentRuntimeVersion', {
      value: agentCore.runtimeVersion,
    });
    new CfnOutput(this, 'MemoryId', { value: agentCore.memoryId });
    new CfnOutput(this, 'GatewayUrl', { value: agentCore.gatewayUrl });
    new CfnOutput(this, 'FrontendBucket', {
      value: frontend.bucket.bucketName,
    });
    new CfnOutput(this, 'CloudFrontDistributionId', {
      value: frontend.distribution.distributionId,
    });
    new CfnOutput(this, 'PartnerValtroveFunctionArn', {
      value: compute.partnerValtroveFunction.functionArn,
    });
    new CfnOutput(this, 'DemoLogin', { value: 'demo@example.com / Demo1234!' });
  }
}
