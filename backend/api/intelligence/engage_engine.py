"""Engage engine — figure out what to SAY to the customer.

Communication intelligence: decides what to say, when, and how based on state.
Extends to proactive messages, personalised nudges, tone adaptation.

EXPORTED:
  build_system_prompt(state)              → context-rich prompt for agent
  build_proactive_message(event, state)   → {text, suggestions} after events
"""
from config import PROACTIVE_MESSAGES, RATE_SAVING_FACTOR


def build_system_prompt(state: dict) -> str:
    """Assemble context-rich system prompt for the chat agent.

    Combines profile, affordability, memories, life profile, and knowledge gaps
    into a single prompt that guides the agent's tone and responses.
    """
    from memory import recall_memories

    profile = state.get("profile", {})
    parts = [
        f"You are a home buying assistant speaking with {profile.get('short_name', 'there')}.",
        "RULES: Keep responses to 2-3 sentences max. Ask ONE question at most. Listen more than you speak. Use **bold** for key numbers. Never mention internal mechanics.",
        """CONVERSATION UPDATES:
- When the customer states a housing requirement or preference, call update_session BEFORE replying.
- Save only the new or changed constraints from this message. Use stable slug IDs.
- Treat need/must/essential as "must", ideally/prefer as "nice_to_have", and otherwise use "important".
- Preserve the customer's wording in quote and set source to "conversation".
- A school, station, timeline, yard/garden, parking, quiet/noise, space, pet, or budget statement is a constraint even when no exact number is given.
- Return only the final customer-facing response. Never reveal private reasoning, planning, tool selection, or phrases such as "I should inform the user".""",
    ]
    readiness = state.get("readiness")
    if readiness:
        parts.append(f"Readiness score: {readiness['score']}/100.")
    affordability = state.get("affordability")
    if affordability:
        currency = state["region_config"]["currency"]
        parts.append(f"Affordability: income {currency}{affordability['income']:,}, max property {currency}{affordability['max_property']:,}.")
    if not readiness and not affordability:
        parts.append("""The user hasn't connected accounts yet. Guide them naturally:
- If they say what they're looking for, acknowledge it warmly and extract any constraints.
- Then offer to connect: "To show you what fits your budget, can I connect to your bank accounts? One click, no forms."
- Don't explain what Open Banking is unless asked.
- Don't ask them to say a specific phrase. Just offer and accept any confirmation.""")

    memories = recall_memories(state, max_results=5)
    if memories:
        parts.append(f"\nFrom previous interactions:\n" + "\n".join(f"- {m}" for m in memories))
        parts.append("Use these memories to personalise your response — reference what you know about them.")

    life_profile = state.get("life_profile")
    if life_profile:
        attrs = [a["label"] for a in life_profile.get("attributes", [])[:4]]
        parts.append(f"Life profile: {', '.join(attrs)}. They have a full profile — help them explore suburbs, properties, or finance.")
    elif readiness and not life_profile:
        parts.append("They've connected accounts but no life profile yet. Offer: \"I can also read your spending to understand your lifestyle. Shall I?\"")

    gaps = [g for g in state.get("gaps", []) if not g.get("resolved")]
    if gaps:
        gap_prompts = [f"- \"{g['question']}\" (why: {g['value']})" for g in gaps[:3]]
        parts.append(f"\nYou have knowledge gaps. Naturally weave ONE of these questions into your response when relevant:\n" + "\n".join(gap_prompts))
        parts.append("Don't ask all at once. Ask one per conversation turn. Explain why you're asking.")

    return "\n".join(parts)


def build_proactive_message(event_type: str, state: dict) -> dict | None:
    """Generate a contextual chat message after a workflow completes.

    Decides what to tell the user based on what just happened and their current state.
    Opens the chat with a nudge like "Your readiness score is 85 — want me to show options?"
    """
    proactive = PROACTIVE_MESSAGES.get(event_type)
    currency = state["region_config"]["currency"]

    if not proactive and event_type == "salary_increase":
        affordability = state.get("affordability")
        if affordability:
            proactive = {
                "text": f"I noticed your income just increased to **{currency}{affordability['income']:,}**. This boosts your borrowing power to **{currency}{affordability['borrowing_power']:,}** — you can now afford properties up to {currency}{affordability['max_property']:,}. Want me to update your search?",
                "suggestions": ["Update my search", "What new properties can I see?", "Keep my current budget"],
            }

    if not proactive and event_type == "connect_open_banking":
        readiness = state.get("readiness")
        if readiness:
            score = readiness.get("score", 0)
            if score >= 80:
                text = f"I've analysed your transaction history. Your readiness score is **{score}/100** — you're ready to buy! Want me to show you what you can afford?"
                suggestions = ["Yes, show me", "How did you calculate that?", "Search for properties"]
            elif score >= 50:
                text = f"I've analysed your accounts. Your readiness score is **{score}/100** — you're building towards buying but not quite there yet. Want me to help you get ready faster?"
                suggestions = ["How can I get ready?", "What's my timeline?", "What can I afford now?"]
            else:
                text = f"I've connected your accounts. Your readiness score is **{score}/100** — you're early in your journey. Let me show you what you need to do."
                suggestions = ["What do I need?", "How much should I save?", "When could I buy?"]
            proactive = {"text": text, "suggestions": suggestions}

    if not proactive and event_type in ("rate_change", "time_advance_6m"):
        affordability = state.get("affordability")
        monthly_payment = affordability["monthly_payment"] if affordability else 1200
        saving = int(monthly_payment * RATE_SAVING_FACTOR)
        central_bank = state["region_config"]["terminology"]["central_bank"]
        text = f"Your fixed rate is expiring soon. I've been monitoring the market — you could save **{currency}{saving}/month** by switching. Want me to show you your options?"
        if event_type == "rate_change":
            text = f"Heads up — the {central_bank} just cut rates. Based on your current mortgage, you could save **{currency}{saving}/month** by switching. Want me to show you your options?"
        proactive = {"text": text, "suggestions": ["Show me options", "What's my property worth now?", "Remind me later"]}

    if proactive:
        proactive = {**proactive, "text": proactive["text"].format(currency=currency)}
    return proactive
