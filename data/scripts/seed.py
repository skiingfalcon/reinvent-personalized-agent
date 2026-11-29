"""Unified seed script. Seeds persona data to DynamoDB.

Usage:
  python3 data/scripts/seed.py --all          # Seed all personas + listings
  python3 data/scripts/seed.py --persona sarah # Seed one persona
  python3 data/scripts/seed.py --listings      # Seed listings only
"""
import argparse
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent


def main():
    parser = argparse.ArgumentParser(description="Seed data to DynamoDB")
    parser.add_argument("--all", action="store_true", help="Seed everything")
    parser.add_argument("--persona", type=str, help="Seed a specific persona by ID")
    parser.add_argument("--listings", action="store_true", help="Seed listings only")
    args = parser.parse_args()

    if not any([args.all, args.persona, args.listings]):
        parser.print_help()
        sys.exit(1)

    if args.all:
        print(f"→ Seeding config (regions, intents, profiles)...")
        subprocess.run([sys.executable, str(SCRIPTS_DIR / "seed_config.py")], check=True)

    if args.all or args.persona:
        cmd = [sys.executable, str(SCRIPTS_DIR / "seed_profiles.py")]
        if args.persona:
            cmd += ["--persona", args.persona]
        print(f"→ Seeding profiles...")
        subprocess.run(cmd, check=True)

        cmd = [sys.executable, str(SCRIPTS_DIR / "seed_transactions.py")]
        if args.persona:
            cmd += ["--persona", args.persona]
        print(f"→ Seeding transactions...")
        subprocess.run(cmd, check=True)

    if args.all or args.listings:
        print(f"→ Seeding listings...")
        subprocess.run([sys.executable, str(SCRIPTS_DIR / "seed_listings.py")], check=True)

        print(f"→ Seeding suburbs...")
        subprocess.run([sys.executable, str(SCRIPTS_DIR / "seed_suburbs.py")], check=True)

    print("✓ Done")


if __name__ == "__main__":
    main()
