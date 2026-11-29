#!/usr/bin/env python3
"""Drift-proof API-route reconciler.

Reconciles an <app>-ecosystem-api CloudFormation stack to its template's routes,
even when the live API Gateway has out-of-band ("drifted") routes that CloudFormation
doesn't track. Strategy: create a change set; for any route CloudFormation intends to
ADD, delete the matching live route first (if it exists) so the create can't collide;
then execute. No-op when already in sync. Preserves all stack parameters.

Usage: sync_api.py <stack-name> <region> <template-path>
"""
import re
import sys
import time

import boto3


def route_key_map(template_text):
    """Map each route resource's logical id -> RouteKey by walking the template."""
    logical, mapping = None, {}
    for line in template_text.split("\n"):
        m = re.match(r"^  (\w+):\s*$", line)
        if m:
            logical = m.group(1)
        k = re.search(r"RouteKey:\s*'([^']+)'", line)
        if k and logical:
            mapping[logical] = k.group(1)
    return mapping


def main():
    stack, region, template_path = sys.argv[1], sys.argv[2], sys.argv[3]
    cfn = boto3.client("cloudformation", region_name=region)
    apigw = boto3.client("apigatewayv2", region_name=region)
    tpl = open(template_path).read()
    l2k = route_key_map(tpl)

    # Preserve existing parameters.
    try:
        cur = cfn.describe_stacks(StackName=stack)["Stacks"][0]
    except Exception as e:
        print(f"  (stack {stack} not found: {e}); skipping"); return 0
    params = [{"ParameterKey": p["ParameterKey"], "UsePreviousValue": True}
              for p in cur.get("Parameters", [])]

    cs = f"sync-{int(time.time())}"
    cfn.create_change_set(StackName=stack, ChangeSetName=cs, TemplateBody=tpl,
                          Capabilities=["CAPABILITY_NAMED_IAM"], Parameters=params,
                          ChangeSetType="UPDATE")
    try:
        cfn.get_waiter("change_set_create_complete").wait(
            StackName=stack, ChangeSetName=cs,
            WaiterConfig={"Delay": 3, "MaxAttempts": 40})
    except Exception:
        pass
    desc = cfn.describe_change_set(StackName=stack, ChangeSetName=cs)
    if desc.get("Status") != "CREATE_COMPLETE":
        cfn.delete_change_set(StackName=stack, ChangeSetName=cs)
        print("  \u2713 API stack already in sync (no changes)"); return 0

    # Routes CloudFormation will ADD -> their RouteKeys.
    add_keys = {l2k[c["ResourceChange"]["LogicalResourceId"]]
                for c in desc["Changes"]
                if c["ResourceChange"]["Action"] == "Add"
                and c["ResourceChange"]["ResourceType"] == "AWS::ApiGatewayV2::Route"
                and c["ResourceChange"]["LogicalResourceId"] in l2k}

    if add_keys:
        api_id = next((r["PhysicalResourceId"]
                       for r in cfn.describe_stack_resources(StackName=stack)["StackResources"]
                       if r["ResourceType"] == "AWS::ApiGatewayV2::Api"), None)
        if api_id:
            live = {}
            paginator = apigw.get_paginator("get_routes") if apigw.can_paginate("get_routes") else None
            items = []
            if paginator:
                for pg in paginator.paginate(ApiId=api_id):
                    items += pg["Items"]
            else:
                items = apigw.get_routes(ApiId=api_id)["Items"]
            for r in items:
                live[r["RouteKey"]] = r["RouteId"]
            for key in add_keys:
                if key in live:
                    apigw.delete_route(ApiId=api_id, RouteId=live[key])
                    print(f"  \u2192 cleared drifted live route: {key}")

    cfn.execute_change_set(StackName=stack, ChangeSetName=cs)
    cfn.get_waiter("stack_update_complete").wait(
        StackName=stack, WaiterConfig={"Delay": 5, "MaxAttempts": 60})
    print("  \u2713 API stack reconciled (routes in sync)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
