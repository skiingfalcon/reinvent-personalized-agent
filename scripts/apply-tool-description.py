#!/usr/bin/env python3
"""Copy an MCP tool's docstring into the Gateway target that advertises it.

Every tool has two descriptions and they serve different readers:

  - the docstring in backend/mcp_server/index.py, for the next engineer to open the file
  - "description" in backend/mcp_server/targets/<tool>.json, which is what a model reads when it
    decides whether to call the tool

The second one is the one that changes agent behaviour. Gateway advertises the schema a target was
registered with and never introspects the Lambda, so editing the docstring alone has no effect on
tool selection. This script carries the docstring across, keeping one source of truth.

Usage:
    python3 scripts/apply-tool-description.py get_walk_times
"""

import argparse
import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent

# A docstring that still contains any of these is exercise scaffolding, not a description. The
# specification tests refuse it for the same reason: registering it would tell the model nothing.
SCAFFOLDING = ("todo", "notimplementederror", "module 2.2")


def main():
    parser = argparse.ArgumentParser(description="Copy a tool's docstring into its Gateway target.")
    parser.add_argument("tool", help="tool name, for example get_walk_times")
    parser.add_argument(
        "--target",
        help="path to the target JSON (default: backend/mcp_server/targets/<tool>.json)",
    )
    args = parser.parse_args()

    sys.path.insert(0, str(REPO / "backend" / "mcp_server"))
    import index

    handler = getattr(index, f"tool_{args.tool}", None)
    if handler is None:
        sys.exit(f"There is no tool_{args.tool} in backend/mcp_server/index.py - implement it first.")

    doc = " ".join((handler.__doc__ or "").split())
    if not doc:
        sys.exit(f"tool_{args.tool} has no docstring. Write the description first - that is the exercise.")
    if any(marker in doc.lower() for marker in SCAFFOLDING):
        sys.exit("That is still the exercise scaffolding, not a description. Rewrite the docstring first.")

    default_target = REPO / "backend" / "mcp_server" / "targets" / f"{args.tool}.json"
    path = pathlib.Path(args.target) if args.target else default_target
    if not path.is_file():
        sys.exit(f"No target file at {path}")

    target = json.loads(path.read_text())
    try:
        payload = target["mcp"]["lambda"]["toolSchema"]["inlinePayload"]
    except (KeyError, TypeError):
        sys.exit(f"{path} is not an MCP Lambda target with an inline tool schema.")

    entry = next((item for item in payload if item.get("name") == args.tool), None)
    if entry is None:
        sys.exit(f"{path} does not register a tool named {args.tool}.")

    entry["description"] = doc
    path.write_text(json.dumps(target, indent=2) + "\n")

    print(f"Updated {path}\n")
    print(f"The model will read:\n\n{doc}\n")


if __name__ == "__main__":
    main()
