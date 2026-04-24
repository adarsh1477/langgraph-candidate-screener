# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the app

```bash
uvicorn main:app --port 8001
```

Docker (runs on port 8000 internally):
```bash
docker build -t langgraph-app .
docker run -p 8000:8000 --env-file .env langgraph-app
```

Install dependencies:
```bash
pip install -r requirements.txt
```

Requires `ANTHROPIC_API_KEY` in a `.env` file at the project root.

## Architecture

This is an AI candidate screening app. The two source files have distinct responsibilities:

**`app.py`** — Pure LangGraph logic. Defines the graph state, Pydantic output schemas, and three nodes wired together into a `StateGraph`. No FastAPI concerns here.

**`main.py`** — FastAPI layer. Builds the graph once at startup (`graph = build_graph()`), exposes two POST endpoints, handles PDF/text parsing, and mounts the static frontend last (important — API routes must be registered before the static mount or they are shadowed).

### LangGraph workflow (`app.py`)

The graph has three nodes and a conditional router:

```
extract_skills → score_candidate ──(router)──► write_rejection → END
                      ↑                   └──► END (score ≥ 40)
                      └── retry if not confident (max 3 times)
```

1. **`extract_skills_node`** — Calls Claude with the job description to produce `ExtractedSkills` (technical skills, soft skills, required years).
2. **`score_candidate_node`** — Calls Claude to score the resume against extracted skills, returning `CandidateEvaluation`. Includes a `retry_count` in state; on retries the prompt becomes more directive to force `is_confident=true`.
3. **`rejection_email_node`** — Only reached when `overall_score < 40`. Generates a `RejectionEmail` with subject + body.

**Router (`route_after_scoring`)**: If `is_confident=False` and `retry_count < 3`, loops back to `score_candidate`. Once confident (or retries exhausted), routes to `write_rejection` if score < 40, otherwise `END`.

### API endpoints

| Endpoint | Method | Input | Notes |
|---|---|---|---|
| `/api/analyze` | POST | JSON `{job_description, candidate_resume}` | Plain text resume |
| `/api/analyze-file` | POST | multipart form `job_description` + `resume_file` | `.pdf` or `.txt`; text-based PDFs only |

### Frontend (`static/`)

Vanilla HTML/CSS/JS served by FastAPI's `StaticFiles` mount. Calls `/api/analyze` or `/api/analyze-file` depending on which tab (paste vs. upload) is active. No build step.

## Key design decisions

- **Structured output throughout**: all three nodes use `llm.with_structured_output(...)` — the LLM is never asked to return freeform text.
- **`temperature=0`** on the LLM for deterministic scoring.
- **Static files mounted last** in `main.py` — this is intentional and must stay that way to avoid the `"/"` mount catching API requests.
- **`pdfplumber`** is used for PDF extraction (text-based only; scanned PDFs are rejected with a 400).
