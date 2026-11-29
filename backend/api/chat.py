"""Chat handler: the conversational brain of the app.

THREE PATHS (tried in order):
  1. AgentCore Runtime — invoke the Strands agent Runtime (primary, full MCP tool discovery)
  2. Orchestrator fallback — the same personal_banker.py, run inline in this Lambda
     (_try_orchestrator), reached only if the Runtime call fails or returns empty
  3. Inline Bedrock Converse — last resort with local tool use (if AgentCore and the
     orchestrator are both down/cold)

Every message takes one of these three. There is no keyword short-circuit: "connect my accounts"
is answered by the agent, which decides for itself whether to call session___connect_open_banking.

POST-PROCESSING (runs after every message, regardless of path):
  - Append to chat_history
  - Write to AgentCore Memory (if substantive, 4+ words)
  - Resolve knowledge gaps from user's message
  - Extract preferences + re-score all suburbs (_extract_and_rescore)
  - Save state to DynamoDB

KEY FUNCTIONS:
  handle_chat()           — main entry point (HTTP path)
  handle_chat_ws()        — WebSocket streaming path (same logic, pushes status updates)
  _invoke_agentcore()     — calls Strands agent on AgentCore Runtime with context payload
  _invoke_inline()        — Bedrock Converse with tool loop (fallback)
  _extract_and_rescore()  — keyword/negation detection → priority boost → suburb re-rank
  _resolve_gaps_from_message() — matches user answers to known gaps
  _build_system_prompt()  — assembles context-rich prompt (profile, memories, gaps)
"""
import json
import os
import re
import traceback

import boto3

from config import (
    REGION, MEMORY_ID, BEDROCK_MODEL_ID,
    CHAT_MAX_TOKENS, CHAT_MAX_TURNS, CHAT_HISTORY_LIMIT,
    GUARDRAIL_ID, GUARDRAIL_VERSION,
    CHAT_MAX_INPUT_LENGTH, FINANCIAL_DISCLAIMER, INJECTION_PATTERNS,
    get_state, save_state, logger, get_model,
)
from partners import invoke_tool, partner_context
from middleware import check_guardrail
# TODO Module 5.2 (IMPORT): import guard_output from middleware here.
from memory import (
    derive_actor_id,
    get_namespace,
    read_profile,
    write_constraints_memory,
    write_memory,
    write_profile_fact,
)

# The agent lives on AgentCore Runtime, as a direct code asset assembled by code/cdk/lib/ai.ts.
# personal_banker.py runs there, not here - these two imports serve the fallback path and the
# walk-question hint. If the Runtime is unreachable, the same orchestrator runs in this Lambda
# instead, so a failed Runtime code deployment degrades the demo rather than breaking it.
from agents.personal_banker import ask as ask_banker
from agents.personal_banker import (asks_about_walking, asks_for_homes_within_budget, asks_for_valuation,
                                    is_stated_requirement)

ORCHESTRATOR_ENABLED = os.environ.get("ORCHESTRATOR_ENABLED", "1") == "1"

# Offered as a suggestion chip so the participant clicks this question rather than typing it.
# Module 2's before/after in chat is the same button pressed twice, so the wording must be
# identical on both sides of the exercise. Quoted verbatim in two other places - the opening
# chip array in frontend/src/components/ChatPopup.jsx, and the Module 2 workshop pages. A
# one-word drift between the three silently breaks that demo; tests/test_routing.py pins them.
WALK_QUESTION = "Find houses within walking distance of the school"

AGENT_RUNTIME_ARN = os.environ.get("AGENTCORE_RUNTIME_ARN", "")

# The deployed AgentCore code-runtime version, injected by CDK from the Runtime
# resource (see build_runtime_session_id for why this matters). Defaults to "2"
# so a stack deployed before this variable existed keeps the session ids it already had.
AGENT_VERSION = os.environ.get("AGENT_VERSION", "2")


def build_runtime_session_id(region: str, session_id: str) -> str:
    """The ONE place the AgentCore runtimeSessionId is built. Five call sites depend on it agreeing.

    WHY the shape: AgentCore requires runtimeSessionId >= 33 chars, hence the pad. region is in it so
    a region change gets a fresh agent conversation, and AGENT_VERSION so a code-asset deploy does
    too - AgentCore keeps one warm microVM per runtimeSessionId, and that microVM goes on serving the
    runtime version it started with until it idles out (15 minutes). Without the version here, `deploy.sh
    agentcore` appears to do nothing for up to 15 minutes, and every retry resets the idle clock.
    session_id is build_session_id(sub, profile_id) in index.py, i.e. constant for a participant, so
    nothing else in this string ever changes on a redeploy.

    WHY one function: four other places build this id - warmup_agentcore below, services/simulate.py
    and both reset handlers in workflows/lifecycle.py. They must produce the same string as the
    invoke path or they act on a session nobody is using: warmup would pre-warm an unused microVM
    (and, worse, /warmup is how the runtime rebuilds its agent), and Reset Demo would stop a
    session that does not exist, which both reset handlers swallow as a warning. Copies of the
    formula went stale exactly that way when AGENT_VERSION was introduced.
    """
    return f"v{AGENT_VERSION}-{region}-{session_id}".ljust(33, "-")


def _validate_input(prompt: str) -> tuple[str, str | None]:
    """Sanitise and validate chat input. Returns (cleaned_prompt, error_message)."""
    import re
    # Strip control characters (keep newlines and tabs)
    cleaned = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', prompt).strip()
    if not cleaned:
        return "", "Please type a message."
    if len(cleaned) > CHAT_MAX_INPUT_LENGTH:
        return "", f"Message too long (max {CHAT_MAX_INPUT_LENGTH} characters). Please shorten it."
    # Injection detection
    lower = cleaned.lower()
    if any(pattern in lower for pattern in INJECTION_PATTERNS):
        logger.warning(json.dumps({"action": "injection_blocked", "prompt_snippet": cleaned[:50]}))
        return "", "I can only help with home buying questions. Could you rephrase?"
    return cleaned, None


def _customer_facing_text(text: str) -> str:
    """Remove model planning traces while preserving the customer-facing answer."""
    import re

    cleaned = re.sub(r"<thinking>.*?</thinking>", "", text or "", flags=re.DOTALL | re.IGNORECASE).strip()
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    planning_markers = ("i should ", "i need to ", "i will ", "i'll ")
    # WHY the pronoun test: a planning phrase alone is not a leak. A consent request says "I'd need
    # to connect your accounts - here's what I'll access" TO the customer, and dropping everything up
    # to it left only "Shall I go ahead?" in the bubble. A leaked plan talks ABOUT her ("I should
    # inform her"), in the third person, and never to "you".
    about_customer = re.compile(r"\b(she|her|hers|he|him|his|they|them|their)\b")
    to_customer = re.compile(r"\b(you|your|yours)\b")

    def is_internal(sentence: str) -> bool:
        lower = sentence.lower()
        if "the user " in lower or "the customer " in lower:
            return True
        return (
            any(marker in lower for marker in planning_markers)
            and bool(about_customer.search(lower))
            and not to_customer.search(lower)
        )

    last_internal = max(
        (index for index, sentence in enumerate(sentences) if is_internal(sentence)),
        default=-1,
    )
    if 0 <= last_internal < len(sentences) - 1:
        cleaned = " ".join(sentences[last_internal + 1:]).strip()
    return cleaned


def warmup_agentcore(session_id: str = "demo") -> dict:
    """Pre-warm AgentCore by sending a warmup ping. Call on app load."""
    try:
        client = boto3.client("bedrock-agentcore", region_name=REGION)
        # Warm the SAME runtime session chat will use - hence the shared builder, not a copy of the
        # formula. Warming a different id costs a whole microVM and leaves chat's own cold, and the
        # Runtime treats this ping as "rebuild your agent" (agentcore/agent.py), so a mismatch here
        # also means the rebuild happens somewhere the participant never talks to.
        state = get_state(session_id)
        region = state.get("region", "uk")
        runtime_session_id = build_runtime_session_id(region, session_id)
        # Same canonical expression as :207 and :405 - warm the band this participant will
        # actually land in, so the first real message does not immediately force a rebuild.
        readiness = int((state.get("readiness") or {}).get("score") or 0)
        payload = json.dumps({"type": "warmup", "readiness": readiness}).encode()
        client.invoke_agent_runtime(
            agentRuntimeArn=AGENT_RUNTIME_ARN,
            runtimeSessionId=runtime_session_id,
            payload=payload,
        )
        return {"status": "warm"}
    except Exception as e:
        logger.warning(json.dumps({"action": "warmup_error", "error": str(e)}))
        return {"status": "cold", "error": str(e)}

# --- Tool definitions for inline fallback (used when DATA_SOURCE != "agentcore") ---
CHAT_TOOLS = [
    {"toolSpec": {"name": "update_session", "description": "Persist new or changed housing constraints the customer states in conversation. Call this before replying whenever they mention a school, station, timeline, garden or yard, parking, noise, space, pet, budget, or another home requirement.", "inputSchema": {"json": {"type": "object", "properties": {"constraints": {"type": "array", "description": "Only the new or changed constraints from this message.", "items": {"type": "object", "properties": {"id": {"type": "string"}, "type": {"type": "string"}, "subtype": {"type": "string"}, "for": {"type": "string"}, "label": {"type": "string"}, "value": {"type": "object"}, "priority": {"type": "string", "enum": ["must", "important", "nice_to_have"]}, "quote": {"type": "string"}, "source": {"type": "string"}}, "required": ["id", "type", "subtype", "label", "value", "priority"]}}}, "required": ["constraints"]}}}},
    {"toolSpec": {"name": "search_properties", "description": "Search available property listings by price, bedrooms, and area.", "inputSchema": {"json": {"type": "object", "properties": {"max_price": {"type": "integer"}, "min_bedrooms": {"type": "integer"}, "area": {"type": "string"}}}}}},
    {"toolSpec": {"name": "get_affordability", "description": "Get affordability data (income, savings, borrowing power, max property).", "inputSchema": {"json": {"type": "object", "properties": {}}}}},
    {"toolSpec": {"name": "get_readiness", "description": "Get readiness score and signals from transaction history.", "inputSchema": {"json": {"type": "object", "properties": {}}}}},
    {"toolSpec": {"name": "get_journey_status", "description": "Get status of all 6 housing journey stages.", "inputSchema": {"json": {"type": "object", "properties": {}}}}},
    {"toolSpec": {"name": "get_alerts", "description": "Get active alerts and notifications.", "inputSchema": {"json": {"type": "object", "properties": {}}}}},
]


def _banker_context(state: dict) -> dict:
    """The facts the orchestrator needs before it can brief a specialist.

    Property is the only specialist that takes upstream arguments - a ceiling and a
    shortlist - because it is the only one at the end of a chain. Without them the
    orchestrator has to invent them. _invoke_agentcore builds the same picture for the
    Runtime agent below; same context, two different agents.

    scored_suburbs is written sorted by overall_match, and discover_agent.SHORTLIST_SIZE is 3,
    so the top-3 slice is the shortlist Discover would itself return.
    """
    ctx = {}
    rc = state.get("region_config") or {}
    ctx["currency"] = rc.get("currency", "£")
    if state.get("affordability"):
        ctx["budget_ceiling"] = state["affordability"].get("max_property")
    if (state.get("life_profile") or {}).get("priorities"):
        ctx["priorities"] = state["life_profile"]["priorities"]
    if (state.get("life_profile") or {}).get("attributes"):
        ctx["attributes"] = [a.get("label") for a in state["life_profile"]["attributes"] if a.get("label")]
    if state.get("scored_suburbs"):
        ctx["neighborhoods"] = [s["name"] for s in state["scored_suburbs"][:3]]
    if state.get("constraints"):
        ctx["constraints"] = state["constraints"]
    if state.get("_remembered_preferences"):
        ctx["remembered_preferences"] = state["_remembered_preferences"]
    return ctx


def _preference_revision(state: dict) -> int:
    """The number of agent-approved preference updates written to this session."""
    try:
        return int(state.get("_preference_revision") or 0)
    except (TypeError, ValueError):
        return 0


def _try_orchestrator(prompt: str, session_id: str, state: dict) -> str | None:
    """Fallback: run the orchestrator in this Lambda, or return None so the caller falls through.

    The same personal_banker.py the AgentCore Runtime runs - one copy of the code,
    which happens to be importable from two places. Reached only when the Runtime is
    unavailable: an unfinished Runtime code deployment, a cold image, ORCHESTRATOR_ENABLED=0.

    None means "did not answer": switched off, or it raised. Shared by the HTTP and WebSocket
    handlers so the two transports cannot drift into answering the same question with
    different agents.
    """
    if not ORCHESTRATOR_ENABLED:
        return None
    try:
        # Canonical shape: state["readiness"]["score"] - see services/settings.py.
        readiness = int((state.get("readiness") or {}).get("score") or 0)
        # ask()'s second parameter is customer_id, not session_id - _brief() renders it into the
        # prompt as [customer:...]. Same default as _invoke_agentcore's "profile_id" at :373.
        customer_id = (state.get("profile") or {}).get("id", "sarah")
        with partner_context(session_id, customer_id):
            candidate = ask_banker(prompt, customer_id, readiness, _banker_context(state))
        if candidate and candidate.strip():
            logger.info(json.dumps({"action": "orchestrator_ok", "session_id": session_id}))
            return candidate
        logger.info(json.dumps({"action": "orchestrator_deferred", "session_id": session_id}))
    except Exception as exc:  # noqa: BLE001 - never let the orchestrator break chat
        logger.warning(json.dumps({"action": "orchestrator_fallback",
                                   "error": str(exc)[:200]}))
    return None


_REASONING_CLOSED = re.compile(r"<(thinking|reasoning)>.*?</\1>", re.IGNORECASE | re.DOTALL)
_REASONING_OPEN = re.compile(r"<(thinking|reasoning)>.*$", re.IGNORECASE | re.DOTALL)


def _strip_reasoning(text: str) -> str:
    """Drop the model's scratchpad tags so they never reach the customer.

    Nova wraps its plan in <thinking>...</thinking> and nothing downstream removed it, so the
    reasoning rendered inside the chat bubble. Applied to all three paths - orchestrator,
    Runtime and inline - because the same model sits behind each of them. An answer that is
    nothing but a scratchpad becomes empty here and picks up the follow-up below.
    """
    cleaned = _REASONING_CLOSED.sub("", text or "")
    # An unclosed opener means the block ran to the end of the answer - drop the remainder.
    cleaned = _REASONING_OPEN.sub("", cleaned)
    return cleaned.strip()


_BRIEF_ECHO = re.compile(r"\[customer:[^\]]*\]\s*")


def _strip_brief_echo(text: str) -> str:
    """Drop the brief's machine header if the model read it back out loud.

    personal_banker._brief() opens the turn with [customer:sarah] so the orchestrator knows
    which id to pass to its specialists, and each specialist wrapper puts the same head on its
    own inner turn. It is addressing, not content - but Nova sometimes begins its answer by
    restating the turn it was handed, and the bracket then renders inside the chat bubble.

    Removed on the way out rather than forbidden in a prompt, because the head has to stay on
    the turn for the tool arguments to be right. Unanchored, since the echo also arrives
    mid-answer inside a specialist summary the orchestrator is quoting.
    """
    return _BRIEF_ECHO.sub("", text or "").strip()


def _presentable(text: str) -> str:
    """The whole distance between the model's raw answer and the chat bubble.

    Both transports call exactly this, so the HTTP and WebSocket handlers cannot drift on what
    a customer is allowed to see. Order matters: tags go first, so a header inside a scratchpad
    is already gone; the header next, so a planning sentence is judged on its words alone.
    """
    return _customer_facing_text(_strip_brief_echo(_strip_reasoning(text)))


def _consent_request(state: dict) -> dict | None:
    """What the chat needs to draw Allow / Not now, when connect_open_banking is waiting on a click.

    mcp_server/index.py sets pending_consent when it refuses to connect without a grant; the
    buttons call POST /consent (services/consent.py), which clears it. Read from state written
    DURING the turn, so callers must pass a fresh read, not the copy taken before the agent ran.
    """
    if state.get("pending_consent") != "open_banking":
        return None
    partners = (state.get("region_config") or {}).get("partners") or {}
    return {"scope": "open_banking", "partner": partners.get("open_banking", "Open Banking")}


# Affirmative claims only. A bare "connected" also matched "your accounts aren't connected yet", and
# the honest reply was replaced by the same fixed sentence four turns running.
_CLAIMS_CONNECTED = re.compile(
    r"^\W*connected\b|\b(?:now|successfully|fully|are|is|been)\s+connected\b(?!\s+(?:until|once|when|after))"
    r"|\bi(?:'ve| have) connected\b|\bi'?m connecting\b|\bconnecting your (?:bank )?accounts now\b"
    r"|\bi can (?:now )?see your financ",
    re.IGNORECASE,
)
_NOT_YET_CONNECTED = (
    "Your accounts aren't connected yet, and only you can do that: click **Allow** on the card below."
    " Nothing is shared until you do."
)
_NOT_CONNECTED = (
    "Your accounts aren't connected, so nothing has been shared. Ask me what you can afford whenever you'd"
    " like to connect, and I'll show you the consent card."
)


def _no_false_connection(agent_text: str, state: dict) -> str:
    """Replace a reply that claims a connection the session does not have.

    WHY: the tool refusing (consent_required) does not stop Nova writing the prompt's success line.
    Recorded 2026-09-27: after Not now, "ok what now?" got "Connected - I can see your finances now."
    with nothing connected. Checked against state, so it cannot be argued with; pass a fresh read.
    """
    if state.get("affordability") or not _CLAIMS_CONNECTED.search(agent_text or ""):
        return agent_text
    # Recorded the same day, after Not now: "Now that you've clicked Allow, I can see your financial
    # data." No card is showing then, so the correction must not point at one.
    return _NOT_YET_CONNECTED if state.get("pending_consent") == "open_banking" else _NOT_CONNECTED


def handle_chat(body: dict, session_id: str) -> dict:
    """Route chat to AgentCore runtime or inline Converse fallback."""
    prompt = body.get("prompt", "")

    # Input validation — reject before any AI call
    prompt, validation_error = _validate_input(prompt)
    if validation_error:
        return {"result": validation_error, "suggestions": ["What can you do?", "Help me find a home"]}

    # Guardrail — check input before sending to agent
    blocked = check_guardrail(prompt, "INPUT")
    if blocked:
        return {"result": blocked, "suggestions": ["Help me find a home", "What can you do?"]}

    state = get_state(session_id)
    state["_session_id"] = session_id  # for memory namespace ({sub}-{profile_id})
    preference_revision_before = _preference_revision(state)
    profile = state.get("profile", {})
    actor_id = derive_actor_id(session_id)
    try:
        state["_remembered_preferences"] = read_profile(
            actor_id,
            prompt,
        )
    except NotImplementedError:
        # read_profile() is the Module 4.2 exercise. Until it exists, chat works without memory.
        state["_remembered_preferences"] = []

    # All messages go to the agent. No short-circuit logic.
    # AgentCore Runtime is the primary path: personal_banker.py runs in the Runtime, where it
    # holds either the whole Gateway toolset or its five specialists depending on how far
    # through Module 3 the participant is. It falls through to the same orchestrator running in
    # this Lambda, then to inline Converse, so a failed Runtime code deployment degrades the demo
    # rather than breaking it. Pre-warmed via the frontend ping on app load.
    mode = "agentcore"
    agent_text = None
    reason = None
    consent_news = _take_consent_news(state, session_id)
    try:
        agent_text = _invoke_agentcore(prompt, session_id, profile, state, consent_news)
        if not (agent_text or "").strip():
            # A non-raising Runtime call that answers with nothing is still a failure to help
            # the customer - "Agent sometimes returns empty after a tool call" below is the
            # same failure mode. It gets its own reason so it doesn't masquerade as an
            # agentcore_fallback in the logs when nothing actually raised.
            reason = "agentcore_empty"
            logger.warning(json.dumps({"action": "agentcore_empty_fallback"}))
    except Exception as e:
        error_str = str(e)
        # Classify failure for observability
        if "404" in error_str or "UnknownOperation" in error_str:
            reason = "agentcore_not_deployed"
        elif "AccessDenied" in error_str:
            reason = "agentcore_permission_denied"
        elif "RuntimeClientError" in error_str or "500" in error_str:
            reason = "agentcore_runtime_error"
        else:
            reason = "agentcore_unknown"
        logger.warning(json.dumps({"action": "agentcore_fallback", "reason": reason, "error": error_str[:200]}))

    if reason is not None:
        agent_text = _try_orchestrator(prompt, session_id, state)
        mode = "orchestrator" if agent_text is not None else "inline"
        if agent_text is None:
            try:
                agent_text = _invoke_inline(prompt, state, consent_news)
            except Exception as e2:
                logger.error(json.dumps({"action": "chat_error", "error": str(e2), "traceback": traceback.format_exc()}))
                agent_text = f"I'm having trouble connecting right now ({reason}). Please try again."
                mode = "error"

    agent_text = _presentable(agent_text)
    # TODO Module 5.2 (HTTP OUTPUT): apply guard_output(agent_text) here.

    # WHY: Agent sometimes returns empty after a tool call — generate contextual follow-up
    if not agent_text or not agent_text.strip():
        # Re-read state to see current journey position
        state = get_state(session_id)
        if not state.get("affordability"):
            agent_text = (
                "Noted. To show you what fits your budget, I'd need to connect your accounts"
                " - ask me what you can afford and I'll show you the consent card."
            )
        elif not (state.get("life_profile") or {}).get("life_stage"):
            agent_text = "Noted. Want me to read your spending patterns to understand your lifestyle better?"
        elif not state.get("suburbs"):
            agent_text = "Noted. Let me score some areas against your needs."
        else:
            agent_text = "Noted. Want me to update your results with that?"

    # Re-read state from DynamoDB — agent tool calls may have written to it
    state = get_state(session_id)
    state["_session_id"] = session_id
    agent_text = _no_false_connection(agent_text, state)

    # Append financial disclaimer only when agent makes personal financial statements
    # (affordability, borrowing, repayments) — NOT when showing property prices or listings
    if re.search(r'you (can|could) (afford|borrow)|your (budget|borrowing|income|repayment|deposit)|maximum.*borrow|serviceability', agent_text, re.IGNORECASE):
        agent_text = f"{agent_text}\n\n_⚠️ {FINANCIAL_DISCLAIMER}_"

    # Save chat history on top of fresh state
    history = state.get("chat_history", [])
    history.append({"role": "user", "content": [{"text": prompt}]})
    history.append({"role": "assistant", "content": [{"text": agent_text}]})
    state["chat_history"] = history[-CHAT_HISTORY_LIMIT:]

    # WHY: Only write memory for substantive messages (4+ words).
    # Short messages like "yes" or "ok" don't add personalisation value.
    if len(prompt.split()) >= 4:
        write_memory(state, f"User asked: \"{prompt[:100]}\" — Agent responded about {agent_text[:80]}...")
        # Persist constraints to memory for cross-session recall
        if state.get("constraints"):
            write_constraints_memory(state)
        if _preference_revision(state) > preference_revision_before:
            try:
                write_profile_fact(
                    actor_id,
                    session_id,
                    {
                        "text": prompt,
                        "source": "customer_stated",
                        "purpose": "home_personalization",
                    },
                )
            except NotImplementedError:
                pass  # write_profile_fact() is the Module 4.2 exercise

    # Resolve gaps from user's message
    from intelligence.intent_engine import resolve_gaps
    resolve_gaps(state, prompt)
    save_state(state, session_id)

    suggestions = _get_suggestions(state, agent_text)
    return {"result": agent_text, "suggestions": suggestions, "mode": mode, "consent_request": _consent_request(state)}


# Nova weighs the last user turn far more heavily than a rule buried in agent.py's 14,000-character
# system prompt, where "measure it, don't ask which school" was being ignored. Measured against the
# deployed Runtime, six fresh sessions each: the bare question measured 0/6 and asked which school
# instead; the same question with this sentence appended measured 6/6. agent.py keeps its rule - this
# reinforces it on the turn itself rather than replacing it. Only the Runtime payload is augmented;
# the chat history and memory still record the customer's own words.
#
# The last clause answers a second symptom seen in the same runs: the answer opened "I can't measure
# the exact walking times" and then called the tool five times and reported all five. The disclaimer
# is written before the tool results exist and never revised, so it contradicts the answer beneath
# it. It goes on the turn for the same reason the rest of this does - that is the location that was
# measured to work.
#
# The last sentence used to say "You have a tool that measures this, so do not tell me you cannot".
# Before Module 2 registers walkTimes that is false, and on 2026-10-05 the model invented minutes for
# five homes to honour it. It is now conditional.
#
# "Five best-matching" replaced "every candidate" after the 2026-10-05 dry run, where the Module 2
# agent measured 22 homes one Gateway call at a time and ran past the API Lambda's 60-second timeout.
_WALK_HINT = (" Each listing already names its own nearest school, so do not ask me which school -"
              " call the walk-times tool for the five best-matching candidates, no more, and report"
              " each one's listing ID, the destination name returned by the tool, minutes, and whether"
              " it is within the returned threshold. These are walks to the nearest school or station;"
              " never substitute my requested school's or station's name for the returned name. If they"
              " differ, say my requested destination has not been measured. If you have a walk-times"
              " tool, use it and do not tell me you cannot; if a Property specialist of yours has it,"
              " hand the question to that specialist instead of saying you have no tool;"
              " only if nobody has one, say plainly that you cannot measure the walk and give no minutes.")


def _augment_walk_question(prompt: str) -> str:
    """Restate the per-property measurement rule on the customer's own turn."""
    if is_stated_requirement(prompt):
        return prompt
    if not asks_about_walking(prompt):
        return prompt
    asked = prompt.rstrip()
    if not asked.endswith((".", "?", "!")):
        asked += "."
    return asked + _WALK_HINT


# Module 3's headline question asks two things at once: what can we afford, and which homes. On the
# 2026-10 dry run (Brajendra, Ajeet, Mathieu) the orchestrator answered the first half with Finance's
# product list and stopped: mortgage names where the guide promises one home that fits. Same remedy
# as the walk hint, on the turn rather than in the system prompt: both halves, homes as the answer,
# the ceiling as one sentence. "Your Property specialist, if you have one" keeps the monolith of
# Modules 1-2 honest - it holds the listings tool itself.
_HOMES_HINT = (" Answer both halves. Give the indicative budget ceiling in one sentence, then name the"
               " specific homes: hand that ceiling and my shortlisted areas to your Property specialist"
               " if you have one, otherwise use the listings yourself, and list each home with its"
               " listing ID, price and why it fits my must-haves. Homes are the answer; do not stop at"
               " mortgage products or lending figures.")


# Module 2's swap page compares two answers to "UK-001 is listed at £205,000. Is it fairly priced?" and
# the comparison only works if each answer names its provider and basis. The valuation tool returns
# value, source ("Domuval AVM" / "Valtrove AVM"), basis and confidence; on the 2026-10 dry run the
# first answer repeated the figure and dropped the rest, so the swap was invisible in chat.
_VALUATION_HINT = (" Call the valuation tool for this listing and quote, in your answer, the valuation"
                   " figure, the provider name exactly as the tool returns it, what the valuation is"
                   " based on, and its confidence level, then compare the figure with the asking price."
                   " Do not answer from the listing price alone.")


def _augment_valuation_question(prompt: str) -> str:
    """Put the source-and-basis reporting rule on a question about what a home is worth."""
    if is_stated_requirement(prompt) or asks_about_walking(prompt) or asks_for_homes_within_budget(prompt):
        return prompt
    if not asks_for_valuation(prompt):
        return prompt
    asked = prompt.rstrip()
    if not asked.endswith((".", "?", "!")):
        asked += "."
    return asked + _VALUATION_HINT


def _augment_homes_question(prompt: str) -> str:
    """Put the two-part instruction on a question that asks for homes within what they can afford."""
    if is_stated_requirement(prompt) or asks_about_walking(prompt):
        return prompt
    if not asks_for_homes_within_budget(prompt):
        return prompt
    asked = prompt.rstrip()
    if not asked.endswith((".", "?", "!")):
        asked += "."
    return asked + _HOMES_HINT


# Same placement, same reason, for the whole conversation rather than one question. SYSTEM_PROMPT
# says "home buying assistant" but never says what to do with anything else, so a weather question got
# a weather answer; and after a scripted consent block the model re-sent it verbatim every time the
# customer asked what it meant. Appended to EVERY Runtime turn (after _WALK_HINT when that applies),
# and to the fallback's turn, so the two paths behave alike. As with _WALK_HINT, only the model sees
# it: chat history and memory keep the customer's own words.
#
# Measured 2026-09-27 against the Runtime: an earlier wording opened "Answer what I actually asked
# first" and listed the in-scope topics. Nova then connected Open Banking without consent to answer
# "how much can I afford", invented a flood risk no tool had returned, and recited the list back to the
# customer. Hence no "answer first", no list, and the two explicit refusals below.
_TURN_CONTRACT = (
    " (Stay on buying and moving home: anything about a property, an area, paying for it, or the process"
    " counts. If I ask about something else, say in one sentence that you can't help with that and suggest"
    " one thing you can do for me. Only state facts a tool gave you; if you have no data on something, say"
    " so. Never take an action I have not agreed to. Don't repeat an earlier reply word for word; if I seem"
    " confused or frustrated, acknowledge it and explain in plain words.)"
)


# What the customer clicked on the consent card since the last turn, as a fact the model cannot miss.
_CONSENT_NEWS = {
    "allow": "(I have just clicked Allow on the consent card: my accounts are now connected.)",
    "decline": "(I have just clicked Not now on the consent card: nothing is connected or shared.)",
}


def _take_consent_news(state: dict, session_id: str) -> str | None:
    """Pop the consent decision services/consent.py left, so it opens exactly one turn."""
    news = state.pop("consent_news", None)
    if news:
        save_state(state, session_id)
    return news


def _runtime_turn(prompt: str, consent_news: str | None = None) -> str:
    """The customer's words as the model receives them: any consent news, the walk hint, the contract."""
    note = _CONSENT_NEWS.get(consent_news or "", "")
    turn = _augment_valuation_question(_augment_homes_question(_augment_walk_question(prompt)))
    return (note + " " if note else "") + turn + _TURN_CONTRACT


def _invoke_agentcore(prompt: str, session_id: str, profile: dict, state: dict = None, consent_news=None) -> str:
    """Invoke the Strands agent on AgentCore."""
    client = boto3.client("bedrock-agentcore", region_name=REGION)
    region = state.get("region", "uk") if state else "uk"
    runtime_session_id = build_runtime_session_id(region, session_id)
    # Logged because the 15-minute warm-microVM wall is invisible without it: if the API stack ever
    # misses its AGENT_VERSION override, this id stops moving across redeploys and the only symptom
    # is a redeploy that seems to do nothing. This log group is the one the pages already open.
    logger.info(json.dumps({"action": "invoke_agentcore", "runtime_session_id": runtime_session_id}))

    # Build context from state so agent knows region, budget, constraints
    context = {}
    if state:
        context["region"] = state.get("region", "uk")
        context["model"] = get_model()  # global deployment model setting
        rc = state.get("region_config", {})
        context["currency"] = rc.get("currency", "£")
        context["currency_code"] = rc.get("currency_code", "GBP")
        context["partners"] = rc.get("partners", {})
        if state.get("affordability"):
            context["max_budget"] = state["affordability"].get("max_property")
            context["affordability"] = state["affordability"]
        if state.get("life_profile"):
            context["life_profile_exists"] = True
            if state["life_profile"].get("priorities"):
                context["priorities"] = state["life_profile"]["priorities"]
        if state.get("constraints"):
            context["constraints"] = state["constraints"]
        if state.get("suburbs"):
            context["suburbs_loaded"] = True
        if state.get("properties"):
            context["properties_loaded"] = True

    # build_banker() gates the specialist toolset on readiness, and _brief() renders the same
    # picture onto the user turn that the Lambda fallback would. Both live in the Runtime now,
    # so both have to travel in the payload. Canonical shape: state["readiness"]["score"] -
    # see services/settings.py.
    readiness = int((state.get("readiness") or {}).get("score") or 0) if state else 0
    banker_context = _banker_context(state) if state else {}

    payload = json.dumps({
        "prompt": _runtime_turn(prompt, consent_news),
        "customer_prompt": prompt,
        "session_id": session_id,
        "profile_name": profile.get("short_name", "there"),
        "profile_id": profile.get("id", "sarah"),
        "readiness": readiness,
        "banker_context": banker_context,
        "context": context,
    }).encode()

    response = client.invoke_agent_runtime(
        agentRuntimeArn=AGENT_RUNTIME_ARN,
        runtimeSessionId=runtime_session_id,
        payload=payload,
    )

    # Parse response — Runtime deployment returns JSON in response field
    resp_body = response.get("response")
    if resp_body and hasattr(resp_body, "read"):
        result_text = resp_body.read().decode()
    elif response.get("body"):
        # Code deployment returns streaming body
        result_chunks = []
        for event in response.get("body", []):
            if "chunk" in event:
                result_chunks.append(event["chunk"]["bytes"].decode())
        result_text = "".join(result_chunks)
    else:
        result_text = ""

    # AgentCore returns JSON with "result" field
    try:
        parsed = json.loads(result_text)
        return parsed.get("result", result_text)
    except (json.JSONDecodeError, TypeError):
        return result_text


def _invoke_inline(prompt: str, state: dict, consent_news=None) -> str:
    """Fallback: run Bedrock Converse inline with tool use."""
    model_id = get_model()
    system = _build_system_prompt(state)

    # Retrieve memory context
    try:
        memory_client = boto3.client("bedrock-agentcore", region_name=REGION)
        namespace = get_namespace(state)
        # WHY: searchCriteria/searchQuery and memoryRecordSummaries are the real shapes; query= and
        # memoryRecords raised or read nothing, and the except below hid it. Checked against live Memory.
        resp = memory_client.retrieve_memory_records(
            memoryId=MEMORY_ID, namespace=namespace, searchCriteria={"searchQuery": prompt}, maxResults=3
        )
        records = resp.get("memoryRecordSummaries", [])
        if records:
            system += "\n\nRelevant context:\n" + "\n".join(r.get("content", {}).get("text", "") for r in records if r.get("content"))
    except Exception:
        pass

    messages = [m for m in state.get("chat_history", [])]
    messages.append({"role": "user", "content": [{"text": _runtime_turn(prompt, consent_news)}]})

    try:
        bedrock = boto3.client("bedrock-runtime", region_name=REGION)
        return _converse_with_tools(bedrock, system, messages, state, model_id=model_id)
    except Exception as e:
        logger.error(json.dumps({"action": "chat_error", "error": str(e), "traceback": traceback.format_exc()}))
        return "I'm having trouble connecting right now. Please try again."


def _converse_with_tools(bedrock, system, messages, state, max_turns=CHAT_MAX_TURNS, model_id=None):
    """Run converse loop with tool use."""
    model = model_id or BEDROCK_MODEL_ID
    for _ in range(max_turns):
        response = bedrock.converse(
            modelId=model, system=[{"text": system}],
            messages=messages, toolConfig={"tools": CHAT_TOOLS},
            inferenceConfig={"maxTokens": CHAT_MAX_TOKENS},
        )
        output = response["output"]["message"]
        if response["stopReason"] == "tool_use":
            tool_results = []
            for block in output["content"]:
                if "toolUse" in block:
                    result = _execute_tool(block["toolUse"]["name"], block["toolUse"]["input"], state)
                    tool_results.append({"toolResult": {"toolUseId": block["toolUse"]["toolUseId"], "content": [{"json": result}]}})
            messages.append(output)
            messages.append({"role": "user", "content": tool_results})
        else:
            for block in output["content"]:
                if "text" in block:
                    return block["text"]
            return "I'm not sure how to help with that."
    return "I'm still thinking about that. Could you rephrase?"


def _execute_tool(tool_name: str, tool_input: dict, state: dict) -> dict:
    """Execute a tool call — routes to MCP Mock Lambda via invoke_tool."""
    if tool_name == "update_session":
        session_id = state.get("_session_id")
        if not session_id:
            return {"error": "Session not ready — cannot save conversation preferences."}
        return invoke_tool(
            "update_session",
            {**tool_input, "session_id": session_id},
        )
    elif tool_name == "search_properties":
        # Join scored_properties with base data for search
        scored = state.get("scored_properties")
        properties = state.get("properties")
        if scored:
            from services.state import _join_properties
            properties = _join_properties(scored, state.get("region", "uk"))
        if properties:
            max_price = tool_input.get("max_price", 999999)
            min_beds = tool_input.get("min_bedrooms", 0)
            area = tool_input.get("area", "").lower()
            results = [p for p in properties if p["price"] <= max_price and p["bedrooms"] >= min_beds and (not area or area in p["address"].lower())]
            return {"properties": results[:10], "total": len(results)}
        else:
            return invoke_tool("search_property_listings", {"max_price": tool_input.get("max_price", 350000), "count": 5})
    elif tool_name == "get_affordability":
        return state.get("affordability") or {"error": "Open Banking not connected."}
    elif tool_name == "get_readiness":
        return state.get("readiness") or {"error": "Open Banking not connected."}
    elif tool_name == "get_journey_status":
        return state.get("journey", {})
    elif tool_name == "get_alerts":
        alerts = state.get("alerts", [])
        return {"alerts": alerts, "count": len(alerts)}
    return {"error": f"Unknown tool: {tool_name}"}


def _build_system_prompt(state: dict) -> str:
    """Delegate to intelligence.engage_engine."""
    from intelligence.engage_engine import build_system_prompt
    return build_system_prompt(state)



def _get_suggestions(state: dict, agent_text: str) -> list[str]:
    if not state.get("readiness"):
        return ["Connect my accounts", "What can you do?", "Tell me more"]
    if not (state.get("life_profile") or {}).get("priorities"):
        return ["Build my life profile", "What can I afford?", "Tell me more"]
    if not state.get("suburbs"):
        return ["Show me suburbs", "What did you learn about me?", "Tell me more"]
    # Areas are scored but no homes are shortlisted yet, which is exactly where a question about
    # walking distance belongs - and where Module 2's before/after is demonstrated.
    if not state.get("properties"):
        return [WALK_QUESTION, "What's next?", "Show me options"]
    return ["Tell me more", "What's next?", "Show me options"]


def handle_chat_ws(body: dict, session_id: str, connection_id: str, endpoint_url: str) -> None:
    """Handle chat via WebSocket — streams response chunks back to client."""
    # Post messages back to WebSocket client
    apigw = boto3.client("apigatewaymanagementapi", endpoint_url=endpoint_url, region_name=REGION)

    def send(data):
        try:
            apigw.post_to_connection(ConnectionId=connection_id, Data=json.dumps(data).encode())
        except Exception as e:
            logger.warning(json.dumps({"action": "ws_send_error", "error": str(e)}))

    # Fail loud: the frontend must relay the backend-issued session_id. Never ghost-write.
    if not session_id:
        logger.warning(json.dumps({"action": "ws_missing_session", "connection_id": connection_id}))
        send({"type": "error", "text": "Session not ready — please reopen the chat."})
        return

    prompt = body.get("prompt", "")
    prompt, validation_error = _validate_input(prompt)
    if validation_error:
        send({"type": "error", "text": validation_error})
        return

    blocked = check_guardrail(prompt, "INPUT")
    if blocked:
        # A decline is the guardrail working, not a fault: "error" turned the header red.
        send({"type": "done", "text": blocked, "mode": "guardrail",
              "suggestions": ["Help me find a home", "What can you do?"]})
        return

    state = get_state(session_id)
    state["_session_id"] = session_id  # for memory namespace ({sub}-{profile_id})
    preference_revision_before = _preference_revision(state)
    profile = state.get("profile", {})
    actor_id = derive_actor_id(session_id)
    try:
        state["_remembered_preferences"] = read_profile(
            actor_id,
            prompt,
        )
    except NotImplementedError:
        # read_profile() is the Module 4.2 exercise. Until it exists, chat works without memory.
        state["_remembered_preferences"] = []

    # All messages go to the agent. No short-circuit logic.
    # Same three paths, in the same order, as handle_chat(). This transport used to try the
    # Lambda orchestrator first and only reach the Runtime as a fallback, which meant
    # the Runtime was unreachable from the chat UI whenever the orchestrator answered - and
    # the WebSocket is the primary transport. Module 3 verifies its three-agent answer through
    # this UI, so the two handlers have to agree on which agent answers.
    try:
        send({"type": "status", "text": "Thinking..."})
        mode = "agentcore"
        needs_fallback = False
        consent_news = _take_consent_news(state, session_id)
        try:
            agent_text = _invoke_agentcore(prompt, session_id, profile, state, consent_news)
            if not (agent_text or "").strip():
                # A non-raising Runtime call that answers with nothing is still a failure to
                # help the customer. Its own action name keeps it distinguishable from
                # ws_agentcore_fallback, which only fires when the call actually raised.
                logger.warning(json.dumps({"action": "ws_agentcore_empty_fallback"}))
                needs_fallback = True
        except Exception as e:
            logger.warning(json.dumps({"action": "ws_agentcore_fallback", "error": str(e)}))
            needs_fallback = True
        if needs_fallback:
            agent_text = _try_orchestrator(prompt, session_id, state)
            mode = "orchestrator" if agent_text is not None else "inline"
            if agent_text is None:
                send({"type": "status", "text": "Connecting..."})
                agent_text = _invoke_inline(prompt, state, consent_news)
    except Exception as e2:
        logger.error(json.dumps({"action": "ws_chat_error", "error": str(e2)}))
        send({"type": "error", "text": "Sorry, I couldn't connect. Try again."})
        return

    agent_text = _presentable(agent_text)
    # TODO Module 5.2 (WEBSOCKET OUTPUT): apply guard_output(agent_text) here.
    if not agent_text:
        agent_text = "I'm having trouble composing a response right now. Please try again."

    # Send final response
    # A fresh read: `state` above predates the turn, and the tool marks pending consent during it.
    fresh = get_state(session_id)
    agent_text = _no_false_connection(agent_text, fresh)
    send({"type": "done", "text": agent_text, "suggestions": _get_suggestions(state, agent_text), "mode": mode,
          "consent_request": _consent_request(fresh)})

    # Re-read state from DynamoDB — agent tool calls may have written to it
    state = get_state(session_id)
    state["_session_id"] = session_id

    # Save chat history on top of the fresh state
    history = state.get("chat_history", [])
    history.append({"role": "user", "content": [{"text": prompt}]})
    history.append({"role": "assistant", "content": [{"text": agent_text}]})
    state["chat_history"] = history[-CHAT_HISTORY_LIMIT:]

    if len(prompt.split()) >= 4:
        write_memory(state, f"User asked: \"{prompt[:100]}\" — Agent responded about {agent_text[:80]}...")
        if state.get("constraints"):
            write_constraints_memory(state)
        if _preference_revision(state) > preference_revision_before:
            try:
                write_profile_fact(
                    actor_id,
                    session_id,
                    {
                        "text": prompt,
                        "source": "customer_stated",
                        "purpose": "home_personalization",
                    },
                )
            except NotImplementedError:
                pass  # write_profile_fact() is the Module 4.2 exercise

    # Resolve gaps from the user's message, then persist.
    # NOTE: previously called an undefined _resolve_gaps_from_message() here, which raised
    # NameError BEFORE save_state() — so the WS path never persisted chat_history (empty on
    # reopen). Use the same resolver as the HTTP path.
    from intelligence.intent_engine import resolve_gaps
    resolve_gaps(state, prompt)
    save_state(state, session_id)
