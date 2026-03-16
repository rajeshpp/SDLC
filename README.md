# Nova SDLC Architect
### Agentic AI for Full-Stack Software Development · Amazon Nova · AWS Bedrock

> **Amazon Nova Hackathon 2025 — Category: Agentic AI**  
> `#AmazonNova`

---

## What It Does

**Nova SDLC Architect** transforms a plain-English requirement (or a whiteboard photo, or a voice description) into a complete, production-ready software project — in minutes — by orchestrating **8 specialised Amazon Nova AI agents** through every phase of the Software Development Lifecycle.

| Agent | Nova Model | Produces |
|---|---|---|
| Requirements Analyst | Nova Pro v1 | User stories, DoR/DoD, risk register, stakeholder map |
| Solution Architect | Nova Pro v1 | System design, ADRs, sequence diagrams, SLOs |
| Data Architect | Nova Pro v1 | Full DB schema, ERD, migrations, indexes |
| API Design | Nova Pro v1 | OpenAPI spec, endpoints, auth flows |
| Senior Dev | Nova Pro v1 | Full source code across all layers |
| UI/UX Design | Nova Lite v1 | Screen mockups, design system, Lighthouse scores |
| Code Review | Nova Lite v1 | Issues, security findings, complexity analysis |
| QA Automation | Nova Pro v1 | 100% test coverage — unit, integration, e2e, perf |

---

## Wow Features

### 🔴 Live Token Streaming
Watch Amazon Nova **think in real-time**. Every token the model generates appears instantly in a terminal-style panel — green text on dark background, blinking cursor — before the structured artifact is rendered. Uses `bedrock-runtime.converse_stream()`.

### 🎙️ Voice Input
Click **Voice** in the New Project modal and speak your requirements. The browser's Web Speech API transcribes them in real-time. Hit Stop — and the pipeline launches.

### 🖼️ Multimodal Image Analysis
Upload a **whiteboard photo, wireframe, diagram, or screenshot**. Amazon Nova Pro's vision capability reads the image and extracts a comprehensive requirements list automatically — no typing needed.

### 🤖 Agent Handoff Visualization
Between every stage, an animated banner shows exactly which agent just finished and which is next — e.g. *"Requirements Analyst Agent completed → handing off context to Solution Architect Agent"*.

### 📦 ZIP Download
Once all stages complete, download the entire generated project as a ZIP — ready to run locally.

---

## Amazon Nova Integration

| API Used | Where |
|---|---|
| `bedrock-runtime.converse_stream()` | All 8 stages — real-time token streaming |
| `bedrock-runtime.converse()` | Image analysis, retries |
| Nova Pro multimodal (image input) | Requirements image upload |
| Model: `amazon.nova-pro-v1:0` | Requirements, Architecture, DB, API, Implementation, Testing |
| Model: `amazon.nova-lite-v1:0` | UI Preview, Code Review (lighter tasks) |

No static text generation. Every artifact is 100% LLM-generated. Falls back to demo mode gracefully if AWS credentials are not configured.

---

## Architecture

```
Browser (SPA)
  │  WebSocket (real-time tokens + progress)
  │  REST API (sessions, pipeline control, ZIP download)
  ▼
FastAPI Backend (Python)
  │
  ├── PipelineSession (in-memory state)
  │
  ├── BedrockNovaAgent
  │     ├── invoke_stage_streaming()  ← converse_stream
  │     ├── invoke_stage()            ← converse (retry/fallback)
  │     └── analyze_image_requirements() ← multimodal vision
  │
  └── Amazon Bedrock Runtime (boto3)
        └── amazon.nova-pro-v1:0 / amazon.nova-lite-v1:0
```

**Frontend**: Vanilla JS SPA · No framework · Custom dark theme CSS  
**Backend**: FastAPI + uvicorn · Python 3.10+  
**AI**: Amazon Bedrock Nova via boto3

---

## Quick Start

### Prerequisites
- Python 3.10+
- AWS account with Bedrock Nova access enabled (us-east-1 recommended)
- AWS credentials configured (`~/.aws/credentials` or environment variables)

### Run

```bash
# Windows
run_ui.bat

# Mac / Linux
pip install -r requirements.txt
python ui_app.py
```

Open **http://localhost:8080**

### AWS Credentials

```bash
# Option A – AWS CLI
aws configure

# Option B – Environment variables
set AWS_ACCESS_KEY_ID=...
set AWS_SECRET_ACCESS_KEY=...
set AWS_DEFAULT_REGION=us-east-1
```

> The app works in **Demo Mode** without AWS credentials — all stages run with rich mock data.

---

## Hackathon Category

**Agentic AI** — 8 specialised Amazon Nova agents tackle a complex real-world problem (software development) autonomously, passing structured context to each other across the full SDLC.

Secondary features also touch **Multimodal Understanding** (image → requirements via Nova Pro vision) and lay the groundwork for **Voice AI** (Web Speech API input + Nova Sonic integration path).

---

## Judging Criteria Alignment

| Criterion | Score | How We Address It |
|---|---|---|
| Technical Implementation (60%) | ★★★★★ | Real Nova API calls, converse_stream, multimodal, 8-agent pipeline, WebSocket, robust fallback |
| Enterprise / Community Impact (20%) | ★★★★☆ | Reduces software planning from weeks to minutes; democratises architecture expertise |
| Creativity & Innovation (20%) | ★★★★★ | Live streaming terminal, voice input, image-to-requirements, agent handoff visualization |

---

## File Structure

```
SDLC_LifeCycle/
├── ui_app.py                   # FastAPI backend, pipeline orchestration
├── src/
│   └── agents/
│       └── bedrock_nova_agent.py  # Nova API integration (streaming + multimodal)
├── static/
│   ├── index.html              # Single-page application
│   ├── css/app.css             # Custom dark theme design system
│   ├── js/app.js               # All client-side logic
│   └── favicon.svg
├── create_bedrock_agent.py     # Optional: provision Bedrock Agent resource
├── requirements.txt
└── run_ui.bat                  # Windows launcher (auto port cleanup)
```
