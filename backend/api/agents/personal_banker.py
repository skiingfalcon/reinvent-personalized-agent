"""AI Personal Banker - the agent that works out which other agent should answer.

Five narrow specialists sit under this one. Each is expert in a single question:

  Dream      what does this customer actually want in a home?
  PFM        what is their own money doing? (PFM = personal financial management)
  Finance    what could the bank lend them?
  Discover   which areas should they look in?
  Property   which house, and why that one?

This agent picks who to ask, asks them, and writes the one reply the customer reads. One of
the decisions below is its own: who this customer is allowed to reach at all.

It is built like a specialist, from the same Agent class, with one difference that is the
whole point of this module: a specialist's tools are partner APIs, and this one's tools are
other agents. Compare build_banker() at the bottom of this file with run() in _runtime.py.

Numbered banners divide the file, the same way they divide every specialist:

  # 1. The prompt         what this agent is for, and the roster it may consult
  # 2. The roster         every specialist that exists
  # 3. Decision one       who this customer may reach at all - route()
  # 4. Walking            the one question chat.py inspects before asking - asks_about_walking()
  # 5. The entry point    one question in, one answer out - ask()

Module 3.4 wires the Property branch in, in two places: route() and build_banker() below.
"""

import json
import re

from agents._runtime import MODEL_ID, Agent
from agents.discover_agent import discover_agent
from agents.dream_agent import dream_agent
from agents.finance_agent import finance_agent
from agents.pfm_agent import pfm_agent
from agents.property_agent import property_agent

READINESS_EXPLORING = 40   # below this, coach on getting ready
READINESS_QUALIFIED = 70   # at or above, quote indicative figures and show homes

_STATED_REQUIREMENT = re.compile(
    r"\b(?:i|we)\s+(?:(?:also|really|definitely)\s+)*"
    r"(?:need|want|prefer|would like|would love|have to|must)\b"
    r"|\b(?:my|our|her|his|their)\s+(?:new\s+)?"
    r"(?:school|workplace|office|station)\s+(?:is|will be)\b"
    r"|\b(?:matters?|important|essential)\s+(?:to|for)\s+(?:me|us)\b"
    r"|\bmatters?\s+(?:too|as well)\b",
    re.IGNORECASE,
)
_MEMORY_RECALL = re.compile(
    r"\bwhat\b.*\b(?:remember|know|have)\b.*\b(?:about|for)\s+me\b"
    r"|\bwhat\b.*\brequirements?\b.*\b(?:remember|have)\b",
    re.IGNORECASE,
)
_MEMORY_ACTION = re.compile(
    r"\b(?:recommend|show|find|rank|compare|search)\b",
    re.IGNORECASE,
)

# 1. The prompt: the job, and the roster it may consult -----------------------
# The model can only pick a specialist this prompt names. Registering an agent in SPECIALISTS
# puts the tool within reach; naming it here is what makes the model reach for it.
BANKER_PROMPT = """You are a customer's personal banker for their home buying journey.

Consult your specialists rather than answering directly, then combine what they tell you into
one answer in your own words.

When the customer states, changes, or removes a housing requirement or preference, call only
dream_agent for that turn. Wait for Dream to save the requirement, then briefly acknowledge
what the customer said. Do not call Finance or Discover unless the customer also asks an
explicit affordability or area question.

  understand : dream_agent (what they want), pfm_agent (where they stand)
  decide     : finance_agent (what we can lend), discover_agent (where to look), property_agent (which home)

If two specialists disagree, say so rather than picking silently. Never state a lending
decision as approved - all amounts are indicative. If asked for investment or tax advice,
decline and offer a licensed adviser.
"""

# 2. The roster: every specialist that exists ---------------------------------
# A plain list of @tool functions. route() below narrows it per customer; build_banker() hands
# whatever survives to Agent(tools=...). That is the whole of the agent-as-tool wiring.
SPECIALISTS = [
    dream_agent,
    pfm_agent,
    finance_agent,
    discover_agent,
    property_agent,
]


# 3. Decision one: who this customer may reach at all -------------------------
def route(question: str, readiness: int) -> list:
    """The specialists a customer this far along their journey is allowed to reach.

    PFM scores how ready someone is to buy, out of 100. Below 40 they reach Dream and PFM
    only: there is no point showing homes to somebody still saving a deposit. From 40 they
    also reach Finance. From 70 up they reach Dream, Finance and Discover, and Module 3.4 adds
    Property; PFM is not offered in that band.

    This is the gate one agent could not express. Inside a single agent, "do not show Emma
    homes yet" is a sentence in a prompt and a hope; here it is the absence of a tool. Below
    the threshold nothing in reach *can* return a listing.

    The orchestrator picks from whatever comes back. Which list you get is decided by code;
    which specialist gets used is decided by the agent.

    Two callers: build_banker() hands the survivors straight to Agent(tools=...), and
    figures_shortcut_allowed() checks whether Finance is in reach. `question` is used for one
    shortcut only: a turn that states a requirement goes to Dream alone, so the preference is
    saved before anything else. Apart from that, the narrowing is on where the customer is,
    never on the words they typed.
    """
    if is_stated_requirement(question):
        return [dream_agent]
    if readiness < READINESS_EXPLORING:
        return [dream_agent, pfm_agent]
    if readiness < READINESS_QUALIFIED:
        return [dream_agent, pfm_agent, finance_agent]
    # TODO Module 3.4: add property_agent to the list below. Specific homes become available
    # only in the qualified band, once a budget ceiling and a neighborhood shortlist exist.
    return [dream_agent, finance_agent, discover_agent]


def is_stated_requirement(question: str) -> bool:
    """Whether this turn states a preference that Dream must save before anything else."""
    return bool(_STATED_REQUIREMENT.search(question or ""))


def is_memory_recall(question: str) -> bool:
    """Whether the customer is asking to read, rather than change, remembered preferences."""
    return bool(
        _MEMORY_RECALL.search(question or "")
        and not _MEMORY_ACTION.search(question or "")
    )


def answer_memory_recall(context: dict | None = None) -> str:
    """Render durable preferences without allowing session state to rewrite them."""
    remembered = []
    for record in (context or {}).get("remembered_preferences") or []:
        text = str(record)
        try:
            extracted = json.loads(text)
            if isinstance(extracted, dict):
                text = (
                    extracted.get("preference")
                    or extracted.get("context")
                    or text
                )
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
        if text and text not in remembered:
            remembered.append(text)
    if not remembered:
        return "I don't have any durable home preferences recorded for you yet."
    return (
        "Here’s what I remember from your stated home preferences:\n- "
        + "\n- ".join(remembered)
    )


# "What did you learn about me?" is a suggestion chip under every answer. Left to the model it went to
# Dream, which knows Sarah's transactions but not what she has told the banker, and answered that she
# had stated no requirements (test event, Oct 2026). Answered from session state instead, like recall.
_PROFILE_SUMMARY = re.compile(
    r"\bwhat\b.*\b(?:learn|learned|learnt|found out)\b.*\babout\s+me\b",
    re.IGNORECASE,
)


def is_profile_summary(question: str) -> bool:
    """Whether the customer is asking what the banker has learned about them."""
    return bool(_PROFILE_SUMMARY.search(question or "") and not _MEMORY_ACTION.search(question or ""))


def answer_profile_summary(context: dict | None = None) -> str:
    """Summarise what the session holds about the customer, in the customer's own terms."""
    context = context or {}
    lines = []
    if context.get("attributes"):
        lines.append("From your spending: " + ", ".join(context["attributes"]))
    stated = []
    for item in context.get("constraints") or []:
        if not isinstance(item, dict) or not item.get("label"):
            continue
        who = str(item.get("for") or "").strip()
        label = str(item["label"])
        stated.append(f"{label} ({who})" if who and who.lower() not in ("household", "customer", "family") else label)
    if stated:
        lines.append("What you told me: " + ", ".join(stated))
    if context.get("budget_ceiling") is not None:
        lines.append(f"Your indicative budget: {context.get('currency', '')}{int(context['budget_ceiling']):,}")
    remembered = [line for line in answer_memory_recall(context).split("\n- ")[1:]]
    if remembered:
        lines.append("Remembered from earlier conversations: " + "; ".join(remembered))
    if not lines:
        return "I don't know much about you yet. Connect your accounts and tell me what you need in a home."
    return "Here's what I know about you so far:\n- " + "\n- ".join(lines)

def _requirement_turn(question: str, context: dict | None = None) -> str:
    """Give Dream just enough prior state to resolve references in the current message."""
    constraints = (context or {}).get("constraints") or []
    prior = [
        {
            key: item.get(key)
            for key in ("for", "label", "value", "quote")
            if item.get(key)
        }
        for item in constraints
        if isinstance(item, dict)
    ]
    if not prior:
        return question
    return (
        "Use these existing requirements only to resolve references such as 'her', "
        "'it', or 'there'; do not save them again:\n"
        f"{json.dumps(prior, ensure_ascii=False)}\n"
        "Current customer message (copy this message's exact words into quote):\n"
        f"{question}"
    )


# The banker leads the requirements interview. The reply is built here from what Dream saved, not
# written by the model: Nova referred to the customer in the third person ("her daughter's school")
# and never asked for anything, so Module 1's script had participants volunteer details nobody had
# requested. Each reply confirms what was saved, then asks for the next thing still missing.
_GENERIC_LABELS = {"school", "secondary school", "high school", "new school", "station", "train station"}
# Fixed facts, so the banker can say where a named school is. Only areas the suburb data contains.
SCHOOL_AREAS = {"wellsway school": ("Keynsham", ("Saltford", "Whitchurch"))}
_PRONOUNS = {"daughter": "she", "son": "he"}


def _named(constraint: dict) -> bool:
    return str(constraint.get("label") or "").strip().lower() not in _GENERIC_LABELS


def _whose(constraint: dict) -> str:
    who = str(constraint.get("for") or "household").strip()
    return "your" if who.lower() in ("household", "customer", "family", "") else f"your {who.lower()}'s"


def _confirm(saved: list) -> str:
    """One sentence, second person, naming what this turn saved."""
    by_kind = {c.get("subtype"): c for c in saved}
    school, station = by_kind.get("school_proximity"), by_kind.get("station_proximity")
    if school and not _named(school):
        return f"Got it: a home within walking distance of {_whose(school)} new school."
    if school:
        label = str(school["label"]).strip()
        area = SCHOOL_AREAS.get(label.lower())
        where = f" It's in {area[0]}, with {' and '.join(area[1])} close by." if area else ""
        return f"{label}, noted.{where}"
    if station:
        label = str(station.get("label") or "").strip()
        if _named(station):
            label = label if "station" in label.lower() else f"{label} station"
            return f"{label}, noted."
        return "Got it: a station within walking distance."
    parts = []
    if "garden" in by_kind:
        quote = str(by_kind["garden"].get("quote") or "").lower()
        parts.append("a proper garden for your Labrador" if "labrador" in quote else "a proper garden")
    if "noise" in by_kind:
        parts.append("a quiet street")
    if not parts:
        parts = [str(c.get("label")) for c in saved if c.get("label")]
    text = " and ".join(parts)
    return f"{text[:1].upper()}{text[1:]}, noted."


def _next_question(known: list) -> str:
    """Ask for the first thing the interview still lacks."""
    by_kind = {c.get("subtype"): c for c in known}
    school, station = by_kind.get("school_proximity"), by_kind.get("station_proximity")
    if school and not _named(school):
        pronoun = _PRONOUNS.get(str(school.get("for") or "").lower(), "they")
        return f"Which school will {pronoun} be going to?"
    if not station:
        return "How does the family get around? Do you need to be near a station?"
    if not _named(station):
        return "Which station would you use?"
    if not ({"garden", "noise", "parking", "space"} & set(by_kind)):
        return "Anything about the home itself, like a garden, parking or a quiet street?"
    return "That's what I need to start. Want me to show you areas that fit?"


def _interview_reply(saved: list, prior: list) -> str:
    known = {c.get("id") or c.get("subtype"): c for c in prior if isinstance(c, dict)}
    known.update({c.get("id") or c.get("subtype"): c for c in saved})
    return f"{_confirm(saved)} {_next_question(list(known.values()))}"


def answer_stated_requirement(
    question: str,
    customer_id: str,
    context: dict | None = None,
) -> str:
    """Send a stated preference directly to Dream so persistence is not optional."""
    result = dream_agent(
        question=_requirement_turn(question, context),
        customer_id=customer_id,
    )
    if not isinstance(result, dict):
        return str(result)
    saved = [c for c in result.get("stated_constraints") or [] if isinstance(c, dict)]
    if saved:
        return _interview_reply(saved, (context or {}).get("constraints") or [])
    return str(result.get("summary") or "Got it — I’ll keep that requirement in mind.")


# A question about the customer's own figures goes straight to Finance. Left to the orchestrator,
# "What income and savings figures is my ceiling based on?" reached Dream about one time in three
# (2026-10-05), and Dream refused; a refusal in the history then made every later ask repeat it. Only
# when this readiness band offers Finance at all, so the gate route() teaches still holds.
_FIGURE_WORDS = re.compile(r"\b(income|savings?|deposit|borrow\w*|ceiling|salary|earn\w*)\b", re.IGNORECASE)
_PLACE_WORDS = re.compile(r"\b(homes|houses|properties|listings|areas?|suburbs?|look at|walking)\b", re.IGNORECASE)


def is_figures_question(question: str) -> bool:
    """Whether the customer is asking about their own financial figures, and nothing else."""
    question = question or ""
    return bool(
        _FIGURE_WORDS.search(question)
        and not _PLACE_WORDS.search(question)
        and not is_stated_requirement(question)
    )


def figures_shortcut_allowed(readiness: int) -> bool:
    return finance_agent in route("", readiness)


def answer_figures_question(question: str, customer_id: str, context: dict | None = None) -> str:
    """Ask Finance directly, with the session brief, and return its answer."""
    result = finance_agent(question=_brief(question, customer_id, context), customer_id=customer_id)
    if isinstance(result, dict):
        return str(result.get("summary") or "")
    return str(result)


# 4. A question about walking, which chat.py asks before it calls the Runtime ---
# Narrower than "a question about property" on purpose: "show me houses" says nothing about
# walking. chat.py uses this to restate the per-property measurement rule on the customer's own
# turn, so a false positive here would staple walk-times instructions onto a question that has
# none. Plain word lists rather than one long regex, matched on word boundaries so "homeowner"
# is not "home".
#
# "commute" and "commutable" were in this list until 2026-10-12. A commute is the train or car
# journey the suburb scores already cover, not a walk the walk-times tool can measure; on the
# dry run the appended rule made the Module 3 orchestrator answer a commute question with "I have
# no walk-times tool".
_WALK_WORDS = ("walk", "walks", "walking", "walkable")


def _any_word(words: tuple, text: str) -> bool:
    """True when text contains any of these words whole.

    Word boundaries matter here: "walk" must not match "boardwalk", and "home" must not match
    "homeowner". One regex built from the tuple rather than a loop, so the scan is single-pass.
    """
    return re.search(r"\b(" + "|".join(words) + r")\b", text) is not None


def asks_about_walking(question: str) -> bool:
    """True when the question is about getting somewhere on foot.

    Called by chat.py (_augment_walk_question) before the turn is forwarded to the Runtime. On
    True, chat.py appends the per-property measurement rule to the customer's own words - a rule
    on the user turn gets followed, and the same rule buried in the system prompt does not.

    Deliberately narrower than "is this about property": "show me houses" says nothing about
    walking, and a false positive staples walk-times instructions onto a question that never
    asked for them.
    """
    return _any_word(_WALK_WORDS, question.lower())


# 4b. A question that asks for homes AND what they can afford, in one breath -------------------
# Module 3's headline question is "what can we actually afford - and which homes should we actually
# look at?". On the 2026-10 dry run the orchestrator answered the first half with Finance's mortgage
# products and never reached Property, so the customer got loan names instead of homes. chat.py uses
# this to put the two-part instruction on the turn itself; see _augment_homes_question there.
_BUDGET_WORDS = ("afford", "affordable", "budget", "borrow", "lend", "ceiling", "price range")
_HOME_WORDS = ("home", "homes", "house", "houses", "property", "properties", "listing", "listings")


def asks_for_homes_within_budget(question: str) -> bool:
    """True when one question asks both what they can afford and which homes to look at."""
    text = (question or "").lower()
    return _any_word(_BUDGET_WORDS, text) and _any_word(_HOME_WORDS, text)


# 4c. A question about what a home is worth --------------------------------------------------------
# Module 2's swap page rests on the answer naming its source: "£200,900 from the Domuval AVM, anchored
# on the asking price" before the swap, "£230,500 from the Valtrove AVM, based on 7 comparables" after.
# On the 2026-10 dry run the first answer gave a figure and no provider, so the reviewer could not see
# the swap. chat.py puts the reporting rule on the turn; see _augment_valuation_question there.
_VALUATION_WORDS = ("valuation", "valued", "worth", "fairly priced", "fair price", "overpriced",
                    "underpriced", "asking price", "priced")


def asks_for_valuation(question: str) -> bool:
    """True when the customer asks what a listing is worth or whether its price is fair."""
    return _any_word(_VALUATION_WORDS, (question or "").lower())


# 5. The entry point: one question in, one answer out -------------------------
def build_banker(readiness: int = 100, mcp_client=None, monolith_prompt: str = "") -> Agent:
    """Build the agent that answers, holding only what this readiness allows.

    Before Module 3.4 it is one do-everything agent: handed the Runtime's Gateway client, it
    discovers all fourteen tools and holds every one of them on every turn. After Module 3.4 it
    is the orchestrator, holding agents instead of tools. Compare run() in _runtime.py: there,
    tools=[t(collected) for t in tools] is a list of partner-API tools; here, tools=route(...) is
    a list of agents. Nothing else differs, and the model cannot tell which it is holding - it
    sees tools with descriptions either way.

    mcp_client and monolith_prompt come from the Runtime (backend/agentcore/agent.py), which
    passes them either way. The API Lambda passes neither.

    Two callers, and they want different things: agent.py builds one of these per session for
    the Runtime, and ask() in this file builds one per question for the Lambda fallback.
    """
    # TODO Module 3.4: replace the whole return below with the orchestrator's own return.
    # The Gateway remains behind specialist tools; only the banker's direct access goes away.
    return Agent(
        system_prompt=monolith_prompt or BANKER_PROMPT,
        tools=[mcp_client] if mcp_client else route("", readiness),
        model=MODEL_ID,
    )


def _brief(question: str, customer_id: str, context: dict | None = None) -> str:
    """Lay out what the orchestrator already knows, then the question, as one user turn.

    On the user turn rather than inside BANKER_PROMPT, and that is a measured choice: during
    Module 2's dry run, a rule buried in a 14k-word system prompt was followed 0 times out of
    6, and the same rule put on the turn itself 6 out of 6.

    property_agent is the only specialist that takes arguments from other agents - a ceiling
    and a shortlist - because it is the only one at the end of a chain. Without them here, the
    orchestrator has to invent them.

    With nothing worth stating, this returns just the customer id and the question, so a
    session with no affordability figures and no scored areas behaves as it always did.

    Called by ask() here, and imported directly by backend/agentcore/agent.py so the Runtime
    renders the turn the same way. One brief, two hosts.
    """
    head = f"[customer:{customer_id}]"
    context = context or {}
    currency = context.get("currency", "")
    facts = []

    if context.get("budget_ceiling") is not None:
        facts.append(f"budget ceiling: {currency}{context['budget_ceiling']}")
    if context.get("priorities"):
        rendered = ", ".join(f"{name}={weight}" for name, weight in context["priorities"].items())
        facts.append(f"priorities: {rendered}")
    if context.get("neighborhoods"):
        facts.append("shortlisted areas: " + ", ".join(context["neighborhoods"]))
    if context.get("constraints"):
        labels = [item.get("label", "") if isinstance(item, dict) else str(item) for item in context["constraints"]]
        labels = [label for label in labels if label]
        if labels:
            facts.append("constraints: " + "; ".join(labels))

    if context.get("remembered_preferences"):
        facts.append(
            "remembered preferences: "
            + "; ".join(context["remembered_preferences"])
        )
    if not facts:
        return f"{head} {question}"
    return "\n".join([head, *facts, question])


def ask(question: str, customer_id: str, readiness: int = 100, context: dict | None = None) -> str:
    """Put one question to the personal banker and get one combined answer back.

    This is the fallback path, not the normal one. chat.py asks the AgentCore Runtime first and
    only calls this when the Runtime is unreachable or hands back nothing - the same
    orchestrator, run inline in the API Lambda instead of in the Runtime.

    Three things in one line: build the agent this readiness allows, render what the session
    already knows onto the turn, ask. Each call builds a fresh agent, so it begins with no
    memory of the previous question; carrying history between turns is Module 4.

    context is whatever the session already knows, and is optional. See _brief().
    """
    if is_memory_recall(question):
        return answer_memory_recall(context)
    if is_profile_summary(question):
        return answer_profile_summary(context)
    if is_stated_requirement(question):
        return answer_stated_requirement(question, customer_id, context)
    if is_figures_question(question) and figures_shortcut_allowed(readiness):
        return answer_figures_question(question, customer_id, context)
    return str(build_banker(readiness)(_brief(question, customer_id, context)))
