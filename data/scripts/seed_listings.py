#!/usr/bin/env python3
"""Seed property listings into DynamoDB from generated JSON files.

Reads: data/{region}_listings.json (produced by generate_listings.py)
Writes: housing-ecosystem-listings table
"""
import json
import os
from pathlib import Path

import boto3
from decimal import Decimal

REGION = os.environ.get("AWS_DEFAULT_REGION", "ap-southeast-2")
TABLE = "housing-ecosystem-listings"
DATA_DIR = Path(__file__).parent.parent

# All regions with listing files
LISTING_FILES = ["uk_listings.json", "au_listings.json", "us_listings.json",
                 "sg_listings.json", "fr_listings.json", "nl_listings.json",
                 "be_listings.json", "es_listings.json", "br_listings.json"]


def _convert_decimals(obj):
    """DynamoDB requires Decimal for numbers."""
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, int):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: _convert_decimals(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_convert_decimals(i) for i in obj]
    return obj


def main():
    ddb = boto3.resource("dynamodb", region_name=REGION)
    table = ddb.Table(TABLE)

    # Clear existing
    scan = table.scan(ProjectionExpression="listing_id")
    with table.batch_writer() as batch:
        for item in scan.get("Items", []):
            batch.delete_item(Key={"listing_id": item["listing_id"]})

    # Seed from JSON files
    total = 0
    for filename in LISTING_FILES:
        filepath = DATA_DIR / filename
        if not filepath.exists():
            continue
        listings = json.load(open(filepath))
        with table.batch_writer() as batch:
            for listing in listings:
                item = {k: _convert_decimals(v) for k, v in listing.items() if v is not None}
                batch.put_item(Item=item)
        total += len(listings)
        region_code = filename.split("_")[0]
        print(f"  {region_code}: {len(listings)} listings")

    print(f"\n{total} listings seeded to {TABLE}")


if __name__ == "__main__":
    main()
