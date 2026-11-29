/**
 * config.js — Environment configuration
 *
 * Resolution order (first non-empty wins):
 *   1. RUNTIME config — window.__APP_CONFIG__, set by /config.js which the CDK
 *      writes to S3 at DEPLOY time from the real stack outputs. This is the
 *      source of truth in a deployed environment: build-time VITE_* baking
 *      cannot know deploy-time resource values (API URL, Cognito ids), so the
 *      values are injected at runtime instead.
 *   2. BUILD-time Vite env vars (.env.local) — for local dev / self-hosted builds.
 *   3. Empty string — no hardcoded fallbacks (see below).
 *
 * Every value is account- and region-specific, so nothing here may be hardcoded:
 * this app is deployed into whichever account and region the participant is given.
 *
 *   apiUrl              — CloudFront distribution URL (fronts API Gateway)
 *   wsUrl               — WebSocket API Gateway endpoint (for streaming chat)
 *   cognito.region      — AWS region for Cognito
 *   cognito.userPoolId  — Cognito User Pool ID
 *   cognito.userPoolClientId — Cognito App Client ID
 */
const rt = (typeof window !== 'undefined' && window.__APP_CONFIG__) || {};

const config = {
  apiUrl: rt.apiUrl || import.meta.env.VITE_API_URL || '',
  wsUrl: rt.wsUrl || import.meta.env.VITE_WS_URL || '',
  cognito: {
    region: rt.region || import.meta.env.VITE_COGNITO_REGION || '',
    userPoolId: rt.userPoolId || import.meta.env.VITE_COGNITO_USER_POOL_ID || '',
    userPoolClientId: rt.userPoolClientId || import.meta.env.VITE_COGNITO_CLIENT_ID || '',
  },
};

export default config;
