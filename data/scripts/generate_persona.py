"""Generate a new persona with profile.json and transactions.json.

Usage:
  python3 data/scripts/generate_persona.py \
    --name "Alex Chen" --id alex --region au --age 35 \
    --situation "upgrader, growing family" --intent upgrade \
    --income 130000 --savings 180000 --budget 950000 \
    --traits "dog owner, car owner, school-age child, cafe culture" \
    --employer "Atlassian" --commute train
"""
import argparse
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

PERSONAS_DIR = Path(__file__).parent.parent / "personas"

# Region-specific merchants for transaction generation
MERCHANTS = {
    "uk": {"cafe": ["Costa Coffee", "Pret A Manger", "Caffe Nero"], "grocery": ["Tesco", "Sainsbury's", "Waitrose"], "fuel": ["Shell", "BP", "Esso"], "transit": ["GWR Trains", "TfL Oyster", "National Rail"], "pets": ["Pets at Home", "VetUK"], "fitness": ["PureGym", "David Lloyd"], "dining": ["Wagamama", "Nando's", "Pizza Express"], "nightlife": ["The Crown", "All Bar One", "Wetherspoons"], "childcare": ["Bright Horizons", "Little Stars Nursery"], "insurance": ["Aviva", "Direct Line", "Admiral"]},
    "au": {"cafe": ["The Grounds", "Bills", "Single O"], "grocery": ["Woolworths", "Coles", "IGA"], "fuel": ["Shell", "BP", "Ampol"], "transit": ["Opal Card", "Metro Trains", "TransLink"], "pets": ["PETstock", "Greencross Vets"], "fitness": ["Fitness First", "Anytime Fitness"], "dining": ["Chin Chin", "Grill'd", "Betty's Burgers"], "nightlife": ["The Ivy", "Baxter Inn", "Opera Bar"], "childcare": ["Goodstart Early Learning", "KindiCare"], "insurance": ["NRMA", "QBE", "Suncorp"]},
    "us": {"cafe": ["Starbucks", "Blue Bottle", "Philz Coffee"], "grocery": ["Whole Foods", "Trader Joe's", "HEB"], "fuel": ["Shell", "Chevron", "HEB Fuel"], "transit": ["MTA MetroCard", "Caltrain", "BART"], "pets": ["PetSmart", "Banfield Vet"], "fitness": ["Equinox", "Planet Fitness"], "dining": ["Chipotle", "Sweetgreen", "Shake Shack"], "nightlife": ["The Roosevelt", "Death & Co", "Whiskey Bar"], "childcare": ["KinderCare", "Bright Horizons"], "insurance": ["State Farm", "Geico", "Progressive"]},
    "sg": {"cafe": ["Common Man Coffee", "Tiong Hoe", "Nylon Coffee"], "grocery": ["FairPrice", "Cold Storage", "Sheng Siong"], "fuel": ["Shell", "SPC", "Esso"], "transit": ["EZ-Link MRT", "SimplyGo", "Grab"], "pets": ["Pet Lovers Centre", "Mount Pleasant Vet"], "fitness": ["Fitness First", "Anytime Fitness"], "dining": ["Burnt Ends", "Lau Pa Sat", "Jumbo Seafood"], "nightlife": ["Atlas Bar", "28 HongKong Street", "Zouk"], "childcare": ["My First Skool", "Pat's Schoolhouse"], "insurance": ["NTUC Income", "AIA", "Great Eastern"]},
    "fr": {"cafe": ["Cafe de Flore", "Le Comptoir", "Coutume"], "grocery": ["Carrefour", "Monoprix", "Franprix"], "fuel": ["Total", "Shell", "Esso"], "transit": ["Navigo RATP", "SNCF", "Velib"], "pets": ["Animalis", "Vetoquinol"], "fitness": ["Basic-Fit", "CMG Sports Club"], "dining": ["Le Bouillon", "Big Mamma", "Chez Janou"], "nightlife": ["Le Baron", "Experimental Cocktail", "Rosa Bonheur"], "childcare": ["Creche Municipale", "People&Baby"], "insurance": ["AXA", "MAIF", "Groupama"]},
}

REGION_MULTIPLIERS = {"uk": 4.5, "au": 6, "us": 4, "sg": 5, "fr": 5.5}
REGION_DEPOSIT_PCT = {"uk": 0.15, "au": 0.20, "us": 0.20, "sg": 0.25, "fr": 0.10}


def generate_transactions(args):
    """Generate 3 months of transactions based on traits and region."""
    region = args.region
    merchants = MERCHANTS[region]
    monthly_income = args.income / 12
    transactions = []

    today = datetime.now()
    for month_offset in range(3):
        month_start = today - timedelta(days=30 * (month_offset + 1))

        # Salary
        transactions.append({"category": "salary", "amount": round(monthly_income), "merchant": args.employer, "date": (month_start + timedelta(days=random.randint(0, 2))).strftime("%Y-%m-%d"), "recurring": True})

        # Savings transfer
        if args.savings > 0:
            monthly_save = round(monthly_income * random.uniform(0.10, 0.20))
            transactions.append({"category": "savings_transfer", "amount": -monthly_save, "merchant": "Savings Account", "date": (month_start + timedelta(days=1)).strftime("%Y-%m-%d"), "recurring": True})

        # Rent or mortgage
        rent = round(monthly_income * 0.30)
        transactions.append({"category": "rent", "amount": -rent, "merchant": "Landlord" if args.intent == "first_home" else "Mortgage DD", "date": (month_start + timedelta(days=1)).strftime("%Y-%m-%d"), "recurring": True})
        if args.intent != "first_home":
            transactions[-1]["category"] = "mortgage"

        # Trait-based transactions
        traits = [t.strip().lower() for t in args.traits.split(",")]

        if "dog owner" in traits or "pet owner" in traits:
            for _ in range(random.randint(2, 4)):
                transactions.append({"category": "pets", "amount": -round(random.uniform(15, 60)), "merchant": random.choice(merchants["pets"]), "date": (month_start + timedelta(days=random.randint(3, 28))).strftime("%Y-%m-%d"), "recurring": False})

        if "cafe culture" in traits:
            for _ in range(random.randint(8, 15)):
                transactions.append({"category": "cafe", "amount": -round(random.uniform(4, 8)), "merchant": random.choice(merchants["cafe"]), "date": (month_start + timedelta(days=random.randint(1, 28))).strftime("%Y-%m-%d"), "recurring": False})

        if "car owner" in traits:
            for _ in range(random.randint(2, 4)):
                transactions.append({"category": "transport", "amount": -round(random.uniform(40, 80)), "merchant": random.choice(merchants["fuel"]), "date": (month_start + timedelta(days=random.randint(3, 28))).strftime("%Y-%m-%d"), "recurring": False})

        if "school-age child" in traits or "childcare" in traits:
            transactions.append({"category": "childcare", "amount": -round(random.uniform(800, 2000)), "merchant": random.choice(merchants["childcare"]), "date": (month_start + timedelta(days=1)).strftime("%Y-%m-%d"), "recurring": True})

        if "active" in traits or "fitness" in traits:
            transactions.append({"category": "fitness", "amount": -round(random.uniform(30, 80)), "merchant": random.choice(merchants["fitness"]), "date": (month_start + timedelta(days=1)).strftime("%Y-%m-%d"), "recurring": True})

        if "nightlife" in traits or "social" in traits:
            for _ in range(random.randint(3, 6)):
                transactions.append({"category": "nightlife", "amount": -round(random.uniform(20, 60)), "merchant": random.choice(merchants["nightlife"]), "date": (month_start + timedelta(days=random.randint(4, 28))).strftime("%Y-%m-%d"), "recurring": False})

        if "diner" in traits or "dining" in traits:
            for _ in range(random.randint(3, 5)):
                transactions.append({"category": "dining", "amount": -round(random.uniform(25, 70)), "merchant": random.choice(merchants["dining"]), "date": (month_start + timedelta(days=random.randint(3, 28))).strftime("%Y-%m-%d"), "recurring": False})

        # Commute
        if args.commute == "train":
            for day in range(random.randint(10, 15)):
                transactions.append({"category": "transport", "amount": -round(random.uniform(8, 25)), "merchant": random.choice(merchants["transit"]), "date": (month_start + timedelta(days=day + 1)).strftime("%Y-%m-%d"), "recurring": True})
        elif args.commute == "transit":
            for day in range(random.randint(15, 22)):
                transactions.append({"category": "transport", "amount": -round(random.uniform(2, 6)), "merchant": merchants["transit"][0], "date": (month_start + timedelta(days=day + 1)).strftime("%Y-%m-%d"), "recurring": True})

        # Groceries (everyone)
        for _ in range(random.randint(4, 8)):
            transactions.append({"category": "grocery", "amount": -round(random.uniform(30, 120)), "merchant": random.choice(merchants["grocery"]), "date": (month_start + timedelta(days=random.randint(1, 28))).strftime("%Y-%m-%d"), "recurring": False})

        # Subscriptions
        transactions.append({"category": "subscription", "amount": -15, "merchant": "Netflix", "date": (month_start + timedelta(days=5)).strftime("%Y-%m-%d"), "recurring": True})
        transactions.append({"category": "subscription", "amount": -12, "merchant": "Spotify", "date": (month_start + timedelta(days=5)).strftime("%Y-%m-%d"), "recurring": True})

    transactions.sort(key=lambda t: t["date"], reverse=True)
    return transactions


def generate_profile(args):
    """Generate profile.json with ob_data structure."""
    multiplier = REGION_MULTIPLIERS[args.region]
    deposit_pct = REGION_DEPOSIT_PCT[args.region]
    borrowing_power = int(args.income * multiplier)
    max_property = borrowing_power + args.savings

    return {
        "id": args.id,
        "name": args.name,
        "short_name": args.name.split()[0],
        "region": args.region,
        "age": args.age,
        "situation": args.situation,
        "intent_type": args.intent,
        "max_budget": args.budget or max_property,
        "ob_data": {
            "readiness": {
                "score": min(95, 60 + (args.savings // 10000) * 5),
                "signals": [
                    {"type": "savings", "text": f"Consistent savings detected", "icon": "💰"},
                    {"type": "income", "text": f"Stable income from {args.employer}", "icon": "📈"},
                ],
                "agent_message": f"Based on your financial data, you're {'ready to buy' if args.savings > 50000 else 'building towards buying'}.",
            },
            "affordability": {
                "income": args.income,
                "savings": args.savings,
                "borrowing_power": borrowing_power,
                "max_property": max_property,
                "ltv": round((1 - args.savings / max_property) * 100, 1) if max_property > 0 else 80,
                "monthly_payment": int(borrowing_power / 300),
                "dti": round(int(borrowing_power / 300) / (args.income / 12), 2),
                "credit_score": None,
                "credit_band": None,
                "schemes": [],
            },
            "application": {"verified": [], "remaining": [], "form_fields": [], "still_required": []},
            "best_deal": {
                "rate": 4.5,
                "type": "2-year fixed",
                "monthly": int(borrowing_power / 300),
                "total_cost": int(borrowing_power / 300) * 24,
                "term": "25-year term",
                "why_right": ["Matches your risk profile", "Lowest rate for your LTV band"],
                "why_beats": ["Variable rates are higher right now", "5-year fix locks you in too long"],
                "alternatives": [],
            },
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
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Generate a new persona")
    parser.add_argument("--name", required=True, help="Full name (e.g. 'Alex Chen')")
    parser.add_argument("--id", required=True, help="Persona ID (e.g. 'alex')")
    parser.add_argument("--region", required=True, choices=["uk", "au", "us", "sg", "fr"])
    parser.add_argument("--age", type=int, required=True)
    parser.add_argument("--situation", required=True, help="Free text description")
    parser.add_argument("--intent", default="first_home", choices=["first_home", "upgrade", "refinance", "dreaming"])
    parser.add_argument("--income", type=int, required=True, help="Annual income")
    parser.add_argument("--savings", type=int, required=True, help="Current savings/deposit")
    parser.add_argument("--budget", type=int, default=0, help="Max budget (auto-calculated if 0)")
    parser.add_argument("--traits", default="", help="Comma-separated: 'dog owner, cafe culture, active'")
    parser.add_argument("--employer", default="Employer Ltd", help="Employer name for salary transactions")
    parser.add_argument("--commute", default="none", choices=["train", "transit", "car", "none"])
    args = parser.parse_args()

    persona_dir = PERSONAS_DIR / args.id
    persona_dir.mkdir(parents=True, exist_ok=True)

    # Generate profile
    profile = generate_profile(args)
    (persona_dir / "profile.json").write_text(json.dumps(profile, indent=2))
    print(f"✓ {persona_dir}/profile.json")

    # Generate transactions
    transactions = generate_transactions(args)
    (persona_dir / "transactions.json").write_text(json.dumps(transactions, indent=2))
    print(f"✓ {persona_dir}/transactions.json ({len(transactions)} transactions)")

    print(f"\nNext: add to PROFILES in backend/config.py, then run:")
    print(f"  python3 data/scripts/seed.py --persona {args.id}")


if __name__ == "__main__":
    main()
