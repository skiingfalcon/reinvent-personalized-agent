"""AgentCore Memory helpers — write and recall personalisation memories.

WHY THIS EXISTS:
  The chat agent (on AgentCore Runtime) needs context from events that happened
  outside the conversation (OB connected, life profile built, priorities changed).
  This module writes structured text to AgentCore Memory so the agent can recall it.

  Also used for multi-visit persistence — memories survive session resets
  and allow "Last time you were looking at 3-beds in Keynsham" narratives.

FUNCTIONS:
  write_memory(state, text)      — write a text record to AgentCore Memory
  recall_memories(state, max=5)  — retrieve recent memories for system prompt injection

NAMESPACES:
  Existing workshop activity records use the backend session key returned by
  get_namespace(). Module 4 preference records use the homePreferences
  strategy namespace and an explicit AgentCore actor ID.

NOTE: This lives in the API Lambda, NOT the agent Runtime. The API retrieves
  preference records and adds them to the orchestrator context before invoking
  the Runtime. This module also handles writes from events and chat processing.
"""

import json
import uuid
from datetime import datetime, timezone
from functools import lru_cache

import boto3

from config import REGION, MEMORY_ID, logger

_client = None
_control_client = None
WORKSHOP_ACTOR_ID = "shared-workshop-user"
PREFERENCE_STRATEGY_NAME = "homePreferences"
PREFERENCE_NAMESPACE = (
    "/strategies/{memory_strategy_id}/actors/{actor_id}/preferences"
)


def _get_client():
    """Lazy-init the AgentCore client (avoids cold start cost if unused)."""
    global _client
    if not _client:
        _client = boto3.client("bedrock-agentcore", region_name=REGION)
    return _client


def _get_control_client():
    """Lazy-init the AgentCore control-plane client."""
    global _control_client
    if not _control_client:
        _control_client = boto3.client(
            "bedrock-agentcore-control",
            region_name=REGION,
        )
    return _control_client


@lru_cache(maxsize=1)
def _get_preference_strategy_id() -> str:
    """Resolve homePreferences once per Lambda execution environment."""
    response = _get_control_client().get_memory(
        memoryId=MEMORY_ID,
        view="full",
    )
    strategies = response["memory"].get("strategies", [])
    for strategy in strategies:
        if strategy.get("name") == PREFERENCE_STRATEGY_NAME:
            return strategy["strategyId"]
    raise RuntimeError(
        f"Memory strategy {PREFERENCE_STRATEGY_NAME!r} was not found"
    )


def get_namespace(state: dict) -> str:
    """Build the legacy activity-record namespace from the backend session key.

    Preference records added in Module 4 use read_profile()/write_profile_fact()
    and the strategy's actor namespace instead.

    The request layer attaches the session id as state["_session_id"]; if absent
    (e.g. offline call), fall back to the profile id so writes/reads still align.
    """
    session_id = state.get("_session_id") or state.get("session_id")
    if session_id:
        return session_id
    profile_id = state.get("profile", {}).get("id", "anonymous")
    return profile_id


def write_memory(state: dict, content: str) -> None:
    """Write a memory record for the current profile."""
    try:
        client = _get_client()
        namespace = get_namespace(state)
        # WHY: batch_create_memory_records is the only direct-write API (there is no
        # create_memory_record). It reports a rejected record in failedRecords rather
        # than raising, so that list has to be checked. memoryStrategyId is omitted
        # because these activity records are written directly, not extracted by a strategy.
        resp = client.batch_create_memory_records(
            memoryId=MEMORY_ID,
            records=[
                {
                    "requestIdentifier": uuid.uuid4().hex,
                    "namespaces": [namespace],
                    "content": {"text": content},
                    "timestamp": datetime.now(timezone.utc),
                }
            ],
        )
        if resp.get("failedRecords"):
            raise RuntimeError(json.dumps(resp["failedRecords"], default=str))
        logger.info(json.dumps({"action": "memory_write", "namespace": namespace, "content": content[:80]}))
    except Exception as e:
        logger.warning(json.dumps({"action": "memory_write_error", "error": str(e)}))


def recall_memories(state: dict, max_results: int = 5) -> list[str]:
    """Recall recent memories for the current profile. Returns list of strings."""
    try:
        client = _get_client()
        namespace = get_namespace(state)
        resp = client.list_memory_records(
            memoryId=MEMORY_ID,
            namespace=namespace,
            maxResults=max_results,
        )
        # WHY: the response key is memoryRecordSummaries. A new record lists after ~10s.
        records = resp.get("memoryRecordSummaries", [])
        return [r.get("content", {}).get("text", "") for r in records if r.get("content", {}).get("text")]
    except Exception as e:
        logger.warning(json.dumps({"action": "memory_recall_error", "error": str(e)}))
        return []


def clear_memories(state: dict) -> None:
    """Delete all memory records for the current profile."""
    try:
        client = _get_client()
        namespace = get_namespace(state)
        resp = client.list_memory_records(memoryId=MEMORY_ID, namespace=namespace, maxResults=100)
        record_ids = [r["memoryRecordId"] for r in resp.get("memoryRecordSummaries", [])]
        if record_ids:
            client.batch_delete_memory_records(
                memoryId=MEMORY_ID, records=[{"memoryRecordId": rid} for rid in record_ids]
            )
            logger.info(json.dumps({"action": "memory_clear", "namespace": namespace, "count": len(record_ids)}))
    except Exception as e:
        logger.warning(json.dumps({"action": "memory_clear_error", "error": str(e)}))


def write_constraints_memory(state: dict) -> None:
    """Write a structured summary of constraints to AgentCore Memory for cross-session recall."""
    constraints = state.get("constraints", [])
    if not constraints:
        return
    lines = []
    for c in constraints:
        who = f" (for {c['for']})" if c.get("for") and c["for"] != "household" else ""
        lines.append(f"- [{c.get('priority', 'important')}] {c.get('label', '')}{who}")
    summary = f"Constraints extracted from conversation ({len(constraints)} total):\n" + "\n".join(lines)
    write_memory(state, summary)


def _preference_texts(records: list) -> list[str]:
    """Turn retrieved memory records into distinct preference statements.

    The User preferences strategy stores each record as JSON with a "preference" field; older or
    hand-written records are plain text. Both come back as one readable sentence each.
    """
    preferences = []
    for record in records:
        text = record.get("content", {}).get("text", "")
        if not text:
            continue
        try:
            extracted = json.loads(text)
            if isinstance(extracted, dict):
                text = extracted.get("preference") or extracted.get("context") or text
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
        if text not in preferences:
            preferences.append(text)
    return preferences


# ---------------------------------------------------------------------------
# WORKSHOP: Module 4 - per-customer isolation
#
# Today memory is scoped by get_namespace(state), which is derived from client-supplied
# session state. That is not an isolation boundary - anything the client controls, the client
# can change. Module 4 replaces it with an actor identity derived server-side from the token.
# ---------------------------------------------------------------------------


# TODO Module 4.6 (ACTOR): replace this function's body with a customer-specific actor.
def derive_actor_id(session_id: str) -> str:
    """Return the AgentCore Memory actor for the customer behind this backend session.

    Module 4.6. Every customer currently shares one actor. Make tests/test_memory_isolation.py pass.
    """
    return WORKSHOP_ACTOR_ID


# TODO Module 4.2 (WRITE): implement preference event writing here.
def write_profile_fact(
    actor_id: str,
    session_id: str,
    fact: dict,
) -> None:
    """Send one selected customer fact to AgentCore Memory.

    Module 4.2. Make tests/test_personalization.py pass.
    """
    raise NotImplementedError("Module 4.2")


# TODO Module 4.2 (READ): implement preference retrieval here.
def read_profile(
    actor_id: str,
    query: str = "home requirements and preferences",
    max_results: int = 5,
) -> list[str]:
    """Retrieve concise preference statements extracted for one actor.

    Module 4.2. Make tests/test_personalization.py pass.
    """
    raise NotImplementedError("Module 4.2")
