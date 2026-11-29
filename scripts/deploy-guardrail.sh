#!/usr/bin/env bash
#
# Publish guardrails/policy.json and point the workshop API at the new version.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
POLICY_FILE="$REPO_ROOT/guardrails/policy.json"
REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-$(aws configure get region 2>/dev/null || true)}}"
REGION="${REGION:-us-east-1}"
FUNCTION_NAME="housing-ecosystem-api"

command -v aws >/dev/null 2>&1 || {
  echo "ERROR: aws is required." >&2
  exit 1
}
command -v jq >/dev/null 2>&1 || {
  echo "ERROR: jq is required." >&2
  exit 1
}
jq -e 'has("_todo") | not' "$POLICY_FILE" >/dev/null || {
  echo "ERROR: Complete guardrails/policy.json and remove _todo before publishing." >&2
  exit 1
}

GUARDRAIL_NAME="$(jq -r '.name' "$POLICY_FILE")"
GUARDRAIL_ID="$(aws bedrock list-guardrails \
  --region "$REGION" \
  --query "guardrails[?name=='${GUARDRAIL_NAME}'].id | [0]" \
  --output text \
  --no-cli-pager)"

if [ -z "$GUARDRAIL_ID" ] || [ "$GUARDRAIL_ID" = "None" ]; then
  echo "Creating guardrail $GUARDRAIL_NAME..."
  GUARDRAIL_ID="$(aws bedrock create-guardrail \
    --region "$REGION" \
    --cli-input-json "file://$POLICY_FILE" \
    --query guardrailId \
    --output text \
    --no-cli-pager)"
else
  echo "Updating guardrail $GUARDRAIL_NAME ($GUARDRAIL_ID)..."
  aws bedrock update-guardrail \
    --region "$REGION" \
    --guardrail-identifier "$GUARDRAIL_ID" \
    --cli-input-json "file://$POLICY_FILE" \
    --no-cli-pager >/dev/null
fi

for _attempt in $(seq 1 30); do
  STATUS="$(aws bedrock get-guardrail \
    --region "$REGION" \
    --guardrail-identifier "$GUARDRAIL_ID" \
    --guardrail-version DRAFT \
    --query status \
    --output text \
    --no-cli-pager)"
  [ "$STATUS" = "READY" ] && break
  [ "$STATUS" = "FAILED" ] && {
    echo "ERROR: Guardrail update failed." >&2
    exit 1
  }
  sleep 2
done
[ "${STATUS:-}" = "READY" ] || {
  echo "ERROR: Guardrail did not become READY within 60 seconds." >&2
  exit 1
}

VERSION="$(aws bedrock create-guardrail-version \
  --region "$REGION" \
  --guardrail-identifier "$GUARDRAIL_ID" \
  --description "Workshop regulated-advice policy" \
  --query version \
  --output text \
  --no-cli-pager)"

TEMP_ENV="$(mktemp)"
trap 'rm -f "$TEMP_ENV"' EXIT
aws lambda get-function-configuration \
  --region "$REGION" \
  --function-name "$FUNCTION_NAME" \
  --query Environment.Variables \
  --output json \
  --no-cli-pager |
  jq --arg id "$GUARDRAIL_ID" --arg version "$VERSION" \
    '{Variables: (. + {GUARDRAIL_ID: $id, GUARDRAIL_VERSION: $version})}' \
    >"$TEMP_ENV"

aws lambda update-function-configuration \
  --region "$REGION" \
  --function-name "$FUNCTION_NAME" \
  --environment "file://$TEMP_ENV" \
  --no-cli-pager >/dev/null
aws lambda wait function-updated-v2 \
  --region "$REGION" \
  --function-name "$FUNCTION_NAME"

echo "Guardrail published and attached to the API."
echo "Guardrail ID: $GUARDRAIL_ID"
echo "Version: $VERSION"
