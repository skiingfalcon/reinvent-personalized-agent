#!/usr/bin/env python3
"""Seed profiles into DynamoDB from data/[persona]/profile.json files."""
import json
from pathlib import Path

import boto3

import os
REGION = os.environ.get("AWS_DEFAULT_REGION", "ap-southeast-2")
TABLE = "housing-ecosystem-profiles"

def main():
    data_dir = Path(__file__).parent.parent / "personas"
    ddb = boto3.resource("dynamodb", region_name=REGION)
    table = ddb.Table(TABLE)

    count = 0
    for profile_dir in sorted(data_dir.iterdir()):
        profile_file = profile_dir / "profile.json"
        if profile_file.exists():
            profile_id = profile_dir.name
            data = json.loads(profile_file.read_text())
            table.put_item(Item={"profile_id": profile_id, "data": json.dumps(data)})
            print(f"  Seeded: {profile_id}")
            count += 1

    print(f"\n{count} profiles seeded to {TABLE}")

if __name__ == "__main__":
    main()
