"""Seed config data (regions, intents, profiles) to DynamoDB config table."""

import json
import boto3
from pathlib import Path

import os

REGION = os.environ.get("AWS_DEFAULT_REGION", "ap-southeast-2")
TABLE = "housing-ecosystem-config"
DATA_DIR = Path(__file__).parent.parent


def main():
    ddb = boto3.resource("dynamodb", region_name=REGION)
    table = ddb.Table(TABLE)

    # Seed regions
    regions = json.loads((DATA_DIR / "regions.json").read_text())
    table.put_item(Item={"config_id": "regions", "data": json.dumps(regions)})
    print(f"  ✓ {len(regions)} regions → {TABLE}")

    # Seed intents
    intents = json.loads((DATA_DIR / "intents.json").read_text())
    table.put_item(Item={"config_id": "intents", "data": json.dumps(intents)})
    print(f"  ✓ {len(intents)} intents → {TABLE}")

    # Seed profiles summary
    # WHY: Old profile.json files don't have region/name fields — they were in the hardcoded config.
    # This mapping bridges old data until profiles are regenerated with generate_persona.py.
    PERSONA_REGIONS = {
        "sarah": "uk",
        "tom": "uk",
        "emma": "uk",
        "james-priya": "uk",
        "liam": "au",
        "mei": "au",
        "marcus": "us",
        "rachel": "us",
        "wei": "sg",
        "priya-sg": "sg",
        "julien": "fr",
        "claire": "fr",
    }
    PERSONA_NAMES = {
        "sarah": ("Sarah Mitchell", "Sarah"),
        "tom": ("Tom Harrison", "Tom"),
        "emma": ("Emma Chen", "Emma"),
        "james-priya": ("James & Priya", "James & Priya"),
        "liam": ("Liam O'Brien", "Liam"),
        "mei": ("Mei Zhang", "Mei"),
        "marcus": ("Marcus Johnson", "Marcus"),
        "rachel": ("Rachel & Mike", "Rachel & Mike"),
        "wei": ("Wei Lin", "Wei"),
        "priya-sg": ("Priya & Raj", "Priya & Raj"),
        "julien": ("Julien Moreau", "Julien"),
        "claire": ("Claire & Thomas", "Claire & Thomas"),
    }
    PERSONA_SITUATIONS = {
        "sarah": '"I want to buy my first home" · First-time buyer, employed, ready to buy',
        "tom": '"Am I getting the best deal?" · Remortgaging, rate expiring, property value up',
        "emma": '"I\'m thinking about buying someday" · Renting, not ready yet, building deposit',
        "james-priya": '"We need more space" · Couple, second home, self-employed + employed',
        "liam": '"I want to buy my first home" · First-time buyer, tech worker, Sydney',
        "mei": '"We need more space" · Couple, upgrading, Melbourne',
        "marcus": '"I want to buy my first home" · First-time buyer, software engineer, Austin TX',
        "rachel": '"We need more space" · Couple, upgrading, Brooklyn to suburbs',
        "wei": '"I want my own BTO flat" · First-time buyer, tech worker, applying for HDB BTO',
        "priya-sg": '"Upgrading from HDB to condo" · Couple, MOP completed, private property',
        "julien": '"Je veux acheter mon premier appartement" · Primo-accedant, CDI, Paris',
        "claire": '"On cherche une maison en banlieue" · Couple, upgrading, Paris suburbs',
    }

    profiles = {}
    personas_dir = DATA_DIR / "personas"
    for persona_dir in sorted(personas_dir.iterdir()):
        profile_file = persona_dir / "profile.json"
        if profile_file.exists():
            p = json.loads(profile_file.read_text())
            pid = p.get("id", persona_dir.name)
            name, short = PERSONA_NAMES.get(pid, (pid.title(), pid.title()))
            profiles[pid] = {
                "id": pid,
                "name": p.get("name", name),
                "short_name": p.get("short_name", short),
                "region": p.get("region", PERSONA_REGIONS.get(pid, "uk")),
                "age": p.get("age", 30),
                "situation": PERSONA_SITUATIONS.get(pid, p.get("situation", "")),
                "intent_type": p.get("intent_type", "first_home"),
                "max_budget": p.get("max_budget", 0),
            }
    table.put_item(Item={"config_id": "profiles", "data": json.dumps(profiles)})
    print(f"  ✓ {len(profiles)} profiles → {TABLE}")


if __name__ == "__main__":
    main()
