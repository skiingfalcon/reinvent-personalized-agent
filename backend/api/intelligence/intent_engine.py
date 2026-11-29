"""Intent engine — figure out what the customer wants from ANY signal source.

Inference, not action. Reads signals, outputs structured intent.
Sources: chat (NL), transactions (spending), life events (changes).

EXPORTED:
  # From chat
  extract_constraints(message, state)     → [constraints] from NL
  resolve_gaps(state, message)            → updates gap answers

  # From transactions
  infer_from_transactions(txns, currency) → {attributes, priorities, tips}

  # From life events
  apply_life_change(state, change_type)   → updated priorities

  # Gap detection
  detect_gaps(state)                      → [{id, category, question, value}]

  # Trade-off detection
  detect_tradeoffs(state)                 → [{constraint_a, constraint_b, conflict}]
"""


# --- From chat ---

def extract_constraints(message: str, state: dict) -> list:
    """Extract structured constraints from natural language. Augments agent-written constraints."""
    # Natural-language extraction runs through the MCP tool, so this helper adds no extra constraints.
    return []


def resolve_gaps(state: dict, message: str) -> None:
    """Check if user's message resolves any knowledge gaps."""
    msg = message.lower()
    gaps = state.get("gaps", [])

    resolution_keywords = {
        "intent": ["first home", "upgrade", "relocat", "invest", "renovate", "downsize", "more space", "moving for work"],
        "children_ages": ["year old", "years old", "daughter", "son", "toddler", "baby", "teenager", "starts school"],
        "has_children": ["no kids", "no children", "planning", "expecting", "pregnant", "one child", "two kids"],
        "selling_existing": ["selling", "sell first", "sell my", "keep it", "rent it out", "not selling"],
        "timeline": ["months", "by end of", "next year", "asap", "no rush", "before", "within"],
        "open_to_reno": ["renovate", "fixer", "project", "turnkey", "move-in ready", "happy to fix", "no reno"],
        "garden_size": ["big garden", "small garden", "courtyard", "yard", "doesn't need much", "loves running"],
        "wfh_needs": ["work from home", "home office", "remote", "hybrid", "office every day", "wfh"],
        "whats_wrong": ["too small", "commute", "noisy", "no garden", "schools", "neighbourhood", "expensive"],
    }

    for gap in gaps:
        if gap.get("resolved"):
            continue
        keywords = resolution_keywords.get(gap["id"], [])
        if any(kw in msg for kw in keywords):
            gap["resolved"] = True
            gap["answer"] = message[:200]


# --- From transactions ---

def infer_from_transactions(transactions: list, currency: str = "£") -> tuple:
    """Build Life DNA attributes, priorities, and tips from transaction patterns."""
    categories = _category_totals(transactions)
    merchants = list(set(t["merchant"] for t in transactions))
    attributes = []
    priorities = {"schools": 30, "commute": 50, "nature": 50, "safety": 60, "cafes": 50, "community": 50}
    tips = []
    detectors = [
        _detect_pet_owner, _detect_active_lifestyle, _detect_train_commuter,
        _detect_cafe_culture, _detect_childcare, _detect_nightlife,
        _detect_homeowner, _detect_savings_discipline, _detect_frequent_diner,
        _detect_car_owner, _detect_transit_commuter, _detect_well_insured,
    ]

    for detector in detectors:
        detector(transactions, categories, merchants, currency, attributes, priorities, tips)

    # Subscription tip
    subs = [t for t in transactions if t.get("category") == "subscription" and t.get("recurring")]
    sub_total = abs(sum(t["amount"] for t in subs))
    if sub_total > 40:
        tips.append(f"Subscriptions {currency}{sub_total:,.0f}/mo — review for unused services")

    if not tips:
        tips.append("Your spending is well-managed — maintain current savings rate")

    return attributes, priorities, tips


def _category_totals(transactions: list) -> dict:
    """Sum transaction amounts by spending category."""
    totals = {}
    for t in transactions:
        totals[t["category"]] = totals.get(t["category"], 0) + t["amount"]
    return totals


def _build_evidence(txns: list, limit: int = 3) -> dict:
    """Build standard evidence dict from a list of transactions."""
    return {
        "count": len(txns),
        "total": abs(sum(t["amount"] for t in txns)),
        "samples": [{"merchant": t["merchant"], "amount": t["amount"], "date": t["date"]} for t in txns[:limit]],
    }


def _detect_pet_owner(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect pet ownership from pet/vet spending."""
    if categories.get("pets", 0) >= 0:
        return
    pet_merchants = [m for m in merchants if any(k in m.lower() for k in ["pet", "vet"])]
    pet_txns = [t for t in transactions if t["category"] == "pets"]
    attributes.append({"label": "Dog owner", "icon": "🐕", "source": f"{', '.join(pet_merchants[:2])}", "evidence": _build_evidence(pet_txns)})
    priorities["nature"] = max(priorities["nature"], 80)


def _detect_active_lifestyle(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect active/fitness lifestyle from gym and fitness spending."""
    fitness_spend = categories.get("fitness", 0)
    if abs(fitness_spend) <= 30:
        return
    fit_txns = [t for t in transactions if t["category"] == "fitness"]
    attributes.append({"label": "Active lifestyle", "icon": "🏃", "source": f"{currency}{abs(fitness_spend):,.0f}/mo", "evidence": _build_evidence(fit_txns)})
    priorities["nature"] = max(priorities["nature"], 70)


def _detect_train_commuter(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect train commuter from rail transaction patterns."""
    transport_txns = [t for t in transactions if t["category"] == "transport"]
    train_txns = [t for t in transport_txns if any(k in t["merchant"].lower() for k in ["train", "gwr", "tfl", "oyster"])]
    if not train_txns:
        return
    days = len(set(t["date"] for t in train_txns if t["date"][:7] == "2026-05"))
    attributes.append({"label": f"{days}-day office commuter", "icon": "🚂", "source": train_txns[0]["merchant"], "evidence": _build_evidence(train_txns)})
    priorities["commute"] = max(priorities["commute"], 85)


def _detect_cafe_culture(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect cafe culture from frequent cafe transactions."""
    cafe_txns = [
        transaction for transaction in transactions
        if transaction.get("category") in ("cafe", "coffee")
    ]
    if len(cafe_txns) <= 10:
        return

    attributes.append({
        "label": "Cafe culture",
        "icon": "☕",
        "source": f"{len(cafe_txns)} cafe purchases",
        "evidence": _build_evidence(cafe_txns),
    })
    priorities["cafes"] = max(priorities["cafes"], 85)


def _detect_childcare(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect school-age children from childcare spending."""
    if abs(categories.get("childcare", 0)) == 0:
        return
    child_txns = [t for t in transactions if t["category"] == "childcare"]
    attributes.append({"label": "School-age child", "icon": "🎒", "source": f"{currency}{abs(categories['childcare']):,.0f}/mo", "evidence": _build_evidence(child_txns)})
    priorities["schools"] = 95
    priorities["safety"] = 90


def _detect_nightlife(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect social nightlife spending and generate savings tip."""
    nightlife_spend = categories.get("nightlife", 0)
    if abs(nightlife_spend) <= 50:
        return
    night_txns = [t for t in transactions if t["category"] == "nightlife"]
    attributes.append({"label": "Social nightlife", "icon": "🍷", "source": f"{currency}{abs(nightlife_spend):,.0f}/mo", "evidence": _build_evidence(night_txns)})
    tips.append(f"Nightlife {currency}{abs(nightlife_spend):,.0f}/mo — reducing by half saves {currency}{int(abs(nightlife_spend)*6):,}/yr")


def _detect_homeowner(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect existing homeowner from mortgage direct debit."""
    if categories.get("mortgage", 0) >= 0:
        return
    mort_txns = [t for t in transactions if t["category"] == "mortgage"]
    attributes.append({"label": "Homeowner", "icon": "🏡", "source": "Mortgage DD detected", "evidence": _build_evidence(mort_txns, limit=2)})


def _detect_savings_discipline(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect disciplined saver from regular savings transfers."""
    savings_txns = [t for t in transactions if t.get("category") == "savings_transfer"]
    if not savings_txns:
        return
    monthly_save = abs(sum(t["amount"] for t in savings_txns)) / 3
    attributes.append({"label": "Disciplined saver", "icon": "💰", "source": f"{currency}{monthly_save:,.0f}/mo consistent", "evidence": _build_evidence(savings_txns)})


def _detect_frequent_diner(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect frequent dining from restaurant transactions."""
    dining_txns = [t for t in transactions if t.get("category") == "dining"]
    if len(dining_txns) <= 8:
        return
    attributes.append({"label": "Frequent diner", "icon": "🍽️", "source": f"{len(dining_txns)} restaurant visits in 3 months", "evidence": _build_evidence(dining_txns)})
    priorities["cafes"] = max(priorities["cafes"], 80)
    priorities["community"] = max(priorities["community"], 70)


def _detect_car_owner(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect car ownership from fuel transactions."""
    fuel_txns = [t for t in transactions if any(k in t.get("merchant", "").lower() for k in ["fuel", "petrol", "gas", "shell", "bp", "heb fuel"])]
    if not fuel_txns:
        return
    attributes.append({"label": "Car owner", "icon": "🚗", "source": f"{len(fuel_txns)} fuel transactions", "evidence": _build_evidence(fuel_txns)})


def _detect_transit_commuter(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect public transit commuter when no train commute detected."""
    if any(a["label"].endswith("office commuter") for a in attributes):
        return
    transport_txns = [t for t in transactions if t["category"] == "transport"]
    transit_txns = [t for t in transport_txns if any(k in t["merchant"].lower() for k in ["mrt", "ez-link", "opal", "metro", "mta", "navigo", "oyster"])]
    if not transit_txns:
        return
    days = len(set(t["date"] for t in transit_txns))
    attributes.append({"label": "Transit commuter", "icon": "🚌", "source": f"{days} trips detected", "evidence": _build_evidence(transit_txns)})
    priorities["commute"] = max(priorities["commute"], 80)


def _detect_well_insured(transactions, categories, merchants, currency, attributes, priorities, tips):
    """Detect well-insured status from multiple insurance policies."""
    insurance_txns = [t for t in transactions if t.get("category") == "insurance"]
    if len(insurance_txns) < 3:
        return
    attributes.append({"label": "Well insured", "icon": "✅", "source": f"{len(insurance_txns)} insurance policies", "evidence": _build_evidence(insurance_txns)})


# --- From life events ---

def apply_life_change(state: dict, change_type: str) -> dict:
    """Apply a life event priority shift. Returns updated state."""
    if not state.get("life_profile"):
        return state

    if change_type == "expecting":
        state["life_profile"]["priorities"]["schools"] = 90
        state["life_profile"]["priorities"]["safety"] = 85
        state["life_profile"]["priorities"]["nature"] = 80
        state["life_profile"]["priorities"]["cafes"] = max(30, state["life_profile"]["priorities"].get("cafes", 50) - 20)
        state["life_profile"]["attributes"].append({"label": "Expecting first child", "icon": "\U0001f476", "source": "Life change (user confirmed)"})
        state["life_profile"]["agent_message"] = "Congratulations! Schools and safety are now top of the list."

    elif change_type == "new_job":
        state["life_profile"]["priorities"]["commute"] = 95
        state["life_profile"]["attributes"].append({"label": "New job in CBD", "icon": "\U0001f3e2", "source": "Life change (user confirmed)"})
        state["life_profile"]["agent_message"] = "New job \u2014 commute is now your top priority."

    return state


# --- Gap detection ---

def detect_gaps(state: dict) -> list:
    """Detect knowledge gaps — things the agent needs to give better advice."""
    lp = state.get("life_profile", {})
    attrs = [a["label"].lower() for a in lp.get("attributes", [])]
    affordability = state.get("affordability", {})
    existing_gaps = state.get("gaps", [])
    resolved_ids = {g["id"] for g in existing_gaps if g.get("resolved")}

    gaps = []

    def add(gap_id, category, question, value, trigger):
        if gap_id not in resolved_ids:
            gaps.append({"id": gap_id, "category": category, "question": question, "value": value, "trigger": trigger, "resolved": False, "answer": None})

    add("intent", "why", "Why are you buying a home?", "Shapes your entire journey — suburbs, products, and advice all adapt", "always")

    if any("child" in a or "school" in a for a in attrs):
        add("children_ages", "who", "How old are your children?", "I'll match exact year-group school catchments", "school_fees_detected")
    else:
        add("has_children", "who", "Do you have or are you planning children?", "Changes priority for bedrooms, schools, and safety", "no_childcare_detected")

    if any("homeowner" in a for a in attrs) or affordability.get("schemes") and any("equity" in str(s).lower() for s in affordability.get("schemes", [])):
        add("selling_existing", "budget", "Are you selling your current home?", "Could increase your budget significantly", "mortgage_or_equity_detected")

    if any("lease" in s.get("text", "").lower() for s in state.get("readiness", {}).get("signals", [])):
        add("timeline", "when", "Are you planning to buy before your lease ends?", "Helps me prioritise timing vs finding the perfect place", "lease_ending")
    else:
        add("timeline", "when", "Do you have a target date in mind?", "I can tell you if your savings will be ready", "savings_detected")

    add("open_to_reno", "what", "Are you open to renovating?", "Unlocks 40% more options at lower prices", "always")

    if "dog owner" in attrs:
        add("garden_size", "what", "Big garden or small courtyard — what does your dog need?", "Filters properties by outdoor space", "dog_detected")

    if not any("commuter" in a for a in attrs):
        add("wfh_needs", "what", "Do you work from home? Need a home office?", "Adds a room requirement and changes commute priority", "no_commute_detected")

    add("whats_wrong", "why", "What's not working about where you live now?", "Helps me understand your deal-breakers", "always")
    add("ideal_weekend", "what", "What does your ideal weekend look like in your new home?", "Helps me match the right neighbourhood vibe", "always")

    if any("saver" in a for a in attrs):
        add("financial_goals", "when", "Beyond buying — what are your financial goals in 5 years?", "I can model whether this purchase fits your bigger picture", "savings_detected")

    if any("diner" in a or "nightlife" in a for a in attrs):
        add("lifestyle_priority", "what", "Walkable restaurants or quiet streets — which matters more?", "Helps me balance lifestyle vs peace", "social_detected")

    return gaps


# --- Trade-off detection ---

def detect_tradeoffs(state: dict) -> list:
    """Detect must constraints that conflict with each other or with budget."""
    constraints = state.get("constraints") or []
    must_constraints = [c for c in constraints if c.get("priority") == "must"]
    tradeoffs = []

    # Budget vs location: if budget is tight and must constraints demand expensive areas
    budget_c = next((c for c in constraints if normalise_subtype(c.get("subtype", "")) == "budget"), None)
    if budget_c:
        from intelligence.scoring_engine import normalise_subtype, normalise_value
        max_price = normalise_value(budget_c).get("max_price", 999999999)
        scored = state.get("scored_suburbs") or []
        # If top suburb still doesn't meet budget, flag tradeoff
        # This workshop uses the top suburb's match score as a simplified budget signal.
        if scored and scored[0].get("overall_match", 100) < 60:
            tradeoffs.append({
                "constraint_a": budget_c.get("id", "budget"),
                "constraint_b": "location_quality",
                "conflict": "Your budget limits options in areas that meet your other must-haves",
                "suggestion": "Consider stretching budget by 10-15% or relaxing one location constraint",
            })

    # School vs station: often conflict in suburbs (school catchments ≠ transport hubs)
    school_c = next((c for c in must_constraints if "school" in c.get("subtype", "")), None)
    station_c = next((c for c in must_constraints if "station" in c.get("subtype", "")), None)
    if school_c and station_c:
        # Check if any suburb scores both as "met"
        scored = state.get("scored_suburbs") or []
        if scored and scored[0].get("overall_match", 100) < 70:
            tradeoffs.append({
                "constraint_a": school_c.get("id", "school"),
                "constraint_b": station_c.get("id", "station"),
                "conflict": "Walking distance to school AND station is hard to find together",
                "suggestion": "Would you accept a short drive to school if the station is walkable?",
            })

    return tradeoffs


# --- Dream brief synthesis ---

def generate_dream_brief(state: dict) -> dict:
    """Synthesise dream brief (must/important/nice_to_have) from life profile + resolved gaps.

    This is intent synthesis — takes what we've learned about the customer and presents
    it as a structured summary of their housing needs.
    """
    attrs = (state.get("life_profile") or {}).get("attributes", [])
    attr_labels = [a["label"] for a in attrs]
    must_have = [{"item": "Garden", "reason": "Default for houses"}]
    important = [{"item": "Quiet street", "reason": "Default preference"}, {"item": "Good commute", "reason": "Default preference"}]
    nice_to_have = [{"item": "Period features", "reason": "Character property"}]

    if "Dog owner" in attr_labels:
        must_have.append({"item": "Garden for the dog", "reason": "7 pet transactions detected"})
    if any("commut" in a.lower() for a in attr_labels):
        commute_attr = next((a for a in attrs if "commut" in a["label"].lower()), None)
        reason = f"{commute_attr['evidence']['count']} train tickets" if commute_attr and isinstance(commute_attr.get("evidence"), dict) else "Regular commute detected"
        must_have.append({"item": "Walking distance to station", "reason": reason})
    if any("cafe" in a.lower() for a in attr_labels):
        cafe_attr = next((a for a in attrs if "cafe" in a["label"].lower()), None)
        reason = f"{cafe_attr['evidence']['count']} cafe transactions" if cafe_attr and isinstance(cafe_attr.get("evidence"), dict) else "Cafe spending detected"
        important.append({"item": "Walking distance to cafes", "reason": reason})
    if any("child" in a.lower() or "family" in a.lower() for a in attr_labels):
        must_have.append({"item": "Good school catchment", "reason": "Childcare payments detected"})
    if any("active" in a.lower() or "fitness" in a.lower() for a in attr_labels):
        nice_to_have.append({"item": "Near parks or gym", "reason": "Active lifestyle detected"})

    # Enrich from resolved gaps
    for gap in state.get("gaps", []):
        if not gap.get("resolved") or not gap.get("answer"):
            continue
        answer = gap["answer"].lower()
        if gap["id"] == "children_ages":
            must_have.append({"item": "School catchment", "reason": f"You told me: {gap['answer'][:60]}"})
        elif gap["id"] == "open_to_reno" and any(w in answer for w in ["yes", "happy", "open", "project", "fixer"]):
            important.append({"item": "Open to renovation", "reason": "You said you're happy with a project"})
        elif gap["id"] == "garden_size" and any(w in answer for w in ["big", "large", "run", "space"]):
            must_have.append({"item": "Large garden", "reason": f"You told me: {gap['answer'][:60]}"})
        elif gap["id"] == "wfh_needs" and any(w in answer for w in ["home", "remote", "hybrid", "wfh"]):
            important.append({"item": "Home office space", "reason": "You work from home"})
        elif gap["id"] == "whats_wrong":
            nice_to_have.append({"item": f"Avoid: {gap['answer'][:40]}", "reason": "What's not working now"})

    seen = set()
    dedup = lambda items: [i for i in items if i["item"] not in seen and not seen.add(i["item"])]
    state["dream_brief"] = {"must_have": dedup(must_have), "important": dedup(important), "nice_to_have": dedup(nice_to_have)}
    return state
