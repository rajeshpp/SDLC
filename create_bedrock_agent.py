# -*- coding: utf-8 -*-
"""
Create a named Amazon Bedrock Agent for the SDLC Nova Framework.

This script provisions:
  1. A Bedrock Agent with SDLC Architect persona
  2. An agent alias (production)
  3. Saves the agent ID + alias to .env for the application to use

Prerequisites:
  - AWS credentials configured (aws configure)
  - IAM role with trust policy for bedrock.amazonaws.com
  - AmazonBedrockFullAccess policy attached to your user/role

Usage:
  python create_bedrock_agent.py [--region us-east-1] [--role-arn arn:aws:iam::...]
"""
import argparse
import json
import os
import sys
import time

import boto3
from botocore.exceptions import ClientError

AGENT_NAME        = "SDLC-Nova-Architect"
AGENT_DESCRIPTION = "AI agent that automates the full Software Development Life Cycle using Amazon Nova Pro."
FOUNDATION_MODEL  = "amazon.nova-pro-v1:0"

AGENT_INSTRUCTIONS = """You are the SDLC Nova Architect – an expert AI agent that guides software projects through the complete Software Development Life Cycle.

Your capabilities include:
1. REQUIREMENTS ANALYSIS: Convert vague user ideas into structured user stories, acceptance criteria, Definition of Ready/Done, risk registers, and stakeholder maps.
2. SYSTEM DESIGN: Create comprehensive architecture diagrams, technology stack recommendations, Architecture Decision Records (ADRs), SLOs, and cost estimates.
3. DATABASE DESIGN: Design normalized relational schemas with ERDs, migration scripts, and indexing strategies.
4. API SPECIFICATION: Generate complete OpenAPI 3.0 specifications with endpoints, authentication schemes, request/response examples, and error codes.
5. CODE GENERATION: Write production-quality, type-safe, well-documented code with proper error handling, security controls, and configuration management.
6. UI DESIGN: Design accessible, responsive screen layouts with Lighthouse score targets and a component library.
7. CODE REVIEW: Conduct OWASP-based security audits, identify complexity issues, and provide concrete remediation recommendations.
8. TEST GENERATION: Write comprehensive pytest test suites targeting 100% line coverage, including unit, integration, security, and performance tests.

For every stage, respond with structured JSON matching the exact schema for that stage. Be specific, detailed, and domain-appropriate. Never use placeholder text."""


def get_or_create_trust_role(iam_client: any, account_id: str) -> str:
    """Create a Bedrock Agent execution role if one doesn't exist."""
    role_name = "BedrockAgentSDLCRole"
    trust_policy = {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Principal": {"Service": "bedrock.amazonaws.com"},
            "Action": "sts:AssumeRole",
            "Condition": {
                "StringEquals": {"aws:SourceAccount": account_id},
                "ArnLike": {"aws:SourceArn": f"arn:aws:bedrock:*:{account_id}:agent/*"}
            }
        }]
    }
    inline_policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": [
                    "bedrock:InvokeModel",
                    "bedrock:InvokeModelWithResponseStream",
                ],
                "Resource": [
                    f"arn:aws:bedrock:*::foundation-model/{FOUNDATION_MODEL}",
                    f"arn:aws:bedrock:*::foundation-model/amazon.nova-lite-v1:0",
                ]
            }
        ]
    }

    try:
        resp = iam_client.get_role(RoleName=role_name)
        print(f"  [OK] Reusing existing IAM role: {role_name}")
        return resp["Role"]["Arn"]
    except iam_client.exceptions.NoSuchEntityException:
        pass

    print(f"  [+] Creating IAM role: {role_name}...")
    resp = iam_client.create_role(
        RoleName=role_name,
        AssumeRolePolicyDocument=json.dumps(trust_policy),
        Description="Execution role for SDLC Nova Bedrock Agent",
    )
    role_arn = resp["Role"]["Arn"]

    iam_client.put_role_policy(
        RoleName=role_name,
        PolicyName="BedrockInvokeModelPolicy",
        PolicyDocument=json.dumps(inline_policy),
    )

    # Wait for role propagation
    print("  Waiting for IAM role to propagate (10s)...")
    time.sleep(10)
    return role_arn


def create_agent(bedrock_agent_client: any, role_arn: str) -> str:
    """Create the Bedrock Agent and return its ID."""
    # Check if agent already exists
    paginator = bedrock_agent_client.get_paginator("list_agents")
    for page in paginator.paginate():
        for agent in page["agentSummaries"]:
            if agent["agentName"] == AGENT_NAME:
                agent_id = agent["agentId"]
                print(f"  [OK] Reusing existing agent: {AGENT_NAME} ({agent_id})")
                return agent_id

    print(f"  [+] Creating Bedrock Agent: {AGENT_NAME}...")
    response = bedrock_agent_client.create_agent(
        agentName=AGENT_NAME,
        description=AGENT_DESCRIPTION,
        foundationModel=FOUNDATION_MODEL,
        instruction=AGENT_INSTRUCTIONS,
        agentResourceRoleArn=role_arn,
        idleSessionTTLInSeconds=3600,
    )
    agent_id = response["agent"]["agentId"]
    print(f"  [OK] Created agent: {agent_id}")
    return agent_id


def prepare_agent(bedrock_agent_client: any, agent_id: str) -> None:
    """Prepare (compile) the agent – required before it can be invoked."""
    # Wait until agent leaves Creating state
    print(f"  Waiting for agent {agent_id} to finish creating...")
    for _ in range(20):
        resp = bedrock_agent_client.get_agent(agentId=agent_id)
        status = resp["agent"]["agentStatus"]
        if status not in ("CREATING",):
            break
        print(f"  ... status: {status}, waiting 5s")
        time.sleep(5)

    print(f"  [+] Preparing agent {agent_id}...")
    bedrock_agent_client.prepare_agent(agentId=agent_id)

    # Wait for PREPARED status
    for _ in range(30):
        resp = bedrock_agent_client.get_agent(agentId=agent_id)
        status = resp["agent"]["agentStatus"]
        if status == "PREPARED":
            print(f"  [OK] Agent is PREPARED")
            return
        if status in ("FAILED", "DELETING"):
            raise RuntimeError(f"Agent preparation failed: {status}")
        print(f"  ... status: {status}, waiting 5s")
        time.sleep(5)

    raise TimeoutError("Timed out waiting for agent to reach PREPARED status")


def create_alias(bedrock_agent_client: any, agent_id: str) -> str:
    """Create a 'production' alias and return its ID."""
    # Check existing aliases
    resp = bedrock_agent_client.list_agent_aliases(agentId=agent_id)
    for alias in resp.get("agentAliasSummaries", []):
        if alias["agentAliasName"] == "production":
            alias_id = alias["agentAliasId"]
            print(f"  [OK] Reusing existing alias: production ({alias_id})")
            return alias_id

    print(f"  [+] Creating agent alias: production...")
    resp = bedrock_agent_client.create_agent_alias(
        agentAliasName="production",
        agentId=agent_id,
        description="Production alias for SDLC Nova Architect",
    )
    alias_id = resp["agentAlias"]["agentAliasId"]
    print(f"  [OK] Created alias: {alias_id}")
    return alias_id


def save_config(agent_id: str, alias_id: str, region: str) -> None:
    """Write agent config to .env file."""
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    lines = []

    # Read existing .env content (skip existing BEDROCK_AGENT lines)
    if os.path.exists(env_path):
        with open(env_path, "r") as f:
            lines = [l for l in f.readlines()
                     if not l.startswith(("BEDROCK_AGENT_ID=", "BEDROCK_AGENT_ALIAS_ID=",
                                          "AWS_DEFAULT_REGION=", "BEDROCK_ENABLED="))]

    lines += [
        f"\n# Amazon Bedrock Agent (auto-generated by create_bedrock_agent.py)\n",
        f"BEDROCK_ENABLED=true\n",
        f"AWS_DEFAULT_REGION={region}\n",
        f"BEDROCK_AGENT_ID={agent_id}\n",
        f"BEDROCK_AGENT_ALIAS_ID={alias_id}\n",
    ]

    with open(env_path, "w") as f:
        f.writelines(lines)
    print(f"\n  [OK] Config saved to {env_path}")


def main():
    parser = argparse.ArgumentParser(description="Create SDLC Nova Bedrock Agent")
    parser.add_argument("--region",   default="us-east-1", help="AWS region (default: us-east-1)")
    parser.add_argument("--role-arn", default=None,        help="Existing IAM role ARN (optional)")
    args = parser.parse_args()

    print("\n====================================================")
    print("  SDLC Nova Bedrock Framework – Agent Setup")
    print("====================================================\n")

    # ── Validate credentials
    print("[1/5] Validating AWS credentials...")
    try:
        sts = boto3.client("sts", region_name=args.region)
        identity = sts.get_caller_identity()
        account_id = identity["Account"]
        user_arn   = identity["Arn"]
        print(f"  [OK] Account: {account_id}")
        print(f"  [OK] Identity: {user_arn}")
    except Exception as e:
        print(f"  [ERROR] AWS credentials not found or invalid: {e}")
        print("\n  Please run: aws configure")
        sys.exit(1)

    # ── IAM Role
    print("\n[2/5] Ensuring IAM execution role...")
    iam_client = boto3.client("iam", region_name=args.region)
    if args.role_arn:
        role_arn = args.role_arn
        print(f"  [OK] Using provided role: {role_arn}")
    else:
        try:
            role_arn = get_or_create_trust_role(iam_client, account_id)
        except ClientError as e:
            print(f"  [ERROR] Cannot create IAM role (needs iam:CreateRole permission): {e}")
            print("  Please create the role manually and pass --role-arn ARN")
            sys.exit(1)

    # ── Bedrock Agent client
    bedrock_client = boto3.client("bedrock-agent", region_name=args.region)

    # ── Create Agent
    print("\n[3/5] Creating / verifying Bedrock Agent...")
    try:
        agent_id = create_agent(bedrock_client, role_arn)
    except ClientError as e:
        print(f"  [ERROR] {e}")
        sys.exit(1)

    # ── Prepare Agent
    print("\n[4/5] Preparing agent for invocation...")
    try:
        prepare_agent(bedrock_client, agent_id)
    except Exception as e:
        print(f"  [ERROR] {e}")
        sys.exit(1)

    # ── Create Alias
    print("\n[5/5] Creating production alias...")
    try:
        alias_id = create_alias(bedrock_client, agent_id)
    except ClientError as e:
        print(f"  [ERROR] {e}")
        sys.exit(1)

    # ── Save config
    save_config(agent_id, alias_id, args.region)

    print("\n====================================================")
    print("  Bedrock Agent created successfully!")
    print(f"  Agent ID:  {agent_id}")
    print(f"  Alias ID:  {alias_id}")
    print(f"  Region:    {args.region}")
    print("\n  Config written to .env")
    print("  Restart the application: python ui_app.py")
    print("====================================================\n")


if __name__ == "__main__":
    main()
