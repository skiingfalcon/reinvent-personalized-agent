"""Seed suburbs data from all suburbs files to DynamoDB."""
import json
import boto3
from pathlib import Path

import os
REGION = os.environ.get("AWS_DEFAULT_REGION", "ap-southeast-2")
TABLE = "housing-ecosystem-suburbs"


def main():
    data_dir = Path(__file__).parent.parent
    ddb = boto3.resource("dynamodb", region_name=REGION)
    table = ddb.Table(TABLE)

    count = 0

    # Read the combined suburbs.json (has uk, au, us, sg, fr nested by region)
    combined_file = data_dir / "suburbs.json"
    if combined_file.exists():
        all_suburbs = json.loads(combined_file.read_text())
        for region_id, suburbs in all_suburbs.items():
            table.put_item(Item={"region_id": region_id, "suburbs": json.dumps(suburbs)})
            count += len(suburbs)

    # Read per-region files (suburbs_be.json, suburbs_es.json, etc.)
    for f in sorted(data_dir.glob("suburbs_*.json")):
        region_id = f.stem.replace("suburbs_", "")
        data = json.loads(f.read_text())
        # Per-region files are {region_id: [suburbs]} format
        suburbs = data.get(region_id, [])
        if suburbs:
            table.put_item(Item={"region_id": region_id, "suburbs": json.dumps(suburbs)})
            count += len(suburbs)

    regions_count = len(list(data_dir.glob("suburbs_*.json")))
    if combined_file.exists():
        regions_count += len(json.loads(combined_file.read_text()))
    print(f"  ✓ {count} suburbs across all regions → {TABLE}")


if __name__ == "__main__":
    main()
