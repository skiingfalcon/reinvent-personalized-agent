#!/usr/bin/env bash
#
# Participant-facing deployment entry point for the workshop.
#
# CDK is the source of truth for every AWS resource. Full application and
# AgentCore deployments therefore go through scripts/cdk-deploy.sh. The `api`
# and `frontend` commands retain a short workshop edit/deploy/test loop by
# updating code in CDK-owned resources; the next CDK deployment converges those
# assets from the same checkout.
set -euo pipefail

PROJECT="housing-ecosystem"
APP_STACK="${PROJECT}-app"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CDK_DIR="$REPO_ROOT/cdk"
BACKEND_DIR="$REPO_ROOT/backend"
FRONTEND_DIR="$REPO_ROOT/frontend"
BUILD_DIR="$REPO_ROOT/.build"
ENV_CONFIG="$REPO_ROOT/environments.json"
ENV="${ENV:-workshop}"
COMMAND="${1:-help}"

PACKAGE_TEMP_DIR=""
cleanup() {
  if [ -n "$PACKAGE_TEMP_DIR" ]; then
    rm -rf -- "$PACKAGE_TEMP_DIR"
  fi
}
trap cleanup EXIT

usage() {
  cat <<'EOF'
Usage: ./scripts/deploy.sh {infra|api|agentcore|guardrail|frontend|all|setup|seed|generate|status|outputs|destroy}

  infra     Deploy the complete CDK application stack
  api       Fast-update the three CDK-owned workshop Lambdas
  agentcore Deploy the direct-code AgentCore Runtime through CDK
  guardrail Publish guardrails/policy.json and attach its version to the API
  frontend  Fast-build the UI and sync it using CDK stack outputs
  all       Deploy the complete CDK application stack
  setup     Deploy the stack, including its setup custom resource
  seed      Re-seed all data (or: seed <persona_id>)
  generate  Generate a new persona interactively
  status    Show the CDK application stack status
  outputs   Show the deployed CDK application stack outputs
  destroy   Destroy the CDK application stack

Environment:
  ENV              environments.json entry (default: workshop)
  AWS_REGION       target region override
  AWS_DEFAULT_REGION
  CDK_DOCKER       Docker-compatible CDK asset builder; Finch is supported
  PYTHON_BIN       Python 3.10+ executable override for packaging and data tools
EOF
}

require() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "ERROR: '$1' is required. $2" >&2
    exit 1
  }
}

# Help must work on a fresh shell before AWS, jq, Node, or Docker is installed.
case "$COMMAND" in
  help|-h|--help)
    usage
    exit 0
    ;;
esac

require aws "Install AWS CLI v2 before deploying."
require jq "Install jq to read $ENV_CONFIG."
[ -f "$ENV_CONFIG" ] || {
  echo "ERROR: environment registry not found at $ENV_CONFIG" >&2
  exit 1
}

ENV_JSON="$(jq -e --arg environment "$ENV" '.[$environment] // empty' "$ENV_CONFIG" 2>/dev/null || true)"
[ -n "$ENV_JSON" ] || {
  echo "ERROR: environment '$ENV' is not defined in $ENV_CONFIG" >&2
  exit 1
}

MODE="$(jq -r '.mode // "workshop"' <<<"$ENV_JSON")"
CONFIG_REGION="$(jq -r '.region // "auto"' <<<"$ENV_JSON")"
CONFIG_ACCOUNT="$(jq -r '.account // "auto"' <<<"$ENV_JSON")"
MODEL_ID="$(jq -r '.model // empty' <<<"$ENV_JSON")"

if [ "$CONFIG_REGION" = "auto" ]; then
  CONFIGURED_REGION="$(aws configure get region 2>/dev/null || true)"
  REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-${CONFIGURED_REGION:-us-east-1}}}"
else
  REGION="$CONFIG_REGION"
  if [ -n "${AWS_REGION:-}" ] && [ "$AWS_REGION" != "$REGION" ]; then
    echo "ERROR: AWS_REGION=$AWS_REGION conflicts with ENV=$ENV region $REGION" >&2
    exit 1
  fi
  if [ -n "${AWS_DEFAULT_REGION:-}" ] && [ "$AWS_DEFAULT_REGION" != "$REGION" ]; then
    echo "ERROR: AWS_DEFAULT_REGION=$AWS_DEFAULT_REGION conflicts with ENV=$ENV region $REGION" >&2
    exit 1
  fi
fi

CALLER_ACCOUNT="$(aws sts get-caller-identity \
  --region "$REGION" \
  --query Account \
  --output text)" || {
  echo "ERROR: unable to resolve the active AWS account." >&2
  echo "       Refresh the workshop credentials and retry." >&2
  exit 1
}

if [ "$CONFIG_ACCOUNT" = "auto" ]; then
  ACCOUNT_ID="$CALLER_ACCOUNT"
elif [ "$CALLER_ACCOUNT" = "$CONFIG_ACCOUNT" ]; then
  ACCOUNT_ID="$CONFIG_ACCOUNT"
else
  echo "ERROR: credentials are for account $CALLER_ACCOUNT," >&2
  echo "       but ENV=$ENV targets account $CONFIG_ACCOUNT." >&2
  exit 1
fi

export AWS_REGION="$REGION"
export AWS_DEFAULT_REGION="$REGION"
export CDK_DEFAULT_ACCOUNT="$ACCOUNT_ID"
export CDK_DEFAULT_REGION="$REGION"

echo "=== Housing Ecosystem Deployment ==="
echo "Command: $COMMAND | Env: $ENV | Mode: $MODE"
echo "Account: $ACCOUNT_ID | Region: $REGION | Stack: $APP_STACK"
echo

stack_exists() {
  aws cloudformation describe-stacks \
    --region "$REGION" \
    --stack-name "$APP_STACK" \
    --query 'Stacks[0].StackId' \
    --output text >/dev/null 2>&1
}

require_stack() {
  stack_exists || {
    echo "ERROR: CDK stack '$APP_STACK' is not deployed in $ACCOUNT_ID/$REGION." >&2
    echo "       Run ./scripts/deploy.sh all first." >&2
    exit 1
  }
}

stack_output() {
  local key="$1"
  aws cloudformation describe-stacks \
    --region "$REGION" \
    --stack-name "$APP_STACK" \
    --query "Stacks[0].Outputs[?OutputKey==\`$key\`].OutputValue | [0]" \
    --output text
}

deploy_cdk_app() {
  require node "Install Node.js 20 or newer."
  require npm "npm is installed with Node.js."

  echo "--- Deploying $APP_STACK through CDK ---"
  echo "AgentCore source: backend/agentcore/agent.py (direct Python code asset)"
  if [ -d "$CDK_DIR/node_modules" ]; then
    CDK_MODEL="$MODEL_ID" SKIP_INSTALL=1 "$SCRIPT_DIR/cdk-deploy.sh" app
  else
    CDK_MODEL="$MODEL_ID" "$SCRIPT_DIR/cdk-deploy.sh" app
  fi
}

requirements_hash() {
  local requirements_file="$1"
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$requirements_file" | awk '{print $1}'
  else
    sha256sum "$requirements_file" | awk '{print $1}'
  fi
}

WORKSHOP_PYTHON=""
resolve_python() {
  local candidate resolved
  local candidates=()

  if [ -n "${PYTHON_BIN:-}" ]; then
    candidates+=("$PYTHON_BIN")
  else
    candidates+=(python3.13 python3.12 python3.11 python3.10 python3)
  fi

  for candidate in "${candidates[@]}"; do
    resolved="$(command -v "$candidate" 2>/dev/null || true)"
    [ -n "$resolved" ] || continue
    if "$resolved" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
      WORKSHOP_PYTHON="$resolved"
      return 0
    fi
  done

  echo "ERROR: Python 3.10 or newer is required." >&2
  echo "       Set PYTHON_BIN to a compatible Python executable." >&2
  exit 1
}

prepare_lambda_package() {
  local source_dir="$1"
  local package_dir="$2"
  local requirements_file="$source_dir/requirements.txt"

  cp -R "$source_dir"/. "$package_dir"/
  rm -rf \
    "$package_dir/.pytest_cache" \
    "$package_dir/.venv" \
    "$package_dir/node_modules" \
    "$package_dir/vendor"
  find "$package_dir" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
  find "$package_dir" -name '*.pyc' -delete 2>/dev/null || true

  if [ -f "$requirements_file" ]; then
    local dependency_hash dependency_cache dependency_staging
    dependency_hash="$(requirements_hash "$requirements_file")"
    dependency_cache="$BUILD_DIR/vendor-arm64-py312-${dependency_hash}"

    if [ ! -f "$dependency_cache/.complete" ]; then
      echo "  Vendoring Lambda dependencies (cached after the first run)..."
      dependency_staging="${dependency_cache}.tmp.$$"
      rm -rf "$dependency_cache" "$dependency_staging"
      mkdir -p "$dependency_staging"
      if ! "$WORKSHOP_PYTHON" -m pip install \
        -r "$requirements_file" \
        --target "$dependency_staging" \
        --platform manylinux2014_aarch64 \
        --python-version 3.12 \
        --implementation cp \
        --only-binary=:all: \
        --upgrade \
        --quiet; then
        rm -rf "$dependency_staging"
        echo "ERROR: could not resolve ARM64/Python 3.12 Lambda dependencies." >&2
        return 1
      fi
      find "$dependency_staging" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
      touch "$dependency_staging/.complete"
      mv "$dependency_staging" "$dependency_cache"
    fi

    mkdir -p "$package_dir/vendor"
    cp -R "$dependency_cache"/. "$package_dir/vendor"/
    rm -f "$package_dir/vendor/.complete"
  fi
}

deploy_lambda() {
  local function_name="$1"
  local source_dir="$2"
  local package_dir zip_file

  resolve_python
  require zip "Install zip before updating workshop Lambdas."

  package_dir="$(mktemp -d)"
  PACKAGE_TEMP_DIR="$package_dir"
  zip_file="$BUILD_DIR/${function_name}.zip"

  echo "--- Updating $function_name ---"
  mkdir -p "$BUILD_DIR"
  prepare_lambda_package "$source_dir" "$package_dir"
  rm -f "$zip_file"
  (
    cd "$package_dir"
    zip -rq "$zip_file" .
  )

  aws lambda update-function-code \
    --region "$REGION" \
    --function-name "$function_name" \
    --zip-file "fileb://$zip_file" \
    --no-cli-pager >/dev/null
  aws lambda wait function-updated-v2 \
    --region "$REGION" \
    --function-name "$function_name"
  rm -rf -- "$package_dir"
  PACKAGE_TEMP_DIR=""
  echo "✓ $function_name updated"
}

deploy_api() {
  require_stack
  # These are code-only updates to resources defined by Compute in the CDK app.
  # Roles, environment variables, routes, and resource policies remain CDK-owned.
  deploy_lambda "$PROJECT-api" "$BACKEND_DIR/api"
  deploy_lambda "$PROJECT-mcp-server" "$BACKEND_DIR/mcp_server"
  deploy_lambda "$PROJECT-partner-valtrove" "$BACKEND_DIR/partner_valtrove"
}

deploy_frontend() {
  local bucket distribution

  require npm "npm is required to build the workshop UI."
  require_stack
  bucket="$(stack_output FrontendBucket)"
  distribution="$(stack_output CloudFrontDistributionId)"
  [ -n "$bucket" ] && [ "$bucket" != "None" ] || {
    echo "ERROR: FrontendBucket is missing from the CDK stack outputs." >&2
    exit 1
  }

  echo "--- Building frontend ---"
  if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
    (cd "$FRONTEND_DIR" && npm ci --no-audit --no-fund) \
      || (cd "$FRONTEND_DIR" && npm install --no-audit --no-fund)
  fi
  (cd "$FRONTEND_DIR" && npm run build)

  echo "--- Syncing frontend to s3://$bucket ---"
  # CDK writes the real deploy-time endpoints to /config.js. Preserve it while
  # replacing the endpoint-agnostic Vite bundle.
  aws s3 sync "$BUILD_DIR/frontend/" "s3://$bucket/" \
    --region "$REGION" \
    --delete \
    --exclude config.js

  if [ -n "$distribution" ] && [ "$distribution" != "None" ]; then
    aws cloudfront create-invalidation \
      --distribution-id "$distribution" \
      --paths '/*' \
      --no-cli-pager >/dev/null
  fi
  echo "✓ frontend updated"
}

show_status() {
  require_stack
  aws cloudformation describe-stacks \
    --region "$REGION" \
    --stack-name "$APP_STACK" \
    --query 'Stacks[0].{Stack:StackName,Status:StackStatus,Updated:LastUpdatedTime}' \
    --output table

  printf 'AgentCore Runtime version: %s\n' "$(stack_output AgentRuntimeVersion)"
  printf 'Demo URL: %s\n' "$(stack_output DemoUrl)"
}

show_outputs() {
  require_stack
  # CDK outputs are materialized as CloudFormation stack outputs.
  aws cloudformation describe-stacks \
    --region "$REGION" \
    --stack-name "$APP_STACK" \
    --query 'sort_by(Stacks[0].Outputs, &OutputKey)[].{Name:OutputKey,Value:OutputValue}' \
    --output table
}

destroy_app() {
  require node "Install Node.js 20 or newer."
  require npm "npm is installed with Node.js."
  [ -d "$CDK_DIR/node_modules" ] || (cd "$CDK_DIR" && npm ci --no-audit --no-fund)
  (
    cd "$CDK_DIR"
    npx --no-install cdk destroy "$APP_STACK" --force
  )
}

case "$COMMAND" in
  infra|all|setup)
    # The application is intentionally one CDK stack, so these workshop aliases
    # all converge the complete application.
    deploy_cdk_app
    ;;
  api)
    deploy_api
    ;;
  agentcore)
    # AgentCore Runtime code, Gateway targets, Memory, and permissions are
    # connected in one stack; a CDK deployment safely reconciles them together.
    deploy_cdk_app
    ;;
  guardrail)
    "$SCRIPT_DIR/deploy-guardrail.sh"
    ;;
  frontend)
    deploy_frontend
    ;;
  status)
    show_status
    ;;
  outputs)
    show_outputs
    ;;
  destroy)
    destroy_app
    ;;
  seed)
    resolve_python
    if [ -n "${2:-}" ]; then
      "$WORKSHOP_PYTHON" "$REPO_ROOT/data/scripts/seed.py" --persona "$2"
    else
      "$WORKSHOP_PYTHON" "$REPO_ROOT/data/scripts/seed.py" --all
    fi
    ;;
  generate)
    resolve_python
    "$WORKSHOP_PYTHON" "$REPO_ROOT/data/scripts/generate_persona.py" "${@:2}"
    ;;
  *)
    echo "ERROR: unknown command '$COMMAND'." >&2
    usage >&2
    exit 1
    ;;
esac
