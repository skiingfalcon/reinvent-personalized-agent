#!/usr/bin/env node

import * as cdk from "aws-cdk-lib";

import { resolveWorkshopConfig, resourceName } from "../lib/config";

import { AppStack } from "../lib/app-stack";

const app = new cdk.App();
const workshop = resolveWorkshopConfig(app);

/**
 * Region/account resolve from the deploy credentials (Workshop Studio ephemeral
 * accounts have random ids). CDK_DEFAULT_* are populated by the CDK CLI from the
 * active credentials at synth/deploy time — the same "resolve from caller"
 * behavior the legacy environments.json `"account": "auto"` provided.
 */
const env: cdk.Environment = {
  account: process.env.CDK_DEFAULT_ACCOUNT,
  region: process.env.CDK_DEFAULT_REGION,
};

// The Code Editor is provisioned by Workshop Studio's outer template. This CDK
// app owns the workshop application that runs inside the participant account.
new AppStack(app, resourceName(workshop, "app"), {
  env,
  workshop,
  description:
    "Housing Ecosystem app: DynamoDB, Cognito, Lambdas, AgentCore, APIs, CloudFront UI.",
});

cdk.Tags.of(app).add("workshop", "multiagent-personalized-homebuying-journey");
cdk.Tags.of(app).add("project", workshop.projectName);

app.synth();
