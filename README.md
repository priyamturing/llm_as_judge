# LLM-as-Judge: Task Harness Evaluation System

A multi-model evaluation framework for assessing LLM task harnesses (prompts and verifiers) using an LLM-as-Judge approach with consensus-based scoring.

## Overview

This system evaluates task harnesses designed for autonomous AI agents working with Jira MCP servers. It supports:

- **Multiple evaluation types**: Full harness, prompt-only, or verifier-only
- **Multiple LLM providers**: Anthropic, OpenAI, Google, xAI, and OpenRouter
- **Consensus strategy**: Run multiple models and synthesize their evaluations into a final report
- **Async processing**: Celery-based job queue for handling long-running evaluations

## Features

- 🤖 **Multi-model support**: Claude, GPT, Gemini, Grok, and any OpenRouter model
- 📊 **Structured scoring**: Rubric-based evaluation with detailed justifications
- 🔄 **Consensus aggregation**: Synthesize reports from multiple models
- 📝 **Detailed reports**: Markdown reports with scores and reasoning
- 🔧 **Retry mechanisms**: Automatic retries for API failures
- 🐳 **Docker-based**: Easy deployment with Docker Compose

## Prerequisites

- Docker and Docker Compose
- API keys for the LLM providers you want to use

## Setup

### 1. Configure API Keys

Create a `.env` file in the project root:

```bash
# Required - add at least one
ANTHROPIC_API_KEY=sk-ant-...
GOOGLE_API_KEY=AIza...
OPENAI_API_KEY=sk-...
XAI_API_KEY=xai-...
OPENROUTER_API_KEY=sk-or-...

# Optional
DEEPSEEK_API_KEY=sk-...
```

### 2. Configure Docker Compose

Update the volume mounts in `docker-compose.yml` to point to your local paths:

```yaml
services:
  judge-app:
    volumes:
      # Mount the Jira MCP codebase (for agent analysis)
      - /path/to/jira_mcp_codebase:/app/jira_mcp_codebase:ro
      
      # Mount temp data directory (for evaluation outputs)
      - ./temp_data:/app/temp_data:rw
      
      # Mount tool schema
      - ./tool_schema.json:/app/tool_schema.json:ro
      
      # Mount seed database
      - ./jira.db:/app/jira.db:ro
```

### 3. Build and Start Services

```bash
# Build and start in detached mode
docker compose up -d --build
```

This starts:
- **judge-app**: FastAPI server + Celery worker on port 8000
- **redis**: Job queue backend

### 4. Verify It's Running

```bash
curl http://localhost:8000/health
```

Expected response:
```json
{"status": "healthy"}
```

### 5. Rebuild After Code Changes

```bash
docker compose up -d --build
```

### 6. View Logs

```bash
# All logs
docker compose logs -f

# Just the app logs
docker compose logs -f judge-app
```

### 7. Stop Services

```bash
docker compose down
```

### 8. Clear Job Queue (if needed)

```bash
docker compose exec redis redis-cli FLUSHALL
docker compose restart judge-app
```

## Usage

### Harness Evaluation (Prompt + Verifier)

Evaluates both the prompt quality and all verifiers in the harness.

```bash
curl -X POST http://localhost:8000/evaluate-harness \
  -F "harness_file=@Harness/sample_task_1.json" \
  -F "seed_db_file=@jira.db" \
  -F "tool_schema_file=@tool_schema.json" \
  -F "strategy=consensus" \
  -F "models=claude-opus-4-5,google:gemini-3-pro-preview,grok-4-1-fast-reasoning" \
  -F "repeat=1" \
  -F "label=my_harness_eval"
```

### Verifier-Only Evaluation

Evaluates only the verifiers (correctness, completeness, robustness, atomicity).

```bash
curl -X POST http://localhost:8000/evaluate-verifier \
  -F "harness_file=@task.json" \
  -F "seed_db_file=@jira.db" \
  -F "tool_schema_file=@tool_schema.json" \
  -F "strategy=consensus" \
  -F "models=claude-opus-4-5,google:gemini-3-pro-preview" \
  -F "label=verifier_check"
```

### Prompt-Only Evaluation

Evaluates only the prompt quality (clarity, completeness, realism).

```bash
curl -X POST http://localhost:8000/evaluate-prompt \
  -F "harness_file=@task.json" \
  -F "seed_db_file=@jira.db" \
  -F "tool_schema_file=@tool_schema.json" \
  -F "strategy=consensus" \
  -F "models=claude-opus-4-5,google:gemini-3-pro-preview" \
  -F "label=prompt_check"
```

### Request Parameters

| Parameter | Required | Description |
|-----------|----------|-------------|
| `harness_file` | Yes | JSON file containing the task harness |
| `seed_db_file` | Yes | SQLite database with initial state |
| `tool_schema_file` | Yes | JSON file with tool definitions |
| `strategy` | No | `consensus` (default), `parallel`, or `single` |
| `models` | No | Comma-separated list of models |
| `repeat` | No | Number of times to repeat each model (default: 1) |
| `label` | No | Custom label for the evaluation |

### Check Evaluation Status

```bash
curl http://localhost:8000/result/<task_id>
```

Response:
```json
{
  "task_id": "abc123...",
  "status": "SUCCESS",
  "label": "my_eval",
  "agent_type": "harness_evaluator",
  "strategy": "consensus",
  "models": ["claude-opus-4-5", "google:gemini-3-pro-preview"]
}
```

### Download Report

```bash
# Download as markdown file
curl http://localhost:8000/download/<task_id> -o report.md
```

### View Execution Logs

```bash
curl http://localhost:8000/logs/<task_id>
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Health check |
| `/models` | GET | List available models |
| `/evaluate-harness` | POST | Full harness evaluation (prompt + verifiers) |
| `/evaluate-verifier` | POST | Verifier-only evaluation |
| `/evaluate-prompt` | POST | Prompt-only evaluation |
| `/result/<task_id>` | GET | Get evaluation status |
| `/download/<task_id>` | GET | Download completed report |
| `/logs/<task_id>` | GET | View execution logs |

## Supported Models

### Anthropic Models

| Name | Description |
|------|-------------|
| `claude-opus-4-5` | Claude Opus 4.5 with thinking |
| `claude-sonnet-4-5` | Claude Sonnet 4.5 with thinking |
| `claude-sonnet-4` | Claude Sonnet 4 with thinking |
| `claude-3.5-sonnet` | Claude 3.5 Sonnet |

### OpenAI Models

| Name | Description |
|------|-------------|
| `gpt-4o` | GPT-4o |
| `gpt-4o-mini` | GPT-4o Mini |
| `o1` | OpenAI o1 with reasoning |
| `o3-mini` | OpenAI o3-mini with reasoning |
| `gpt-5.1` | GPT-5.1 with reasoning |
| `gpt-5.1-codex` | GPT-5.1 Codex |

### xAI Models

| Name | Description |
|------|-------------|
| `grok-4-1-fast-reasoning` | Grok 4.1 Fast with reasoning |

### Google Models (prefix with `google:`)

```
google:gemini-3-pro-preview
google:gemini-2.5-flash
google:gemini-2.5-pro
```

### OpenRouter Models (prefix with `openrouter:`)

Use any model from [OpenRouter](https://openrouter.ai/models):

```
openrouter:anthropic/claude-3.5-sonnet
openrouter:google/gemini-2.5-flash-lite
openrouter:x-ai/grok-4.1-fast
openrouter:deepseek/deepseek-v3.2
openrouter:moonshotai/kimi-k2-thinking
```

## Evaluation Strategies

### `consensus` (default)

1. Runs each model independently in parallel
2. Collects all individual evaluation reports
3. Uses an aggregator model to synthesize a final consensus report
4. Resolves disagreements with detailed reasoning

### `parallel`

Runs all models in parallel and returns individual reports without aggregation.

### `single`

Runs a single model evaluation.

## Evaluation Rubrics

### Prompt Evaluation

| Criterion | Score Range | Description |
|-----------|-------------|-------------|
| Clarity & Completeness | 1-3 | How unambiguous and explicit the prompt is |
| Realism | 1-3 | Whether it reflects authentic Jira workflows |

**Score meanings:**
- 3 = Crystal-clear / Realistic
- 2 = Partially clear / Somewhat realistic
- 1 = Ambiguous / Unrealistic

### Verifier Evaluation

| Criterion | Score | Description |
|-----------|-------|-------------|
| Correctness | 0-1 | Does it correctly detect success/failure? |
| Completeness | 0-1 | Does it cover all prompt requirements? |
| Robustness | 0-1 | Does it handle acceptable variations? |
| Atomicity | 0-1 | Does it check exactly one thing? |

## Project Structure

```
llm_as_judge/
├── backend/
│   ├── agents/           # Evaluation agents
│   │   ├── harness_evaluator.py
│   │   ├── verifier_evaluator.py
│   │   └── prompt_evaluator.py
│   ├── api/              # FastAPI routes
│   ├── llm/              # LLM factory and registry
│   ├── strategies/       # Evaluation strategies
│   └── worker/           # Celery tasks
├── frontend/             # Simple HTML UI
├── Harness/              # Sample task harnesses
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── jira.db               # Sample seed database
└── tool_schema.json      # Tool definitions
```

## Troubleshooting

### Container won't start

```bash
# Check logs
docker compose logs judge-app

# Rebuild from scratch
docker compose down
docker compose up -d --build
```

### Evaluation stuck or timed out

```bash
# Check task status
curl http://localhost:8000/result/<task_id>

# View logs for errors
curl http://localhost:8000/logs/<task_id>

# Check worker logs
docker compose logs judge-app | grep -i error
```

### Clear stuck jobs

```bash
docker compose exec redis redis-cli FLUSHALL
docker compose restart judge-app
```

### Model-specific issues

- **Google schema errors**: The system auto-falls back to JSON extraction
- **Anthropic context overflow**: Large prompts may fail; try smaller harnesses
- **OpenRouter rate limits**: Add delays between requests or use fewer models
- **Timeout errors**: The system retries up to 5 times automatically
