#!/bin/bash
#
# cdk-deploy.sh — one-shot CDK deploy for the Housing Ecosystem workshop.
#
# Takes a fresh checkout to the housing-ecosystem-app stack in the CURRENT
# AWS account/region:
#
#   1. checks prerequisites (aws, node, npm, and Docker or Finch for CDK bundling)
#   2. installs the CDK app's dependencies (brings the pinned aws-cdk CLI in
#      locally — no global install needed)
#   3. builds the TypeScript app
#   4. bootstraps the current account/region for CDK (idempotent)
#   5. deploys the stack(s)
#
# Region/account resolve from your active credentials (the workshop's
# "account": "auto" behaviour) unless you override AWS_REGION / CDK env vars.
#
# Usage:
#   ./scripts/cdk-deploy.sh            # bootstrap + deploy the App stack
#   ./scripts/cdk-deploy.sh app        # same, explicit
#   ./scripts/cdk-deploy.sh bootstrap  # bootstrap only (no deploy)
#   ./scripts/cdk-deploy.sh synth      # synth only (no deploy)
#   ./scripts/cdk-deploy.sh outputs    # print deployed App stack outputs
#
# Env overrides:
#   AWS_REGION / AWS_DEFAULT_REGION   target region (default: from credentials, then us-east-1)
#   AWS_PROFILE                       named profile to use
#   CDK_MODEL / bedrockModel context  override the Bedrock model (-c bedrockModel=...)
#   SKIP_INSTALL=1                    skip `npm install` (deps already present)
#   SKIP_BUILD=1                      skip `npm run build`
#   REQUIRE_APPROVAL=broadening       pass through to cdk (default: never)

set -euo pipefail

# --- Resolve paths ---------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# The CDK app lives at <repo>/cdk. scripts/ is at <repo>/code/scripts.
REPO_ROOT="$(cd "$SCRIPT_DIR/../" && pwd)"
CDK_DIR="$REPO_ROOT/cdk"

[ -d "$CDK_DIR" ] || { echo "ERROR: CDK app not found at $CDK_DIR"; exit 1; }
[ -f "$CDK_DIR/package.json" ] || { echo "ERROR: $CDK_DIR/package.json missing — is this the right repo?"; exit 1; }

COMMAND="${1:-all}"
REQUIRE_APPROVAL="${REQUIRE_APPROVAL:-never}"

# --- Prerequisite checks ---------------------------------------------------
require() {
  command -v "$1" >/dev/null 2>&1 || { echo "ERROR: '$1' is required but not installed. $2"; exit 1; }
}

echo "=== CDK Deploy — Housing Ecosystem ==="
require aws  "Install the AWS CLI v2: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html"
require node "Install Node.js 18+: https://nodejs.org/"
require npm  "npm ships with Node.js: https://nodejs.org/"

# AgentCore itself is a direct Python code asset. A container engine is still
# used by CDK to bundle the API Lambda, frontend, and setup assets reproducibly.
# CDK honors CDK_DOCKER as a Docker-compatible CLI, so Finch works without a
# Docker daemon.
if [ -z "${CDK_DOCKER:-}" ]; then
  if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    export CDK_DOCKER="$(command -v docker)"
  elif command -v finch >/dev/null 2>&1; then
    export CDK_DOCKER="$(command -v finch)"
  fi
fi
if [ -n "${CDK_DOCKER:-}" ]; then
  echo "CDK asset builder: $CDK_DOCKER"
else
  echo "WARN: neither a running Docker daemon nor Finch is available."
  echo "      App synth/deploy needs one for Lambda/frontend asset bundling."
fi

# --- Resolve account / region ----------------------------------------------
# Prefer an explicit region; else the CLI-configured region; else us-east-1.
REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-$(aws configure get region 2>/dev/null || true)}}"
REGION="${REGION:-us-east-1}"
export AWS_REGION="$REGION"
export AWS_DEFAULT_REGION="$REGION"

echo "--- Verifying AWS credentials ---"
ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)" || {
  echo "ERROR: unable to resolve AWS credentials. Configure them (aws configure / SSO / env vars) and retry."
  exit 1
}
# CDK reads these to fill unspecified env() stacks — mirrors the "account: auto" flow.
export CDK_DEFAULT_ACCOUNT="$ACCOUNT_ID"
export CDK_DEFAULT_REGION="$REGION"
echo "Account: $ACCOUNT_ID | Region: $REGION"
echo ""

# --- Choose how to invoke the CDK CLI --------------------------------------
# The app pins aws-cdk in devDependencies, so after `npm install` the local
# binary is authoritative. Use `npx cdk` so the pinned version always wins over
# any (possibly mismatched) global install.
cdk() { ( cd "$CDK_DIR" && npx --no-install cdk "$@" ); }

# Optional model override, applied to every cdk invocation that accepts context.
CTX_ARGS=()
if [ -n "${CDK_MODEL:-}" ]; then
  CTX_ARGS+=(-c "bedrockModel=${CDK_MODEL}")
  echo "Overriding Bedrock model: $CDK_MODEL"
fi

# --- Install dependencies (brings the pinned CDK CLI in locally) -----------
if [ "${SKIP_INSTALL:-0}" != "1" ]; then
  echo "--- Installing CDK app dependencies ($CDK_DIR) ---"
  if [ -f "$CDK_DIR/package-lock.json" ]; then
    ( cd "$CDK_DIR" && npm ci --no-audit --no-fund ) || ( cd "$CDK_DIR" && npm install --no-audit --no-fund )
  else
    ( cd "$CDK_DIR" && npm install --no-audit --no-fund )
  fi
  echo "✓ dependencies installed"
  echo ""
else
  echo "SKIP_INSTALL=1 — assuming node_modules is present"
fi

# Sanity: the pinned CLI must now be resolvable.
if ! ( cd "$CDK_DIR" && npx --no-install cdk --version >/dev/null 2>&1 ); then
  echo "ERROR: the CDK CLI is not available in $CDK_DIR/node_modules."
  echo "       Run without SKIP_INSTALL, or 'cd cdk && npm install'."
  exit 1
fi
echo "CDK CLI: $(cd "$CDK_DIR" && npx --no-install cdk --version)"
echo ""

# --- Build TypeScript ------------------------------------------------------
if [ "${SKIP_BUILD:-0}" != "1" ]; then
  echo "--- Building (tsc) ---"
  ( cd "$CDK_DIR" && npm run build )
  echo "✓ build clean"
  echo ""
fi

# --- Bootstrap the current account/region ----------------------------------
# Idempotent: safe to run every time. Creates/updates the CDKToolkit stack
# (the asset bucket, publishing resources, and roles this app needs).
bootstrap() {
  echo "--- Bootstrapping CDK (account $ACCOUNT_ID, region $REGION) ---"
  cdk bootstrap "aws://${ACCOUNT_ID}/${REGION}" ${CTX_ARGS[@]+"${CTX_ARGS[@]}"}
  echo "✓ bootstrap complete"
  echo ""
}

# --- Deploy ----------------------------------------------------------------
deploy() {
  local target="$1"   # --all | stack id
  echo "--- Deploying: $target ---"
  cdk deploy "$target" --require-approval "$REQUIRE_APPROVAL" ${CTX_ARGS[@]+"${CTX_ARGS[@]}"}
  echo ""
}

case "$COMMAND" in
  bootstrap)
    bootstrap
    ;;
  synth)
    echo "--- Synthesizing ---"
    cdk synth ${CTX_ARGS[@]+"${CTX_ARGS[@]}"}
    ;;
  outputs)
    aws cloudformation describe-stacks \
      --region "$REGION" \
      --stack-name housing-ecosystem-app \
      --query 'Stacks[0].Outputs[].{Name:OutputKey,Value:OutputValue}' \
      --output table
    ;;
  app)
    bootstrap
    deploy housing-ecosystem-app
    ;;
  all)
    bootstrap
    deploy housing-ecosystem-app
    ;;
  *)
    echo "Usage: $0 {all|app|bootstrap|synth|outputs}"
    echo ""
    echo "  all        - bootstrap + deploy the App stack (default)"
    echo "  app        - bootstrap + deploy the App stack"
    echo "  bootstrap  - bootstrap the current account/region only"
    echo "  synth      - synthesize CloudFormation templates only"
    echo "  outputs    - print deployed App stack outputs"
    exit 1
    ;;
esac

echo "=== Done ==="
echo "Stack operation completed in account $ACCOUNT_ID, region $REGION."
echo "View outputs: (cd $CDK_DIR && npx cdk deploy --outputs-file ./outputs.json) or the CloudFormation console."
