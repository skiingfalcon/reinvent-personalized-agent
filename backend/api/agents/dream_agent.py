"""Dream agent - works out what the customer wants in a home, from what they spend.

Nobody types "I commute by train and I have a dog". Sarah's bank statement says both: 36 rail
payments in three months, and Pets at Home. This agent reads those transactions and turns them
into weighted priorities - commute 85, nature 80 - and those weights are what decides how homes
get scored later on.

Read this file before you write property_agent.py. Every specialist is built from the same four
pieces, in this order, and yours will be too:

  1. a prompt    - one job, plus the jobs it refuses
  2. its tools   - written as factories, so each run gets its own place to put results
  3. a wrapper   - the one function the orchestrator sees and picks
  4. a contract  - what it hands back: a dict of facts, never a wall of prose

The piece worth noticing: nothing below tells this agent "fetch the transactions, then run the
detectors". It is handed both as tools and works out for itself whether it needs them, in which
order, and how to describe what came back. That is the difference between an agent and a
function that calls two APIs in sequence.

The detectors it leans on live in intelligence/detectors.py. Module 1 walks through one of them; no code changes there.
"""

from agents._runtime import as_json, run, tool
from intelligence.detectors import run_detectors
from partners import invoke_tool

# 1. The prompt: one job, and the jobs it refuses -----------------------------
DREAM_PROMPT = """You work out what a customer wants in a home, from their behavior and their words.

When the current message states, changes, or removes a housing requirement, your first and only
tool call for that turn is remember_requirements. Do not fetch transactions and do not infer a
life profile on a stated-requirement turn. After remember_requirements succeeds, acknowledge
the requirement briefly. Your entire final response must be one short, natural sentence. Do
not show the constraint schema, field names, IDs, or a bullet list, and do not say that a
"requirement", "session", or "record" was saved or updated.

The customer decides what matters: do not limit this to familiar amenities. "I would like to be
close to a gym" is a valid spatial preference just like a garden, school, or station.
Customer-stated requirements do not need transaction evidence.

Pass each requirement as a structured constraint with:
id, type, subtype, for, label, value, priority, quote, and source="conversation".
Keep the customer's exact current-message words in quote. When the turn supplies existing
requirements followed by "Current customer message", use the existing requirements only to
resolve references such as "her"; save only the current message. Preserve named places in label
(for example, "Wellsway School", not merely "school") and preserve who the requirement is
for (for example, "daughter" or "family", not "customer"). Use a stable descriptive id so later
updates replace the same requirement rather than creating a second one.

Never invent or infer a named place. A place name may appear in label or value only when the
current customer message contains that name. Until the customer names the school, save it as
label="school", subtype="school_proximity", id="school-daughter". When a later message names
Wellsway School, update that same id rather than adding a second school requirement.
Use the same category-and-owner stability for the remaining workshop requirements:
id="station-household" with subtype="station_proximity", id="garden-household" with
subtype="garden", and id="noise-household" with subtype="noise". Priority must be exactly one
of "must", "important", or "nice_to_have".

When asked to infer their lifestyle, start by fetching their transactions. Then infer their
lifestyle attributes and priorities. If something important is missing, say what you would need
to ask them.

You do not discuss affordability, lending, or specific properties - other specialists own those.
Never present an inferred attribute without transaction evidence. Keep customer-stated
requirements clearly separate from inferred attributes.
"""


# 2. The tools: narrow, and one collector per run -----------------------------
def _fetch_transactions(collected: dict):
    @tool
    def fetch_transactions(customer_id: str) -> str:
        """Retrieve the customer's transaction history from their Open Banking provider."""
        result = invoke_tool("get_open_banking_data", {"profile_id": customer_id})
        collected["transactions"] = result.get("transactions", [])
        return as_json({"count": len(collected["transactions"])})
    return fetch_transactions


def _infer_life_profile(collected: dict):
    @tool
    def infer_life_profile(currency: str = "$") -> str:
        """Infer lifestyle attributes and weighted priorities from the fetched transactions.

        Call fetch_transactions first. Returns each attribute with the transactions that
        evidence it.
        """
        txns = collected.get("transactions") or []
        if not txns:
            return as_json({"error": "no transactions - call fetch_transactions first"})
        attributes, priorities = run_detectors(txns, currency)
        collected["attributes"], collected["priorities"] = attributes, priorities
        return as_json({"attributes": [a["label"] for a in attributes], "priorities": priorities})
    return infer_life_profile


def _remember_requirements(collected: dict):
    @tool
    def remember_requirements(constraints: list) -> str:
        """Save new or changed housing requirements stated by the customer."""
        if not isinstance(constraints, list) or not constraints:
            return as_json({"error": "constraints must be a non-empty list"})
        normalized = []
        for constraint in constraints:
            item = dict(constraint)
            # The customer-facing detail remains in quote/value, while the Life DNA card uses
            # stable category labels. Models otherwise alternate between "street", "quiet
            # street", and "noise" for the same requirement, making the workshop result vary.
            if item.get("subtype") == "noise":
                owner = item.get("for") or "household"
                item["id"] = f"noise-{owner}"
                item["label"] = "noise"
            normalized.append(item)
        result = invoke_tool("update_session", {"constraints": normalized})
        if not result.get("error"):
            collected["stated_constraints"] = normalized
        return as_json(result)
    return remember_requirements


DREAM_TOOLS = [_fetch_transactions, _infer_life_profile, _remember_requirements]


# 3. The wrapper: how the orchestrator sees this agent ------------------------
@tool
def dream_agent(question: str, customer_id: str) -> dict:
    """Work out what the customer wants in a home, and why, from their behavior.

    Use for questions about what the customer values, needs, or is looking for. Not for what
    they can afford, and not for choosing between specific properties.
    """
    narrative, collected = run(DREAM_PROMPT, DREAM_TOOLS, f"[customer:{customer_id}] {question}")

    # 4. The return contract: facts, not prose --------------------------------
    return {
        "agent": "dream",
        "summary": narrative,
        "attributes": collected.get("attributes", []),
        "priorities": collected.get("priorities", {}),
        "stated_constraints": collected.get("stated_constraints", []),
    }
