"""CloudFormation Custom Resource handler for workshop setup.

Replaces `deploy.sh setup`:
  1. Create the Cognito demo user (idempotent).
  2. Seed all persona data into DynamoDB by running the packaged data/scripts/seed.py.

Runs inside stack creation and blocks CREATE_COMPLETE until done, so the App
stack's terminal status genuinely means "app is ready + seeded" — the whole
point of the CDK migration.

Packaging: the CDK Setup construct bundles the repo's `code/data` tree (personas,
listings, suburbs, regions, and scripts/) into the Lambda, and drops this file in
at the package root as `setup_handler.py`.
"""

import os
import subprocess
import sys

import boto3


def _create_demo_user() -> None:
    pool_id = os.environ["USER_POOL_ID"]
    email = os.environ.get("DEMO_EMAIL", "demo@example.com")
    password = os.environ.get("DEMO_PASSWORD", "Demo1234!")
    idp = boto3.client("cognito-idp")

    try:
        idp.admin_create_user(
            UserPoolId=pool_id,
            Username=email,
            UserAttributes=[
                {"Name": "email", "Value": email},
                {"Name": "name", "Value": "Demo User"},
            ],
            TemporaryPassword=password,
            MessageAction="SUPPRESS",
        )
        print(f"Created demo user {email}")
    except idp.exceptions.UsernameExistsException:
        print(f"Demo user {email} already exists — continuing")

    idp.admin_set_user_password(
        UserPoolId=pool_id,
        Username=email,
        Password=password,
        Permanent=True,
    )
    print("Set permanent password for demo user")


def _seed_data() -> None:
    # The data tree is packaged at the Lambda task root (personas/, scripts/,
    # *_listings.json, etc.). `seed.py --all` runs the config/profiles/
    # transactions/listings/suburbs child scripts.
    #
    # Why we run from a COPY in /tmp: seed_transactions.py writes a "save locally"
    # copy to the CWD-relative path `data/personas/<pid>/transactions.json`. On
    # Lambda, /var/task is READ-ONLY, so that open(..., "w") fails. We copy the
    # packaged data tree into writable /tmp and run the seed with that as CWD, so
    # the relative reads AND writes resolve there. The workshop's seed scripts are
    # left untouched (they still run as-is from deploy.sh on the instance); boto3
    # puts still hit the real DynamoDB tables regardless of CWD.
    import shutil

    entry = os.environ.get("SEED_ENTRYPOINT", "scripts/seed.py")
    root = os.path.dirname(os.path.abspath(__file__))  # /var/task (read-only)

    workdir = "/tmp/seedroot"
    data_dst = os.path.join(workdir, "data")
    os.makedirs(workdir, exist_ok=True)
    # Idempotent on Update re-runs.
    if os.path.exists(data_dst):
        shutil.rmtree(data_dst)
    # `data/` under CWD holds the whole tree so both the child scripts' reads
    # (data/regions.json, data/personas/<pid>/profile.json via their own
    # __file__-relative logic OR CWD-relative) and the transactions writes work.
    shutil.copytree(root, data_dst)
    seed_path = os.path.join(data_dst, entry)

    print(f"Seeding via {seed_path} --all (cwd={workdir})")
    env = dict(os.environ)
    env.setdefault("AWS_DEFAULT_REGION", env.get("AWS_REGION", "us-east-1"))
    result = subprocess.run(
        [sys.executable, seed_path, "--all"],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
    )
    print("SEED STDOUT:\n" + (result.stdout or ""))
    print("SEED STDERR:\n" + (result.stderr or ""))
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "")[-900:]
        raise RuntimeError(f"seed.py --all failed (exit {result.returncode}): {tail}")
    print("Seeding complete")


def on_event(event, context):
    request_type = event.get("RequestType")
    print(f"Setup custom resource: {request_type}")

    if request_type in ("Create", "Update"):
        _create_demo_user()
        _seed_data()
    # Delete: nothing to undo — the stack teardown removes the tables + pool.

    return {"PhysicalResourceId": "housing-ecosystem-setup"}
