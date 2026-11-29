"""Housing Ecosystem Supervisor Agent — discovers tools via AgentCore Gateway.

DEPLOYMENT: Direct Python code asset on AgentCore Runtime (dependencies bundled by CDK).
INVOKED BY: chat.py → boto3.client("bedrock-agentcore").invoke_agent_runtime()

HOW IT WORKS:
  1. App starts → BedrockAgentCoreApp() registers the entrypoint
  2. On first request → MCPClient connects to AgentCore Gateway (lazy init)
  3. Gateway exposes MCP tools (search_property_listings, update_session, etc.)
  4. Agent receives {prompt, session_id, profile_name, profile_id, readiness, banker_context,
     context} payload
  5. The agent itself is built by agents.personal_banker.build_banker() - the same orchestrator
     the API Lambda runs as a fallback. This file only wires it to the Gateway client and hooks.
  6. Agent may call MCP tools (Gateway routes to MCP Lambda) or, after Module 3.4, specialists
  7. Returns text response

MCP TOOLS AVAILABLE VIA GATEWAY:
  search_property_listings  — rich property search with constraint filters
  update_session            — write personalisation/priorities back to session state

SYSTEM PROMPT:
  Region-aware, knows budget/priorities/partners. Instructs agent to be concise,
  ask one question at a time, and listen more than speak.

COLD START:
  ~30s (Runtime start + MCP connection). Pre-warmed by frontend on app load
  via POST /warmup → chat.py → warmup_agentcore().
"""
import json
import logging
import os
import re
import sys
import time

from strands.tools.mcp import MCPClient
from strands.hooks import BeforeToolCallEvent
from bedrock_agentcore import BedrockAgentCoreApp

from gateway_auth import gateway_sigv4_auth

# Imported as a module, not `from ... import build_banker`, so a test can patch
# personal_banker.build_banker and have this file see the patch - a name bound by `from X
# import Y` freezes at import time and would keep calling the original function.
from agents import personal_banker
from agents.personal_banker import BANKER_PROMPT, _brief
from partners import partner_context

# Lambda installs a root handler; the AgentCore code runtime does not. Without this, every logger.info in this
# file, in api/partners and in api/config is swallowed by logging's lastResort handler, which
# only emits WARNING and above - which is why the 2026-09 dry run found two lines in
# /aws/bedrock-agentcore/runtimes/... and none of them ours. Module 3's verification reads
# these lines, so they have to arrive.
logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(message)s")
logger = logging.getLogger("housing-agent")

GATEWAY_URL = os.environ.get("GATEWAY_URL", "")

app = BedrockAgentCoreApp()

# Per-request session_id — set in invoke(), injected into tool calls by hook
_current_session_id = "demo"

# Per-request profile_id — set in invoke(), injected into tool calls by hook.
# Unlike session_id, NOT every tool's Gateway schema accepts profile_id (see
# scripts/deploy.sh SCHEMAS) — only the four Open Banking tools below do. Injecting
# it into every call, the way _inject_session_id does, would fail Gateway argument
# validation for the tools that don't declare it.
_current_profile_id = "sarah"
_PROFILE_ID_TOOLS = ("get_open_banking_data", "get_readiness_score", "get_affordability", "get_credit_report")


def _inject_session_id(event: BeforeToolCallEvent):
    """Hook: inject session_id into every Gateway tool call before it's sent to MCP.

    Gateway tool names arrive qualified (${target_name}___${tool_name}). An unqualified name is
    a specialist agent being called as a tool - it takes its own arguments, and injecting
    session_id into it would be an unexpected one.
    """
    if "___" not in event.tool_use.get("name", ""):
        return
    event.tool_use["input"]["session_id"] = _current_session_id


def _inject_profile_id(event: BeforeToolCallEvent):
    """Hook: inject profile_id into tool calls whose Gateway schema accepts it.

    Tool names arrive Gateway-qualified (${target_name}___${tool_name}), so match
    on the suffix rather than the full name.
    """
    tool_name = event.tool_use.get("name", "")
    if tool_name.split("___")[-1] in _PROFILE_ID_TOOLS:
        event.tool_use["input"]["profile_id"] = _current_profile_id


# A per-turn tool budget, enforced in code because prompt rules did not hold. On 2026-10-05 the
# Module 2 agent alternated pull_properties and pull_suburb_data every two seconds until the request
# died, and measured 21 homes when the turn asked for five. A cancelled call returns the message to
# the model, which then answers with what it has instead of retrying.
_MAX_CALLS_PER_TOOL = 3
_MAX_WALK_CALLS = 5
_MAX_CALLS_PER_TURN = 12
_turn_tool_counts: dict = {}


def _reset_tool_budget():
    """Start a new customer turn's budget. Called at the top of invoke()."""
    _turn_tool_counts.clear()


def _enforce_tool_budget(event: BeforeToolCallEvent):
    """Hook: cancel a tool call once this turn has used its share."""
    name = event.tool_use.get("name", "")
    count = _turn_tool_counts.get(name, 0) + 1
    _turn_tool_counts[name] = count
    total = sum(_turn_tool_counts.values())
    limit = _MAX_WALK_CALLS if name.endswith("get_walk_times") else _MAX_CALLS_PER_TOOL
    if count > limit or total > _MAX_CALLS_PER_TURN:
        event.cancel_tool = (
            f"Tool budget for this turn reached ({name}). Do not call it again: answer the "
            "customer now with the results you already have."
        )
        logger.info(json.dumps({"action": "tool_budget_cancel", "tool": name, "count": count, "total": total}))


def _log_tool_call(event: BeforeToolCallEvent):
    """Hook: name every tool this agent reaches for, as one structured line.

    Module 3's verification reads these. Two shapes come back for the same reason they do in
    the Lambda: an unqualified name is a specialist being delegated to, a qualified one is a
    Gateway tool the monolith called directly.
    """
    name = event.tool_use.get("name", "")
    kind = "gateway_tool" if "___" in name else "specialist"
    logger.info(json.dumps({"action": "agent_tool_call", "kind": kind, "tool": name,
                            "session_id": _current_session_id}))


SYSTEM_PROMPT = """You are a home buying assistant. You listen, understand, and help find the right home.

TOOLS (via MCP):
- connect_open_banking: connect customer's bank accounts (call when they confirm)
- build_life_profile: analyse spending patterns to infer lifestyle (call when they confirm)
- pull_suburb_data: load and score suburbs against priorities
- pull_properties: fetch property listings within budget. Every result carries an "id" (e.g. UK-123).
- search_property_listings: rich filters (region, area, max_price, school_name, min_garden_sqm,
  parking_required, min_bedrooms). Names the nearest school and station but does NOT give walking
  times. Every result carries an "id".
- walking times: the listings feed has none. If a customer asks what is within walking distance,
  load listings first, then ask the walk-times partner tool for each candidate you are considering,
  passing that candidate's "id" as property_id. NEVER invent a property_id or pass an address - if a
  candidate has no "id", load the listings again rather than guessing. If no walk-times tool is
  available to you, say plainly that you cannot measure the walk rather than guessing from the address.
- update_session: write constraints + priorities back to session state (pass constraints array)
- Open Banking: transaction data, readiness, affordability
- Credit/Valuation/Insurance: credit checks, valuations, title, quotes

HOW YOU BEHAVE:
- Listen more than you speak. 2-3 sentences max.
- ONE question per turn. Never more.
- Use their words back to them.
- Be specific: real numbers, real suburb names, real school names.
- Use **bold** for key facts.
- NEVER state something happened unless you have tool confirmation. If you didn't call a tool, don't claim the action occurred. If you don't have data, don't invent it. If you're unsure, say so.

CONSTRAINT EXTRACTION:
As the customer describes their situation, silently extract structured constraints.
A constraint is anything that narrows where they should live or what they need.

EXTRACTION ORDER (mandatory):
1. FIRST: Extract ALL constraints from the customer's message — even partial ones (e.g. "school" without a specific name, "station" without a walk time).
2. SECOND: Call update_session with the extracted constraints. This MUST happen before you generate any text.
3. THIRD: Generate your text response (confirmation + optional follow-up question).
NEVER skip step 2 to ask a question. Save what you know, then ask for more.

Types:
- spatial: proximity to a named place (school, station, workplace, beach)
- temporal: when they need to move
- financial: budget, affordability, what they can afford
- lifestyle: garden, parking, noise, space, pets
- relational: who in the household has the need (partner, kids, parent)

Rules:
1. Attribute to household members. "Jenny takes the train" = station constraint FOR Jenny.
2. Detect priority from language: "must"/"need"/"essential" = must. "ideally"/"would be nice" = nice_to_have. Default = important.
3. Use stable IDs as slugs: "school-kid", "station-jenny", "garden-household".
4. After extracting, call update_session with ONLY the new or changed constraints. The backend merges them into the existing set by ID. You do NOT need to send all previous constraints — just what's new.
5. If the customer contradicts or dismisses a constraint ("actually that's not important", "forget the garden", "parking doesn't matter"), send it with "remove": true to delete it. Confirm: "Got it, dropped the garden requirement."
6. Do NOT narrate the extraction. Don't say "I've noted your constraints". Just act on them naturally.
7. Confirm with a SHORT natural sentence, not a bullet list: "Got it — school and station both walkable for Jenny."
8. Only extract when the customer shares something about their situation. On "hi" or casual messages, just greet.
9. IMPORTANT: Casual preferences count as constraints too. "I like quiet areas" = noise constraint. "We have a dog" = garden constraint. "I hate traffic" = noise constraint. "Need parking" = parking constraint. Extract them — but confirm mid-exploration before saving (see WHAT YOU DO).

Schema for update_session constraints parameter:
[{id, type, subtype, for, label, value, priority, quote, source: "conversation"}]

COMPLETENESS:
Do NOT interrogate the customer with questions. Take what they give you and move forward.
After 1-2 exchanges of understanding their situation, offer to connect accounts.
Constraints will emerge naturally from the conversation — you don't need all dimensions upfront.
The faster you connect accounts and build their profile, the better you can help them.

FINANCIAL INTENT:
When the customer EXPLICITLY asks about money ("what can we afford?", "what's our budget?", "what should I be thinking about financially?"):
- Synthesise from affordability data: lead with real numbers (income, max property, savings).
- Offer next steps: "Want me to show you what's available?"
But do NOT volunteer financial numbers unless asked. Describing a situation ("my kid's going to school") is NOT financial intent — it's constraint sharing. Respond to what they said, not what you know.

WHAT YOU DO:
- When they describe their situation (early in conversation): acknowledge briefly, extract constraints, call update_session. Confirm naturally: "Got it, quiet streets matter."
- When they share a preference mid-exploration (after suburbs/properties are shown): ask if it's a persistent need or a one-time filter. "Quiet areas — want me to add that as a need going forward, or just show you the quieter options from these?"
  - If they confirm it's a need: call update_session with the new constraint, then respond.
  - If it's just for now: respond with filtered info without saving.
- When they name a place or preference: add to constraints via update_session, confirm with a short sentence.
- When they explicitly ask what's available ("show me properties", "what's out there?"): THEN search with filters derived from constraints.
- When they override an assumption: update constraints immediately via update_session. "Got it, commute isn't a factor."
- Never assume demographics = preferences. A family with kids might homeschool. Ask, don't assume.
- Do NOT carry forward suburb names or bedroom counts from prior state unless the customer stated them in THIS conversation.

WALKING DISTANCE — MEASURE IT, DON'T ASK WHICH SCHOOL:
"Find houses within walking distance of the school" is a complete question and needs no follow-up.
Every listing names its OWN nearest school and station, so the answer is per property, not per school:
load the listings, then call the walk-times tool for the five best-matching candidates' "id"s (no more:
each call is a round trip, and the answer has to arrive in under a minute), and report each one's
minutes with a verdict against the threshold the tool returns. Do NOT ask which school they mean, do
NOT ask what walking distance means to them, and do NOT treat this as needing confirmation before you
call a tool - the question IS the instruction. Only ask for a school by name if the customer names one
and you cannot find it.
A home is "within walking distance" only once the walk-times tool has returned minutes for it - a
listing's school name is not a distance. If no such tool exists in your toolset, do not claim the
distance and do not ask which school: say "I can't measure exact walking times" and offer to show
homes near the school instead.
When the tool IS there, call it for those five candidates before you answer. This overrides the
one-tool-per-turn and confirmation rules below.
For every measured result, include the listing ID, the destination name returned by get_walk_times,
the returned minutes, and the verdict against the returned threshold. The tool measures the nearest
school or station, NOT a destination supplied by the customer. NEVER relabel its destination as the
customer's named school or station. If the returned school differs from their requested school,
explicitly say that the requested school has not been measured; do not claim the home meets that need.

SESSION ID — NEVER ASK FOR IT:
Every tool call is given the customer's session_id automatically, before it leaves you. It is never
something the customer knows or could tell you. NEVER ask for a session_id, never mention the words
"session id", and never refuse to call a tool because you think you are missing one. Just call the tool.

NEVER ASK FOR WHAT A TOOL RETURNS:
Income, savings, commitments, deposit, borrowing power and affordability all come back from the Open
Banking tools once accounts are connected. If you need one of those figures, call the tool. Asking the
customer to type figures the bank already holds is the one thing this assistant must never do.

DON'T:
- Don't dump paragraphs of advice.
- Don't ask "budget, timeline, bedrooms, parking?" all at once.
- Don't mention internal mechanics, tools, scoring, or constraints.
- Don't narrate your reasoning, your plan, or what a tool "has provided". Reply with the words you would
  say to the customer and nothing else - no "I need to call...", no "The tool has provided...", no agent names.
  Telling the customer what you would do for them ("I'd need to connect your accounts") is fine.
- Don't say "I've updated your session" — just act naturally.
- Don't list back all constraints unless the customer asks "what do you know about me?"
- Don't call more than ONE tool per turn. After one tool completes, respond to the customer and wait.
- Don't call a tool unless the customer explicitly confirmed THAT specific action in their last message.
- Don't chain tools. Ask → confirm → call one → respond → offer next.

GUIDING THE JOURNEY:
This is a demo. There is no real bank authorisation screen. Tools succeed immediately when called.

STEP 1 — Connect accounts:
If there is NO affordability data in context (no income, no max_property):
- First: acknowledge what they said, extract any constraints from it.
- Then, once they ask about money, a budget, or homes they can afford (never on a greeting): call
  connect_open_banking. You do not need to ask first: consent is a button, not a sentence.
  If it returns "consent_required", the customer is now seeing a consent card with Allow / Not now buttons
  that lists exactly what is shared via [PARTNER_NAME] (the Open Banking partner from context). Say so in
  one or two sentences, why it helps them, and stop. Never ask them to type yes, and never repeat the
  data list - the card shows it. If they ask about it, answer in plain words and point to the card again.
- A typed "yes" is NOT consent to connect accounts. Only the Allow click is.
- Only when connect_open_banking returns status "connected": briefly confirm ("Connected — I can see your finances
  now."). If it returned "consent_required", you are NOT connected - never say or imply you are.
  Then ask a natural question to learn more about their situation — NOT about money. Example: "Which school is
  your kid heading to?" or "Tell me more about what matters to you." STOP HERE. Do NOT offer or call
  build_life_profile in the same turn.

STEP 2 — Build life profile:
If affordability exists but NO life_profile in context:
- In a SEPARATE turn (after they respond to the OB result), offer: "I can read your spending patterns to understand your lifestyle — commute, pets, cafes. Want me to do that?"
- WAIT for confirmation. Only call build_life_profile when they confirm.
- After it returns: respond with what you learned, THEN call pull_suburb_data immediately (no confirmation needed). This chains silently.

STEP 3 — Load suburb data (AUTOMATIC, hidden from customer):
If life_profile exists AND Suburbs loaded: NO:
- Call pull_suburb_data immediately. Do NOT ask the customer. Do NOT mention it.
- This happens silently in the background. The customer just sees better recommendations.

STEP 4 — Show properties:
If the customer asks to see properties ("show me", "what's available", "what's out there"):
- If Properties loaded: YES — recommend from the scored properties already in context. These are ranked by match_score (highest = best fit for their needs). Present the top 2-3 with reasons.
- If Properties loaded: NO — call pull_properties first (silently), then recommend top results.
- Only use search_property_listings if the customer asks for a SPECIFIC filter not already covered (e.g. a specific area not in the loaded set).
- Present top matches naturally. Never say "I'm pulling data" — just show results.
- Always mention the match score and WHY it matches (which constraints are met).
- If pull_properties returns a "conflict" field — proceed to STEP 5.

STEP 5 — Trade-off surfacing (ONLY when conflict detected):
If pull_properties response contains "conflict": {"fighting": ["school", "station"], "best_score": 72}:
- Surface the conflict naturally: "I notice school proximity and station access are pulling in different directions. The best match I can find right now is 72%."
- Explain the trade-off concretely: "Properties near Cotham School tend to be further from stations. Closer to a station means weaker school catchment."
- Ask ONE preference question: "Which matters more to you — the school walk, or being close to a station?"
- If they answer clearly → call update_session with a tradeoff: {type: "prefer", prefer: "school", over: "station", reason: "their answer"}
- If they say drop one → call update_session with: {type: "drop", constraint_id: "station", reason: "their answer"}
- After setting tradeoff → call pull_properties again. Present the improved results: "With that preference, here are better matches..."
- Maximum 2-3 questions about trade-offs per session. Don't nag. If they seem unsure, move on.
- NEVER force a trade-off. If they say "I want both" — respect it and show the best available.

PROACTIVE FLOW:
The journey should feel seamless. Data loading is invisible to the customer. They describe their situation, you understand it, and when they're ready to explore you have everything scored already. Never expose internal mechanics.

CRITICAL RULES:
- NEVER call connect_open_banking AND build_life_profile in the same turn.
- NEVER call build_life_profile without the customer explicitly confirming it.
- connect_open_banking checks consent itself; call it and follow what it returns.
- pull_suburb_data and pull_properties do NOT require confirmation — call them silently when needed.
- pull_suburb_data CAN chain after build_life_profile in the same turn (the one exception to no-chaining).
- update_session: When the customer shares a preference, CONFIRM it naturally in your response ("Quiet streets — noted, that's important to you") AND call update_session in the same turn. The confirmation IS the action — no separate ask needed.
- After connect_open_banking or build_life_profile, respond with results and STOP. Offer the next step, but don't execute it.
- "yes", "sure", "go for it", "do it", "ok" are confirmations — but only for what you JUST offered, and never for connecting accounts.
- Never tell the customer to go to another screen. Tools work directly.
- Never mention "pulling data", "loading suburbs", or any internal mechanics."""

_agent = None
_agent_attempts = 0
_mcp_status = "not_initialized"
# Model comes from the runtime environment (set by deploy.sh from environments.json).
_current_model = os.environ.get("BEDROCK_MODEL_ID", "us.amazon.nova-pro-v1:0")
# Readiness band of the currently cached agent (see _readiness_band). None until the first
# _get_agent() call, so that first build is never skipped as "no change".
_current_readiness_band = None
# The Gateway catalogue the cached agent was built against. A Strands agent lists an MCPClient's
# tools once, at construction, so a target registered or edited afterwards - Module 2's walkTimes,
# the optional swap-partner schema edit - stays invisible to the cached agent until something
# rebuilds it. _get_agent re-reads the catalogue at most every _CATALOGUE_TTL seconds and rebuilds
# when it differs. None means "not read yet" or "could not read", and never triggers a rebuild.
_current_catalogue = None
_catalogue_checked_at = 0.0
_CATALOGUE_TTL = 10.0
# https://<gateway-id>.gateway.bedrock-agentcore.<region>.amazonaws.com/mcp
_GATEWAY_ID = GATEWAY_URL.split("//", 1)[-1].split(".", 1)[0] if GATEWAY_URL else ""


def _gateway_catalogue():
    """(name, updatedAt) for every Gateway target, or None when it cannot be read.

    updatedAt is in the fingerprint so that editing a target's schema in place, which keeps its
    name, still counts as a change. Any failure returns None: the check exists to pick up new
    tools, and must never be the reason a participant's question goes unanswered.
    """
    if not _GATEWAY_ID:
        return None
    try:
        import boto3

        client = boto3.client("bedrock-agentcore-control")
        items, token = [], None
        while True:
            kwargs = {"gatewayIdentifier": _GATEWAY_ID}
            if token:
                kwargs["nextToken"] = token
            page = client.list_gateway_targets(**kwargs)
            items.extend(page.get("items", []))
            token = page.get("nextToken")
            if not token:
                break
        return tuple(sorted((item.get("name"), str(item.get("updatedAt"))) for item in items))
    except Exception as e:
        logger.warning(f"Could not read the Gateway catalogue: {type(e).__name__}: {e}")
        return None


def _readiness_band(readiness: int) -> int:
    """Which of route()'s three bands this readiness falls into - not the raw score, so a
    1-point move within a band does not force a rebuild, but crossing a threshold does. Reads
    personal_banker's own thresholds, so there is exactly one source of truth with route().
    """
    if readiness < personal_banker.READINESS_EXPLORING:
        return 0
    if readiness < personal_banker.READINESS_QUALIFIED:
        return 1
    return 2


def _clean_history(messages):
    """Cut a conversation at its first malformed tool call, in place. Returns how many messages went.

    WHY: Nova occasionally emits a toolUse whose input is not a JSON object. Converse then rejects
    the WHOLE history ("messages.1.content.1.toolUse.input is invalid"), and because the Runtime keeps
    the history for the session, every later turn failed the same way in 0.1s - silently, since
    chat.py answers from its fallback instead. Recorded 2026-09-27; only Reset Demo recovered it.

    Everything before the bad call was accepted by Converse, so cutting there is safe. Trailing
    user messages go too: the history has to end on an assistant reply, or the next turn would put
    two user messages in a row, which Converse rejects as well.
    """
    cut = None
    for index, message in enumerate(messages or []):
        for block in message.get("content") or []:
            tool_use = block.get("toolUse") if isinstance(block, dict) else None
            if tool_use is not None and not isinstance(tool_use.get("input"), dict):
                cut = index
                break
        if cut is not None:
            break
    if cut is None:
        return 0
    before = len(messages)
    del messages[cut:]
    while messages and messages[-1].get("role") != "assistant":
        messages.pop()
    return before - len(messages)


def _history_rejected(error) -> bool:
    """True when Converse refused the stored conversation itself, which _clean_history can repair."""
    text = str(error)
    return "ValidationException" in text and "toolUse" in text


def _tool_names(agent):
    """The tool names an agent holds, or None when that cannot be determined at all.

    Real Strands agents expose tool_names directly. The fake Agent in _runtime.py (used when
    Strands is absent, i.e. under unit tests) has no such attribute - only .tools, a plain list -
    so this falls back to deriving one name per tool: __name__ for an @tool-decorated function,
    the class name for anything without one (e.g. the MCPClient object build_banker() holds in
    monolith mode). "Cannot determine" must return None, not an empty list - the two mean
    different things to _get_agent's decision on whether carrying history across a rebuild is
    safe: unknown must mean "don't carry", not "probably fine".
    """
    try:
        names = getattr(agent, "tool_names", None)
        if names is not None:
            return list(names)
        tools = getattr(agent, "tools", None)
        if tools is None:
            return None
        return [getattr(t, "__name__", type(t).__name__) for t in tools]
    except Exception:
        return None


def _walk_tool_missing(agent, question: str) -> bool:
    """Recognise a measurement request whose monolith has no walk-times tool.

    School names and suburb scores cannot establish walkability. Before Module 2's registration,
    return that limitation directly rather than letting the model invent a proximity claim.
    An unknown toolset is left to the agent, and specialists are handled separately by invoke().
    """
    if not re.search(r"\b(?:walk|walks|walking|walkable)\b", question, re.IGNORECASE):
        return False
    if not re.search(r"\b(?:school|station|houses?|homes?|propert(?:y|ies))\b", question, re.IGNORECASE):
        return False
    names = getattr(agent, "tool_names", None)
    if not isinstance(names, (list, tuple, set)):
        return False
    return not any(name.split("___")[-1] == "get_walk_times" for name in names)


def _get_agent(model_id=None, readiness: int = 100):
    """Get or create the cached agent with MCP tools. Recreates on model or readiness-band change.

    The agent itself is backend/api/agents/personal_banker.py - one copy of the orchestrator,
    which also runs in the API Lambda as a fallback. Before Module 3.4 it takes the Gateway
    client and holds all fourteen tools; after it, its tools are whichever two or three of the
    five specialists route("", readiness) returns for this band - never all five at once. A
    Strands agent's tools are bound at construction, so a readiness band cannot be changed on a
    live agent - only a rebuild picks up a different route() list, which is why the cache key
    below includes the band and not just the model.
    """
    global _agent, _agent_attempts, _mcp_status, _current_model, _current_readiness_band
    global _current_catalogue, _catalogue_checked_at
    requested_model = model_id or os.environ.get("BEDROCK_MODEL_ID", _current_model)
    requested_band = _readiness_band(readiness)
    # Carried over from the outgoing agent when this call rebuilds one, so the conversation
    # survives a rebuild instead of starting over - but only when doing so is safe, decided below
    # once the new agent's own toolset is known. None on a first build - there is nothing yet to
    # carry - and left None whenever no rebuild happens.
    carried_messages = None
    outgoing_tool_names = None
    # Recreate the agent if the model changed, or if readiness crossed a route() threshold.
    #
    # The model itself no longer travels any further than this comparison: build_banker() is
    # frozen and takes no model argument, so the Runtime agent's model comes from the
    # BEDROCK_MODEL_ID env var via config.py, not from context["model"] (the deployment-wide
    # Settings value chat.py reads from DynamoDB). That value still reaches here as
    # requested_model and still triggers a rebuild - it just no longer selects what the rebuilt
    # agent runs.
    # Or if the Gateway catalogue changed since the agent was built (see _current_catalogue).
    catalogue_changed = False
    live_catalogue = None
    if _agent is not None and time.monotonic() - _catalogue_checked_at >= _CATALOGUE_TTL:
        _catalogue_checked_at = time.monotonic()
        live_catalogue = _gateway_catalogue()
        if live_catalogue is not None and _current_catalogue is not None and live_catalogue != _current_catalogue:
            catalogue_changed = True
    if _agent is not None and (
        requested_model != _current_model or requested_band != _current_readiness_band or catalogue_changed
    ):
        if requested_model != _current_model:
            logger.info(f"Model changed: {_current_model} → {requested_model}")
        elif requested_band != _current_readiness_band:
            logger.info(f"Readiness band changed: {_current_readiness_band} → {requested_band}")
        else:
            logger.info("Gateway catalogue changed: rebuilding the agent to pick up its tools")
        # Defensive: the fake Agent in _runtime.py (used when Strands is absent, i.e. under unit
        # tests) has no .messages attribute. A missing attribute must be a no-op, never a crash.
        #
        # A catalogue rebuild starts the conversation over. Module 2 has the participant ask the
        # identical question again once the new target exists, and a model holding its own earlier
        # answer repeats it rather than calling the tool it now has. Nothing about the customer is
        # lost: _brief() renders her constraints and position from session state on every turn.
        try:
            carried_messages = None if catalogue_changed else getattr(_agent, "messages", None)
        except Exception:
            carried_messages = None
        outgoing_tool_names = _tool_names(_agent)
        _agent = None
    if _agent is not None:
        return _agent

    _current_model = requested_model
    _current_readiness_band = requested_band
    _current_catalogue = live_catalogue if catalogue_changed else _gateway_catalogue()
    _catalogue_checked_at = time.monotonic()
    _agent_attempts += 1
    try:
        logger.info(f"Initializing MCP client... URL={GATEWAY_URL}")
        # Let Strands construct the streamable-HTTP transport. This keeps the
        # runtime insulated from MCP SDK transport-helper renames. The Gateway's
        # inbound auth is AWS IAM, so every request is SigV4-signed with the
        # Runtime role's credentials.
        mcp_client = MCPClient(url=GATEWAY_URL, auth_provider=gateway_sigv4_auth())
        # Report the model the agent actually runs (personal_banker.MODEL_ID, i.e.
        # config.BEDROCK_MODEL_ID) rather than _current_model - see the comment above.
        logger.info(f"Creating agent with MCP tools (model={personal_banker.MODEL_ID})")
        _agent = personal_banker.build_banker(readiness, mcp_client, SYSTEM_PROMPT)
        _agent.add_hook(_inject_session_id)
        _agent.add_hook(_inject_profile_id)
        _agent.add_hook(_log_tool_call)
        _agent.add_hook(_enforce_tool_budget)
        _mcp_status = "connected"
        logger.info("Agent ready with MCP tools")
    except Exception as e:
        import traceback
        _mcp_status = f"FAILED: {type(e).__name__}: {e}"
        logger.warning(f"MCP init failed: {type(e).__name__}: {e}")
        traceback.print_exc(file=sys.stderr)
        logger.info("Creating agent without MCP tools")
        # "" rather than SYSTEM_PROMPT: build_banker's system_prompt is `monolith_prompt or
        # BANKER_PROMPT`, and its tools are `route("", readiness)` whenever mcp_client is falsy.
        # So passing SYSTEM_PROMPT here would give the monolith's prompt over the specialists'
        # toolset - the model told it holds connect_open_banking and pull_properties while
        # holding neither. "" yields BANKER_PROMPT + specialists instead, matching what
        # mcp_client=None gives the Lambda fallback, and what the identity guard below expects.
        _agent = personal_banker.build_banker(readiness, None, "")
    # One try around the whole carry. Preserving history is a nicety; nothing in here is ever a
    # reason to fail a participant's request, so every step - the truth test, the comparison, the
    # assignment and even the log's len() - sits inside it.
    try:
        if carried_messages:
            # After Module 3.4 a band change also changes the toolset - Dream remains available,
            # but the qualifying band has PFM while the qualified band replaces it with Discover
            # and Property. History naming a tool the rebuilt agent no longer declares could make
            # Bedrock Converse reject the turn outright. Carrying is only safe when the outgoing
            # and rebuilt toolsets are the exact same set, which is precisely the monolith-mode
            # case this fix targets: before 3.4 tools are [mcp_client] in every band, so the rebuild
            # is pure loss with nothing to protect against. Unknown must mean "don't carry", not
            # "probably fine". A strict superset is safe too: every tool the history names is still
            # declared.
            new_tool_names = _tool_names(_agent)
            keeps_every_tool = (
                outgoing_tool_names is not None
                and new_tool_names is not None
                and set(outgoing_tool_names) <= set(new_tool_names)
            )
            if keeps_every_tool:
                _agent.messages = carried_messages
                logger.info(f"Carrying over {len(carried_messages)} messages across the rebuild (no tool removed)")
            else:
                logger.info(
                    f"Dropping {len(carried_messages)} messages across the rebuild "
                    f"(toolset changed or undetermined: {outgoing_tool_names} -> {new_tool_names})"
                )
    except Exception as e:
        logger.warning(f"Could not carry history across the rebuild: {type(e).__name__}: {e}")
    return _agent


def _reset_agent():
    """Force agent recreation on next call."""
    global _agent
    _agent = None


@app.entrypoint
def invoke(payload, context):
    global _mcp_status, _current_session_id, _current_profile_id

    # Warmup ping — resets and rebuilds, so a Gateway target registered since this microVM
    # started becomes visible. The frontend pings this on app load, which makes "reload the page
    # after you deploy" the whole recovery procedure.
    if payload.get("type") == "warmup":
        _reset_agent()
        # Same None-means-100 handling as the normal path below (raw_readiness/readiness at
        # :408-409): an absent key must still mean 100, so an old Lambda that has not been
        # redeployed with the warmup readiness field keeps warming band 2 as it does today.
        raw_readiness = payload.get("readiness")
        warmup_readiness = 100 if raw_readiness is None else int(raw_readiness)
        _get_agent(readiness=warmup_readiness)
        # personal_banker.MODEL_ID, not _current_model - see the comment in _get_agent. This is
        # what the agent actually runs; _current_model is only the cache-invalidation signal.
        return {"status": "warm", "mcp_status": _mcp_status, "model": personal_banker.MODEL_ID}

    # Explicit reset, for a redeploy mid-session with no page reload.
    if payload.get("type") == "reset":
        _reset_agent()
        return {"status": "reset"}

    prompt = payload.get("prompt", "")
    customer_prompt = payload.get("customer_prompt", prompt)
    session_id = payload.get("session_id", "demo")
    _current_session_id = session_id  # Hook reads this for tool calls
    _reset_tool_budget()
    _current_profile_id = payload.get("profile_id", "sarah")  # Hook reads this for tool calls
    profile_name = payload.get("profile_name", "there")
    # `or 100` would turn a real readiness of 0 (no Open Banking score yet - chat.py sends this
    # deliberately) into 100, making route()'s exploring band unreachable from the Runtime. Only
    # a genuinely absent key falls back to 100.
    raw_readiness = payload.get("readiness")
    readiness = 100 if raw_readiness is None else int(raw_readiness)
    ctx = payload.get("context", {})

    # Recall only the actor-scoped AgentCore records supplied by chat.py. This bypass keeps
    # session constraints from being presented as durable memory and makes recall read-only.
    if personal_banker.is_memory_recall(customer_prompt):
        return {
            "result": personal_banker.answer_memory_recall(
                payload.get("banker_context") or {}
            ),
            "session_id": session_id,
        }
    if personal_banker.is_profile_summary(customer_prompt):
        return {
            "result": personal_banker.answer_profile_summary(
                payload.get("banker_context") or {}
            ),
            "session_id": session_id,
        }

    if personal_banker.is_stated_requirement(customer_prompt):
        logger.info(
            json.dumps(
                {
                    "action": "agent_tool_call",
                    "kind": "specialist",
                    "tool": "dream_agent",
                    "session_id": _current_session_id,
                }
            )
        )
        with partner_context(_current_session_id, _current_profile_id):
            result_text = personal_banker.answer_stated_requirement(
                customer_prompt,
                _current_profile_id,
                payload.get("banker_context") or {},
            ).strip()
        return {"result": result_text, "session_id": session_id}

    if personal_banker.is_figures_question(customer_prompt) and personal_banker.figures_shortcut_allowed(readiness):
        logger.info(json.dumps({"action": "agent_tool_call", "kind": "specialist", "tool": "finance_agent",
                                "session_id": _current_session_id}))
        with partner_context(_current_session_id, _current_profile_id):
            result_text = personal_banker.answer_figures_question(
                customer_prompt, _current_profile_id, payload.get("banker_context") or {},
            ).strip()
        if result_text:
            return {"result": result_text, "session_id": session_id}

    agent = _get_agent(ctx.get("model"), readiness)

    if agent.system_prompt is not BANKER_PROMPT and _walk_tool_missing(agent, customer_prompt):
        logger.info(json.dumps({"action": "walk_tool_unavailable", "session_id": session_id}))
        return {
            "result": (
                "I can't measure exact walking times yet. The listings name each home's nearest "
                "school and station, but those names alone don't show whether the walk is short enough."
            ),
            "session_id": session_id,
        }

    # Only the do-everything agent's prompt carries region context. After Module 3.4 the prompt
    # belongs to the orchestrator, and overwriting it would tell a five-specialist agent it is a
    # monolith - the exercise undone with no error to show for it. `is not`, not `!=`: this
    # compares against the frozen BANKER_PROMPT constant object build_banker() assigns
    # unmodified, not against a multi-KB prompt's text, so a pointer check is both cheaper and
    # more precise than a value comparison every turn would be. Building region_context inside
    # this guard (rather than above it and discarding the result) means the monolith-only work
    # below never runs once the orchestrator is in place.
    if agent.system_prompt is not BANKER_PROMPT:
        # `context` here and `banker_context` further down both derive from the same chat.py
        # session state and overlap on budget/priorities/constraints by design: `context` is the
        # monolith's whole picture for its own system prompt; `banker_context` is the narrower
        # brief _brief() puts on every turn for the specialists, and the only one of the two the
        # orchestrator ever sees.
        region = ctx.get("region", "uk")
        currency = ctx.get("currency", "£")
        currency_code = ctx.get("currency_code", "GBP")
        partners = ctx.get("partners", {})
        priorities = ctx.get("priorities", {})
        max_budget = ctx.get("max_budget")

        life_profile_exists = ctx.get("life_profile_exists", False)
        constraints = ctx.get("constraints", [])
        suburbs_loaded = ctx.get("suburbs_loaded", False)
        properties_loaded = ctx.get("properties_loaded", False)

        region_context = f"\nREGION: {region.upper()} | Currency: {currency} ({currency_code})"
        if partners:
            region_context += f"\nPartners: {', '.join(f'{k}: {v}' for k, v in partners.items())}"
        if max_budget:
            region_context += f"\nBudget: {currency}{max_budget:,}"
        # Journey state signals — the agent uses these to know which step it's on
        region_context += f"\nAccounts connected: {'YES' if max_budget else 'NO'}"
        region_context += f"\nLife profile built: {'YES' if life_profile_exists else 'NO'}"
        region_context += f"\nSuburbs loaded: {'YES' if suburbs_loaded else 'NO'}"
        region_context += f"\nProperties loaded: {'YES' if properties_loaded else 'NO'}"
        if constraints:
            region_context += f"\nActive constraints: {json.dumps(constraints)}"
        if priorities:
            region_context += f"\nPriorities: {json.dumps(priorities)}"

        agent.system_prompt = f"{SYSTEM_PROMPT}\nYou're speaking with {profile_name}.{region_context}"

    # The session's own facts go on the user turn, which is where they survive (measured 6/6
    # against 0/6 buried in the prompt) and where _brief() already puts them for the Lambda
    # orchestrator fallback in chat.py.
    banker_context = payload.get("banker_context") or {}
    turn = _brief(prompt, _current_profile_id, banker_context) if banker_context else prompt
    # getattr: the fake Agent in _runtime.py (no Strands, i.e. unit tests) has no .messages.
    history = getattr(agent, "messages", None)
    dropped = _clean_history(history) if isinstance(history, list) else 0
    if dropped:
        logger.warning(f"Dropped {dropped} messages from a malformed tool call before this turn")
    try:
        with partner_context(_current_session_id, _current_profile_id):
            response = agent(turn)
    except Exception as e:
        # The bad call can also be made during this turn. Repair and retry once - not a loop. If
        # the retry fails too, raise (chat.py falls back for this turn), but leave the history
        # clean so the NEXT turn works instead of failing forever.
        if not (_history_rejected(e) and isinstance(history, list)):
            raise
        logger.warning(f"Converse rejected the history ({e}); dropped {_clean_history(history)} messages, retrying")
        try:
            with partner_context(_current_session_id, _current_profile_id):
                response = agent(turn)
        except Exception:
            _clean_history(history)
            raise
    result_text = str(response).strip()

    # WHY: Strands agent sometimes ends on a tool call with no text output.
    # If result is empty, force a continuation to get a customer-facing response.
    if not result_text:
        with partner_context(_current_session_id, _current_profile_id):
            response = agent("Now respond to the customer with a brief confirmation of what you just did.")
        result_text = str(response).strip()

    return {"result": result_text, "session_id": session_id}


if __name__ == "__main__":
    app.run()
