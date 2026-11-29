"""SigV4 request signing for the AgentCore Gateway's IAM inbound auth.

The Gateway's inbound auth is AWS IAM, so the Runtime signs every MCP request
with its own role credentials. Strands builds the streamable-HTTP transport and
accepts an ``httpx.Auth``; this module provides one that SigV4-signs each
request against the ``bedrock-agentcore`` service. The Runtime role is granted
``bedrock-agentcore:InvokeGateway`` on the gateway in CDK.
"""
import os

import boto3
import httpx
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

_SERVICE = "bedrock-agentcore"
# Only sign the two headers whose values the Gateway reads for the MCP call;
# httpx adds host/content-length/user-agent itself, and leaving them out of the
# signed set keeps the signature stable regardless of what the client appends.
_SIGNED_HEADERS = ("content-type", "accept")


class SigV4HttpxAuth(httpx.Auth):
    """httpx.Auth that SigV4-signs each request with the caller's AWS credentials."""

    # Force httpx to materialise the body before auth_flow runs: SigV4 hashes it.
    requires_request_body = True

    def __init__(self, region: str, service: str = _SERVICE):
        self._region = region
        self._service = service
        self._credentials = boto3.Session().get_credentials()

    def auth_flow(self, request):
        aws_request = AWSRequest(
            method=request.method,
            url=str(request.url),
            data=request.content,
            headers={k: v for k, v in request.headers.items() if k.lower() in _SIGNED_HEADERS},
        )
        SigV4Auth(self._credentials, self._service, self._region).add_auth(aws_request)
        for key, value in aws_request.headers.items():
            request.headers[key] = value
        yield request


def gateway_sigv4_auth() -> SigV4HttpxAuth:
    """Build the signer for the Runtime's region (AWS_REGION in the Runtime env)."""
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    return SigV4HttpxAuth(region)
