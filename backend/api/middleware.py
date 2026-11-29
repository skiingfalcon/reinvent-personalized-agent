"""Middleware: session extraction, request timing, audit logging, guardrails."""
import time
import json

import boto3

from config import REGION, GUARDRAIL_ID, GUARDRAIL_VERSION, logger


def extract_session(body, event):
    """Extract session_id from body, or from JWT claims (future), or default."""
    return body.get("session_id", "demo")


def timed(handler_fn, body, session_id, method, path, request_id):
    """Execute handler with timing and audit logging for mutations."""
    start = time.time()
    result = handler_fn(body, session_id)
    duration_ms = int((time.time() - start) * 1000)

    log_entry = {"action": "response", "method": method, "path": path, "duration_ms": duration_ms, "request_id": request_id}
    if method == "POST":
        log_entry["action"] = "mutation"
    logger.info(json.dumps(log_entry))

    return result


# --- Guardrail Middleware ---

_bedrock_runtime = None


def _get_bedrock_runtime():
    """Lazy-init bedrock-runtime client."""
    global _bedrock_runtime
    if not _bedrock_runtime:
        _bedrock_runtime = boto3.client("bedrock-runtime", region_name=REGION)
    return _bedrock_runtime


def check_guardrail(text: str, source: str) -> str | None:
    """Apply Bedrock Guardrail. Returns blocked message if intervened, None if passed.

    Args:
        text: The text to evaluate
        source: "INPUT" for user messages, "OUTPUT" for agent responses
    """
    if not GUARDRAIL_ID:
        return None
    try:
        client = _get_bedrock_runtime()
        resp = client.apply_guardrail(
            guardrailIdentifier=GUARDRAIL_ID,
            guardrailVersion=GUARDRAIL_VERSION,
            source=source,
            content=[{"text": {"text": text}}],
        )
        if resp.get("action") == "GUARDRAIL_INTERVENED":
            logger.warning(json.dumps({"action": "guardrail_blocked", "source": source, "text_snippet": text[:50]}))
            outputs = resp.get("outputs", [])
            return outputs[0]["text"] if outputs else "I'm here to help with your home journey. That's outside what I can assist with right now."
    except Exception as e:
        logger.warning(json.dumps({"action": "guardrail_error", "error": str(e)}))
    return None


def guard_output(text: str) -> str:
    """Return the model response after applying the configured output policy."""
    if not GUARDRAIL_ID or not text:
        return text
    try:
        response = _get_bedrock_runtime().apply_guardrail(
            guardrailIdentifier=GUARDRAIL_ID,
            guardrailVersion=GUARDRAIL_VERSION,
            source="OUTPUT",
            content=[{"text": {"text": text}}],
        )
        if response.get("action") == "GUARDRAIL_INTERVENED":
            logger.warning(
                json.dumps(
                    {
                        "action": "guardrail_blocked",
                        "source": "OUTPUT",
                    }
                )
            )
            outputs = response.get("outputs", [])
            if outputs and outputs[0].get("text"):
                return outputs[0]["text"]
            return (
                "I cannot provide that response, but I can still help with "
                "factual home-buying information."
            )
    except Exception as error:
        logger.warning(
            json.dumps(
                {
                    "action": "guardrail_error",
                    "source": "OUTPUT",
                    "error": str(error),
                }
            )
        )
    return text
