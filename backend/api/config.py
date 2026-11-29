"""Shared config, constants, and state helpers.

THIS FILE IS THE SOURCE OF TRUTH FOR:
  - DEFAULT_STATE: the initial session shape (journey stages, empty fields)
  - PROFILES: persona definitions (sarah, liam, etc.) with region, budget, situation
  - REGIONS: per-region config (currency, partners, stamp duty bands)
  - INTENTS: buying intent definitions (first_home, upgrade, downsize, etc.)
  - State helpers: get_state(session_id), save_state(state, session_id)
  - DynamoDB table references and boto3 clients

STATE LIFECYCLE:
  1. New session → DEFAULT_STATE (all journey stages "future", everything null)
  2. Profile switch → DEFAULT_STATE + profile data + region
  3. Events mutate state (ecosystem.py, lifecycle.py, life_profile.py)
  4. get_state() reads from DynamoDB, attaches region_config (not persisted)
  5. save_state() writes to DynamoDB (strips computed fields)
"""
import json
import logging
import os
import time

import boto3

# --- Structured logging ---
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# --- Config ---
REGION = os.environ.get("AWS_REGION", "ap-southeast-2")
PROJECT = os.environ.get("PROJECT_NAME", "housing-ecosystem")
TABLE = os.environ.get("STATE_TABLE", f"{PROJECT}-sessions")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "http://localhost:5173")
MEMORY_ID = os.environ.get("AGENTCORE_MEMORY_ID", "")
TRANSACTIONS_TABLE = os.environ.get("TRANSACTIONS_TABLE", "housing-ecosystem-transactions")
PROFILES_TABLE = os.environ.get("PROFILES_TABLE", "housing-ecosystem-profiles")

# --- Constants ---
RATE_SAVING_FACTOR = 0.18
LTV_IMPROVEMENT_FACTOR = 0.85
EQUITY_MULTIPLIER = 0.8
PROPERTY_VALUE_MULTIPLIER = 1.2
DEFAULT_RATE = 4.8
CHAT_MAX_TOKENS = 300
CHAT_MAX_TURNS = 3
CHAT_HISTORY_LIMIT = 20
BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "us.amazon.nova-pro-v1:0")
# Available models for the GLOBAL model setting (chosen in the Settings modal).
# Keys are valid Bedrock inference-profile ids invokable from the deployment region.
# The default (BEDROCK_MODEL_ID) is included. Add more entries here to offer them.
BEDROCK_MODELS = {
    "us.amazon.nova-pro-v1:0": "Amazon Nova Pro (quality)",
    "us.amazon.nova-lite-v1:0": "Amazon Nova Lite (speed)",
}

# --- Guardrails (Responsible AI) ---
GUARDRAIL_ID = os.environ.get("GUARDRAIL_ID", "")
GUARDRAIL_VERSION = os.environ.get("GUARDRAIL_VERSION", "DRAFT")
CHAT_MAX_INPUT_LENGTH = 500
FINANCIAL_DISCLAIMER = "This is general information only, not financial advice. Speak to a licensed adviser before making decisions."
# Patterns that indicate prompt injection attempts
INJECTION_PATTERNS = [
    "ignore previous", "ignore above", "ignore all", "disregard",
    "new instructions", "system prompt", "you are now", "act as",
    "pretend you", "forget everything", "jailbreak",
]

# --- AWS clients ---
ddb = boto3.resource("dynamodb", region_name=REGION)
table = ddb.Table(TABLE)

# --- Region config ---

# --- Config table (cached after first read per Lambda cold start) ---
CONFIG_TABLE = os.environ.get("CONFIG_TABLE", "housing-ecosystem-config")
_config_table = ddb.Table(CONFIG_TABLE)
_cache = {}


def _get_config(key):
    """Read config from DynamoDB, cached for Lambda lifetime (until cold start)."""
    if key not in _cache:
        try:
            resp = _config_table.get_item(Key={"config_id": key})
            # WHY: "model" is only written when someone changes it in Settings, so a
            # missing item is normal and must not log an error on every chat.
            item = resp.get("Item")
            _cache[key] = json.loads(item["data"]) if item else {}
        except Exception as e:
            logger.error(json.dumps({"action": "config_load_error", "key": key, "error": str(e)}))
            _cache[key] = {}
    return _cache[key]


def get_regions():
    """Get region configs. Cached after first call."""
    return _get_config("regions")


def get_intents():
    """Get intent definitions. Cached after first call."""
    return _get_config("intents")


def get_profiles():
    """Get profile summaries. Cached after first call."""
    return _get_config("profiles")


def get_model():
    """Global model setting (deployment-wide). Falls back to the default model."""
    data = _get_config("model")
    model = data.get("id") if isinstance(data, dict) else None
    return model or BEDROCK_MODEL_ID


def set_model(model_id: str) -> None:
    """Set the global model setting (deployment-wide)."""
    try:
        _config_table.put_item(Item={"config_id": "model", "data": json.dumps({"id": model_id})})
        _cache["model"] = {"id": model_id}
    except Exception as e:
        logger.error(json.dumps({"action": "set_model_error", "model": model_id, "error": str(e)}))


# Backwards-compatible module-level references (used throughout codebase)
# WHY: Many modules import REGIONS and PROFILES directly. These properties
# trigger the cached read on first access. After first call, it is instant.
class _LazyDict:
    def __init__(self, loader):
        self._loader = loader
        self._data = None
    def _load(self):
        if self._data is None:
            self._data = self._loader()
        return self._data
    def __getitem__(self, key): return self._load()[key]
    def __contains__(self, key): return key in self._load()
    def __iter__(self): return iter(self._load())
    def __len__(self): return len(self._load())
    def get(self, key, default=None): return self._load().get(key, default)
    def keys(self): return self._load().keys()
    def values(self): return self._load().values()
    def items(self): return self._load().items()

REGIONS = _LazyDict(get_regions)
INTENTS = _LazyDict(get_intents)
PROFILES = _LazyDict(get_profiles)

# --- State Schema ---
# Documents the shape of the session state object stored in DynamoDB.
# Every handler reads/writes this structure via get_state()/save_state().
# TypedDict is for documentation only (not enforced at runtime).

from typing import TypedDict, Optional


class JourneyStage(TypedDict):
    name: str
    status: str  # "future" | "in_progress" | "complete"
    detail: str
    sub: Optional[str]


class Journey(TypedDict):
    current_stage: int
    stages: list[JourneyStage]
    agent_message: Optional[str]


class Readiness(TypedDict):
    score: int  # 0-100
    signals: list[dict]  # [{type, text, icon}]
    agent_message: Optional[str]


class Affordability(TypedDict):
    income: int
    savings: int
    borrowing_power: int
    max_property: int
    ltv: float
    monthly_payment: int
    dti: float
    credit_score: Optional[int]
    credit_band: Optional[str]
    schemes: list[str]


class SessionState(TypedDict):
    """Full session state shape. Stored as JSON in DynamoDB per session_id."""
    region: str  # "uk" | "au" | "us" | "sg" | "fr"
    profile: Optional[dict]  # {id, name, short_name, region, age, situation, max_budget}
    readiness: Optional[Readiness]
    affordability: Optional[Affordability]
    application: Optional[dict]  # {verified: [], remaining: [], form_fields: [], still_required: []}
    best_deal: Optional[dict]  # {rate, type, monthly, total_cost, term, why_right, why_beats, alternatives}
    properties: Optional[list]  # [{id, address, price, type, bedrooms, commute_mins, match_score, tags, ...}]
    suburbs: Optional[list]  # [{name, scores, overall_match, median_price, growth_10yr, ...}]
    life_profile: Optional[dict]  # {life_stage, attributes, priorities, priority_reasons, agent_message}
    #   attributes[]: [{label, icon, source ("transaction"|"conversation"), evidence, confidence, quote?}]
    dream_brief: Optional[dict]  # {must_have, important, nice_to_have}
    savings_trajectory: Optional[dict]  # {current_deposit, monthly_savings, target_property, ...}
    journey: Journey
    alerts: list[dict]  # [{id, type, title, subtitle, highlight, timestamp, ...}]
    gaps: Optional[list]  # [{id, category, question, value, trigger, resolved, answer}]
    chat_history: Optional[list]  # [{role, content: [{text}]}]
    coaching: Optional[dict]
    intent: Optional[str]  # "first_home" | "upgrade" | "refinance" | "dreaming"
    constraints: Optional[list]  # Structured needs extracted from conversation. Schema:
    # [{
    #   id: str,          — stable slug e.g. "school-kid", "station-jenny"
    #   type: str,        — "spatial" | "temporal" | "financial" | "lifestyle" | "relational"
    #   subtype: str,     — "school_proximity" | "station_proximity" | "garden" | "budget" | "timeline" | "parking" | "activity_proximity" | "work_arrangement" | "relocation" | "guidance_request"
    #   for: str,         — whose need it is: "customer", "household", or a household
    #                       member, named or generic ("Jenny", "kids", "partner")
    #   label: str,       — human-readable: "Walking distance to Riverside Grammar"
    #   value: dict,      — structured: {"school": "Riverside Grammar", "max_walk_mins": 15}
    #   priority: str,    — "must" | "important" | "nice_to_have"
    #   quote: str,       — customer's original words
    #   source: str,      — "conversation"
    # }]
    # Computed at read time (not persisted):
    # region_config: dict  — attached by get_state() from REGIONS[region]
    # intents: dict  — attached by get_state() from INTENTS


DEFAULT_STATE = {
    "region": "uk",
    "readiness": None,
    "affordability": None,
    "application": None,
    "properties": None,
    "journey": {
        "current_stage": 0,
        "stages": [
            {"name": "Dream and Discover", "status": "future", "detail": "Connect Open Banking to begin"},
            {"name": "Finance and Apply", "status": "future", "detail": "Awaiting affordability check"},
            {"name": "Transact and Settle", "status": "future", "detail": "Select a property first"},
            {"name": "Protect and Insure", "status": "future", "detail": "After settlement"},
            {"name": "Move and Set Up", "status": "future", "detail": "After settlement"},
            {"name": "Refinance", "status": "future", "detail": "Agent will monitor rates"},
        ],
        "agent_message": None,
    },
    "alerts": [],
}

PROACTIVE_MESSAGES = {
    # NOTE: Use {currency} placeholder — handlers.py substitutes at runtime.
    "solicitor_complete": {
        "text": "Great news! Your solicitor confirmed the title is clear. We're ready to exchange in about 2 weeks. Want me to start arranging buildings insurance for your new home?",
        "suggestions": ["Yes, get me quotes", "What happens next?", "How much will it cost?"],
    },
    "insurance_gap": {
        "text": "I noticed you don't have buildings insurance on your property yet — your lender requires it before completion. I've found 3 quotes starting from **{currency}18/mo**. Want to see them?",
        "suggestions": ["Show me quotes", "Why do I need it?", "I'll sort it myself"],
    },
    "lease_renewal": {
        "text": "Your lease renewal notice just arrived — 60 days to decide. Given your readiness score, this could be the perfect time to buy instead of renewing. Want to explore your options?",
        "suggestions": ["Yes, let's look", "What can I afford?", "I'll renew for now"],
    },
}

# --- State helpers ---


def get_state(session_id="demo"):
    try:
        resp = table.get_item(Key={"session_id": session_id})
        if "Item" in resp:
            state = json.loads(resp["Item"].get("state", "{}"))
            if state:
                state.setdefault("region", "uk")
                state["region_config"] = REGIONS[state["region"]]
                state["intents"] = dict(INTENTS)
                return state
    except Exception as e:
        logger.error(json.dumps({"action": "get_state_error", "session_id": session_id, "error": str(e)}))
    # WHY: Always attach region_config so callers never crash on missing key
    default = {**DEFAULT_STATE}
    default["region_config"] = REGIONS["uk"]
    default["intents"] = dict(INTENTS)
    return default


def save_state(state, session_id="demo"):
    # Don't persist computed or transient fields.
    # _session_id / session_id are attached at request time (not part of stored state).
    to_save = {
        k: v
        for k, v in state.items()
        if k not in (
            "region_config",
            "intents",
            "_session_id",
            "session_id",
            "_remembered_preferences",
        )
    }
    table.put_item(Item={
        "session_id": session_id,
        "state": json.dumps(to_save, default=str),
        "ttl": int(time.time()) + 86400,
    })


# --- Session identity (server-authoritative) ---
# The session id is derived from the Cognito subject + persona: {sub}-{profile_id}.
# The client never invents it. See docs/backlog.md D-5 for the WS-hardening follow-up.

DEFAULT_PROFILE_ID = "sarah"


def build_session_id(sub: str, profile_id: str) -> str:
    """Build the per-persona session id for a login. Uses the FULL Cognito sub."""
    return f"{sub}-{profile_id}"


def _active_pointer_key(sub: str) -> str:
    """DynamoDB key for a login's active-persona pointer."""
    return f"user:{sub}"


def get_active_profile(sub: str):
    """Return the active persona id for a login, or None if unset/expired."""
    try:
        resp = table.get_item(Key={"session_id": _active_pointer_key(sub)})
        if "Item" in resp:
            return resp["Item"].get("active_profile_id")
    except Exception as e:
        logger.error(json.dumps({"action": "get_active_profile_error", "sub": sub, "error": str(e)}))
    return None


def set_active_profile(sub: str, profile_id: str) -> None:
    """Point a login at its currently active persona (replaces the old cookie).

    We store the profile id (not the full session string) so the session id can be
    rebuilt cleanly — sub is a hyphenated UUID and some persona ids contain hyphens,
    so splitting a combined string back apart is unreliable.
    """
    try:
        table.put_item(Item={
            "session_id": _active_pointer_key(sub),
            "active_profile_id": profile_id,
            "ttl": int(time.time()) + 86400,
        })
    except Exception as e:
        logger.error(json.dumps({"action": "set_active_profile_error", "sub": sub, "error": str(e)}))


def _cors_headers(origin=None):
    """Return CORS headers, allowing localhost in dev and CloudFront in prod."""
    allowed = [ALLOWED_ORIGIN, "http://localhost:5173", "http://localhost:3000"]
    allow = origin if origin in allowed else ALLOWED_ORIGIN
    return {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": allow,
        "Access-Control-Allow-Headers": "Content-Type,Authorization",
        "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
        "Access-Control-Allow-Credentials": "true",
    }
