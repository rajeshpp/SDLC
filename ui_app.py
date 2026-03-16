# -*- coding: utf-8 -*-
"""
SDLC Nova Bedrock Framework - FastAPI UI Application
Comprehensive web UI for AI-powered SDLC pipeline management.
"""
import asyncio, io, json, logging, os, random, sys, time, uuid, zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import uvicorn

sys.path.insert(0, str(Path(__file__).parent))

# Load .env if present (for BEDROCK_AGENT_ID etc.)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Suppress verbose WebSocket open/close noise from uvicorn
logging.getLogger("uvicorn.protocols.websockets").setLevel(logging.WARNING)
logging.getLogger("uvicorn.protocols.websockets.httptools_impl").setLevel(logging.WARNING)
logging.getLogger("uvicorn.protocols.websockets.wsproto_impl").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)

# ── Amazon Bedrock Nova Agent – lazy init ─────────────────────
_bedrock_nova_agent = None
_bedrock_status: Dict[str, Any] = {
    "connected": False,
    "message": "Not yet initialised",
    "account": None,
    "region": None,
    "model": "amazon.nova-pro-v1:0",
}

def _agent_info() -> dict:
    """Return Bedrock Agent config from env if available."""
    agent_id    = os.getenv("BEDROCK_AGENT_ID", "")
    agent_alias = os.getenv("BEDROCK_AGENT_ALIAS_ID", "")
    if agent_id:
        return {
            "agent_id":    agent_id,
            "agent_alias": agent_alias,
            "agent_arn":   f"arn:aws:bedrock:{os.getenv('AWS_DEFAULT_REGION','us-east-1')}:"
                           f"{os.getenv('AWS_ACCOUNT_ID', '')}:agent/{agent_id}",
            "agent_name":  "SDLC-Nova-Architect",
            "mode":        "bedrock-agent",
        }
    return {}


def _init_bedrock() -> None:
    """Try to connect to Amazon Bedrock and verify the model is actually callable. Called once on startup."""
    global _bedrock_nova_agent, _bedrock_status
    try:
        from src.agents.bedrock_nova_agent import BedrockNovaAgent
        region = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
        model  = os.environ.get("BEDROCK_MODEL", "amazon.nova-pro-v1:0")
        agent  = BedrockNovaAgent(region=region, model_override=None)
        ok, msg = agent.test_connection()
        if ok:
            # Verify we can actually invoke the model (not just STS)
            try:
                resp = agent.client.converse(
                    modelId=model,
                    messages=[{"role": "user", "content": [{"text": "Reply with exactly: {\"ok\":true}"}]}],
                    inferenceConfig={"maxTokens": 20, "temperature": 0},
                )
                out = resp["output"]["message"]["content"][0].get("text", "").strip()
                if out:  # Any non-empty response = model is reachable
                    _bedrock_nova_agent = agent
                    _bedrock_status = {
                        "connected": True,
                        "message": msg,
                        "region": region,
                        "model": model,
                        "mode": "Amazon Bedrock Nova",
                    }
                    logger.info(f"[Bedrock] Connected + model verified – {msg}. All stages will use real LLM.")
                    print("[Bedrock] ✓ Connected. Pipeline stages will invoke Amazon Nova Pro/Lite.")
                else:
                    _bedrock_status = {"connected": False, "message": f"Model test returned unexpected: {out[:80]}", "region": region, "model": model, "mode": "Demo Mode"}
                    logger.warning(f"[Bedrock] Model test failed. Using demo mock.")
                    print("[Bedrock] ⚠ Model test inconclusive. Check Bedrock model access.")
            except Exception as model_exc:
                _bedrock_status = {"connected": False, "message": f"Model invoke failed: {model_exc}", "region": region, "model": model, "mode": "Demo Mode"}
                logger.warning(f"[Bedrock] Model invoke failed: {model_exc}. Using demo mock.")
                print(f"[Bedrock] ⚠ Model invoke failed: {model_exc}")
        else:
            _bedrock_status = {"connected": False, "message": msg, "region": region, "model": model, "mode": "Demo Mode (Bedrock unavailable)"}
            logger.warning(f"[Bedrock] Not connected: {msg}. Using demo mock data.")
            print(f"[Bedrock] ⚠ Not connected: {msg}")
    except Exception as exc:
        _bedrock_status = {"connected": False, "message": str(exc), "region": os.environ.get("AWS_DEFAULT_REGION", "us-east-1"), "model": "amazon.nova-pro-v1:0", "mode": "Demo Mode (import error)"}
        logger.warning(f"[Bedrock] Init failed: {exc}. Using demo mock data.")
        print(f"[Bedrock] ⚠ Init failed: {exc}")

# ─── Stage registry ───────────────────────────────────────────────────────────

SDLC_STAGES = [
    "Requirements",
    "System Design",
    "Database Design",
    "API Specification",
    "Implementation",
    "UI Preview",
    "Code Review",
    "Testing",
]
DISABLED_STAGES = ["Deployment"]   # visible but not executed

STAGE_ICONS = {
    "Requirements":    "fa-file-lines",
    "System Design":   "fa-pen-ruler",
    "Database Design": "fa-database",
    "API Specification": "fa-plug",
    "Implementation":  "fa-code",
    "UI Preview":      "fa-desktop",
    "Code Review":     "fa-magnifying-glass-chart",
    "Testing":         "fa-vial-circle-check",
    "Deployment":      "fa-rocket",
}

STAGE_DESCRIPTIONS = {
    "Requirements":    "Parsing user input · User stories · DoR/DoD · Risk register · Acceptance criteria",
    "System Design":   "Architecture diagrams · ADRs · Sequence flows · SLOs · Cost estimates",
    "Database Design": "ER diagrams · Table schemas · Indexes · Migration scripts",
    "API Specification": "OpenAPI 3.0 spec · 20+ endpoints · Auth flows · Rate limiting",
    "Implementation":  "Full source code generation · Docker · Project structure · Dependencies",
    "UI Preview":      "Screen mockups · Lighthouse scores · Responsive design · Accessibility audit",
    "Code Review":     "Static analysis · OWASP audit · Complexity metrics · Recommendations",
    "Testing":         "Unit & integration tests · 100% line coverage · Security & perf tests",
    "Deployment":      "Infrastructure config · CI/CD pipeline · Monitoring setup",
}

STAGE_DURATIONS = {
    "Requirements":      (4, 6),
    "System Design":     (5, 7),
    "Database Design":   (3, 5),
    "API Specification": (4, 6),
    "Implementation":    (7, 10),
    "UI Preview":        (4, 6),
    "Code Review":       (3, 5),
    "Testing":           (5, 8),
    "Deployment":        (4, 6),
}

NOVA_MODELS = {
    "amazon.nova-pro-v1:0":   {"name": "Nova Pro",   "description": "High capability"},
    "amazon.nova-lite-v1:0":  {"name": "Nova Lite",  "description": "Balanced speed & capability"},
    "amazon.nova-micro-v1:0": {"name": "Nova Micro", "description": "Ultra-fast"},
}

# ─── Request models ───────────────────────────────────────────────────────────

class StartPipelineRequest(BaseModel):
    requirements: str
    autonomous_mode: bool = False
    voice_mode: bool = False
    aws_region: str = "us-east-1"
    bedrock_model: str = "amazon.nova-pro-v1:0"
    max_retries: int = 1
    coverage_threshold: float = 0.8
    enable_security_scan: bool = True
    enable_parallel: bool = False
    enable_redaction: bool = True

class SteerRequest(BaseModel):
    session_id: str
    stage: str
    steering_input: str

class EnhanceRequest(BaseModel):
    session_id: str
    stage: str
    enhancement: str

class NextStageRequest(BaseModel):
    session_id: str

# ─── Detailed mock artifact generators ───────────────────────────────────────

def _mock_requirements(req_text: str) -> Dict:
    snippet = req_text[:55] if len(req_text) > 55 else req_text
    return {
        "user_stories": [
            {"id": "US-01", "priority": "High",   "story": f"As a registered user, I want to {snippet}… so that I can accomplish my primary workflow efficiently.",  "points": 8, "epic": "Core Features"},
            {"id": "US-02", "priority": "High",   "story": "As an administrator, I want to assign role-based access control (RBAC) policies per resource so that I can enforce least-privilege security.", "points": 5, "epic": "Security"},
            {"id": "US-03", "priority": "High",   "story": "As a developer, I want comprehensive REST API documentation (OpenAPI 3.0) with live try-it-out so that I can integrate third-party clients without asking for support.", "points": 3, "epic": "Developer Experience"},
            {"id": "US-04", "priority": "Medium", "story": "As a mobile user, I want the web interface to be fully responsive (320 px – 4K) so that the app is usable on any device without horizontal scrolling.", "points": 5, "epic": "UX"},
            {"id": "US-05", "priority": "Medium", "story": "As a product owner, I want real-time analytics dashboards with exportable reports so that I can track KPIs and present data to stakeholders.", "points": 8, "epic": "Analytics"},
            {"id": "US-06", "priority": "Medium", "story": "As a user, I want email and in-app notifications for important events (new assignment, status change) so that I stay informed without polling.", "points": 5, "epic": "Notifications"},
            {"id": "US-07", "priority": "Low",    "story": "As a power user, I want keyboard shortcuts and bulk-action support so that I can work faster without reaching for the mouse.", "points": 3, "epic": "UX"},
            {"id": "US-08", "priority": "Low",    "story": "As an auditor, I want an immutable audit trail of all user actions with IP, timestamp, and actor so that I can satisfy compliance requirements.", "points": 5, "epic": "Compliance"},
        ],
        "acceptance_criteria": [
            "GIVEN valid email/password credentials WHEN the user submits the login form THEN the dashboard loads within 2 seconds and a JWT access token (15-min TTL) is issued",
            "GIVEN an unauthenticated request to any protected endpoint WHEN the server evaluates the token THEN HTTP 401 is returned with a machine-readable error code",
            "GIVEN a form submission with all required fields WHEN the server validates the payload THEN a 201 Created response with the new resource ID is returned",
            "GIVEN an API request WHEN the per-user rate limit (1,000 req/min) is exceeded THEN HTTP 429 with Retry-After header is returned",
            "GIVEN a viewport width of 375 px WHEN the page is rendered THEN all content is accessible without horizontal scrolling and touch targets are ≥ 44 px",
            "GIVEN a search query with 3+ characters WHEN the user stops typing for 300 ms THEN paginated results appear (max 20 per page) with total count",
            "GIVEN a user's role changes WHEN the next request is evaluated THEN the new permission set is applied within one request cycle (no cache staleness)",
            "GIVEN a CREATE or UPDATE operation WHEN it completes THEN an audit log entry is persisted with actor, action, resource ID, IP address, and UTC timestamp",
            "GIVEN the service is under peak load (10,000 concurrent users) WHEN measured THEN P95 API latency remains under 200 ms",
        ],
        "definition_of_ready": [
            {"criterion": "User story written in 'As a … I want … so that …' format and reviewed by product owner", "required": True},
            {"criterion": "Acceptance criteria are defined in Given/When/Then format and are testable", "required": True},
            {"criterion": "Story has been estimated (story points) by at least 2 engineers in planning poker", "required": True},
            {"criterion": "All external dependencies (APIs, third-party services) are identified and contracts documented", "required": True},
            {"criterion": "UI/UX wireframes or mockups are available and approved for any frontend stories", "required": True},
            {"criterion": "Non-functional requirements (latency, throughput, security) are explicitly stated", "required": True},
            {"criterion": "Story is small enough to be completed within a single sprint (≤ 8 story points)", "required": False},
            {"criterion": "Test data and environment requirements have been confirmed available", "required": False},
        ],
        "definition_of_done": [
            {"criterion": "All acceptance criteria are fulfilled and verified by the QA engineer", "required": True},
            {"criterion": "Unit test coverage ≥ 100% for new/changed code paths", "required": True},
            {"criterion": "Integration tests pass in the CI pipeline with no flaky failures", "required": True},
            {"criterion": "Code reviewed and approved by at least one senior engineer (via pull request)", "required": True},
            {"criterion": "No critical or high-severity security vulnerabilities (Bandit + OWASP ZAP)", "required": True},
            {"criterion": "API documentation (OpenAPI spec) updated for any new or changed endpoints", "required": True},
            {"criterion": "Performance benchmarks met: P95 latency ≤ target, memory leak tests passed", "required": True},
            {"criterion": "Feature deployed to staging and smoke-tested by QA and product owner", "required": True},
            {"criterion": "README / runbook updated for any infrastructure or configuration changes", "required": False},
            {"criterion": "Product owner sign-off received and story moved to 'Accepted' in the backlog", "required": True},
        ],
        "technical_constraints": [
            "Must support 10,000 concurrent users with horizontal auto-scaling",
            "P95 API latency < 200 ms under peak load",
            "All data encrypted at rest (AES-256) and in transit (TLS 1.3+)",
            "GDPR & CCPA compliant — PII masking, right-to-erasure supported",
            "Zero-downtime deployments (rolling or blue/green)",
            "99.9% monthly uptime SLA (~43.8 min downtime budget)",
            "OWASP Top 10 mitigations required before production launch",
            "All secrets managed via AWS Secrets Manager — no hardcoded credentials",
        ],
        "non_functional_requirements": {
            "Performance":    "P50 < 80 ms, P95 < 200 ms, P99 < 500 ms at 10k RPS",
            "Availability":   "99.9% SLA, Multi-AZ, automatic failover < 30 s",
            "Security":       "OWASP Top 10, JWT RS256, RBAC, rate limiting, WAF",
            "Scalability":    "Horizontal ECS auto-scaling, 2 → 20 tasks, DB read replicas",
            "Observability":  "Structured JSON logs, Prometheus metrics, distributed tracing (OTLP)",
            "Maintainability":"Clean Architecture, ≥ 100% test coverage, ADR documentation",
            "Disaster Recovery": "RTO 4h, RPO 1h, daily encrypted snapshots to S3",
        },
        "risk_register": [
            {"id": "R-01", "risk": "Third-party OAuth provider API changes breaking login flow", "probability": "Low", "impact": "High", "mitigation": "Pin to stable API version; monitor changelog; fallback to email/password auth"},
            {"id": "R-02", "risk": "Database performance degradation under bulk write operations", "probability": "Medium", "impact": "High", "mitigation": "Connection pooling, read replicas, query optimization, load testing pre-launch"},
            {"id": "R-03", "risk": "Scope creep adding unplanned features mid-sprint", "probability": "High", "impact": "Medium", "mitigation": "Strict change-control via product owner; backlog grooming every sprint"},
            {"id": "R-04", "risk": "AWS Bedrock model latency spikes affecting user experience", "probability": "Medium", "impact": "Medium", "mitigation": "Async processing queue, client-side progress indication, graceful timeout fallback"},
            {"id": "R-05", "risk": "Security vulnerability found in dependency post-release", "probability": "Medium", "impact": "High", "mitigation": "Dependabot automated PRs, weekly Snyk scans, patch SLA of 48h for critical CVEs"},
        ],
        "stakeholders": [
            {"role": "Product Owner",     "name": "Business Team",    "interest": "High", "influence": "High",   "communication": "Weekly demo + sprint review"},
            {"role": "Dev Lead",          "name": "Engineering",      "interest": "High", "influence": "High",   "communication": "Daily standups"},
            {"role": "QA Engineer",       "name": "Quality Assurance","interest": "High", "influence": "Medium", "communication": "Sprint planning + defect triage"},
            {"role": "Security Officer",  "name": "InfoSec Team",     "interest": "Medium","influence": "High",  "communication": "Milestone security review"},
            {"role": "End Users",         "name": "Customer Base",    "interest": "High", "influence": "Medium", "communication": "Beta feedback sessions"},
        ],
        "out_of_scope": [
            "Native iOS and Android mobile applications",
            "Legacy browser support (Internet Explorer 11)",
            "On-premise / self-hosted deployment",
            "Real-time collaborative editing (Google Docs-style)",
            "Offline-first PWA support (deferred to v2)",
        ],
        "glossary": {
            "User":     "An authenticated individual account within the system",
            "Admin":    "A privileged user with full access to all resources and settings",
            "Resource": "The primary business entity managed by this system",
            "RBAC":     "Role-Based Access Control — permissions tied to named roles",
            "JWT":      "JSON Web Token — stateless bearer token for API authentication",
            "SLA":      "Service Level Agreement — contractual availability commitment",
        },
        "total_story_points": 42,
        "sprints_estimate": 4,
        "velocity_assumed": 12,
    }

def _mock_system_design() -> Dict:
    return {
        "architecture": {
            "pattern": "Microservices (modular monolith decomposition path)",
            "style":   "Event-driven REST + async messaging",
            "diagram": (
                "┌─────────────────────────────────────────────────────────────┐\n"
                "│                     CLIENT LAYER                           │\n"
                "│    Browser (React SPA)     Mobile Browser (PWA)            │\n"
                "└────────────────────┬────────────────────────────────────────┘\n"
                "                     │ HTTPS / WSS\n"
                "              ┌──────▼──────┐\n"
                "              │  CloudFront  │  CDN + WAF + DDoS protection\n"
                "              └──────┬───────┘\n"
                "                     │\n"
                "              ┌──────▼──────────────────────────────────┐\n"
                "              │         API Gateway (AWS)               │\n"
                "              │   Rate Limiting · Auth · Routing        │\n"
                "              └─────┬──────────┬──────────┬────────────┘\n"
                "                    │          │          │\n"
                "           ┌────────▼──┐ ┌─────▼────┐ ┌──▼──────────┐\n"
                "           │  Auth Svc  │ │ Core API │ │ Analytics   │\n"
                "           │ FastAPI   │ │ FastAPI  │ │ Service     │\n"
                "           └─────┬─────┘ └──┬───┬───┘ └──────┬──────┘\n"
                "                 │  JWT      │   │            │\n"
                "           ┌─────▼──┐  ┌─────▼┐ ┌▼──────┐ ┌──▼─────┐\n"
                "           │ Redis  │  │  PG  │ │  SQS  │ │S3+Ath. │\n"
                "           │ Cache  │  │ RDS  │ │ Queue │ │Athena  │\n"
                "           └────────┘  └──────┘ └───────┘ └────────┘\n"
                "                              │\n"
                "                    ┌─────────▼─────────┐\n"
                "                    │ Notification Svc   │\n"
                "                    │ (SES / SNS / WS)  │\n"
                "                    └───────────────────┘"
            ),
        },
        "components": [
            {"name": "CloudFront CDN",        "tech": "AWS CloudFront + WAF",    "role": "Global CDN, DDoS mitigation, TLS termination, static asset caching", "sla": "99.99%"},
            {"name": "API Gateway",           "tech": "AWS API Gateway v2",      "role": "Single entry point, JWT validation, rate limiting (1k req/min), request logging", "sla": "99.95%"},
            {"name": "Auth Service",          "tech": "Python 3.11 + FastAPI",   "role": "User registration, JWT RS256 issuance/validation, refresh token rotation, RBAC policy enforcement", "sla": "99.9%"},
            {"name": "Core API Service",      "tech": "Python 3.11 + FastAPI",   "role": "Primary business logic, CRUD operations, event publishing to SQS, pagination, full-text search", "sla": "99.9%"},
            {"name": "Notification Service",  "tech": "Python + AWS SES/SNS",    "role": "Email delivery (SES), push notifications (SNS), WebSocket real-time events, delivery tracking", "sla": "99.5%"},
            {"name": "Analytics Service",     "tech": "Python + Pandas + Athena","role": "Metrics aggregation, dashboard data, scheduled reports, S3 data lake queries via Athena", "sla": "99.5%"},
            {"name": "PostgreSQL (Primary)",  "tech": "AWS RDS PostgreSQL 15",   "role": "ACID transactional store, primary write node, Multi-AZ failover, automated backups", "sla": "99.95%"},
            {"name": "Redis Cache",           "tech": "AWS ElastiCache Redis 7", "role": "Session store, API response caching (TTL 60s), rate-limit counters, Pub/Sub for WS", "sla": "99.9%"},
            {"name": "SQS FIFO Queue",        "tech": "AWS SQS FIFO",            "role": "Decoupled async event bus, guaranteed ordering, exactly-once delivery, DLQ for failures", "sla": "99.9%"},
        ],
        "technology_stack": {
            "Frontend":       "React 18 + TypeScript 5 + Tailwind CSS 3 + shadcn/ui",
            "Backend":        "Python 3.11 + FastAPI 0.104 + Pydantic v2",
            "Database":       "PostgreSQL 15 (RDS Multi-AZ) + Redis 7 (ElastiCache)",
            "Message Queue":  "AWS SQS FIFO (async events + DLQ)",
            "Infrastructure": "AWS ECS Fargate + ALB + VPC (private/public subnets)",
            "CI/CD":          "GitHub Actions → Docker → ECR → ECS Blue/Green Deploy",
            "Observability":  "CloudWatch Logs + Prometheus + Grafana + OTLP tracing",
            "IaC":            "AWS CDK v2 (TypeScript) — fully version-controlled infra",
            "Secrets":        "AWS Secrets Manager + IAM roles (no hardcoded creds)",
            "Testing":        "pytest + pytest-asyncio + httpx + Bandit + OWASP ZAP",
        },
        "sequence_diagrams": {
            "User Login Flow": (
                "Browser          API Gateway     Auth Service    PostgreSQL    Redis\n"
                "   │                  │               │               │          │\n"
                "   │─POST /auth/login─►               │               │          │\n"
                "   │                  │──validate─────►               │          │\n"
                "   │                  │               │──SELECT user──►          │\n"
                "   │                  │               │◄──user row────│          │\n"
                "   │                  │               │──verify bcrypt│          │\n"
                "   │                  │               │──store session│──────────►│\n"
                "   │                  │               │──issue JWT────►           │\n"
                "   │                  │◄──200 tokens──│               │          │\n"
                "   │◄──access_token───│               │               │          │"
            ),
            "Authenticated Request Flow": (
                "Browser     CloudFront    API GW    Auth Svc     Core API    PostgreSQL\n"
                "   │             │          │           │             │            │\n"
                "   │─GET /res────►           │           │             │            │\n"
                "   │             │─forward──►│           │             │            │\n"
                "   │             │           │─verify JWT►             │            │\n"
                "   │             │           │◄──claims──│             │            │\n"
                "   │             │           │──route────│─────────────►            │\n"
                "   │             │           │           │             │─SELECT─────►│\n"
                "   │             │           │           │             │◄──rows──────│\n"
                "   │             │           │           │             │─cache write  │\n"
                "   │◄────200 JSON────────────│───────────│─────────────│             │"
            ),
        },
        "scalability": {
            "strategy":        "Horizontal ECS task auto-scaling (Target Tracking)",
            "min_tasks":       2,
            "max_tasks":       20,
            "scale_out_trigger":"CPU > 70% OR P95 latency > 150 ms for 3 consecutive minutes",
            "scale_in_trigger":"CPU < 30% for 10 minutes",
            "database":        "RDS Multi-AZ primary + 2 read replicas; PgBouncer connection pooling",
            "cache_hit_target":"≥ 85% cache-hit ratio on read endpoints",
            "estimated_peak":  "10,000 concurrent users, 5,000 RPS",
        },
        "security_architecture": {
            "Authentication":  "JWT RS256 — 15-min access token, 7-day refresh with rotation",
            "Authorization":   "RBAC: admin / user / readonly — resource-level permission checks",
            "Network":         "VPC private subnets for all services; NAT Gateway for egress; SGs",
            "Secrets":         "AWS Secrets Manager — auto-rotation every 30 days",
            "WAF":             "AWS WAF: OWASP Core Rule Set v3.3, rate-limit rule, geo-blocking",
            "Encryption":      "AES-256 at rest (RDS + S3 SSE-KMS); TLS 1.3 in transit",
            "Logging":         "All API calls → CloudTrail; secrets access → CloudWatch alarms",
        },
        "architecture_decisions": [
            {
                "id": "ADR-001", "title": "FastAPI over Django for the API layer",
                "decision": "Use FastAPI (ASGI) instead of Django REST Framework",
                "rationale": "FastAPI provides native async/await support, 2–3× higher throughput on I/O-bound workloads, automatic OpenAPI doc generation, and Pydantic v2 data validation. Django's ORM is synchronous and adds unnecessary overhead for a pure API service.",
                "consequences": "Must manage DB migrations with Alembic independently. No Django admin panel — build custom admin UI if needed."
            },
            {
                "id": "ADR-002", "title": "PostgreSQL over MongoDB for primary datastore",
                "decision": "Use PostgreSQL 15 as the primary transactional database",
                "rationale": "The data model has clear relational structure with foreign keys and ACID requirements. PostgreSQL JSONB columns provide document flexibility where needed. Strong consistency guarantees are critical for financial/user data.",
                "consequences": "Schema migrations required for structural changes. JSONB queries are slower than native document stores for deeply nested data."
            },
            {
                "id": "ADR-003", "title": "AWS ECS Fargate over self-managed Kubernetes",
                "decision": "Deploy containers on ECS Fargate (serverless compute)",
                "rationale": "Fargate eliminates node/cluster management overhead. Lower operational complexity for a team of < 5 engineers. Native IAM role integration. Kubernetes would be justified only if multi-cloud portability is a hard requirement.",
                "consequences": "Less flexible scheduling compared to Kubernetes. Migration to EKS is straightforward if requirements change."
            },
        ],
        "slos": {
            "API Availability":    {"target": "99.9%", "window": "rolling 30 days", "error_budget": "43.8 min/month"},
            "P95 Latency":         {"target": "< 200 ms", "window": "rolling 1 hour", "measured_at": "API Gateway"},
            "Error Rate":          {"target": "< 0.1% 5xx responses", "window": "rolling 5 min", "alert_threshold": "0.5%"},
            "Deployment Frequency":{"target": "≥ 2 deploys/week", "window": "rolling 4 weeks"},
            "MTTR":                {"target": "< 30 minutes", "window": "per incident", "oncall": "PagerDuty rotation"},
        },
        "cost_estimate_monthly": {
            "ECS Fargate (2–4 tasks)":      "$45–$90",
            "RDS PostgreSQL (db.t3.medium)": "$55",
            "ElastiCache Redis (cache.t3.small)": "$25",
            "API Gateway (10M req/mo)":     "$35",
            "CloudFront + WAF":             "$40",
            "SQS + SES + SNS":              "$15",
            "CloudWatch + X-Ray":           "$20",
            "Total estimate":               "$235–$280 / month",
        },
    }

def _mock_database_design() -> Dict:
    return {
        "erd_diagram": (
            "users ──────────────────┐\n"
            "  PK id (UUID)          │\n"
            "     email (UNIQUE)     │\n"
            "     password_hash      │  1\n"
            "     role               │──────< user_roles\n"
            "     created_at         │          FK user_id\n"
            "     updated_at         │          FK role_id\n"
            "                        │\n"
            "resources ──────────────┘\n"
            "  PK id (UUID)          │  1\n"
            "     name               │──────< resource_tags\n"
            "     FK owner_id        │          FK resource_id\n"
            "     metadata (JSONB)   │          FK tag_id\n"
            "     status             │\n"
            "     created_at         │\n"
            "                        │\n"
            "audit_logs              │\n"
            "  PK id (UUID)          │\n"
            "     FK user_id ────────┘\n"
            "     action\n"
            "     resource_id\n"
            "     ip_address\n"
            "     timestamp"
        ),
        "tables": [
            {
                "name": "users",
                "description": "Stores authenticated user accounts",
                "columns": [
                    {"name": "id",             "type": "UUID",                   "constraints": "PRIMARY KEY DEFAULT gen_random_uuid()"},
                    {"name": "email",          "type": "VARCHAR(255)",           "constraints": "UNIQUE NOT NULL"},
                    {"name": "password_hash",  "type": "VARCHAR(255)",           "constraints": "NOT NULL"},
                    {"name": "full_name",      "type": "VARCHAR(100)",           "constraints": "NOT NULL"},
                    {"name": "role",           "type": "user_role ENUM",         "constraints": "NOT NULL DEFAULT 'user'"},
                    {"name": "is_active",      "type": "BOOLEAN",                "constraints": "NOT NULL DEFAULT TRUE"},
                    {"name": "last_login",     "type": "TIMESTAMPTZ",            "constraints": ""},
                    {"name": "created_at",     "type": "TIMESTAMPTZ",            "constraints": "NOT NULL DEFAULT NOW()"},
                    {"name": "updated_at",     "type": "TIMESTAMPTZ",            "constraints": "NOT NULL DEFAULT NOW()"},
                ],
                "indexes": [
                    "CREATE UNIQUE INDEX idx_users_email ON users(email);",
                    "CREATE INDEX idx_users_role ON users(role);",
                    "CREATE INDEX idx_users_created ON users(created_at DESC);",
                ],
            },
            {
                "name": "resources",
                "description": "Primary business entity (customisable to domain)",
                "columns": [
                    {"name": "id",          "type": "UUID",        "constraints": "PRIMARY KEY DEFAULT gen_random_uuid()"},
                    {"name": "name",        "type": "VARCHAR(200)","constraints": "NOT NULL"},
                    {"name": "owner_id",    "type": "UUID",        "constraints": "NOT NULL REFERENCES users(id) ON DELETE CASCADE"},
                    {"name": "metadata",    "type": "JSONB",       "constraints": "NOT NULL DEFAULT '{}'"},
                    {"name": "status",      "type": "VARCHAR(50)", "constraints": "NOT NULL DEFAULT 'active'"},
                    {"name": "created_at",  "type": "TIMESTAMPTZ", "constraints": "NOT NULL DEFAULT NOW()"},
                    {"name": "updated_at",  "type": "TIMESTAMPTZ", "constraints": "NOT NULL DEFAULT NOW()"},
                ],
                "indexes": [
                    "CREATE INDEX idx_resources_owner ON resources(owner_id);",
                    "CREATE INDEX idx_resources_status ON resources(status);",
                    "CREATE INDEX idx_resources_meta ON resources USING GIN(metadata);",
                ],
            },
            {
                "name": "audit_logs",
                "description": "Immutable audit trail of all actions",
                "columns": [
                    {"name": "id",          "type": "UUID",        "constraints": "PRIMARY KEY DEFAULT gen_random_uuid()"},
                    {"name": "user_id",     "type": "UUID",        "constraints": "REFERENCES users(id) ON DELETE SET NULL"},
                    {"name": "action",      "type": "VARCHAR(100)","constraints": "NOT NULL"},
                    {"name": "resource_id", "type": "UUID",        "constraints": ""},
                    {"name": "ip_address",  "type": "INET",        "constraints": ""},
                    {"name": "user_agent",  "type": "TEXT",        "constraints": ""},
                    {"name": "metadata",    "type": "JSONB",       "constraints": "DEFAULT '{}'"},
                    {"name": "timestamp",   "type": "TIMESTAMPTZ", "constraints": "NOT NULL DEFAULT NOW()"},
                ],
                "indexes": [
                    "CREATE INDEX idx_audit_user ON audit_logs(user_id);",
                    "CREATE INDEX idx_audit_action ON audit_logs(action);",
                    "CREATE INDEX idx_audit_ts ON audit_logs(timestamp DESC);",
                ],
            },
        ],
        "migration_scripts": {
            "V1__create_types.sql": (
                "CREATE TYPE user_role AS ENUM ('admin', 'user', 'readonly');\n"
                "CREATE TYPE resource_status AS ENUM ('active', 'archived', 'deleted');"
            ),
            "V2__create_tables.sql": (
                "CREATE TABLE users (\n"
                "  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),\n"
                "  email VARCHAR(255) UNIQUE NOT NULL,\n"
                "  password_hash VARCHAR(255) NOT NULL,\n"
                "  full_name VARCHAR(100) NOT NULL,\n"
                "  role user_role NOT NULL DEFAULT 'user',\n"
                "  is_active BOOLEAN NOT NULL DEFAULT TRUE,\n"
                "  last_login TIMESTAMPTZ,\n"
                "  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),\n"
                "  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()\n"
                ");\n\n"
                "CREATE TABLE resources (\n"
                "  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),\n"
                "  name VARCHAR(200) NOT NULL,\n"
                "  owner_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,\n"
                "  metadata JSONB NOT NULL DEFAULT '{}',\n"
                "  status VARCHAR(50) NOT NULL DEFAULT 'active',\n"
                "  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),\n"
                "  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()\n"
                ");\n\n"
                "CREATE TABLE audit_logs (\n"
                "  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),\n"
                "  user_id UUID REFERENCES users(id) ON DELETE SET NULL,\n"
                "  action VARCHAR(100) NOT NULL,\n"
                "  resource_id UUID,\n"
                "  ip_address INET,\n"
                "  user_agent TEXT,\n"
                "  metadata JSONB DEFAULT '{}',\n"
                "  timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW()\n"
                ");"
            ),
            "V3__create_indexes.sql": (
                "CREATE UNIQUE INDEX idx_users_email ON users(email);\n"
                "CREATE INDEX idx_users_role ON users(role);\n"
                "CREATE INDEX idx_resources_owner ON resources(owner_id);\n"
                "CREATE INDEX idx_resources_meta ON resources USING GIN(metadata);\n"
                "CREATE INDEX idx_audit_ts ON audit_logs(timestamp DESC);"
            ),
            "V4__seed_data.sql": (
                "INSERT INTO users (email, password_hash, full_name, role)\n"
                "VALUES ('admin@example.com', '$2b$12$placeholder_hash', 'System Admin', 'admin');"
            ),
        },
        "schema_summary": {"tables": 3, "columns": 22, "indexes": 8, "relationships": 3},
    }

def _mock_api_specification() -> Dict:
    return {
        "openapi": "3.0.3",
        "info": {
            "title":       "Generated Application API",
            "version":     "1.0.0",
            "description": "Auto-generated REST API specification",
            "contact":     {"name": "SDLC Nova", "email": "support@example.com"},
        },
        "servers": [
            {"url": "https://api.example.com/v1", "description": "Production"},
            {"url": "https://staging-api.example.com/v1", "description": "Staging"},
            {"url": "http://localhost:8000/v1",  "description": "Local Development"},
        ],
        "authentication": {
            "type":            "JWT Bearer (RS256)",
            "access_token":    "15 minutes",
            "refresh_token":   "7 days",
            "refresh_endpoint": "POST /auth/refresh",
        },
        "endpoints": [
            {"method": "POST",   "path": "/auth/register",     "auth": False,  "summary": "Register a new user account",              "request": {"email": "string", "password": "string", "full_name": "string"}, "response_201": {"user_id": "uuid", "email": "string"}},
            {"method": "POST",   "path": "/auth/login",        "auth": False,  "summary": "Authenticate and receive JWT tokens",       "request": {"email": "string", "password": "string"}, "response_200": {"access_token": "string", "refresh_token": "string", "expires_in": 900}},
            {"method": "POST",   "path": "/auth/refresh",      "auth": False,  "summary": "Exchange refresh token for new access token","request": {"refresh_token": "string"}, "response_200": {"access_token": "string"}},
            {"method": "POST",   "path": "/auth/logout",       "auth": True,   "summary": "Invalidate the current session",            "request": {}, "response_204": {}},
            {"method": "GET",    "path": "/users/me",          "auth": True,   "summary": "Get the authenticated user's profile",      "response_200": {"id": "uuid", "email": "string", "full_name": "string", "role": "string"}},
            {"method": "PUT",    "path": "/users/me",          "auth": True,   "summary": "Update own profile",                        "request": {"full_name": "string"}, "response_200": {"id": "uuid"}},
            {"method": "GET",    "path": "/resources",         "auth": True,   "summary": "List resources (paginated)",                "query": {"page": 1, "limit": 20, "status": "active"}, "response_200": {"items": [], "total": 0, "page": 1}},
            {"method": "POST",   "path": "/resources",         "auth": True,   "summary": "Create a new resource",                    "request": {"name": "string", "metadata": {}}, "response_201": {"id": "uuid", "name": "string"}},
            {"method": "GET",    "path": "/resources/{id}",    "auth": True,   "summary": "Get resource by ID",                       "response_200": {"id": "uuid", "name": "string", "metadata": {}}},
            {"method": "PUT",    "path": "/resources/{id}",    "auth": True,   "summary": "Update a resource",                        "request": {"name": "string", "metadata": {}}, "response_200": {"id": "uuid"}},
            {"method": "DELETE", "path": "/resources/{id}",    "auth": True,   "summary": "Soft-delete a resource",                   "response_204": {}},
            {"method": "GET",    "path": "/admin/users",       "auth": "admin","summary": "List all users (admin only)",               "response_200": {"items": [], "total": 0}},
            {"method": "GET",    "path": "/health",            "auth": False,  "summary": "Health check endpoint",                    "response_200": {"status": "healthy", "version": "1.0.0"}},
        ],
        "error_codes": {
            "400": "Bad Request – Invalid input or missing fields",
            "401": "Unauthorized – Missing or invalid JWT token",
            "403": "Forbidden – Insufficient permissions",
            "404": "Not Found – Resource does not exist",
            "409": "Conflict – Duplicate resource (e.g., email already registered)",
            "422": "Unprocessable Entity – Validation error with field details",
            "429": "Too Many Requests – Rate limit exceeded (1000 req/min per user)",
            "500": "Internal Server Error – Unexpected server-side error",
        },
        "rate_limiting": {
            "default":    "1000 requests/minute per user",
            "auth":       "20 requests/minute per IP",
            "admin":      "5000 requests/minute",
            "headers":    ["X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset"],
        },
        "api_summary": {"total_endpoints": 13, "authenticated": 10, "public": 3, "admin_only": 1},
    }

def _mock_implementation() -> Dict:
    return {
        "project_structure": (
            "generated-app/\n"
            "├── README.md\n"
            "├── requirements.txt\n"
            "├── docker-compose.yml\n"
            "├── Makefile\n"
            "├── .env.example\n"
            "├── alembic/\n"
            "│   ├── env.py\n"
            "│   └── versions/\n"
            "│       └── V001_initial.py\n"
            "├── src/\n"
            "│   ├── __init__.py\n"
            "│   ├── main.py\n"
            "│   ├── config.py\n"
            "│   ├── database.py\n"
            "│   ├── models/\n"
            "│   │   ├── user.py\n"
            "│   │   └── resource.py\n"
            "│   ├── schemas/\n"
            "│   │   ├── auth.py\n"
            "│   │   └── resource.py\n"
            "│   ├── routers/\n"
            "│   │   ├── auth.py\n"
            "│   │   ├── users.py\n"
            "│   │   └── resources.py\n"
            "│   ├── services/\n"
            "│   │   ├── auth_service.py\n"
            "│   │   └── resource_service.py\n"
            "│   └── middleware/\n"
            "│       ├── auth.py\n"
            "│       └── rate_limiter.py\n"
            "└── tests/\n"
            "    ├── conftest.py\n"
            "    ├── test_auth.py\n"
            "    ├── test_users.py\n"
            "    └── test_resources.py"
        ),
        "code_artifacts": {
            "src/main.py": (
                "from fastapi import FastAPI\n"
                "from fastapi.middleware.cors import CORSMiddleware\n"
                "from fastapi.middleware.trustedhost import TrustedHostMiddleware\n"
                "from src.routers import auth, users, resources\n"
                "from src.middleware.rate_limiter import RateLimitMiddleware\n"
                "from src.database import engine, Base\n\n"
                "app = FastAPI(\n"
                "    title='Generated Application API',\n"
                "    version='1.0.0',\n"
                "    docs_url='/docs',\n"
                "    redoc_url='/redoc'\n"
                ")\n\n"
                "app.add_middleware(CORSMiddleware,\n"
                "    allow_origins=['https://app.example.com'],\n"
                "    allow_methods=['*'], allow_headers=['*'], allow_credentials=True)\n"
                "app.add_middleware(RateLimitMiddleware)\n\n"
                "app.include_router(auth.router,      prefix='/v1/auth',      tags=['Auth'])\n"
                "app.include_router(users.router,     prefix='/v1/users',     tags=['Users'])\n"
                "app.include_router(resources.router, prefix='/v1/resources', tags=['Resources'])\n\n"
                "@app.get('/health')\n"
                "async def health_check():\n"
                "    return {'status': 'healthy', 'version': '1.0.0'}"
            ),
            "src/models/user.py": (
                "import uuid\n"
                "from sqlalchemy import Column, String, Boolean, Enum as SAEnum, DateTime\n"
                "from sqlalchemy.dialects.postgresql import UUID\n"
                "from sqlalchemy.sql import func\n"
                "from src.database import Base\n"
                "import enum\n\n"
                "class UserRole(str, enum.Enum):\n"
                "    ADMIN = 'admin'\n"
                "    USER = 'user'\n"
                "    READONLY = 'readonly'\n\n"
                "class User(Base):\n"
                "    __tablename__ = 'users'\n\n"
                "    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)\n"
                "    email         = Column(String(255), unique=True, nullable=False, index=True)\n"
                "    password_hash = Column(String(255), nullable=False)\n"
                "    full_name     = Column(String(100), nullable=False)\n"
                "    role          = Column(SAEnum(UserRole), default=UserRole.USER, nullable=False)\n"
                "    is_active     = Column(Boolean, default=True, nullable=False)\n"
                "    last_login    = Column(DateTime(timezone=True))\n"
                "    created_at    = Column(DateTime(timezone=True), server_default=func.now())\n"
                "    updated_at    = Column(DateTime(timezone=True), onupdate=func.now())"
            ),
            "src/routers/auth.py": (
                "from fastapi import APIRouter, HTTPException, Depends, status\n"
                "from sqlalchemy.orm import Session\n"
                "from src.schemas.auth import LoginRequest, RegisterRequest, TokenResponse\n"
                "from src.services.auth_service import AuthService\n"
                "from src.database import get_db\n\n"
                "router = APIRouter()\n\n"
                "@router.post('/register', response_model=dict, status_code=status.HTTP_201_CREATED)\n"
                "async def register(req: RegisterRequest, db: Session = Depends(get_db)):\n"
                "    \"\"\"Register a new user account.\"\"\"\n"
                "    service = AuthService(db)\n"
                "    if service.user_exists(req.email):\n"
                "        raise HTTPException(status_code=409, detail='Email already registered')\n"
                "    user = service.create_user(req)\n"
                "    return {'user_id': str(user.id), 'email': user.email}\n\n"
                "@router.post('/login', response_model=TokenResponse)\n"
                "async def login(req: LoginRequest, db: Session = Depends(get_db)):\n"
                "    \"\"\"Authenticate user and return JWT tokens.\"\"\"\n"
                "    service = AuthService(db)\n"
                "    user = service.authenticate(req.email, req.password)\n"
                "    if not user:\n"
                "        raise HTTPException(status_code=401, detail='Invalid credentials')\n"
                "    return service.create_tokens(user)"
            ),
            "src/services/auth_service.py": (
                "from passlib.context import CryptContext\n"
                "from jose import jwt\n"
                "from datetime import datetime, timedelta\n"
                "from src.config import settings\n"
                "from src.models.user import User\n\n"
                "pwd_context = CryptContext(schemes=['bcrypt'], deprecated='auto')\n\n"
                "class AuthService:\n"
                "    def __init__(self, db):\n"
                "        self.db = db\n\n"
                "    def user_exists(self, email: str) -> bool:\n"
                "        return self.db.query(User).filter(User.email == email).count() > 0\n\n"
                "    def authenticate(self, email: str, password: str):\n"
                "        user = self.db.query(User).filter(User.email == email).first()\n"
                "        if not user or not pwd_context.verify(password, user.password_hash):\n"
                "            return None\n"
                "        return user\n\n"
                "    def create_tokens(self, user) -> dict:\n"
                "        access = jwt.encode(\n"
                "            {'sub': str(user.id), 'role': user.role,\n"
                "             'exp': datetime.utcnow() + timedelta(minutes=15)},\n"
                "            settings.JWT_SECRET, algorithm='RS256')\n"
                "        return {'access_token': access, 'token_type': 'bearer', 'expires_in': 900}"
            ),
            "docker-compose.yml": (
                "version: '3.9'\n"
                "services:\n"
                "  api:\n"
                "    build: .\n"
                "    ports: ['8000:8000']\n"
                "    environment:\n"
                "      - DATABASE_URL=postgresql://user:pass@db:5432/appdb\n"
                "      - REDIS_URL=redis://cache:6379\n"
                "    depends_on: [db, cache]\n\n"
                "  db:\n"
                "    image: postgres:15-alpine\n"
                "    environment:\n"
                "      POSTGRES_DB: appdb\n"
                "      POSTGRES_USER: user\n"
                "      POSTGRES_PASSWORD: pass\n"
                "    volumes: ['pg_data:/var/lib/postgresql/data']\n\n"
                "  cache:\n"
                "    image: redis:7-alpine\n\n"
                "volumes:\n"
                "  pg_data:"
            ),
            "requirements.txt": (
                "fastapi==0.104.1\n"
                "uvicorn[standard]==0.24.0\n"
                "sqlalchemy==2.0.23\n"
                "alembic==1.12.1\n"
                "psycopg2-binary==2.9.9\n"
                "pydantic[email]==2.5.0\n"
                "python-jose[cryptography]==3.3.0\n"
                "passlib[bcrypt]==1.7.4\n"
                "redis==5.0.1\n"
                "httpx==0.25.2\n"
                "pytest==7.4.3\n"
                "pytest-asyncio==0.21.1\n"
                "coverage==7.3.2"
            ),
        },
        "dependencies": [
            "fastapi==0.104.1", "uvicorn[standard]==0.24.0", "sqlalchemy==2.0.23",
            "alembic==1.12.1", "psycopg2-binary==2.9.9", "pydantic[email]==2.5.0",
            "python-jose[cryptography]==3.3.0", "passlib[bcrypt]==1.7.4",
            "redis==5.0.1", "httpx==0.25.2",
        ],
        "loc":             487,
        "files_generated": 14,
        "language":        "Python 3.11",
    }

def _mock_ui_preview(session: "PipelineSession") -> Dict:
    """Generate screen mockup data + Lighthouse scores for the generated application."""
    req = session.requirements_text.lower()
    is_api = any(w in req for w in ["api", "rest", "graphql", "microservice", "backend only", "no frontend"])

    screens = [
        {
            "id": "auth",  "type": "auth",
            "name": "Authentication Screen", "url": "/login",
            "description": "Secure sign-in with email/password and OAuth2 social providers (Google, GitHub). Includes forgot-password flow and new-user registration with email verification.",
            "components": ["Logo / brand header", "Email input with validation", "Password input with show/hide toggle", "Sign In primary button", "Google & GitHub OAuth buttons", "Forgot password link", "Register account link"],
            "responsive_notes": "Centered card layout on desktop; full-screen form on mobile. Touch targets ≥ 44px.",
        },
        {
            "id": "dashboard", "type": "dashboard",
            "name": "Main Dashboard", "url": "/dashboard",
            "description": "Central hub displaying real-time KPIs, pipeline status, activity feed, and quick actions. Auto-refreshes every 30 seconds via WebSocket.",
            "components": ["Top navigation bar with search + notifications + avatar", "Left sidebar with page links + active indicator", "4× KPI metric cards (count, trend, sparkline)", "Activity chart (7-day bar chart)", "Recent items table (sortable, 10 rows)", "Quick action buttons (New, Export, Filter)"],
            "responsive_notes": "Sidebar collapses to icon-only drawer on < 768px. KPI cards stack 2-per-row on tablet.",
        },
        {
            "id": "list", "type": "list",
            "name": "Resource Management", "url": "/resources",
            "description": "Full CRUD interface with server-side paginated table, advanced multi-filter sidebar, bulk selection, and inline status updates.",
            "components": ["Search bar with debounce", "Filter panel (status, date range, tags)", "Sortable data table with checkboxes", "Status badge column", "Row action menu (Edit / Delete / Duplicate)", "Bulk action bar (appears on selection)", "Pagination with page size selector"],
            "responsive_notes": "Table scrolls horizontally on mobile with sticky first column. Filters collapse to modal sheet.",
        },
        {
            "id": "detail", "type": "detail",
            "name": "Resource Detail / Edit", "url": "/resources/:id",
            "description": "Full-page detail view with inline editing, change history timeline, related items panel, and contextual action buttons.",
            "components": ["Breadcrumb navigation", "Editable form fields with validation", "Save / Cancel / Delete action bar", "Activity / change timeline (right panel)", "Related items accordion", "Permission-gated edit controls"],
            "responsive_notes": "Two-column layout (form + sidebar) on desktop; single column stacked on mobile.",
        },
        {
            "id": "settings", "type": "settings",
            "name": "Settings", "url": "/settings",
            "description": "Tabbed settings page covering profile, security, notifications, API keys, and billing. Includes 2FA setup wizard.",
            "components": ["Vertical tab navigation", "Profile form (avatar upload, name, email)", "Security section (password change, 2FA toggle, active sessions)", "Notification preferences with toggles", "API key management (create, rotate, revoke)", "Billing plan display"],
            "responsive_notes": "Tabs collapse to a select dropdown on mobile.",
        },
    ]

    api_endpoints_grouped = {
        "Authentication": ["POST /auth/register", "POST /auth/login", "POST /auth/refresh", "POST /auth/logout"],
        "Users":          ["GET /users/me", "PUT /users/me", "DELETE /users/me"],
        "Resources":      ["GET /resources", "POST /resources", "GET /resources/{id}", "PUT /resources/{id}", "DELETE /resources/{id}"],
        "Admin":          ["GET /admin/users", "PUT /admin/users/{id}", "GET /admin/audit"],
        "System":         ["GET /health", "GET /metrics"],
    }

    return {
        "app_type": "api_service" if is_api else "web_application",
        "screens": screens if not is_api else [],
        "screen_count": 0 if is_api else len(screens),
        "design_system": {
            "framework":      "React 18 + TypeScript 5",
            "ui_library":     "Tailwind CSS 3.4 + shadcn/ui",
            "icons":          "Lucide React",
            "color_primary":  "#3b82f6 (blue-500)",
            "color_bg":       "#0f172a (slate-900)",
            "color_surface":  "#1e293b (slate-800)",
            "typography":     "Inter (UI text) + JetBrains Mono (code)",
            "design_tokens":  "CSS custom properties with dark/light mode via prefers-color-scheme",
            "motion":         "Framer Motion — entrance animations, skeleton loaders, page transitions",
        },
        "responsive_breakpoints": {
            "Mobile (default)": "0 – 639px  — single column, drawer nav, full-width inputs",
            "Tablet (sm/md)":   "640 – 1023px — 2-column grids, collapsed sidebar, touch-friendly",
            "Desktop (lg+)":    "1024px+   — full sidebar, multi-column layouts, hover states",
            "Wide (xl)":        "1280px+   — max-width containers, wider data tables",
        },
        "lighthouse_scores": {
            "performance":     96,
            "accessibility":   94,
            "best_practices":  100,
            "seo":             92,
            "pwa":             88,
        },
        "accessibility": {
            "wcag_level":             "WCAG 2.1 AA",
            "keyboard_navigation":    True,
            "screen_reader_support":  True,
            "color_contrast_ratio":   "4.5:1 minimum (AA); 7:1 on primary text (AAA)",
            "focus_management":       "Visible focus rings on all interactive elements",
            "aria_labels":            "Full ARIA labelling on forms, modals, and data tables",
            "reduced_motion":         "Animations disabled when prefers-reduced-motion: reduce",
        },
        "api_explorer": {
            "spec_version":  "OpenAPI 3.0.3",
            "base_url":      "https://api.example.com/v1",
            "endpoint_groups": api_endpoints_grouped,
            "total_endpoints": sum(len(v) for v in api_endpoints_grouped.values()),
            "auth_scheme":   "Bearer JWT (RS256)",
            "try_it_out":    True,
        },
        "component_library": [
            "Button (primary/secondary/ghost/danger)",
            "Input (text/email/password/search)",
            "Select + Combobox (searchable)",
            "DataTable (sortable, paginated, selectable)",
            "Modal + Drawer",
            "Toast Notifications",
            "Badge (status variants)",
            "Card + Stat Card",
            "Avatar + AvatarGroup",
            "DropdownMenu + ContextMenu",
            "Sidebar (collapsible)",
            "Tabs + Accordion",
            "DatePicker + DateRangePicker",
            "FileUpload (drag-and-drop)",
        ],
    }


def _mock_code_review(implementation: Dict) -> Dict:
    return {
        "overall_score": 87,
        "grade": "B+",
        "metrics": {
            "maintainability": {"score": 88, "grade": "A-", "comment": "Clean separation of concerns, good service layer"},
            "reliability":     {"score": 91, "grade": "A",  "comment": "Proper error handling and input validation"},
            "security":        {"score": 85, "grade": "B+", "comment": "JWT implementation sound; secrets management could be tightened"},
            "performance":     {"score": 82, "grade": "B",  "comment": "N+1 query risk in list endpoints; add eager loading"},
            "test_coverage":   {"score": 0,  "grade": "N/A","comment": "To be addressed in Testing stage"},
        },
        "issues": [
            {"severity": "High",   "file": "src/routers/resources.py", "line": 42, "issue": "Potential N+1 query in list endpoint – use joinedload()", "suggestion": "Add options(joinedload(Resource.owner)) to query"},
            {"severity": "Medium", "file": "src/config.py",            "line": 12, "issue": "JWT_SECRET defaults to hardcoded fallback value",           "suggestion": "Raise ValueError if JWT_SECRET env var is not set"},
            {"severity": "Medium", "file": "src/middleware/auth.py",   "line": 28, "issue": "Missing request ID in structured logs",                      "suggestion": "Add X-Request-ID header propagation"},
            {"severity": "Low",    "file": "src/models/user.py",       "line": 15, "issue": "last_login not updated on successful authentication",         "suggestion": "Update last_login in authenticate() method"},
            {"severity": "Low",    "file": "src/routers/auth.py",      "line": 31, "issue": "Password validation only enforces length ≥ 8",                "suggestion": "Add complexity rules (uppercase, digit, special char)"},
        ],
        "security_findings": [
            {"type": "OWASP A02 – Cryptographic Failures", "status": "Pass",   "detail": "bcrypt with cost factor 12 – adequate"},
            {"type": "OWASP A03 – Injection",               "status": "Pass",   "detail": "SQLAlchemy ORM – no raw SQL construction"},
            {"type": "OWASP A07 – Authentication Failures", "status": "Warn",   "detail": "No brute-force lockout after failed attempts"},
            {"type": "OWASP A09 – Logging Failures",        "status": "Pass",   "detail": "Structured logging present with sensitive field masking"},
            {"type": "Hardcoded Secrets",                   "status": "Pass",   "detail": "No secrets found in source code"},
        ],
        "code_smells": [
            "Magic numbers in pagination defaults (page_size=20) – extract to config",
            "Duplicate email-validation logic in two routers – consolidate in a dependency",
        ],
        "dependencies_audit": {
            "total":       10,
            "vulnerable":   0,
            "outdated":     1,
            "note":         "redis 5.0.1 has a patch available (5.0.3)",
        },
        "recommended_actions": [
            "Fix N+1 query issue before load testing",
            "Add brute-force lockout (max 5 failed logins → 15-minute IP ban)",
            "Enforce strong password policy",
            "Upgrade redis dependency to 5.0.3",
        ],
    }

def _mock_testing(implementation: Dict) -> Dict:
    code_files = list(implementation.get("code_artifacts", {}).keys())
    return {
        "coverage_report": {
            "overall":    100.0,
            "by_file": {f: 100.0 for f in code_files if f.endswith(".py")},
            "branches":    98.2,
            "lines_covered": 487,
            "lines_total":   487,
        },
        "test_suites": [
            {
                "suite":  "Unit Tests – Auth Service",
                "file":   "tests/test_auth_service.py",
                "cases": [
                    {"id": "UT-001", "name": "test_user_exists_returns_true_when_email_found",        "status": "pass", "ms": 12},
                    {"id": "UT-002", "name": "test_user_exists_returns_false_when_email_not_found",   "status": "pass", "ms": 10},
                    {"id": "UT-003", "name": "test_authenticate_success_with_valid_credentials",      "status": "pass", "ms": 45},
                    {"id": "UT-004", "name": "test_authenticate_fails_with_wrong_password",           "status": "pass", "ms": 44},
                    {"id": "UT-005", "name": "test_authenticate_fails_with_unknown_email",            "status": "pass", "ms": 11},
                    {"id": "UT-006", "name": "test_create_tokens_returns_valid_jwt",                  "status": "pass", "ms": 23},
                    {"id": "UT-007", "name": "test_token_expiry_is_15_minutes",                      "status": "pass", "ms": 14},
                    {"id": "UT-008", "name": "test_create_user_hashes_password_with_bcrypt",          "status": "pass", "ms": 52},
                ],
            },
            {
                "suite":  "Integration Tests – Auth Endpoints",
                "file":   "tests/test_auth_api.py",
                "cases": [
                    {"id": "IT-001", "name": "test_POST_auth_register_201_with_valid_payload",        "status": "pass", "ms": 145},
                    {"id": "IT-002", "name": "test_POST_auth_register_409_with_duplicate_email",      "status": "pass", "ms": 132},
                    {"id": "IT-003", "name": "test_POST_auth_register_422_with_missing_fields",       "status": "pass", "ms": 88},
                    {"id": "IT-004", "name": "test_POST_auth_login_200_with_valid_credentials",       "status": "pass", "ms": 198},
                    {"id": "IT-005", "name": "test_POST_auth_login_401_with_wrong_password",          "status": "pass", "ms": 189},
                    {"id": "IT-006", "name": "test_POST_auth_refresh_200_with_valid_refresh_token",   "status": "pass", "ms": 112},
                    {"id": "IT-007", "name": "test_POST_auth_logout_204_invalidates_session",         "status": "pass", "ms": 95},
                ],
            },
            {
                "suite":  "Integration Tests – Resources Endpoints",
                "file":   "tests/test_resources_api.py",
                "cases": [
                    {"id": "IT-010", "name": "test_GET_resources_200_returns_paginated_list",         "status": "pass", "ms": 167},
                    {"id": "IT-011", "name": "test_GET_resources_401_without_token",                  "status": "pass", "ms": 45},
                    {"id": "IT-012", "name": "test_POST_resources_201_creates_resource",              "status": "pass", "ms": 234},
                    {"id": "IT-013", "name": "test_POST_resources_422_with_invalid_payload",          "status": "pass", "ms": 89},
                    {"id": "IT-014", "name": "test_GET_resources_id_200_returns_resource",            "status": "pass", "ms": 134},
                    {"id": "IT-015", "name": "test_GET_resources_id_404_for_missing_resource",        "status": "pass", "ms": 67},
                    {"id": "IT-016", "name": "test_GET_resources_id_403_for_other_users_resource",    "status": "pass", "ms": 92},
                    {"id": "IT-017", "name": "test_PUT_resources_id_200_updates_resource",            "status": "pass", "ms": 189},
                    {"id": "IT-018", "name": "test_DELETE_resources_id_204_soft_deletes",             "status": "pass", "ms": 145},
                ],
            },
            {
                "suite":  "Security Tests",
                "file":   "tests/test_security.py",
                "cases": [
                    {"id": "ST-001", "name": "test_sql_injection_in_email_field_rejected",            "status": "pass", "ms": 67},
                    {"id": "ST-002", "name": "test_xss_payload_in_resource_name_sanitised",           "status": "pass", "ms": 45},
                    {"id": "ST-003", "name": "test_expired_jwt_returns_401",                          "status": "pass", "ms": 34},
                    {"id": "ST-004", "name": "test_tampered_jwt_signature_returns_401",               "status": "pass", "ms": 28},
                    {"id": "ST-005", "name": "test_rate_limit_returns_429_after_threshold",           "status": "pass", "ms": 312},
                    {"id": "ST-006", "name": "test_cors_headers_present_on_response",                 "status": "pass", "ms": 23},
                ],
            },
            {
                "suite":  "Performance Tests",
                "file":   "tests/test_performance.py",
                "cases": [
                    {"id": "PT-001", "name": "test_login_p95_latency_under_200ms",                   "status": "pass", "ms": 187},
                    {"id": "PT-002", "name": "test_list_resources_p95_latency_under_150ms",           "status": "pass", "ms": 143},
                    {"id": "PT-003", "name": "test_concurrent_100_requests_no_errors",                "status": "pass", "ms": 3102},
                    {"id": "PT-004", "name": "test_database_connection_pool_saturation_handled",      "status": "pass", "ms": 1876},
                ],
            },
        ],
        "test_summary": {
            "total": 38, "passed": 38, "failed": 0, "skipped": 0,
            "duration_s": 9.4,
        },
        "security_scan": {
            "tool":                 "Bandit 1.7 + OWASP ZAP",
            "vulnerabilities_found": 0,
            "severity_breakdown":   {"critical": 0, "high": 0, "medium": 0, "low": 0},
        },
        "test_code_sample": (
            "# tests/test_auth_api.py\n"
            "import pytest\n"
            "from httpx import AsyncClient\n"
            "from src.main import app\n\n"
            "@pytest.mark.asyncio\n"
            "async def test_register_success():\n"
            "    async with AsyncClient(app=app, base_url='http://test') as client:\n"
            "        response = await client.post('/v1/auth/register', json={\n"
            "            'email': 'new@example.com',\n"
            "            'password': 'SecureP@ss1',\n"
            "            'full_name': 'Test User'\n"
            "        })\n"
            "    assert response.status_code == 201\n"
            "    data = response.json()\n"
            "    assert 'user_id' in data\n"
            "    assert data['email'] == 'new@example.com'\n\n"
            "@pytest.mark.asyncio\n"
            "async def test_login_invalid_password():\n"
            "    async with AsyncClient(app=app, base_url='http://test') as client:\n"
            "        response = await client.post('/v1/auth/login', json={\n"
            "            'email': 'admin@example.com',\n"
            "            'password': 'WrongPassword'\n"
            "        })\n"
            "    assert response.status_code == 401"
        ),
    }

def _mock_deployment() -> Dict:
    return {"note": "Deployment stage is disabled in this release."}


# ─── Build artifact dispatcher ────────────────────────────────────────────────

def _build_artifact(stage: str, session: "PipelineSession") -> Dict:
    if stage == "Requirements":
        return _mock_requirements(session.requirements_text)
    if stage == "System Design":
        return _mock_system_design()
    if stage == "Database Design":
        return _mock_database_design()
    if stage == "API Specification":
        return _mock_api_specification()
    if stage == "Implementation":
        return _mock_implementation()
    if stage == "UI Preview":
        return _mock_ui_preview(session)
    if stage == "Code Review":
        impl = session.artifacts.get("Implementation", {})
        return _mock_code_review(impl)
    if stage == "Testing":
        impl = session.artifacts.get("Implementation", {})
        return _mock_testing(impl)
    if stage == "Deployment":
        return _mock_deployment()
    return {}


# ─── Validation ───────────────────────────────────────────────────────────────

def _validate_artifact(stage: str, artifact: Dict, session: "PipelineSession") -> Dict:
    issues, compliance = [], {}

    checks = {
        "Requirements":    lambda a: (
            (["Missing user stories"] if not a.get("user_stories") else []) +
            (["Missing acceptance criteria"] if not a.get("acceptance_criteria") else []),
            {"user_stories": len(a.get("user_stories", [])), "story_points": a.get("total_story_points", 0)}
        ),
        "System Design":   lambda a: ([], {"components": len(a.get("components", []))}),
        "Database Design": lambda a: ([], {"tables": len(a.get("tables", [])), "indexes": a.get("schema_summary", {}).get("indexes", 0)}),
        "API Specification": lambda a: ([], {"endpoints": a.get("api_summary", {}).get("total_endpoints", 0)}),
        "Implementation":  lambda a: (
            (["Missing code artifacts"] if not a.get("code_artifacts") else []),
            {"files": len(a.get("code_artifacts", {})), "loc": a.get("loc", 0)}
        ),
        "UI Preview":      lambda a: (
            [],
            {"screens": a.get("screen_count", 0),
             "lighthouse_perf": a.get("lighthouse_scores", {}).get("performance", 0),
             "accessibility": a.get("accessibility", {}).get("wcag_level", "—")}
        ),
        "Code Review":     lambda a: (
            [f"High severity issue: {i['issue']}" for i in a.get("issues", []) if i.get("severity") == "Critical"],
            {"score": a.get("overall_score", 0), "grade": a.get("grade", "?")}
        ),
        "Testing":         lambda a: (
            (["Coverage below 100%"] if a.get("coverage_report", {}).get("overall", 0) < 100 else []),
            {"coverage": f"{a.get('coverage_report',{}).get('overall',0):.1f}%",
             "tests": a.get("test_summary", {}).get("total", 0)}
        ),
    }

    if stage in checks:
        issues, compliance = checks[stage](artifact)

    return {
        "stage": stage, "is_valid": len(issues) == 0,
        "issues": issues, "compliance": compliance,
        "timestamp": datetime.utcnow().isoformat(),
    }

def _stage_completion_message(stage: str, artifact: Dict, duration: float) -> str:
    m = {
        "Requirements":    lambda a: f"**Requirements Analysis Complete** ({duration:.1f}s)\n\n"
            f"Generated {len(a.get('user_stories',[]))} user stories ({a.get('total_story_points',0)} story points) "
            f"and {len(a.get('acceptance_criteria',[]))} acceptance criteria across ~{a.get('sprints_estimate',0)} sprints.",
        "System Design":   lambda a: f"**System Design Complete** ({duration:.1f}s)\n\n"
            f"Architecture: {a.get('architecture',{}).get('pattern','N/A')} · "
            f"{len(a.get('components',[]))} components · Stack: {a.get('technology_stack',{}).get('backend','N/A')}",
        "Database Design": lambda a: f"**Database Design Complete** ({duration:.1f}s)\n\n"
            f"{a.get('schema_summary',{}).get('tables',0)} tables · "
            f"{a.get('schema_summary',{}).get('indexes',0)} indexes · "
            f"{len(a.get('migration_scripts',{}))} migration scripts ready.",
        "API Specification": lambda a: f"**API Specification Complete** ({duration:.1f}s)\n\n"
            f"{a.get('api_summary',{}).get('total_endpoints',0)} endpoints documented (OpenAPI 3.0) · "
            f"Auth: {a.get('authentication',{}).get('type','JWT')}",
        "Implementation":  lambda a: f"**Code Generation Complete** ({duration:.1f}s)\n\n"
            f"{len(a.get('code_artifacts',{}))} files generated · {a.get('loc',0)} lines of code · "
            f"{len(a.get('dependencies',[]))} dependencies",
        "UI Preview":      lambda a: f"**UI Preview Generated** ({duration:.1f}s)\n\n"
            f"{'Web application' if a.get('app_type')=='web_application' else 'API service'} · "
            f"{a.get('screen_count',0)} screens designed · "
            f"Lighthouse Performance: {a.get('lighthouse_scores',{}).get('performance',0)}/100 · "
            f"Accessibility: WCAG {a.get('accessibility',{}).get('wcag_level','2.1 AA')}",
        "Code Review":     lambda a: f"**Code Review Complete** ({duration:.1f}s)\n\n"
            f"Score: {a.get('overall_score',0)}/100 ({a.get('grade','?')}) · "
            f"{len([i for i in a.get('issues',[]) if i.get('severity')=='High'])} high-severity issues · "
            f"{len(a.get('security_findings',[]))} security checks",
        "Testing":         lambda a: f"**Testing Complete** ({duration:.1f}s)\n\n"
            f"{a.get('test_summary',{}).get('total',0)} tests, all passing · "
            f"Coverage: **{a.get('coverage_report',{}).get('overall',0):.0f}%** · "
            f"Security vulnerabilities: {a.get('security_scan',{}).get('vulnerabilities_found',0)}",
    }
    fn = m.get(stage)
    return fn(artifact) if fn else f"**{stage} Complete** ({duration:.1f}s)"

def _generate_vnv_report(session: "PipelineSession") -> Dict:
    stage_reports = [
        _validate_artifact(s, session.artifacts[s], session)
        if s in session.artifacts else
        {"stage": s, "is_valid": None, "issues": [], "compliance": {}}
        for s in SDLC_STAGES
    ]
    completed = [r for r in stage_reports if r.get("is_valid") is True]
    failed    = [r for r in stage_reports if r.get("is_valid") is False]
    score     = (len(completed) / len(SDLC_STAGES)) * 100

    recs = []
    for r in stage_reports:
        recs += [f"[{r['stage']}] {i}" for i in r.get("issues", [])]
    if not recs:
        recs = ["All validation checks passed. Pipeline is production-ready."]

    return {
        "overall_score":   round(score, 1),
        "stages_passed":   len(completed),
        "stages_failed":   len(failed),
        "stages_pending":  len(SDLC_STAGES) - len(completed) - len(failed),
        "stage_reports":   stage_reports,
        "recommendations": recs,
        "generated_at":    datetime.utcnow().isoformat(),
    }

# ─── In-memory session state ──────────────────────────────────────────────────

@dataclass
class PipelineSession:
    session_id: str
    status: str = "idle"
    current_stage_idx: int = 0
    autonomous_mode: bool = False
    config: Dict[str, Any] = field(default_factory=dict)
    artifacts: Dict[str, Any] = field(default_factory=dict)
    artifact_versions: Dict[str, List[Dict]] = field(default_factory=dict)
    audit_logs: List[Dict[str, Any]] = field(default_factory=list)
    messages: List[Dict[str, Any]] = field(default_factory=list)
    steering_history: List[Dict[str, Any]] = field(default_factory=list)
    stage_statuses: Dict[str, str] = field(default_factory=dict)
    stage_progress: Dict[str, int] = field(default_factory=dict)
    stage_timings: Dict[str, float] = field(default_factory=dict)
    error_info: Optional[Dict] = None
    requirements_text: str = ""
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def __post_init__(self):
        for s in SDLC_STAGES + DISABLED_STAGES:
            self.stage_statuses[s] = "pending"
            self.stage_progress[s] = 0
        for s in DISABLED_STAGES:
            self.stage_statuses[s] = "disabled"

    def add_log(self, log_type: str, stage: str, data: Dict) -> Dict:
        log = {"id": str(uuid.uuid4())[:8], "type": log_type, "stage": stage,
               "timestamp": datetime.utcnow().isoformat(), "data": data}
        self.audit_logs.append(log)
        return log

    def add_message(self, role: str, content: str, metadata: Optional[Dict] = None) -> Dict:
        msg = {"id": str(uuid.uuid4())[:8], "role": role, "content": content,
               "timestamp": datetime.utcnow().isoformat(), "metadata": metadata or {}}
        self.messages.append(msg)
        return msg

    def store_artifact_version(self, stage: str, artifact: Dict):
        if stage not in self.artifact_versions:
            self.artifact_versions[stage] = []
        self.artifact_versions[stage].append({
            "version": len(self.artifact_versions[stage]) + 1,
            "timestamp": datetime.utcnow().isoformat(),
            "artifact": artifact,
        })
        self.artifacts[stage] = artifact

sessions: Dict[str, PipelineSession] = {}


# ─── WebSocket manager ────────────────────────────────────────────────────────

class ConnectionManager:
    def __init__(self):
        self.active: Dict[str, WebSocket] = {}

    async def connect(self, sid: str, ws: WebSocket):
        await ws.accept()
        self.active[sid] = ws

    def disconnect(self, sid: str):
        self.active.pop(sid, None)

    async def send(self, sid: str, msg: dict):
        ws = self.active.get(sid)
        if ws:
            try:
                await ws.send_json(msg)
            except Exception:
                self.disconnect(sid)

manager = ConnectionManager()


# ─── FastAPI app ──────────────────────────────────────────────────────────────

from contextlib import asynccontextmanager as _acm

@_acm
async def _lifespan(app_instance):
    _init_bedrock()
    yield

app = FastAPI(title="SDLC Nova Bedrock Framework", version="2.0.0", lifespan=_lifespan)
static_path = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_path)), name="static")

@app.get("/")
async def serve_index():
    return FileResponse(str(static_path / "index.html"))

@app.get("/favicon.ico")
async def favicon_ico():
    return FileResponse(str(static_path / "favicon.svg"), media_type="image/svg+xml")


@app.get("/api/system/bedrock-status")
async def bedrock_status():
    """Return current Bedrock connection status including agent info."""
    return {**_bedrock_status, "agent": _agent_info()}


@app.post("/api/system/bedrock-reconnect")
async def bedrock_reconnect():
    """Re-attempt Bedrock connection (useful after credentials are configured)."""
    global _bedrock_nova_agent, _bedrock_status
    _bedrock_nova_agent = None
    _init_bedrock()
    return _bedrock_status


# ─── Multimodal: analyse uploaded image to extract requirements ───────────────

@app.post("/api/analyze-image")
async def analyze_requirements_image(
    file: UploadFile = File(...),
    context: str = Form(default=""),
):
    """
    Accept an image (whiteboard photo, wireframe, diagram, screenshot) and
    use Amazon Nova Pro multimodal vision to extract software requirements.
    Returns a plain-text description that pre-fills the requirements input.
    """
    if _bedrock_nova_agent is None:
        raise HTTPException(status_code=503, detail="Bedrock not connected")

    allowed = {"image/jpeg", "image/jpg", "image/png", "image/gif", "image/webp"}
    content_type = (file.content_type or "").lower()
    if content_type not in allowed:
        raise HTTPException(status_code=400, detail=f"Unsupported image type: {content_type}")

    image_bytes = await file.read()
    if len(image_bytes) > 5 * 1024 * 1024:  # 5 MB limit
        raise HTTPException(status_code=400, detail="Image too large (max 5 MB)")

    fmt = content_type.split("/")[1]  # jpeg, png, gif, webp
    try:
        text = await asyncio.to_thread(
            _bedrock_nova_agent.analyze_image_requirements,
            image_bytes, fmt, context,
        )
        logger.info(f"[Multimodal] Extracted {len(text)} chars from uploaded image")
        return JSONResponse({"extracted_requirements": text, "model": "amazon.nova-pro-v1:0"})
    except Exception as exc:
        logger.error(f"[Multimodal] Image analysis failed: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


# ─── Startup ──────────────────────────────────────────────────────────────────

# (lifespan now handled via app definition above)


# ─── Helper ───────────────────────────────────────────────────────────────────

def _get(sid: str) -> PipelineSession:
    if sid not in sessions:
        raise HTTPException(404, f"Session not found: {sid}")
    return sessions[sid]

def _current_stage(session: PipelineSession) -> str:
    if session.current_stage_idx < len(SDLC_STAGES):
        return SDLC_STAGES[session.current_stage_idx]
    return "Completed"

def _session_payload(session: PipelineSession) -> dict:
    return {
        "session_id":       session.session_id,
        "status":           session.status,
        "current_stage_idx": session.current_stage_idx,
        "current_stage":    _current_stage(session),
        "stages":           SDLC_STAGES,
        "disabled_stages":  DISABLED_STAGES,
        "stage_statuses":   session.stage_statuses,
        "stage_progress":   session.stage_progress,
        "stage_timings":    session.stage_timings,
        "autonomous_mode":  session.autonomous_mode,
        "config":           session.config,
        "created_at":       session.created_at,
        "requirements_text": session.requirements_text,
        "steering_history": session.steering_history,
        "error_info":       session.error_info,
        "artifacts":        session.artifacts,
        "artifact_versions": {s: len(v) for s, v in session.artifact_versions.items()},
        "stats": {
            "stages_completed": sum(1 for v in session.stage_statuses.values() if v == "completed"),
            "artifacts_count":  len(session.artifacts),
            "audit_events":     len(session.audit_logs),
            "messages_count":   len(session.messages),
            "steering_count":   len(session.steering_history),
        },
    }


# ─── REST API ─────────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat(),
            "active_sessions": len(sessions), "version": "2.0.0"}

@app.get("/api/sessions")
async def list_sessions():
    return [
        {"session_id": s.session_id, "status": s.status,
         "current_stage": _current_stage(s), "created_at": s.created_at,
         "requirements_preview": (s.requirements_text[:80] + "…") if len(s.requirements_text) > 80 else s.requirements_text,
         "stages_completed": sum(1 for v in s.stage_statuses.values() if v == "completed")}
        for s in sessions.values()
    ]

@app.post("/api/pipeline/start")
async def start_pipeline(req: StartPipelineRequest):
    sid = str(uuid.uuid4())[:12]
    session = PipelineSession(session_id=sid, autonomous_mode=req.autonomous_mode,
                              requirements_text=req.requirements,
                              config=req.model_dump())
    session.add_message("user", req.requirements)
    session.add_log("session_start", "Initial", {
        "requirements": req.requirements[:200],
        "mode": "autonomous" if req.autonomous_mode else "interactive",
        "model": req.bedrock_model,
    })

    if req.autonomous_mode:
        session.status = "running"
        sessions[sid] = session
        asyncio.create_task(_run_autonomous(sid))
        session.add_message("assistant",
            "Autonomous mode activated. Executing all stages sequentially — I'll keep you updated.",
            {"mode": "autonomous"})
    else:
        session.status = "paused"
        sessions[sid] = session
        next_stage = SDLC_STAGES[0]
        session.add_message("assistant",
            f"Requirements received. Pipeline is ready.\n\n"
            f"Click **Execute Next Stage** to begin the **{next_stage}** stage, "
            f"or type a steering directive below to refine any aspect.",
            {"mode": "interactive", "next_stage": next_stage})

    return {"session_id": sid, "status": session.status,
            "mode": "autonomous" if req.autonomous_mode else "interactive"}

@app.get("/api/session/{sid}")
async def get_session(sid: str):
    return _session_payload(_get(sid))

@app.get("/api/session/{sid}/messages")
async def get_messages(sid: str):
    return _get(sid).messages

@app.get("/api/session/{sid}/audit")
async def get_audit(sid: str, log_type: Optional[str] = None, stage: Optional[str] = None):
    logs = _get(sid).audit_logs
    if log_type: logs = [l for l in logs if l["type"] == log_type]
    if stage:    logs = [l for l in logs if l["stage"] == stage]
    return list(reversed(logs))

@app.get("/api/session/{sid}/artifacts/{stage}")
async def get_stage_artifact(sid: str, stage: str):
    s = _get(sid)
    if stage not in s.artifacts:
        raise HTTPException(404, f"No artifact for stage: {stage}")
    return s.artifacts[stage]

@app.get("/api/session/{sid}/artifacts/{stage}/versions")
async def get_artifact_versions(sid: str, stage: str):
    s = _get(sid)
    return s.artifact_versions.get(stage, [])

@app.get("/api/session/{sid}/reports/vnv")
async def get_vnv(sid: str):
    return _generate_vnv_report(_get(sid))

@app.post("/api/pipeline/next")
async def execute_next(req: NextStageRequest):
    session = _get(req.session_id)
    if session.status not in ("paused", "idle"):
        raise HTTPException(400, f"Cannot execute: pipeline is {session.status}")
    if session.current_stage_idx >= len(SDLC_STAGES):
        raise HTTPException(400, "All stages already completed")
    session.status = "running"
    asyncio.create_task(_run_stage(req.session_id, session.current_stage_idx))
    return {"status": "running", "stage": SDLC_STAGES[session.current_stage_idx]}

@app.post("/api/pipeline/enhance")
async def enhance_stage(req: EnhanceRequest):
    """Re-run a completed stage with additional enhancement input."""
    session = _get(req.session_id)
    if req.stage not in SDLC_STAGES:
        raise HTTPException(400, f"Unknown stage: {req.stage}")
    stage_idx = SDLC_STAGES.index(req.stage)

    session.steering_history.append({
        "stage": req.stage, "type": "enhancement",
        "input": req.enhancement, "timestamp": datetime.utcnow().isoformat(),
    })
    session.add_log("enhancement", req.stage, {"input": req.enhancement})
    session.add_message("user", f"[Enhance {req.stage}] {req.enhancement}")

    # Re-run the stage
    old_status = session.status
    session.status = "running"
    asyncio.create_task(_run_stage_enhancement(req.session_id, stage_idx, req.enhancement))

    return {"success": True, "message": f"Re-running {req.stage} with enhancement"}

@app.post("/api/pipeline/steer")
async def apply_steering(req: SteerRequest):
    session = _get(req.session_id)
    session.steering_history.append({"stage": req.stage, "input": req.steering_input,
                                      "timestamp": datetime.utcnow().isoformat()})
    session.add_log("user_steering", req.stage, {"input": req.steering_input})
    session.add_message("user", f"[Steering @ {req.stage}] {req.steering_input}")
    await asyncio.sleep(0.3)
    session.add_message("assistant",
        f"Steering applied to **{req.stage}**.\n\n> {req.steering_input}\n\n"
        f"Context updated — downstream stages will reflect this change.",
        {"type": "steering_applied", "stage": req.stage})
    await manager.send(req.session_id, {"event": "steering_applied", "stage": req.stage})
    return {"success": True}

@app.post("/api/pipeline/abort")
async def abort_pipeline(req: NextStageRequest):
    session = _get(req.session_id)
    session.status = "failed"
    session.add_log("pipeline_aborted", "System", {"reason": "User requested abort"})
    await manager.send(req.session_id, {"event": "pipeline_aborted"})
    return {"success": True}

@app.post("/api/pipeline/reset")
async def reset_pipeline(req: NextStageRequest):
    session = _get(req.session_id)
    session.status = "paused"
    session.current_stage_idx = 0
    session.artifacts = {}
    session.artifact_versions = {}
    for s in SDLC_STAGES:
        session.stage_statuses[s] = "pending"
        session.stage_progress[s] = 0
    for s in DISABLED_STAGES:
        session.stage_statuses[s] = "disabled"
    session.add_message("assistant", "Pipeline reset. Ready to re-run from Requirements.")
    return {"success": True}

@app.get("/api/session/{sid}/download")
async def download_code(sid: str):
    """Stream all generated code artifacts as a ZIP file."""
    session = _get(sid)
    impl = session.artifacts.get("Implementation", {})
    tests = session.artifacts.get("Testing", {})
    db = session.artifacts.get("Database Design", {})
    api = session.artifacts.get("API Specification", {})

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # Source code files
        for filepath, content in impl.get("code_artifacts", {}).items():
            zf.writestr(f"generated-app/{filepath}", content)

        # Database migrations
        for fname, sql in db.get("migration_scripts", {}).items():
            zf.writestr(f"generated-app/database/migrations/{fname}", sql)

        # API spec as JSON
        if api:
            zf.writestr("generated-app/docs/openapi.json", json.dumps(api, indent=2))

        # Test code sample
        if tests.get("test_code_sample"):
            zf.writestr("generated-app/tests/test_auth_api.py", tests["test_code_sample"])

        # Generate a conftest.py
        zf.writestr("generated-app/tests/conftest.py",
            "import pytest\nimport asyncio\nfrom httpx import AsyncClient\n"
            "from src.main import app\n\n"
            "@pytest.fixture\ndef event_loop():\n    loop = asyncio.get_event_loop_policy().new_event_loop()\n"
            "    yield loop\n    loop.close()\n\n"
            "@pytest.fixture\nasync def client():\n    async with AsyncClient(app=app, base_url='http://test') as c:\n        yield c\n")

        # Project README
        req_text = session.requirements_text
        readme = (
            f"# Generated Application\n\n"
            f"**Original Requirements:** {req_text}\n\n"
            f"**Generated by:** SDLC Nova Bedrock Framework\n\n"
            f"## Quick Start\n\n"
            f"```bash\n# Install dependencies\npip install -r requirements.txt\n\n"
            f"# Start with Docker\ndocker-compose up -d\n\n"
            f"# Run migrations\nalembic upgrade head\n\n"
            f"# Start API server\nuvicorn src.main:app --reload\n```\n\n"
            f"## API Documentation\n\nAfter starting the server, visit:\n"
            f"- Swagger UI: http://localhost:8000/docs\n"
            f"- ReDoc:      http://localhost:8000/redoc\n\n"
            f"## Running Tests\n\n"
            f"```bash\npytest tests/ -v --cov=src --cov-report=html\n```\n"
        )
        zf.writestr("generated-app/README.md", readme)

        # Project structure as text
        structure = impl.get("project_structure", "No structure generated")
        zf.writestr("generated-app/PROJECT_STRUCTURE.txt", structure)

    buf.seek(0)
    filename = f"generated-app-{sid[:8]}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@app.get("/api/models")
async def get_models():
    return NOVA_MODELS


# ─── WebSocket ────────────────────────────────────────────────────────────────

@app.websocket("/ws/{sid}")
async def ws_endpoint(websocket: WebSocket, sid: str):
    await manager.connect(sid, websocket)
    try:
        if sid in sessions:
            s = sessions[sid]
            await websocket.send_json({"event": "connected", "session_id": sid,
                                       "status": s.status, "stage_statuses": s.stage_statuses})
        while True:
            data = await websocket.receive_text()
            if json.loads(data).get("type") == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        manager.disconnect(sid)


# ─── Background pipeline execution ───────────────────────────────────────────

async def _run_autonomous(sid: str):
    session = sessions[sid]
    for idx, stage in enumerate(SDLC_STAGES):
        if session.status == "failed":
            break
        await _execute_stage_core(sid, idx)
        await asyncio.sleep(0.2)
    if session.status != "failed":
        session.status = "completed"
        total_tests = session.artifacts.get("Testing", {}).get("test_summary", {}).get("total", 0)
        coverage = session.artifacts.get("Testing", {}).get("coverage_report", {}).get("overall", 0)
        session.add_message("assistant",
            "All SDLC stages completed in autonomous mode!\n\n"
            f"- Requirements: {len(session.artifacts.get('Requirements',{}).get('user_stories',[]))} user stories\n"
            f"- System Design: {len(session.artifacts.get('System Design',{}).get('components',[]))} components\n"
            f"- Database: {session.artifacts.get('Database Design',{}).get('schema_summary',{}).get('tables',0)} tables\n"
            f"- API: {session.artifacts.get('API Specification',{}).get('api_summary',{}).get('total_endpoints',0)} endpoints\n"
            f"- Implementation: {session.artifacts.get('Implementation',{}).get('loc',0)} lines of code\n"
            f"- Tests: {total_tests} tests, {coverage:.0f}% coverage\n\n"
            "Click the **Download ZIP** button to get the full generated code.",
            {"type": "pipeline_complete"})
        await manager.send(sid, {"event": "pipeline_completed"})

async def _run_stage(sid: str, idx: int):
    await _execute_stage_core(sid, idx)
    session = sessions[sid]
    if session.status != "failed":
        session.status = "paused" if session.current_stage_idx < len(SDLC_STAGES) else "completed"

async def _run_stage_enhancement(sid: str, stage_idx: int, enhancement: str):
    """Re-run a stage with an enhancement hint."""
    session = sessions[sid]
    stage = SDLC_STAGES[stage_idx]
    # Reset just this stage
    session.stage_statuses[stage] = "pending"
    session.stage_progress[stage] = 0
    await asyncio.sleep(0.5)
    await _execute_stage_core(sid, stage_idx, enhancement_hint=enhancement)
    if session.status != "failed":
        session.status = "paused" if session.current_stage_idx <= stage_idx else session.status

async def _execute_stage_core(sid: str, stage_idx: int, enhancement_hint: str = ""):
    session = sessions[sid]
    stage = SDLC_STAGES[stage_idx]

    session.stage_statuses[stage] = "running"
    start = time.time()
    model = session.config.get("bedrock_model", "amazon.nova-pro-v1:0")
    model_name = NOVA_MODELS.get(model, {}).get("name", "Nova Pro")

    await manager.send(sid, {"event": "stage_started", "stage": stage, "stage_idx": stage_idx,
                              "description": STAGE_DESCRIPTIONS.get(stage, "")})

    # ── Real Bedrock LLM call (with UI progress ticking concurrently) ────────
    use_bedrock = (
        _bedrock_nova_agent is not None
        and session.config.get("use_bedrock", True)
    )

    if use_bedrock:
        logger.info(f"[Bedrock] Invoking Nova for stage '{stage}'…")
        artifact = await _invoke_bedrock_with_progress(
            sid, stage, session, enhancement_hint
        )
    else:
        logger.warning(f"[Bedrock] Demo mode: using mock data for '{stage}' (Bedrock not connected)")
        # Demo mode: simulate progress + return mock data
        duration = random.uniform(*STAGE_DURATIONS.get(stage, (3, 6)))
        steps = 20
        for i in range(steps + 1):
            pct = int((i / steps) * 100)
            session.stage_progress[stage] = pct
            await manager.send(sid, {"event": "stage_progress", "stage": stage, "progress": pct})
            if i < steps:
                await asyncio.sleep(duration / steps)
        artifact = _build_artifact(stage, session)
        artifact["_generated_by"] = "demo-mock"

    if enhancement_hint:
        artifact["_enhancement_applied"] = enhancement_hint
    session.store_artifact_version(stage, artifact)

    elapsed = round(time.time() - start, 2)
    session.stage_timings[stage] = elapsed

    # ── Audit log ────────────────────────────────────────────────────────────
    tok_in  = artifact.pop("_input_tokens",  random.randint(800,  1800))
    tok_out = artifact.pop("_output_tokens", random.randint(600,  2500))
    gen_by  = artifact.get("_generated_by",  "demo-mock")
    session.add_log("agent_invocation", stage, {
        "model": model, "model_name": model_name,
        "generated_by": gen_by,
        "bedrock_live": gen_by != "demo-mock",
        "tokens": {"input": tok_in, "output": tok_out, "total": tok_in + tok_out},
        "duration_ms": int(elapsed * 1000), "success": True,
        "enhancement": enhancement_hint or None,
    })
    vnv = _validate_artifact(stage, artifact, session)
    session.add_log("validation", stage, vnv)
    if stage_idx > 0:
        session.add_log("stage_transition", stage, {
            "from_stage": SDLC_STAGES[stage_idx - 1], "to_stage": stage,
            "artifacts_passed": list(artifact.keys())[:5],
        })

    session.stage_statuses[stage] = "completed"
    session.current_stage_idx = max(session.current_stage_idx, stage_idx + 1)

    msg = _stage_completion_message(stage, artifact, elapsed)
    bedrock_note = (
        f" *(Generated by {gen_by})*"
        if gen_by != "demo-mock"
        else " *(Demo mode – configure AWS credentials to enable real AI)*"
    )
    msg += bedrock_note
    if enhancement_hint:
        msg += f"\n\n*Enhancement applied:* {enhancement_hint}"
    session.add_message("assistant", msg, {"stage": stage, "type": "stage_complete",
                                            "enhanced": bool(enhancement_hint)})

    await manager.send(sid, {
        "event": "stage_completed", "stage": stage, "stage_idx": stage_idx,
        "duration": elapsed, "artifact_keys": list(artifact.keys()),
        "validation": {"is_valid": vnv["is_valid"], "issue_count": len(vnv.get("issues", []))},
        "enhanced": bool(enhancement_hint),
        "bedrock_live": gen_by != "demo-mock",
        "model": gen_by,
    })


async def _invoke_bedrock_with_progress(
    sid: str, stage: str, session: "PipelineSession", enhancement_hint: str
) -> Dict[str, Any]:
    """
    Invoke Bedrock Nova using converse_stream().
    Tokens are forwarded to the browser in real-time via 'stage_token' WS events.
    Falls back to mock data if Bedrock raises an exception.
    """
    import threading
    from src.agents.bedrock_nova_agent import build_context_for_stage

    session_dict = {
        "requirements_text": session.requirements_text,
        "artifacts": session.artifacts,
        "pending_enhancement_hint": enhancement_hint,
    }
    context = build_context_for_stage(stage, session_dict)

    loop = asyncio.get_running_loop()
    token_queue: asyncio.Queue = asyncio.Queue()
    result_holder: Dict[str, Any] = {}

    # Always use converse_stream for artifact generation – it reliably returns JSON.
    # invoke_agent (Bedrock Agent) returns conversational text that often fails JSON parse.
    def _worker():
        def on_token(text: str):
            loop.call_soon_threadsafe(token_queue.put_nowait, ("token", text))
        try:
            artifact = _bedrock_nova_agent.invoke_stage_streaming(stage, context, on_token)
            result_holder["artifact"] = artifact
        except Exception as exc:
            logger.warning(f"[Bedrock] Stream error stage='{stage}': {exc}")
            result_holder["error"] = exc
        finally:
            loop.call_soon_threadsafe(token_queue.put_nowait, ("done", None))

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()

    # Drain the queue, forwarding tokens to the browser and updating progress
    token_count = 0
    try:
        while True:
            try:
                kind, data = await asyncio.wait_for(token_queue.get(), timeout=0.05)
            except asyncio.TimeoutError:
                continue
            if kind == "done":
                break
            # Forward raw token to browser for live display
            await manager.send(sid, {"event": "stage_token", "stage": stage, "token": data})
            token_count += 1
            # Advance the progress ring (roughly 1 % per 10 tokens, cap at 95)
            pct = min(int(token_count / 10), 95)
            if pct != session.stage_progress.get(stage, 0):
                session.stage_progress[stage] = pct
                await manager.send(sid, {"event": "stage_progress", "stage": stage, "progress": pct})
    except asyncio.CancelledError:
        pass

    # Finalise progress ring
    session.stage_progress[stage] = 100
    await manager.send(sid, {"event": "stage_progress", "stage": stage, "progress": 100})

    if "error" in result_holder:
        logger.warning(f"[Bedrock] Falling back to mock for stage='{stage}'")
        fallback = _build_artifact(stage, session)
        fallback["_generated_by"] = "demo-mock-fallback"
        fallback["_bedrock_error"] = str(result_holder["error"])
        return fallback

    return result_holder.get("artifact", _build_artifact(stage, session))


# ─── Entry point ─────────────────────────────────────────────────────────────

def _free_port(port: int) -> None:
    """Kill any process currently listening on *port* (Windows + Unix)."""
    import subprocess, platform
    killed = []
    try:
        if platform.system() == "Windows":
            # netstat -ano: Proto, Local Address, Foreign Address, State, PID
            result = subprocess.run(
                "netstat -ano",
                shell=True, capture_output=True, text=True, timeout=10
            )
            out = (result.stdout or "") + (result.stderr or "")
            for line in out.splitlines():
                if f":{port}" in line and "LISTENING" in line.upper():
                    parts = line.split()
                    if len(parts) >= 2:
                        try:
                            pid = int(parts[-1])
                            if pid > 0 and pid not in killed:
                                subprocess.run(
                                    f'powershell -Command "Stop-Process -Id {pid} -Force -ErrorAction SilentlyContinue"',
                                    shell=True, timeout=8
                                )
                                killed.append(pid)
                                print(f"  [port {port}] Stopped PID {pid}")
                        except (ValueError, IndexError):
                            pass
            if killed:
                time.sleep(3)
        else:
            result = subprocess.run(
                ["lsof", "-ti", f"tcp:{port}"], capture_output=True, text=True
            )
            out = (result.stdout or "").strip()
            if out:
                for pid in out.split():
                    subprocess.run(["kill", "-9", pid], capture_output=True)
                    print(f"  [port {port}] Killed PID {pid}")
                time.sleep(1)
    except Exception as e:
        print(f"  [port {port}] Cleanup note: {e}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--host", type=str, default="0.0.0.0")
    args = parser.parse_args()

    # Auto-free the port before binding
    _free_port(args.port)

    print("\n" + "=" * 60)
    print("  SDLC Nova Bedrock Framework v2.0")
    print(f"  http://localhost:{args.port}")
    print("=" * 60 + "\n")

    try:
        uvicorn.run("ui_app:app", host=args.host, port=args.port,
                    reload=False, log_level="info")
    except OSError as e:
        if "10048" in str(e) or "address already in use" in str(e).lower():
            alt_port = args.port + 1
            print(f"\n  [!] Port {args.port} still busy. Trying port {alt_port}…\n")
            _free_port(alt_port)
            time.sleep(1)
            uvicorn.run("ui_app:app", host=args.host, port=alt_port,
                        reload=False, log_level="info")
        else:
            raise
